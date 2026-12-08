import logging
import os
import re
import time
from typing import List, Dict, Any, Optional, Set

import httpx
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from app.config import settings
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


# ---------------------------------------------------------------------------
# Answer language: mirror the user's message language
#
# The stored agent Language field is fixed to English, but answers now
# follow the language the user actually wrote in: Roman Urdu (Latin-
# script Urdu) gets a Roman Urdu answer, English gets an English answer.
# Detection is a plain word-list match — no new dependencies. Mixed
# Roman Urdu/English messages answer in Roman Urdu. When nothing
# matches, default to English (the previous behaviour).
# ---------------------------------------------------------------------------

_ROMAN_URDU_WORDS = frozenset({
    "kya", "kiya", "hai", "hain", "mera", "meri", "mere", "ye", "yeh", "wo", "woh",
    "kaise", "kaisa", "kaisi", "batao", "bata", "bataen", "bataye", "batayen",
    "btayen", "btaye", "btao", "bta",
    "shukriya", "salaam", "salam", "aoa", "mujhe", "mujha", "tum", "tumhara",
    "tumhari", "tumhare", "aap", "aapka", "aapki", "apka", "apki",
    "ka", "ki", "ke", "ko", "mein", "ma", "hoon", "hun", "ho", "tha", "thi",
    "karo", "karna", "kare", "karein", "kar", "kr", "krna", "kyun", "kab", "kahan",
    "kidhar", "kon", "kaun", "acha", "achha", "theek", "nahi", "nahin",
    "bhi", "aur", "se", "kis", "kisko", "kisne", "de", "lo", "ja", "aa",
    "raha", "rahi", "rahe", "rha", "rhi", "rhe", "gaya", "gayi", "gaye", "chahiye", "sakta",
    "sakti", "sakte", "hoga", "hogi", "honge", "naam", "umar", "kaam",
    "allah", "hafiz", "khuda", "kuch", "koi", "sab", "kabhi", "abhi",
    "aaj", "kal", "phir", "bohat", "bahut", "zyada",
    # Common chat spelling variants (Qadir's real spellings, 2026-12-08).
    # Collision words stay excluded on purpose: "main", "the", "do",
    # "par", and "ha" (laughter false-positive risk).
    "kesa", "kesy", "kaisay", "mjhy", "mujhy", "kia", "nhi", "chahye",
    "bht", "boht", "thk", "jab", "tab", "konsa", "konsi", "kitna",
    "kitni", "kiun", "idhar", "udhar",
})
_URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def detect_user_language(text: str) -> str:
    """Return "ur" when the message is Roman Urdu (or Urdu script), else "en"."""
    if not text:
        return "en"
    if _URDU_SCRIPT_RE.search(text):
        return "ur"
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & _ROMAN_URDU_WORDS:
        return "ur"
    return "en"


def language_note_for(language: str) -> str:
    """System-prompt language instruction for a detected language."""
    if language == "ur":
        return ("Answer in Roman Urdu — Urdu written in the Latin alphabet, "
                "the way people type it in chat (for example 'mera naam kya hai'). "
                "Write your whole answer in Roman Urdu, not in Urdu script and not in English. "
                "IMPORTANT — do NOT translate loosely: FIRST compose the full, complete answer from "
                "the Facts exactly as you would in English — start with what the thing IS (its purpose "
                "or definition), then include EVERY relevant fact in the same order and with the same "
                "completeness. THEN render that SAME complete answer in Roman Urdu. Never drop, shorten, "
                "reorder, or summarise away facts when switching language. Technical and product names "
                "(PushMsgs, React, Tailwind, Node.js, Express, PostgreSQL, Redis, and any other name "
                "from the Facts) must stay in English EXACTLY as written — never transliterate, "
                "translate, or split them (never write 'React act' for React). "
                "Write PROFESSIONAL Roman Urdu: use standard, consistent spellings throughout the "
                "whole answer (hai, kya, kaise, mein, aap, karna, hota, chahiye, batao, samajh, "
                "asaan) — never mix random spelling variants in one answer. Use natural, correct "
                "Roman Urdu word order and grammar; never write garbled or awkward sentences. Do "
                "not use Urdu script, and do not mix in English sentences (single English technical "
                "words and names are fine). "
                "STYLE EXAMPLE ONLY (copy this style, not its facts — always answer from the Facts, "
                "never from this example): Q: 'PushMsg kya hai?' A: 'PushMsgs ek self-hosted web "
                "push notification platform hai. Is se website owners apni website connect karke "
                "subscribers ko notifications bhej sakte hain, ek hi dashboard se.'")
    return "Answer in English."


