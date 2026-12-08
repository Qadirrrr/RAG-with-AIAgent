"""Per-message answer ratings (thumbs up / down).

Ratings live in their own table so the existing messages table needs
no migration: the table is created by Base.metadata.create_all on
startup, like every other table in the project. One row per message,
upserted on change; deleting the rating row clears it. This module is
imported by app.routes.ratings, which main.py imports before
init_db() runs, so the table exists before any rating is saved.
"""
from sqlalchemy import Column, DateTime, ForeignKey, String

from app.db import Base, _new_id, _utcnow


class MessageRating(Base):
    __tablename__ = "message_ratings"

    id = Column(String(64), primary_key=True, default=_new_id)
    message_id = Column(String(64), ForeignKey("messages.id"), nullable=False, unique=True, index=True)
    rating = Column(String(16), nullable=False)  # "up" or "down"
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, nullable=False)
