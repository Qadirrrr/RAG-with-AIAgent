"""Website widget lead capture.

Visitors on a customer website can share their name and email before
chatting. Leads are stored per agent and listed for the owner on the
Integrations page. Public creation uses the same X-Agent-Key auth as
public chat; the owner list is workspace+agent scoped like the other
tenant endpoints.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, get_workspace_or_404
from app.models.lead import Lead
from app.models.schemas import LeadCreate, LeadOut
from app.routes.agent_chat import _api_key_or_401, _get_agent_in_workspace

tenant_router = APIRouter(prefix="/api/workspaces", tags=["leads"])
public_router = APIRouter(prefix="/api/public", tags=["leads"])


def _validate_lead(payload: LeadCreate):
    """Clean name/email or raise 400. Returns (name, email)."""
    name = (payload.name or "").strip()
    email = (payload.email or "").strip()
    if not name or len(name) > 80:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Name is required (max 80 characters).")
    at = email.find("@")
    if at <= 0 or "." not in email[at + 1:] or len(email) > 255:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid email address is required.")
    return name, email


@public_router.post("/leads")
def create_lead(payload: LeadCreate, request: Request, db: Session = Depends(get_db)):
    """Save a visitor lead from the website widget (API-key auth)."""
    api_key = _api_key_or_401(db, request)
    name, email = _validate_lead(payload)
    lead = Lead(workspace_id=api_key.workspace_id, agent_id=api_key.agent_id,
                name=name, email=email)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return {"ok": True, "id": lead.id}


@tenant_router.get("/{workspace_id}/agents/{agent_id}/leads", response_model=List[LeadOut])
def list_leads(workspace_id: str, agent_id: str,
               user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Leads for this agent, newest first (owner only, workspace+agent scoped)."""
    ws = get_workspace_or_404(workspace_id, user, db)
    agent = _get_agent_in_workspace(db, ws, agent_id)
    rows = db.query(Lead).filter(
        Lead.agent_id == agent.id, Lead.workspace_id == ws.id).order_by(
        Lead.created_at.desc()).all()
    return [LeadOut(id=r.id, workspace_id=r.workspace_id, agent_id=r.agent_id,
                    name=r.name, email=r.email, created_at=r.created_at) for r in rows]
