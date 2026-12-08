"""Visitor leads captured by the website widget.

A visitor on a customer website can share their name and email before
chatting; the owner sees them on the Integrations page. The table is
created by Base.metadata.create_all on startup, like every other
table in the project, so no migration step is needed. This module is
imported by app.routes.leads, which main.py imports before init_db()
runs, so the table exists before any lead is saved.
"""
from sqlalchemy import Column, DateTime, ForeignKey, String

from app.db import Base, _new_id, _utcnow


class Lead(Base):
    __tablename__ = "leads"

    id = Column(String(64), primary_key=True, default=_new_id)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    agent_id = Column(String(64), ForeignKey("agents.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