def refusal_for(language: str) -> str:
    """The 'no information' refusal in the answer language."""
    if language == "ur":
        return "Mere paas is ke baare mein maloomat nahi hai."
    return "I do not have that information."


# ---------------------------------------------------------------------------
# Roman Urdu two-pass: compose in English, then translate
#
# The 7B model generates garbled Roman Urdu when asked to compose in it
# directly (wrong verb forms, broken word order), even with the style
# guide above. So Roman Urdu answers are built in two passes: pass 1
# composes the answer in ENGLISH from the Facts (the normal prompt,
# without the Roman Urdu rendering instruction), pass 2 translates that
# finished English answer into professional Roman Urdu with the
# dedicated prompt below. English answers stay single-pass. Trade-off
# (owner's order: accuracy first, speed later): a Roman Urdu answer
# costs two model calls, so it takes roughly twice as long.
# ---------------------------------------------------------------------------

# Speed caps (2026-12-08): Roman Urdu answers cost two model calls on
# an 8GB CPU-only server, so both passes get a hard output cap. 400
# tokens is far above a short 2-4 line answer (~80 tokens) and still
# allows a full commands list (~10-15 items with descriptions, plus
# translation headroom), while stopping runaway generation. English
# answers keep the previous 512 cap, unchanged.
DEFAULT_MAX_TOKENS = 512
ROMAN_URDU_MAX_TOKENS = 400

# Shared by every answer prompt (RAG, streaming, agent mode). The
# brevity/minimal-draft pressure must never turn an answer into a
# copied document fragment (e.g. a CV header line) instead of prose.
COMPLETE_SENTENCES_RULE = (
    "COMPLETE SENTENCES (MUST FOLLOW): Always answer in complete, "
    "proper sentences in your own words. NEVER copy raw lines or "
    "fragments from the Facts verbatim — no headers, no contact "
    "lines, no '|' separated text, no symbol dumps. If the Facts "
    "contain a header or fragment, turn it into a proper sentence. "
    "Short means short COMPLETE sentences, never fragments."
)

# Appended to the pass-1 system prompt for Roman Urdu questions only:
# a minimal English draft is faster to generate AND faster to
# translate, so pass 1 must not pad the answer.
ROMAN_URDU_DRAFT_NOTE = (
    " SPEED: This English draft will be translated into Roman Urdu "
    "next, so keep it MINIMAL: for a simple question, 2-4 short "
    "COMPLETE sentences at most and only what was asked; for a list "
    "or commands question, keep every item but one short line per "
    "item. Minimal means few short complete sentences, still proper "
    "sentences in your own words — never fragments, headers, contact "
    "lines, or copied raw lines from the Facts. No extra facts, no "
    "repetition, no closing summary."
)

