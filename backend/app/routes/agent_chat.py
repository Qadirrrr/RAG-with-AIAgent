"""Tenant playground chat (JWT) and public widget/API chat (API key).

Both use the same RAG pipeline with the agent's own instructions,
language, provider and model, searching only that agent's collection.
"""
import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.db import Agent, ApiKey, Conversation, Message, Subscription, UsageEvent, ensure_free_subscription, get_db
from app.deps import get_current_user, get_workspace_or_404
from app.models.schemas import ConversationListOut, ConversationOut, DocumentSource, MessageOut, PublicChatRequest, SuggestedQuestionsOut, TenantChatRequest, TenantChatResponse, WidgetConfigOut
from app.services.rag_agent import rag_agent_service
from app.services.suggested_questions import get_suggested_questions

logger = logging.getLogger(__name__)

tenant_router = APIRouter(prefix="/api/workspaces", tags=["tenant-chat"])
public_router = APIRouter(prefix="/api/public", tags=["public-chat"])


def _agent_config(agent: Agent) -> dict:
    return {"name": agent.name, "instructions": agent.instructions or "", "language": agent.language,
            "provider": agent.provider, "model": agent.model, "temperature": agent.temperature,
            "greeting": agent.greeting or "", "description": agent.description or "",
            "mode": agent.mode or "rag",
            "show_citations": bool(agent.show_citations),
            "workspace_id": agent.workspace_id,
            "tools_enabled": agent.tools_enabled or ""}


def _require_active(agent: Agent):
    if not agent.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This chatbot is deactivated. Please activate it before chatting.")


def _check_message_limit(sub: Subscription):
    # Single-tenant self-hosted: no message limits enforced.
    pass


def _record_usage(db: Session, workspace_id: str, agent_id: str, sub: Subscription):
    db.add(UsageEvent(workspace_id=workspace_id, agent_id=agent_id, kind="chat", tokens_or_count=1))
    sub.messages_used_this_month = (sub.messages_used_this_month or 0) + 1
    db.commit()


async def _run_chat(db: Session, agent: Agent, workspace_id: str, sub: Subscription,
                    message: str, conversation_id, channel: str) -> TenantChatResponse:
    if not message or not message.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty.")
    _require_active(agent)
    _check_message_limit(sub)
    conversation = None
    if conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == conversation_id, Conversation.agent_id == agent.id).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conversation is None:
        conversation = Conversation(agent_id=agent.id, workspace_id=workspace_id,
                                    title=message.strip()[:60], channel=channel)
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    db.add(Message(conversation_id=conversation.id, role="user", content=message.strip()))
    db.commit()

    history_rows = db.query(Message).filter(Message.conversation_id == conversation.id).order_by(Message.created_at.asc()).all()
    # history_rows already includes the new user message as last; pass earlier turns only.
    history = [{"role": m.role, "content": m.content} for m in history_rows[:-1]][-6:]

    result = await rag_agent_service.answer_question(
        question=message.strip(), history=history, agent_config=_agent_config(agent), agent_id=agent.id)

    sources = result.sources if agent.show_citations else []
    stored = json.dumps([s.model_dump(mode="json") for s in sources]) if sources else "[]"
    assistant_message = Message(conversation_id=conversation.id, role="assistant", content=result.response,
                   sources=stored)
    db.add(assistant_message)
    db.commit()
    _record_usage(db, workspace_id, agent.id, sub)
    return TenantChatResponse(conversation_id=conversation.id, response=result.response,
                              sources=sources, agent_steps=[])


@tenant_router.post("/{workspace_id}/agents/{agent_id}/chat", response_model=TenantChatResponse)
async def tenant_chat(workspace_id: str, agent_id: str, payload: TenantChatRequest,
                      user=Depends(get_current_user), db: Session = Depends(get_db)):
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.workspace_id == ws.id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    sub = ensure_free_subscription(db, ws.id)
    return await _run_chat(db, agent, ws.id, sub, payload.message, payload.conversation_id, payload.channel or "playground")


