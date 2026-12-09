import hashlib
import logging
import os
import re
import time
from collections import OrderedDict
from typing import List, Dict, Any, Optional, Set, Tuple

import httpx
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from app.config import settings
from app.services.language import (
    ENGLISH_REFUSAL,
    ROMAN_URDU_REFUSAL,
    basic_conversation_reply,
    build_answer_system_prompt,
    contains_urdu_script,
    detect_user_language,
    fallback_message,
    gloss_query_for_retrieval,
    normalize_roman_urdu_text,
    question_with_english_gloss,
    refusal_for_language,
    roman_urdu_translation_messages,
    strip_urdu_script,
)
from app.services.vector_store import vector_store_service
from app.services.storage import storage_service
from app.models.schemas import ChatResponse, DocumentSource

logger = logging.getLogger("rag_agent")

# Provider -> allowed chat models (validated again in routes/agents.py).
# Ollama is the only provider. The set holds known-good defaults, but
# any qwen* model string is also accepted (see is_model_allowed),
# because the exact tag installed on the self-hosted server is chosen
# by the operator.
ALLOWED_MODELS = {
    "ollama": {"qwen2.5:7b", "qwen2.5:3b", "qwen2.5:14b", "qwen2.5:32b", "qwen3:8b"},
}


def is_model_allowed(provider: str, model: str) -> bool:
    if provider != "ollama":
        return False
    return bool(model) and (model in ALLOWED_MODELS["ollama"] or model.startswith("qwen"))


# ---------------------------------------------------------------------------
# Pulled-model fallback
#
# A chatbot can be stored with any qwen* tag, but the self-hosted Ollama
# server only serves models that were actually pulled onto it. Asking
# Ollama for an unpulled model fails every chat with a 404 "model not
# found", so before building the LLM we check the server's pulled list
# (GET /api/tags, the same endpoint the health route uses) and fall back
# to the configured default model when the stored one is missing. The
# stored model in the DB is never changed; the fallback happens at call
# time only. The pulled list is cached briefly so chat is not slowed by
# an extra request on every message. If the tags fetch fails (Ollama
# unreachable), the resolver returns the requested model unchanged and
# the existing unavailable/error handling runs exactly as before.
# ---------------------------------------------------------------------------
_TAGS_TIMEOUT_SECONDS = 3.0
_TAGS_CACHE_SECONDS = 30.0
_pulled_models_cache: Dict[str, Any] = {"names": None, "fetched_at": 0.0}


def _get_pulled_model_names() -> Optional[Set[str]]:
    """Names of the models pulled on the Ollama server, or None on failure."""
    now = time.monotonic()
    cached = _pulled_models_cache["names"]
    if cached is not None and now - _pulled_models_cache["fetched_at"] < _TAGS_CACHE_SECONDS:
        return cached
    try:
        resp = httpx.get(settings.OLLAMA_BASE_URL.rstrip("/") + "/api/tags",
                         timeout=_TAGS_TIMEOUT_SECONDS)
        if resp.status_code != 200:
            return None
        names = {
            entry.get("name", "")
            for entry in resp.json().get("models", [])
            if isinstance(entry, dict) and entry.get("name")
        }
    except Exception:
        return None
    _pulled_models_cache["names"] = names
    _pulled_models_cache["fetched_at"] = now
    return names


def _is_pulled(model: str, pulled: Set[str]) -> bool:
    if model in pulled:
        return True
    # Ollama lists untagged models with a ":latest" suffix, so a stored
    # bare name (for example "qwen2.5") also matches "qwen2.5:latest".
    return ":" not in model and f"{model}:latest" in pulled


def resolve_chat_model(model: Optional[str]) -> str:
    """Resolve the model a chat should actually run with.

    Returns the stored model when it is pulled on the Ollama server.
    When it is not pulled, falls back to settings.OLLAMA_MODEL if that
    one is pulled. When the pulled list cannot be fetched, returns the
    stored model unchanged so a down server is handled by the existing
    error paths, not masked here.
    """
    requested = model if is_model_allowed("ollama", model or "") else settings.OLLAMA_MODEL
    pulled = _get_pulled_model_names()
    if pulled is None or _is_pulled(requested, pulled):
        return requested
    default = settings.OLLAMA_MODEL
    if _is_pulled(default, pulled):
        return default
    return requested