ROMAN_URDU_TRANSLATION_SYSTEM_PROMPT = (
    "You are a professional English-to-Roman-Urdu translator. "
    "Translate the given English answer into professional Roman Urdu "
    "(Urdu written in the Latin alphabet).\n"
    "STRICT RULES (MUST FOLLOW):\n"
    "1. Translate ONLY: keep the same facts, the same order, and about "
    "the same length. Add nothing, drop nothing, and do not answer any "
    "question yourself.\n"
    "2. Write professional Roman Urdu with standard spellings (hai, kya, "
    "kaise, mein, aap), natural word order, and short clear sentences. "
    "One idea per sentence, subject first.\n"
    "3. Grammar: use 'hai/hain' for the present; use 'kiya hai', "
    "'banaya hai', or 'istemal kiya gaya hai' for completed work. NEVER "
    "end a sentence with 'hota hai' unless describing a general habit.\n"
    "4. Preserve EXACTLY, without translating or transliterating: "
    "technical and product names (PushMsgs, React, YOLOv8, PyQt, "
    "Flutter, Firebase, and any other name in the text), backtick code "
    "spans, markdown links and URLs, and the numbered/bullet list "
    "structure including its numbering.\n"
    "5. Output ONLY the Roman Urdu translation. No preamble, no "
    "explanation, no English sentences.\n"
    "6. COMPLETE SENTENCES: The output must be complete, proper "
    "Roman Urdu sentences in your own words. If the draft contains "
    "a fragment, header, contact line, '|' separated text, or symbol "
    "dump, do NOT pass it through unchanged — render it as a proper "
    "complete Roman Urdu sentence. Short means short COMPLETE "
    "sentences, never fragments.\n"
    "Example: English: 'Ghulam Qadir developed Vision X using Python "
    "and YOLOv8. He has experience in AI application development.' "
    "Roman Urdu: 'Ghulam Qadir ne Python aur YOLOv8 istemal karke "
    "Vision X banaya hai. Unhein AI application development ka "
    "experience hai.'"
)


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


def _translation_messages(english_text: str):
    return [
        SystemMessage(content=ROMAN_URDU_TRANSLATION_SYSTEM_PROMPT),
        HumanMessage(content=f"Translate this answer into Roman Urdu:\n\n{english_text}"),
    ]


async def translate_to_roman_urdu(llm, english_text: str) -> str:
    """Pass 2: translate a finished English answer into Roman Urdu."""
    result = await llm.ainvoke(_translation_messages(english_text))
    return _extract_llm_text(result).strip()


async def stream_translate_to_roman_urdu(llm, english_text: str):
    """Pass 2 (streaming): yield Roman Urdu translation tokens live."""
    async for chunk in llm.astream(_translation_messages(english_text)):
        token = _chunk_text(chunk)
        if token:
            yield token


# ---------------------------------------------------------------------------
# Basic conversation (greetings / small talk)
#
# A greeting has no relevant document chunks, so without this the strict
# RAG path answers "I do not have that information." even to "hello".
# Matching is exact/near-exact on the WHOLE short message only: the
# message is lowercased and stripped of punctuation, spaces and
# apostrophes, then compared against a small fixed set. A longer message
# that merely contains "hello" does not match and still goes through
# RAG. Nothing here mentions documents, and no document question is
# ever answered here. Note "what is my name" (about the USER) is
# deliberately NOT in these sets: it must go through RAG/documents.
# ---------------------------------------------------------------------------

_GREETINGS = {
    "hi", "hello", "hey", "heythere", "hithere", "hellothere",
    "salaam", "salam", "salamalaikum", "assalamoalaikum", "aoa",
    "goodmorning", "goodafternoon", "goodevening",
}
_HOW_ARE_YOU = {
    "howareyou", "howareyoutoday", "howareyoudoing", "howareyoudoingtoday",
}
_WHO_ARE_YOU = {
    "whoareyou", "whatisyourname", "whatsyourname",
}
_WHAT_CAN_YOU_DO = {
    "whatcanyoudo", "whatcanyouhelpwith", "whatcanyouhelpme",
    "howcanyouhelpme", "howcanyouhelp",
}
_THANKS = {
    "thankyou", "thanks", "thanksalot", "thankyousomuch",
    "thankyouverymuch", "shukriya",
}
_FAREWELL = {
    "bye", "goodbye", "allahhafiz", "khudahafiz",
}


