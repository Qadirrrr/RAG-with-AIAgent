"""Answer ratings (thumbs up / down) for the Playground and the widget.

Tenant endpoint: the owner rates any assistant message in one of the
agent's conversations (workspace+agent+conversation scoped). Public
endpoint: the website widget rates by API key. Ratings are stored in
message_ratings (see app.models.message_rating); one row per message,
upserted on change, deleted when cleared.
"""
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import ApiKey, Conversation, Message, get_db
from app.deps import get_current_user, get_workspace_or_404
from app.models.message_rating import MessageRating
from app.models.schemas import PublicRatingRequest, RatingRequest
from app.routes.agent_chat import _get_agent_in_workspace, _get_conversation_in_agent

tenant_router = APIRouter(prefix="/api/workspaces", tags=["ratings"])
public_router = APIRouter(prefix="/api/public", tags=["ratings"])


def _validate_rating(value):
    if value not in ("up", "down", None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="rating must be 'up', 'down', or null.")
    return value


def _set_rating(db: Session, message: Message, rating):
    """Upsert (or delete, when rating is None) the rating row. Returns the saved rating."""
    row = db.query(MessageRating).filter(MessageRating.message_id == message.id).first()
    if rating is None:
        if row:
            db.delete(row)
            db.commit()
        return None
    if row:
        row.rating = rating
    else:
        row = MessageRating(message_id=message.id, rating=rating)
        db.add(row)
    db.commit()
    return rating


def _rate_assistant_message(db: Session, message: Message, rating):
    if not message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    if message.role != "assistant":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only assistant messages can be rated.")
    saved = _set_rating(db, message, _validate_rating(rating))
    return {"ok": True, "message_id": message.id, "rating": saved}


@tenant_router.post("/{workspace_id}/agents/{agent_id}/conversations/{conversation_id}/messages/{message_id}/rating")
def rate_message(workspace_id: str, agent_id: str, conversation_id: str, message_id: str,
                 payload: RatingRequest, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Rate (or clear the rating of) an assistant message. Workspace+agent+conversation scoped."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    conv = _get_conversation_in_agent(db, ws, agent, conversation_id)
    message = db.query(Message).filter(
        Message.id == message_id, Message.conversation_id == conv.id).first()
    return _rate_assistant_message(db, message, payload.rating)


@public_router.post("/chat/rating")
def public_rate_message(payload: PublicRatingRequest, request: Request, db: Session = Depends(get_db)):
    """Rate an assistant message from the website widget (API-key auth)."""
    provided = payload.agent_key or request.headers.get("X-Agent-Key") or request.query_params.get("key") or ""
    if not provided:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing API key.")
    key_hash = hashlib.sha256(provided.encode("utf-8")).hexdigest()
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == key_hash, ApiKey.is_active == True).first()
    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    conv = db.query(Conversation).filter(
        Conversation.id == payload.conversation_id, Conversation.agent_id == api_key.agent_id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    message = db.query(Message).filter(
        Message.id == payload.message_id, Message.conversation_id == conv.id).first()
    return _rate_assistant_message(db, message, payload.rating)