# ---------------------------------------------------------------------------
# Repeated-question answer cache
#
# Retrieval still runs before a cache lookup. The key contains the exact
# retrieved context, agent, question, language, resolved model, agent
# instructions/name, citation setting and recent history. Therefore a
# document or chatbot change produces a different key instead of serving
# a stale answer. Only successful grounded answers are stored; refusals
# and provider/error fallbacks are never cached.
# ---------------------------------------------------------------------------
_answer_cache: "OrderedDict[str, Tuple[float, str, List[DocumentSource]]]" = OrderedDict()


def _normalize_cache_question(question: str) -> str:
    normalized = " ".join((question or "").casefold().split())
    return normalized.strip(" \t\r\n?.!؟۔")


def _answer_cache_key(*, agent_id: Optional[str], question: str,
                      user_language: str, model: Optional[str],
                      agent_name: str, instructions: str,
                      show_citations: bool, context_text: str,
                      history: Optional[List[Dict[str, str]]]) -> str:
    recent_history = [
        (str(msg.get("role") or ""), str(msg.get("content") or ""))
        for msg in (history or [])[-6:]
    ]
    raw = repr((
        str(agent_id or "global"),
        _normalize_cache_question(question),
        user_language,
        resolve_chat_model(model),
        agent_name,
        instructions,
        bool(show_citations),
        context_text,
        recent_history,
    ))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_cached_answer(key: str) -> Optional[Tuple[str, List[DocumentSource]]]:
    if not getattr(settings, "ANSWER_CACHE_ENABLED", True):
        return None
    entry = _answer_cache.get(key)
    if entry is None:
        return None
    expires_at, response, sources = entry
    if expires_at <= time.monotonic():
        _answer_cache.pop(key, None)
        return None
    _answer_cache.move_to_end(key)
    return response, list(sources)


def _is_cacheable_answer(response: str) -> bool:
    text = (response or "").strip()
    if not text or text in {ENGLISH_REFUSAL, ROMAN_URDU_REFUSAL}:
        return False
    lowered = text.casefold()
    blocked_prefixes = (
        "error generating answer:",
        "something went wrong",
        "the self-hosted ollama service is not available",
        "ai provider rate limit",
        "the assistant is taking longer",
        "ai model is waqt dastiyab nahi",
        "ai service ki had poori",
        "jawab mein zyada waqt",
        "jawab banane mein masla",
    )
    return not lowered.startswith(blocked_prefixes)


def _store_cached_answer(key: str, response: str,
                         sources: Optional[List[DocumentSource]] = None) -> None:
    if not getattr(settings, "ANSWER_CACHE_ENABLED", True):
        return
    if not _is_cacheable_answer(response):
        return
    ttl = max(1, int(getattr(settings, "ANSWER_CACHE_TTL_SECONDS", 86400)))
    max_entries = max(1, int(getattr(settings, "ANSWER_CACHE_MAX_ENTRIES", 500)))
    _answer_cache[key] = (
        time.monotonic() + ttl,
        response,
        list(sources or []),
    )
    _answer_cache.move_to_end(key)
    while len(_answer_cache) > max_entries:
        _answer_cache.popitem(last=False)


def clear_answer_cache() -> None:
    """Clear cached answers (used by tests and future admin actions)."""
    _answer_cache.clear()


