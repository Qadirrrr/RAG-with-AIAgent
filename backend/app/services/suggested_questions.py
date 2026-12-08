"""Suggested questions for a chatbot, built from its own documents.

The Playground and the website widget show 3-4 short questions a
visitor might ask, so a new visitor immediately sees what the chatbot
can answer. Questions come from the agent's real documents (titles +
a few chunk excerpts) via the same self-hosted qwen model; nothing is
invented from thin air. When the agent has no documents, the endpoint
returns an empty list and the UI shows nothing rather than fake
questions. Results are cached in memory per agent (keyed by document
count + newest document timestamp, 1h TTL) so opening the chat does
not call the LLM every time.
"""
import logging
import re
import time
from typing import List, Optional

from sqlalchemy.orm import Session

from app.db import Agent, Document
from app.services.language import detect_user_language
from app.services.tenant_vector_store import tenant_vector_store

logger = logging.getLogger("suggested_questions")

_CACHE_TTL_SECONDS = 3600.0
_cache = {}  # agent_id -> (key, questions, fetched_at)


def _clean_question(line: str) -> Optional[str]:
    text = (line or "").strip()
    text = re.sub(r"^[\-\*\u2022\d\.\)\s]+", "", text).strip()
    text = text.strip("\"'").strip()
    if len(text) < 8 or len(text) > 160:
        return None
    if not text.endswith("?"):
        text += "?"
    return text


def _template_questions(titles: List[str]) -> List[str]:
    out = []
    for title in titles:
        name = (title or "").strip()
        name = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name)
        name = name.replace("_", " ").replace("-", " ").strip()
        if not name:
            continue
        question = f"What is covered in {name}?"
        if question not in out:
            out.append(question)
        if len(out) >= 4:
            break
    return out


def _fill_with_templates(titles: List[str], extra: List[str]) -> List[str]:
    questions = list(extra)
    for question in _template_questions(titles):
        if question not in questions:
            questions.append(question)
        if len(questions) >= 4:
            break
    return questions[:4]


async def get_suggested_questions(db: Session, agent: Agent) -> List[str]:
    """3-4 questions grounded in this agent's processed documents."""
    docs = (
        db.query(Document)
        .filter(Document.agent_id == agent.id, Document.status == "processed")
        .order_by(Document.created_at.desc())
        .limit(5)
        .all()
    )
    if not docs:
        return []
    titles = [d.filename for d in docs]
    newest = max((d.created_at for d in docs if d.created_at), default=None)
    cache_key = ("english-v1", len(docs), newest.isoformat() if newest else "")
    cached = _cache.get(agent.id)
    if cached and cached[0] == cache_key and time.monotonic() - cached[2] < _CACHE_TTL_SECONDS:
        return list(cached[1])

    questions: List[str] = []
    try:
        samples = tenant_vector_store.sample_chunks(agent.id, limit=12)
        excerpts = []
        for sample in samples:
            text = (sample.get("text") or "").strip()
            if text:
                excerpts.append(text[:300])
            if len(excerpts) >= 6:
                break
        context = "Documents:\n" + "\n".join(f"- {t}" for t in titles)
        if excerpts:
            context += "\n\nExcerpts:\n" + "\n\n".join(excerpts)
        from app.services.rag_agent import rag_agent_service

        llm = rag_agent_service._get_llm(
            provider=agent.provider, model=agent.model, temperature=0.1,
            num_predict=160)
        if llm is not None:
            from langchain_core.messages import HumanMessage, SystemMessage

            messages = [
                SystemMessage(content=(
                    "Write exactly 4 short questions in English only that "
                    "a visitor might ask about the content below. "
                    "Understand Roman Urdu or Urdu content accurately, but "
                    "write every question in English. One question per "
                    "line, no numbering, no extra text.")),
                HumanMessage(content=context),
            ]
            result = await llm.ainvoke(messages)
            if isinstance(result.content, str):
                raw = result.content
            elif isinstance(result.content, list):
                raw = "\n".join(
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in result.content
                )
            else:
                raw = ""
            seen = set()
            for line in raw.splitlines():
                question = _clean_question(line)
                if (question and detect_user_language(question) != "ur"
                        and question.lower() not in seen):
                    seen.add(question.lower())
                    questions.append(question)
                if len(questions) >= 4:
                    break
    except Exception as e:
        logger.warning(f"[suggested] LLM suggestions failed for agent={agent.id}: {e}")

    questions = _fill_with_templates(titles, questions)
    _cache[agent.id] = (cache_key, list(questions), time.monotonic())
    return questions