async def _stream_chat_response(db: Session, agent: Agent, workspace_id: str, sub: Subscription,
                                message: str, conversation_id, channel: str) -> StreamingResponse:
    """SSE stream for one chat turn. Same turn as _run_chat, but tokens
    arrive as `data: {"token": "..."}` events and a final done event
    carries the saved ids. The full assistant answer is saved to the
    database AFTER the stream ends, exactly like the non-streaming path.
    A client disconnect stops the stream without crashing; whatever
    arrived is still saved."""
    if not message or not message.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty.")
    _require_active(agent)
    _check_message_limit(sub)
    conversation = None
    if conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == conversation_id, Conversation.agent_id == agent.id).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conversation is None:
        conversation = Conversation(agent_id=agent.id, workspace_id=workspace_id,
                                    title=message.strip()[:60], channel=channel)
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    db.add(Message(conversation_id=conversation.id, role="user", content=message.strip()))
    db.commit()

    history_rows = db.query(Message).filter(Message.conversation_id == conversation.id).order_by(Message.created_at.asc()).all()
    # history_rows already includes the new user message as last; pass earlier turns only.
    history = [{"role": m.role, "content": m.content} for m in history_rows[:-1]][-6:]

    async def event_gen():
        full_text = ""
        assistant_id = None
        try:
            async for token in rag_agent_service.stream_answer(
                    question=message.strip(), history=history,
                    agent_config=_agent_config(agent), agent_id=agent.id):
                full_text += token
                yield f"data: {json.dumps({'token': token})}\n\n"
        except asyncio.CancelledError:
            # Client closed the stream: save what arrived, then stop.
            logger.info(f"[chat-stream] client disconnected, agent={agent.id}")
            raise
        except Exception as e:
            logger.error(f"[chat-stream] error agent={agent.id}: {e}", exc_info=True)
            if not full_text.strip():
                full_text = "Something went wrong. Please try again."
                yield f"data: {json.dumps({'token': full_text})}\n\n"
        finally:
            if full_text.strip():
                assistant = Message(conversation_id=conversation.id, role="assistant",
                                    content=full_text, sources="[]")
                db.add(assistant)
                db.commit()
                db.refresh(assistant)
                assistant_id = assistant.id
        _record_usage(db, workspace_id, agent.id, sub)
        yield f"data: {json.dumps({'done': True, 'conversation_id': conversation.id, 'message_id': assistant_id})}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"})


@tenant_router.post("/{workspace_id}/agents/{agent_id}/chat/stream")
async def tenant_chat_stream(workspace_id: str, agent_id: str, payload: TenantChatRequest,
                             user=Depends(get_current_user), db: Session = Depends(get_db)):
    """SSE stream of the chat answer. Same turn as /chat, but tokens
    arrive as data: {"token": ...} events and a final done event."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.workspace_id == ws.id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    sub = ensure_free_subscription(db, ws.id)
    return await _stream_chat_response(db, agent, ws.id, sub, payload.message, payload.conversation_id, payload.channel or "playground")


def _get_agent_in_workspace(db: Session, ws, agent_id: str) -> Agent:
    """Agent scoped to this workspace, or 404 (never leaks another workspace's agent)."""
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.workspace_id == ws.id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    return agent


def _get_conversation_in_agent(db: Session, ws, agent: Agent, conversation_id: str) -> Conversation:
    """Conversation scoped to this workspace and agent, or 404."""
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.agent_id == agent.id,
        Conversation.workspace_id == ws.id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return conv


@tenant_router.get("/{workspace_id}/agents/{agent_id}/conversations", response_model=List[ConversationListOut])
def list_conversations(workspace_id: str, agent_id: str,
                       user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Conversations of this agent, newest first, with message count and first user message."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    convs = db.query(Conversation).filter(
        Conversation.agent_id == agent.id, Conversation.workspace_id == ws.id).order_by(
        Conversation.created_at.desc()).all()
    items = []
    for conv in convs:
        count = db.query(Message).filter(Message.conversation_id == conv.id).count()
        first = db.query(Message).filter(
            Message.conversation_id == conv.id, Message.role == "user").order_by(
            Message.created_at.asc()).first()
        last = db.query(Message).filter(Message.conversation_id == conv.id).order_by(
            Message.created_at.desc()).first()
        items.append(ConversationListOut(
            id=conv.id, agent_id=conv.agent_id, workspace_id=conv.workspace_id,
            title=conv.title or (first.content[:60] if first else ""),
            channel=conv.channel, message_count=count,
            first_message=(first.content[:200] if first else None),
            created_at=conv.created_at,
            updated_at=(last.created_at if last else conv.created_at)))
    return items


@tenant_router.get("/{workspace_id}/agents/{agent_id}/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(workspace_id: str, agent_id: str, conversation_id: str,
                     user=Depends(get_current_user), db: Session = Depends(get_db)):
    """One conversation with its messages in chronological order."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    conv = _get_conversation_in_agent(db, ws, agent, conversation_id)
    rows = db.query(Message).filter(Message.conversation_id == conv.id).order_by(
        Message.created_at.asc()).all()
    out_messages = []
    for m in rows:
        sources = []
        if m.role == "assistant" and m.sources:
            try:
                sources = [DocumentSource(**s) for s in json.loads(m.sources)]
            except Exception:
                sources = []
        out_messages.append(MessageOut(
            id=m.id, role=m.role, content=m.content, sources=sources,
            created_at=m.created_at))
    return ConversationOut(
        id=conv.id, agent_id=conv.agent_id, workspace_id=conv.workspace_id,
        title=conv.title, channel=conv.channel, created_at=conv.created_at, messages=out_messages)


@tenant_router.delete("/{workspace_id}/agents/{agent_id}/conversations/{conversation_id}")
def delete_conversation(workspace_id: str, agent_id: str, conversation_id: str,
                        user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete a conversation and its messages (cascade). 404 if not in this workspace+agent."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    conv = _get_conversation_in_agent(db, ws, agent, conversation_id)
    db.delete(conv)
    db.commit()
    return {"ok": True}


@tenant_router.get("/{workspace_id}/agents/{agent_id}/suggested-questions", response_model=SuggestedQuestionsOut)
async def suggested_questions(workspace_id: str, agent_id: str,
                              user=Depends(get_current_user), db: Session = Depends(get_db)):
    """3-4 questions built from this agent's own documents (cached, empty when it has none)."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    questions = await get_suggested_questions(db, agent)
    return SuggestedQuestionsOut(questions=questions)


def _api_key_or_401(db: Session, request: Request) -> ApiKey:
    """Resolve the X-Agent-Key header (or ?key=) to an active ApiKey row."""
    provided = request.headers.get("X-Agent-Key") or request.query_params.get("key") or ""
    if not provided:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Missing API key. Send it as the X-Agent-Key header or ?key= query parameter.")
    key_hash = hashlib.sha256(provided.encode("utf-8")).hexdigest()
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == key_hash, ApiKey.is_active == True).first()
    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    return api_key