_META_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"based\s+on|according\s+to|from|per|using|in|as\s+per|drawing\s+from|referring\s+to"
    r")\s+(?:the\s+|my\s+|your\s+)?(?:"
    r"(?:provided|given|available|above|shared|uploaded|stored|following)\s+"
    r")*(?:"
    r"knowledge(?:\s+base)?|reference(?:\s+information)?|information|context|data|"
    r"facts|details|documents?|text|sources?|resume|cv|profile"
    r")(?:\s+(?:provided|above|given|available|shared))?\s*[,:\-\u2013\u2014]?\s*",
    re.IGNORECASE,
)
_INLINE_SOURCE_RE = re.compile(r"\s*[\(\[]\s*Source\s*:[^\)\]]+[\)\]]", re.IGNORECASE)
# Catch any remaining sentence that starts with a meta-disclosure phrase
_META_SENTENCE_RE = re.compile(
    r"^(?:based\s+on\s+(?:the\s+)?(?:provided|given|available|above)?\s*(?:knowledge|information|context|document|data|facts)[^,\n]*[,\n]\s*)",
    re.IGNORECASE,
)
# Lead-ins that name the document as the speaker ("The document states that ...",
# "As mentioned in the document, ..."): strip only the lead-in, keep the fact.
_DOC_VERB_PREFIX_RE = re.compile(
    r"^\s*(?:the\s+documents?|this\s+document)\s+"
    r"(?:says?|states?|mentions?|shows?|indicates?|notes?|lists?|contains?|provides?)\s+(?:that\s+)?",
    re.IGNORECASE,
)
_AS_MENTIONED_RE = re.compile(
    r"^\s*as\s+(?:mentioned|stated|noted|described|explained)\s+in\s+(?:the\s+)?(?:documents?|text|above|knowledge|context)[^,\n]*[,\n]\s*",
    re.IGNORECASE,
)


def clean_answer_text(text: str) -> str:
    """Remove robotic meta-references ('Based on the provided knowledge...') and inline source tags."""
    if not text:
        return text
    cleaned = _INLINE_SOURCE_RE.sub("", text)
    # Strip up to three chained meta-prefixes if present
    for _ in range(3):
        next_cleaned = _META_PREFIX_RE.sub("", cleaned, count=1).lstrip()
        next_cleaned = _DOC_VERB_PREFIX_RE.sub("", next_cleaned, count=1).lstrip()
        next_cleaned = _AS_MENTIONED_RE.sub("", next_cleaned, count=1).lstrip()
        if next_cleaned == cleaned:
            break
        cleaned = next_cleaned
    # Also strip trailing sentence-level disclosure that starts the response
    cleaned = _META_SENTENCE_RE.sub("", cleaned).lstrip()
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned.strip() or text.strip()


# Backward-compatible alias
clean_meta_prefix = clean_answer_text


# Hard output cap for one answer. 512 tokens is far above a short
# answer and still allows a full commands list, while stopping runaway
# generation on the CPU-only server.
DEFAULT_MAX_TOKENS = 512