def _normalize_basic_message(text: str) -> str:
    """Canonical form of a message for basic-conversation matching."""
    text = (text or "").strip().lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def _short_description(desc: str) -> str:
    """First sentence of the agent description, when short enough to quote."""
    desc = (desc or "").strip()
    if not desc:
        return ""
    first = desc.split(". ")[0].strip()
    if first and not first.endswith("."):
        first += "."
    return first if first and len(first) <= 200 else ""


def basic_conversation_reply(message: str, agent_name: str = "",
                             agent_greeting: str = "",
                             agent_description: str = "") -> Optional[str]:
    """Short direct reply for a basic greeting / small-talk message.

    Returns the reply string, or None when the message is not a basic
    conversation message (the caller then runs the normal RAG path).
    """
    key = _normalize_basic_message(message)
    if not key:
        return None
    name = (agent_name or "").strip() or "AI Assistant"
    # Greetings mirror the user's language: Roman Urdu in, Roman Urdu out.
    lang = detect_user_language(message)
    if key in _GREETINGS:
        greeting = (agent_greeting or "").strip()
        if greeting:
            return greeting
        if lang == "ur":
            return "Salaam! Main aapki kaise madad kar sakta hoon?"
        return "Hello! How can I help you today?"
    if key in _HOW_ARE_YOU:
        if lang == "ur":
            return "Main theek hoon, shukriya! Aap batayein, main aapki kaise madad kar sakta hoon?"
        return "I'm doing well, thank you! How can I help you today?"
    if key in _WHO_ARE_YOU:
        if lang == "ur":
            return f"Main {name} hoon, aik AI assistant. Main aapki kaise madad kar sakta hoon?"
        desc = _short_description(agent_description)
        if desc:
            return f"I am {name}. {desc}"
        return f"I am {name}, an AI assistant. How can I help you today?"
    if key in _WHAT_CAN_YOU_DO:
        if lang == "ur":
            return "Main aapke sawalon ke jawab de sakta hoon aur maloomat mein madad kar sakta hoon. Aap kya janna chahte hain?"
        desc = _short_description(agent_description)
        if desc:
            return desc
        return "I can answer questions and help with information. What would you like to know?"
    if key in _THANKS:
        if lang == "ur":
            return "Koi baat nahi! Aur kuch chahiye to batayein."
        return "You're welcome! Is there anything else I can help with?"
    if key in _FAREWELL:
        if lang == "ur":
            return "Allah Hafiz! Aapka din acha guzre!"
        return "Goodbye! Have a great day!"
    return None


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
                # pass 2 of a Roman Urdu answer (and the next question)
                # never pays a model-reload cost.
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
        # Answer language mirrors the user's message (Roman Urdu in ->
        # Roman Urdu out); the stored agent Language field is ignored
        # for answers on purpose (owner's order, 2026-12-08).
        language = detect_user_language(question)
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
            provider=provider, model=model, temperature=temperature,
            num_predict=(ROMAN_URDU_MAX_TOKENS if language == "ur"
                         else DEFAULT_MAX_TOKENS))
        if not llm:
            msg = ("The self-hosted Ollama service is not available. "
                   "Please check that Ollama is running on the server and that the model "
                   f"'{settings.OLLAMA_MODEL}' is pulled (ollama pull {settings.OLLAMA_MODEL}), "
                   "then try again.")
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
                docs = vector_store_service.similarity_search(question, k=settings.RETRIEVAL_K)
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
                if content:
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

        # 2. Build prompt from the agent's own instructions and language.
        # Roman Urdu two-pass: pass 1 composes in English (no Roman Urdu
        # rendering instruction); the finished answer is translated in
        # pass 2 below. English answers are single-pass, unchanged.
        compose_language = "en" if language == "ur" else language
        lang_note = language_note_for(compose_language)
        refusal_sentence = refusal_for(compose_language)
        custom = f"\nAgent instructions: {instructions}" if instructions else ""

        if not context_parts:
            # Strictly no knowledge available for this chatbot
            refusal = refusal_for(language)
            return ChatResponse(
                response=refusal,
                sources=[],
                agent_steps=[]
            )

        context_text = "\n\n".join(context_parts)
        system_prompt = (
            f"You are {agent_name}, a professional and helpful assistant.\n"
            f"{custom}\n"
            f"{lang_note}\n"
            "STRICT RULES (MUST FOLLOW):\n"
            "1. Answer using ONLY the Facts provided below. Do not invent names, dates, numbers, skills or details that are not in the Facts, and do not answer from general knowledge when the Facts do not cover the question.\n"
            f"2. Say '{refusal_sentence}' ONLY when the Facts contain nothing relevant to the question at all. If the Facts contain the answer, answer it from the Facts even when it takes a small obvious step to connect them: a question about 'my name' is answered by the name shown in the Facts, a question about 'my skills' by the skills listed in them, and a question about a person or topic in the Facts by what the Facts say about them. Never refuse when the answer is in the Facts.\n"
            "3. Include exact names, dates, numbers, skills, and details directly as stated in the Facts.\n"
            "4. Answer directly and professionally as if you know the facts. NEVER mention documents, files, sources, or that you are reading or looking at anything, and NEVER use phrases like 'According to the document', 'According to the given document', 'Based on the provided documents', 'Based on the documents', 'As per the document', 'The document says', 'The document states', 'From your documents', 'In the uploaded documents', 'As mentioned in the document', 'Based on', 'According to', 'From the provided knowledge' or 'In the document'. Start directly with the answer.\n"
            "5. Format cleanly with short paragraphs or bullet points.\n"
            "6. Answer directly and precisely: start with the answer itself. No preamble, no repeating the question, no hedging words ('maybe', 'possibly', 'it seems', 'it appears', 'likely'), and no roundabout explanation. If the answer is short, keep it short — a few words or one sentence when that is all the Facts support. Keep the answer as short as the question allows: a simple 'what is X' question gets a short 2-4 line definition. Answer ONLY what was asked; do NOT volunteer extra facts (repository names, server IPs, the full tech stack, related features) unless the question asks for them — completeness means covering what was asked fully, not listing everything in the Facts. A question that asks for a list or commands still gets the full list.\n"
            "7. When the answer contains multiple points, put each point on its own line. For steps, number them (1. 2. 3.); for other points, start each line with '- '. Never join points with '•' on one line and never write a list as one running sentence.\n"
            "8. When the answer includes a command, CLI instruction, file path, or technical identifier, wrap it in backticks (for example `display ont autofind all`) and write the plain-language description after it as normal text, so the command stands out from its description. NEVER put a URL or link inside backticks.\n"
            "9. When the answer includes a URL or link, write it as a markdown link [text](url) (for example [PushMsgs dashboard](https://pushmsgs.duckdns.org)) or as a bare URL, NEVER inside backticks, so it stays clickable and copyable.\n"
            "10. Use simple, easy words and short sentences. For steps, use a NUMBERED list (1. 2. 3.) with ONE short line per step — no long explanations inside a step. Keep the whole answer easy to read at a glance. In Roman Urdu, use simple, natural Roman Urdu with correct, natural word order — no garbled or awkward phrasing.\n"
            f"{COMPLETE_SENTENCES_RULE}"
        )
        if language == "ur":
            system_prompt += ROMAN_URDU_DRAFT_NOTE
        user_prompt = f"Facts:\n{context_text}\n\nQuestion:\n{question}"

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
            used_model = model or settings.get_active_model()
            agent_steps.append("Generating answer...")
            result = await llm.ainvoke(messages)

            output_text = ""
            if isinstance(result.content, str):
                output_text = result.content
            elif isinstance(result.content, list):
                parts = []
                for p in result.content:
                    if isinstance(p, dict) and p.get("text"):
                        parts.append(p["text"])
                    elif isinstance(p, str):
                        parts.append(p)
                output_text = "\n".join(parts) if parts else str(result.content)

            output_text = clean_meta_prefix(output_text.strip())
            if not output_text or output_text == refusal_for("en"):
                # Empty output / English refusal draft: answer with the
                # mirrored refusal directly, no translation call needed.
                output_text = refusal_for(language)
            elif language == "ur":
                # Pass 2: translate the finished English answer. The
                # FINAL Roman Urdu text is what is returned (and saved
                # by the caller), never the English draft.
                try:
                    translated = await translate_to_roman_urdu(llm, output_text)
                    if translated:
                        output_text = translated
                except Exception as e:
                    logger.warning(f"[RAG] Roman Urdu translation failed, keeping English draft: {e}")

            if not agent_id:
                storage_service.increment_questions()
                storage_service.log_activity("chat", f"Asked: {question[:50]}...", "Answered")

            return ChatResponse(
                response=output_text,
                sources=sources if show_citations else [],
                agent_steps=[]
            )

        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                friendly_msg = "AI provider rate limit/quota reached. Please wait a few seconds and try again."
            else:
                friendly_msg = f"Error generating answer: {error_str}"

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
        language = detect_user_language(question)
        instructions = agent_config.get("instructions") or ""
        agent_name = agent_config.get("name") or "AI Assistant"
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
                            temperature=temperature,
                            num_predict=(ROMAN_URDU_MAX_TOKENS
                                         if language == "ur"
                                         else DEFAULT_MAX_TOKENS))
        if not llm:
            yield ("The self-hosted Ollama service is not available. "
                   "Please check that Ollama is running on the server and that the model "
                   f"'{settings.OLLAMA_MODEL}' is pulled (ollama pull {settings.OLLAMA_MODEL}), "
                   "then try again.")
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
                docs = vector_store_service.similarity_search(question, k=settings.RETRIEVAL_K)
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
                if content:
                    context_parts.append(content)

        # 2. Build prompt from the agent's own instructions and language.
        # (System prompt copied verbatim from answer_question — keep in sync.)
        # Roman Urdu two-pass: pass 1 composes in English below; pass 2
        # streams the Roman Urdu translation. English streams as before.
        compose_language = "en" if language == "ur" else language
        lang_note = language_note_for(compose_language)
        refusal_sentence = refusal_for(compose_language)
        custom = f"\nAgent instructions: {instructions}" if instructions else ""

        if not context_parts:
            yield refusal_for(language)
            return

        context_text = "\n\n".join(context_parts)
        system_prompt = (
            f"You are {agent_name}, a professional and helpful assistant.\n"
            f"{custom}\n"
            f"{lang_note}\n"
            "STRICT RULES (MUST FOLLOW):\n"
            "1. Answer using ONLY the Facts provided below. Do not invent names, dates, numbers, skills or details that are not in the Facts, and do not answer from general knowledge when the Facts do not cover the question.\n"
            f"2. Say '{refusal_sentence}' ONLY when the Facts contain nothing relevant to the question at all. If the Facts contain the answer, answer it from the Facts even when it takes a small obvious step to connect them: a question about 'my name' is answered by the name shown in the Facts, a question about 'my skills' by the skills listed in them, and a question about a person or topic in the Facts by what the Facts say about them. Never refuse when the answer is in the Facts.\n"
            "3. Include exact names, dates, numbers, skills, and details directly as stated in the Facts.\n"
            "4. Answer directly and professionally as if you know the facts. NEVER mention documents, files, sources, or that you are reading or looking at anything, and NEVER use phrases like 'According to the document', 'According to the given document', 'Based on the provided documents', 'Based on the documents', 'As per the document', 'The document says', 'The document states', 'From your documents', 'In the uploaded documents', 'As mentioned in the document', 'Based on', 'According to', 'From the provided knowledge' or 'In the document'. Start directly with the answer.\n"
            "5. Format cleanly with short paragraphs or bullet points.\n"
            "6. Answer directly and precisely: start with the answer itself. No preamble, no repeating the question, no hedging words ('maybe', 'possibly', 'it seems', 'it appears', 'likely'), and no roundabout explanation. If the answer is short, keep it short — a few words or one sentence when that is all the Facts support. Keep the answer as short as the question allows: a simple 'what is X' question gets a short 2-4 line definition. Answer ONLY what was asked; do NOT volunteer extra facts (repository names, server IPs, the full tech stack, related features) unless the question asks for them — completeness means covering what was asked fully, not listing everything in the Facts. A question that asks for a list or commands still gets the full list.\n"
            "7. When the answer contains multiple points, put each point on its own line. For steps, number them (1. 2. 3.); for other points, start each line with '- '. Never join points with '•' on one line and never write a list as one running sentence.\n"
            "8. When the answer includes a command, CLI instruction, file path, or technical identifier, wrap it in backticks (for example `display ont autofind all`) and write the plain-language description after it as normal text, so the command stands out from its description. NEVER put a URL or link inside backticks.\n"
            "9. When the answer includes a URL or link, write it as a markdown link [text](url) (for example [PushMsgs dashboard](https://pushmsgs.duckdns.org)) or as a bare URL, NEVER inside backticks, so it stays clickable and copyable.\n"
            "10. Use simple, easy words and short sentences. For steps, use a NUMBERED list (1. 2. 3.) with ONE short line per step — no long explanations inside a step. Keep the whole answer easy to read at a glance. In Roman Urdu, use simple, natural Roman Urdu with correct, natural word order — no garbled or awkward phrasing.\n"
            f"{COMPLETE_SENTENCES_RULE}"
        )
        if language == "ur":
            system_prompt += ROMAN_URDU_DRAFT_NOTE
        user_prompt = f"Facts:\n{context_text}\n\nQuestion:\n{question}"

        messages = [SystemMessage(content=system_prompt)]

        if history:
            recent_history = history[-6:]
            for msg in recent_history:
                if msg.get("role") == "user":
                    messages.append(HumanMessage(content=msg.get("content", "")))
                elif msg.get("role") == "assistant":
                    messages.append(AIMessage(content=msg.get("content", "")))

        messages.append(HumanMessage(content=user_prompt))

        # 3. Generate. English: stream tokens through the holdback as
        # before. Roman Urdu: run pass 1 (English compose) to
        # completion first (typing dots show meanwhile), then stream
        # pass 2 translation tokens live. The caller saves the
        # accumulated yielded text, i.e. the final Roman Urdu answer.
        try:
            if language == "ur":
                draft = clean_meta_prefix(
                    _extract_llm_text(await llm.ainvoke(messages)).strip())
                if not draft or draft == refusal_for("en"):
                    yield refusal_for(language)
                    return
                async for token in stream_translate_to_roman_urdu(llm, draft):
                    yield token
            else:
                async for token in _stream_cleaned(llm, messages):
                    yield token
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                yield "AI provider rate limit/quota reached. Please wait a few seconds and try again."
            else:
                yield f"Error generating answer: {error_str}"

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


async def _stream_cleaned(llm, messages):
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
        cleaned = clean_answer_text(raw)
        safe_end = len(cleaned)
        m = _INCOMPLETE_SOURCE_RE.search(cleaned)
        if m:
            safe_end = m.start()
        if cleaned.startswith(emitted) and safe_end > len(emitted):
            yield cleaned[len(emitted):safe_end]
            emitted = cleaned[:safe_end]
    # Flush the remainder through the cleaner.
    cleaned = clean_answer_text(raw)
    cleaned = _INCOMPLETE_SOURCE_RE.sub("", cleaned)
    if cleaned.startswith(emitted):
        tail = cleaned[len(emitted):]
        if tail:
            yield tail


rag_agent_service = RAGAgentService()