@public_router.get("/widget-config", response_model=WidgetConfigOut)
def widget_config(request: Request, db: Session = Depends(get_db)):
    """Appearance config for the embeddable widget, keyed like public chat.

    Returns appearance only (title, welcome message, color, position, icon)
    so the widget can style itself per chatbot. No instructions, documents
    or other agent internals are exposed.
    """
    api_key = _api_key_or_401(db, request)
    agent = db.query(Agent).filter(Agent.id == api_key.agent_id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    _require_active(agent)
    icon = agent.widget_icon or "chat"
    icon_url = agent.widget_icon_url or ""
    if icon == "custom" and not icon_url:
        icon = "chat"
    return WidgetConfigOut(
        title=(agent.widget_title or "").strip() or agent.name,
        welcome_message=agent.widget_welcome_message or "Hello! How can I help you?",
        color=agent.widget_color or "#0F766E",
        position=agent.widget_position or "right",
        icon=icon,
        icon_url=icon_url,
        agent_name=agent.name)


@public_router.get("/agents/{key}/suggested-questions", response_model=SuggestedQuestionsOut)
async def public_suggested_questions(key: str, db: Session = Depends(get_db)):
    """Suggested questions for the website widget, keyed by API key in the path."""
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == key_hash, ApiKey.is_active == True).first()
    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    agent = db.query(Agent).filter(Agent.id == api_key.agent_id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    _require_active(agent)
    questions = await get_suggested_questions(db, agent)
    return SuggestedQuestionsOut(questions=questions)


@public_router.post("/chat", response_model=TenantChatResponse)
async def public_chat(payload: PublicChatRequest, request: Request, db: Session = Depends(get_db)):
    api_key = _api_key_or_401(db, request)
    if payload.agent_id:
        # Caller named a chatbot explicitly: it must be the one this key
        # belongs to.
        agent = db.query(Agent).filter(Agent.id == payload.agent_id).first()
        if not agent or agent.id != api_key.agent_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key does not match this agent.")
    else:
        # No agent_id: the key itself identifies the chatbot.
        agent = db.query(Agent).filter(Agent.id == api_key.agent_id).first()
        if not agent:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    api_key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    sub = ensure_free_subscription(db, agent.workspace_id)
    return await _run_chat(db, agent, agent.workspace_id, sub, payload.message,
                           payload.conversation_id, payload.channel or "widget")


@public_router.post("/chat/stream")
async def public_chat_stream(payload: PublicChatRequest, request: Request, db: Session = Depends(get_db)):
    """SSE stream of the public widget chat. Same API-key auth as /chat."""
    api_key = _api_key_or_401(db, request)
    if payload.agent_id:
        # Caller named a chatbot explicitly: it must be the one this key
        # belongs to.
        agent = db.query(Agent).filter(Agent.id == payload.agent_id).first()
        if not agent or agent.id != api_key.agent_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key does not match this agent.")
    else:
        # No agent_id: the key itself identifies the chatbot.
        agent = db.query(Agent).filter(Agent.id == api_key.agent_id).first()
        if not agent:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    api_key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    sub = ensure_free_subscription(db, agent.workspace_id)
    return await _stream_chat_response(db, agent, agent.workspace_id, sub, payload.message,
                                       payload.conversation_id, payload.channel or "widget")