def _extract_llm_text(result) -> str:
    """Plain text out of an LLM invoke result (str or list content)."""
    content = getattr(result, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("text"):
                parts.append(part["text"])
            elif isinstance(part, str):
                parts.append(part)
        return "\n".join(parts) if parts else str(content)
    return str(content) if content else ""


class RAGAgentService:
    def __init__(self):
        pass

    def _get_llm(self, provider: Optional[str] = None, model: Optional[str] = None,
                 temperature: float = 0.1,
                 num_predict: int = DEFAULT_MAX_TOKENS) -> Optional[Any]:
        """Build the LLM client for the self-hosted Ollama server.

        Ollama is the only provider and needs no API key. The provider
        argument is accepted for call compatibility and ignored.
        """
        chosen_model = resolve_chat_model(model)
        try:
            from langchain_ollama import ChatOllama
            return ChatOllama(
                model=chosen_model,
                temperature=temperature,
                base_url=settings.OLLAMA_BASE_URL.rstrip("/"),
                # keep_alive: the model stays loaded for 30 minutes, so
                # the next question never pays a model-reload cost.
                keep_alive="30m",
                num_ctx=4096,
                num_predict=num_predict,
            )
        except Exception as e:
            logger.error(f"Failed to initialize ChatOllama: {e}")
            return None

    async def answer_question(self, question: str, history: List[Dict[str, str]] = None,
                              agent_config: Optional[Dict[str, Any]] = None,
                              agent_id: Optional[str] = None) -> ChatResponse:
        """Answer a question with RAG.

        agent_config (optional): {"name", "instructions", "language",
        "provider", "model", "temperature", "greeting"}.
        agent_id (optional): when given, retrieval searches ONLY that
        agent's own Chroma collection. When omitted, the legacy global
        collection is used (old /api/chat route).
        """
        agent_config = agent_config or {}
        provider = agent_config.get("provider")
        model = agent_config.get("model")
        # Accuracy mode (owner's order, 2026-12-08): temperature is pinned
        # to 0.1 for deterministic, precise answers. The chatbot's stored
        # temperature is ignored on purpose; speed/creativity tuning
        # comes later. The same pinned value reaches agent mode, which
        # reuses the LLM built here.
        temperature = 0.1
        # Answers mirror the question language. Roman Urdu is glossed
        # for retrieval and drafted in English, then translated.
        user_language = detect_user_language(question)
        instructions = agent_config.get("instructions") or ""
        agent_name = agent_config.get("name") or "AI Assistant"

        show_citations = bool(agent_config.get("show_citations"))
        mode = agent_config.get("mode") or "rag"

        # Basic greetings / small talk: answer directly, before retrieval
        # or the LLM, so "hello" never hits the RAG refusal branch.
        basic_reply = basic_conversation_reply(
            question, agent_name=agent_name,
            agent_greeting=agent_config.get("greeting") or "",
            agent_description=agent_config.get("description") or "")
        if basic_reply is not None:
            return ChatResponse(response=basic_reply, sources=[], agent_steps=[])

        llm = self._get_llm(
            provider=provider, model=model, temperature=temperature)
        if not llm:
            msg = fallback_message(
                user_language, "unavailable", model=settings.OLLAMA_MODEL)
            return ChatResponse(
                response=msg,
                sources=[],
                agent_steps=["Provider check failed."]
            )

        # Agent mode: hand over to the LangGraph tool-calling engine.
        if mode == "agent" and agent_id:
            try:
                from app.services.agent_engine import run_agent_answer
                return await run_agent_answer(
                    llm=llm, question=question, history=history,
                    agent_config=agent_config, agent_id=agent_id)
            except Exception as e:
                logger.warning(f"[RAG] Agent mode fallback to standard RAG for agent={agent_id}: {e}")

        agent_steps = []

        # 1. Vector retrieval: tenant collection only when agent_id is set.
        # Retrieval is strictly scoped to this agent's own Chroma collection.
        try:
            agent_steps.append("Retrieving knowledge...")
            if agent_id:
                from app.services.tenant_vector_store import tenant_vector_store
                docs = tenant_vector_store.similarity_search(agent_id, question, k=settings.RETRIEVAL_K)
            else:
                docs = vector_store_service.similarity_search(
                    gloss_query_for_retrieval(question), k=settings.RETRIEVAL_K)
        except Exception as e:
            logger.error(f"[RAG] Knowledge retrieval failed for agent={agent_id}: {e}", exc_info=True)
            docs = []
            agent_steps.append("Knowledge search warning.")

        # Verify every returned chunk actually belongs to THIS agent (defence-in-depth).
        # If a chunk carries a different agent_id in metadata, discard it immediately.
        if docs and agent_id:
            before = len(docs)
            docs = [
                d for d in docs
                if not (d.metadata or {}).get("agent_id")
                or str((d.metadata or {}).get("agent_id")) == str(agent_id)
            ]
            discarded = before - len(docs)
            if discarded:
                logger.warning(
                    f"[RAG] Agent {agent_id}: discarded {discarded} chunk(s) with wrong agent_id"
                )

        logger.info(
            f"[RAG] Agent={agent_id or 'global'} | "
            f"query={question[:60]!r} | chunks_retrieved={len(docs)}"
        )

        context_parts = []
        sources: List[DocumentSource] = []
        if docs:
            seen_names = set()
            for doc in docs:
                content = (doc.page_content or "").strip()
                if content and content not in context_parts:
                    context_parts.append(content)
                if show_citations:
                    name = (doc.metadata or {}).get("document_name") or "Document"
                    if name not in seen_names:
                        seen_names.add(name)
                        sources.append(DocumentSource(
                            document_id=str((doc.metadata or {}).get("document_id") or ""),
                            document_name=name,
                            page=(doc.metadata or {}).get("page"),
                            snippet=content[:200],
                        ))

        # 2. Build the shared grounded-answer prompt. For Roman Urdu
        # this produces the English draft translated below.
        if not context_parts:
            return ChatResponse(
                response=refusal_for_language(user_language),
                sources=[],
                agent_steps=[]
            )

        context_text = "\n\n".join(context_parts)
        cache_key = _answer_cache_key(
            agent_id=agent_id, question=question,
            user_language=user_language, model=model,
            agent_name=agent_name, instructions=instructions,
            show_citations=show_citations, context_text=context_text,
            history=history)
        cached = _get_cached_answer(cache_key)
        if cached is not None:
            cached_response, cached_sources = cached
            return ChatResponse(
                response=cached_response,
                sources=cached_sources if show_citations else [],
                agent_steps=[])
        system_prompt = build_answer_system_prompt(
            agent_name, instructions, user_language=user_language)
        user_prompt = (
            f"Facts:\n{context_text}\n\n"
            f"Question:\n{question_with_english_gloss(question)}"
        )

        messages = [SystemMessage(content=system_prompt)]

        if history:
            recent_history = history[-6:]
            for msg in recent_history:
                if msg.get("role") == "user":
                    messages.append(HumanMessage(content=msg.get("content", "")))
                elif msg.get("role") == "assistant":
                    messages.append(AIMessage(content=msg.get("content", "")))

        messages.append(HumanMessage(content=user_prompt))

        # 3. Direct LLM invocation
        try:
            agent_steps.append("Generating answer...")
            result = await llm.ainvoke(messages)

            output_text = clean_meta_prefix(_extract_llm_text(result).strip())
            if not output_text:
                output_text = refusal_for_language(user_language)
            elif user_language == "ur":
                output_text = await _translate_draft_to_roman_urdu(
                    llm, output_text)

            if not agent_id:
                storage_service.increment_questions()
                storage_service.log_activity("chat", f"Asked: {question[:50]}...", "Answered")

            _store_cached_answer(
                cache_key, output_text,
                sources if show_citations else [])
            return ChatResponse(
                response=output_text,
                sources=sources if show_citations else [],
                agent_steps=[]
            )

        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                friendly_msg = fallback_message(user_language, "rate_limit")
            else:
                friendly_msg = fallback_message(
                    user_language, "error", error=error_str)

            return ChatResponse(
                response=friendly_msg,
                sources=[],
                agent_steps=[]
            )

    async def stream_answer(self, question: str, history: List[Dict[str, str]] = None,
                            agent_config: Optional[Dict[str, Any]] = None,
                            agent_id: Optional[str] = None):
        """Yield cleaned answer tokens as they arrive (async generator).

        Same pipeline as answer_question — greeting shortcut, retrieval
        (top-8 + reranker), same system prompt, temperature pinned to 0.1 —
        but the model is invoked with astream() and each chunk is cleaned
        through the holdback in _stream_cleaned before it is yielded.
        Agent mode is not streamed (LangGraph): it runs answer_question
        once and yields its answer as a single chunk. The caller owns
        saving the full answer after the stream ends.
        """
        agent_config = agent_config or {}
        temperature = 0.1
        user_language = detect_user_language(question)
        instructions = agent_config.get("instructions") or ""
        agent_name = agent_config.get("name") or "AI Assistant"
        show_citations = bool(agent_config.get("show_citations"))
        mode = agent_config.get("mode") or "rag"

        # Basic greetings / small talk: instant, stream as a single chunk.
        basic_reply = basic_conversation_reply(
            question, agent_name=agent_name,
            agent_greeting=agent_config.get("greeting") or "",
            agent_description=agent_config.get("description") or "")
        if basic_reply is not None:
            yield basic_reply
            return

        llm = self._get_llm(provider=agent_config.get("provider"),
                            model=agent_config.get("model"),
                            temperature=temperature)
        if not llm:
            yield fallback_message(
                user_language, "unavailable", model=settings.OLLAMA_MODEL)
            return

        # Agent mode: run the LangGraph engine once, stream its answer as a
        # single chunk (the engine itself is not streamed).
        if mode == "agent" and agent_id:
            try:
                from app.services.agent_engine import run_agent_answer
                result = await run_agent_answer(
                    llm=llm, question=question, history=history,
                    agent_config=agent_config, agent_id=agent_id)
                if result.response:
                    yield result.response
                return
            except Exception as e:
                logger.warning(f"[RAG] Agent mode fallback to standard RAG for agent={agent_id}: {e}")

        # 1. Vector retrieval: tenant collection only when agent_id is set.
        # (Same as answer_question: top-8, reranker inside similarity_search.)
        try:
            if agent_id:
                from app.services.tenant_vector_store import tenant_vector_store
                docs = tenant_vector_store.similarity_search(agent_id, question, k=settings.RETRIEVAL_K)
            else:
                docs = vector_store_service.similarity_search(
                    gloss_query_for_retrieval(question), k=settings.RETRIEVAL_K)
        except Exception as e:
            logger.error(f"[RAG] Knowledge retrieval failed for agent={agent_id}: {e}", exc_info=True)
            docs = []

        # Verify every returned chunk actually belongs to THIS agent.
        if docs and agent_id:
            docs = [
                d for d in docs
                if not (d.metadata or {}).get("agent_id")
                or str((d.metadata or {}).get("agent_id")) == str(agent_id)
            ]

        context_parts = []
        if docs:
            for doc in docs:
                content = (doc.page_content or "").strip()
                if content and content not in context_parts:
                    context_parts.append(content)

        # 2. Build the same shared grounded-answer prompt used by
        # answer_question, so streaming cannot drift from normal chat.
        if not context_parts:
            yield refusal_for_language(user_language)
            return

        context_text = "\n\n".join(context_parts)
        cache_key = _answer_cache_key(
            agent_id=agent_id, question=question,
            user_language=user_language,
            model=agent_config.get("model"),
            agent_name=agent_name, instructions=instructions,
            show_citations=show_citations, context_text=context_text,
            history=history)
        cached = _get_cached_answer(cache_key)
        if cached is not None:
            yield cached[0]
            return
        system_prompt = build_answer_system_prompt(
            agent_name, instructions, user_language=user_language)
        user_prompt = (
            f"Facts:\n{context_text}\n\n"
            f"Question:\n{question_with_english_gloss(question)}"
        )

        messages = [SystemMessage(content=system_prompt)]

        if history:
            recent_history = history[-6:]
            for msg in recent_history:
                if msg.get("role") == "user":
                    messages.append(HumanMessage(content=msg.get("content", "")))
                elif msg.get("role") == "assistant":
                    messages.append(AIMessage(content=msg.get("content", "")))

        messages.append(HumanMessage(content=user_prompt))

        # 3. English streams directly. Roman Urdu first completes the
        # grounded English draft, then streams only its translation.
        try:
            if user_language == "ur":
                result = await llm.ainvoke(messages)
                draft = clean_meta_prefix(
                    _extract_llm_text(result).strip())
                if not draft or draft == ENGLISH_REFUSAL:
                    yield ROMAN_URDU_REFUSAL
                    return
                streamed_parts = []
                async for token in _stream_roman_urdu_translation(
                        llm, draft):
                    streamed_parts.append(token)
                    yield token
                _store_cached_answer(cache_key, "".join(streamed_parts))
            else:
                streamed_parts = []
                async for token in _stream_cleaned(llm, messages):
                    streamed_parts.append(token)
                    yield token
                _store_cached_answer(cache_key, "".join(streamed_parts))
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                yield fallback_message(user_language, "rate_limit")
            else:
                yield fallback_message(
                    user_language, "error", error=error_str)

# --- Streaming ---------------------------------------------------------
# The answer cleaner only ever changes the START of an answer (anchored
# lead-in phrases) and inline "(Source: ...)" tags. Tokens are therefore
# streamed through a small holdback: while the answer's first word could
# still grow into a banned lead-in ("Based on...", "According to..."),
# nothing is emitted, until 60 raw characters have arrived — long enough
# for any such lead-in (at most ~40 chars, up to 3 chained) to be complete
# and stripped by the cleaner. After that the start is settled and the
# cleaned text is emitted as a growing delta. A trailing incomplete
# "(Source: ..." fragment is also held back until its closing bracket
# arrives, so the cleaner can remove the whole tag. At the end of the
# stream the remainder is flushed through the cleaner, with any dangling
# source fragment stripped. Cost: the first visible token can lag the
# model by up to ~15 tokens when the answer opens with a hold word;
# answers opening with any other word stream immediately.
_STREAM_HOLD_CHARS = 60
_STREAM_HOLD_WORDS = frozenset({
    "based", "according", "as", "from", "per", "using", "in",
    "drawing", "referring", "the", "this",
})
_INCOMPLETE_SOURCE_RE = re.compile(r"[\(\[]\s*Source\s*:[^\)\]]*$", re.IGNORECASE)


def _chunk_text(chunk) -> str:
    """Plain text out of one streamed LLM chunk (str or list content)."""
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict) and p.get("text"):
                parts.append(p["text"])
            elif isinstance(p, str):
                parts.append(p)
        return "\n".join(parts)
    return str(content) if content else ""


async def _stream_cleaned(llm, messages, roman_urdu: bool = False):
    """Yield cleaned answer tokens from llm.astream(messages).

    Same cleaner as the non-streaming path (clean_answer_text), applied
    through the holdback described above, so a document-mention lead-in
    never appears at the start of the stream either.
    """
    raw = ""
    emitted = ""
    released = False
    async for chunk in llm.astream(messages):
        raw += _chunk_text(chunk)
        if not released:
            stripped = raw.lstrip()
            first_word = stripped.split(None, 1)[0].lower() if stripped else ""
            if len(raw) >= _STREAM_HOLD_CHARS or first_word not in _STREAM_HOLD_WORDS:
                released = True
            else:
                continue
        cleaned = clean_answer_text(
            normalize_roman_urdu_text(raw) if roman_urdu else raw)
        safe_end = len(cleaned)
        m = _INCOMPLETE_SOURCE_RE.search(cleaned)
        if m:
            safe_end = m.start()
        if cleaned.startswith(emitted) and safe_end > len(emitted):
            yield cleaned[len(emitted):safe_end]
            emitted = cleaned[:safe_end]
    # Flush the remainder through the cleaner.
    cleaned = clean_answer_text(
        normalize_roman_urdu_text(raw) if roman_urdu else raw)
    cleaned = _INCOMPLETE_SOURCE_RE.sub("", cleaned)
    if cleaned.startswith(emitted):
        tail = cleaned[len(emitted):]
        if tail:
            yield tail


async def _translate_draft_to_roman_urdu(llm, english_text: str) -> str:
    """Translate a finished English draft; never return the draft.

    Roman Urdu must be Latin letters only. If the model writes Urdu
    script anywhere, retry once with a correction prompt, then strip
    any remaining script so it can never reach the user.
    """
    if not english_text or english_text == ENGLISH_REFUSAL:
        return ROMAN_URDU_REFUSAL
    translated = ""
    for retry in (False, True):
        system_prompt, user_prompt = roman_urdu_translation_messages(
            english_text, retry=retry)
        result = await llm.ainvoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ])
        translated = clean_answer_text(normalize_roman_urdu_text(
            _extract_llm_text(result).strip()))
        if translated and not contains_urdu_script(translated):
            return translated
    translated = strip_urdu_script(translated)
    return translated or ROMAN_URDU_REFUSAL


async def _stream_roman_urdu_translation(llm, english_text: str):
    """Yield only validated Roman Urdu, never Urdu script.

    The translation is buffered before anything is emitted so Urdu
    script cannot flash on screen before validation and retry.
    """
    translated = await _translate_draft_to_roman_urdu(llm, english_text)
    yield translated


rag_agent_service = RAGAgentService()




