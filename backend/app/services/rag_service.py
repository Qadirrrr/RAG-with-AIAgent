"""Core RAG service — single agent, no workspace/auth complexity."""
import logging
import re
from typing import List, Dict, Any

import httpx
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from app.config import settings
from app.services.document_loader import document_loader_service
from app.services.language import (
    ENGLISH_REFUSAL,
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

logger = logging.getLogger("rag_service")

# ── Meta-prefix cleaner ───────────────────────────────────────────────────────
_META_RE = re.compile(
    r"^\s*(?:based\s+on|according\s+to|from|per|using|in|as\s+per|drawing\s+from)\s+"
    r"(?:the\s+|my\s+|your\s+)?"
    r"(?:(?:provided|given|available|above|shared|uploaded|stored|following)\s+)*"
    r"(?:knowledge(?:\s+base)?|reference(?:\s+information)?|information|context|data|"
    r"facts|details|document|documents|text|source|sources)\s*[,:\-]?\s*",
    re.IGNORECASE,
)
_SRC_RE = re.compile(r"\s*[\(\[]\s*Source\s*:[^\)\]]+[\)\]]", re.IGNORECASE)


def _clean(text: str) -> str:
    if not text:
        return text
    text = _SRC_RE.sub("", text)
    for _ in range(3):
        next_t = _META_RE.sub("", text, count=1).lstrip()
        if next_t == text:
            break
        text = next_t
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text.strip()


class RAGService:
    def __init__(self):
        self._llm = None

    def _get_llm(self):
        if self._llm is None:
            try:
                from langchain_ollama import ChatOllama
                self._llm = ChatOllama(
                    model=settings.OLLAMA_MODEL,
                    temperature=0.1,
                    base_url=settings.OLLAMA_BASE_URL.rstrip("/"),
                    keep_alive="30m",
                    num_ctx=4096,
                    num_predict=512,
                )
            except Exception as e:
                logger.error(f"Failed to init ChatOllama: {e}")
        return self._llm

    # ── Ingest ────────────────────────────────────────────────────────────────

    def ingest_file(self, file_path: str, doc_id: str, filename: str) -> int:
        """Load, chunk, embed and store a document. Returns chunk count."""
        chunks = document_loader_service.load_and_split(file_path, doc_id, filename)
        if not chunks:
            raise ValueError("No text could be extracted from the document.")

        # Tag each chunk with doc metadata
        for chunk in chunks:
            chunk.metadata["doc_id"] = doc_id
            chunk.metadata["document_id"] = doc_id
            chunk.metadata["document_name"] = filename

        vector_store_service.add_documents(chunks)
        return len(chunks)

    def delete_document(self, doc_id: str):
        """Remove all chunks for a document from the vector store."""
        vector_store_service.delete_by_metadata("doc_id", doc_id)

    # ── Answer ────────────────────────────────────────────────────────────────

    async def answer(self, question: str, history: List[Dict[str, str]] = None) -> str:
        """RAG answer: retrieve → grounded draft → same-language final."""
        user_language = detect_user_language(question)
        basic_reply = basic_conversation_reply(question)
        if basic_reply is not None:
            return basic_reply

        llm = self._get_llm()
        if llm is None:
            return fallback_message(
                user_language, "unavailable", model=settings.OLLAMA_MODEL)

        # 1. Retrieve relevant chunks
        try:
            docs = vector_store_service.similarity_search(
                gloss_query_for_retrieval(question), k=settings.RETRIEVAL_K)
        except Exception as e:
            logger.error(f"Retrieval failed: {e}", exc_info=True)
            docs = []

        # 2. Build the shared grounded-answer prompt. Roman Urdu uses
        # an English draft first, then the translation below.
        context_parts = []
        for doc in docs:
            content = (doc.page_content or "").strip()
            if content and content not in context_parts:
                context_parts.append(content)
        if context_parts:
            context = "\n\n".join(context_parts)
            system_msg = build_answer_system_prompt(
                "AI Assistant", user_language=user_language)
            user_content = (
                f"Facts:\n{context}\n\n"
                f"Question:\n{question_with_english_gloss(question)}"
            )
        else:
            return refusal_for_language(user_language)

        messages = [SystemMessage(content=system_msg)]
        for msg in (history or [])[-6:]:
            if msg.get("role") == "user":
                messages.append(HumanMessage(content=msg.get("content", "")))
            elif msg.get("role") == "assistant":
                messages.append(AIMessage(content=msg.get("content", "")))
        messages.append(HumanMessage(content=user_content))

        # 3. Call LLM
        try:
            result = await llm.ainvoke(messages)
            text = result.content if isinstance(result.content, str) else str(result.content)
            draft = _clean(text.strip())
            if not draft:
                return refusal_for_language(user_language)
            if user_language != "ur":
                return draft
            if draft == ENGLISH_REFUSAL:
                return refusal_for_language(user_language)
            translated = ""
            for retry in (False, True):
                system_prompt, user_prompt = (
                    roman_urdu_translation_messages(draft, retry=retry))
                translation = await llm.ainvoke([
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=user_prompt),
                ])
                raw_translated = (
                    translation.content
                    if isinstance(translation.content, str)
                    else str(translation.content)
                )
                translated = _clean(normalize_roman_urdu_text(
                    raw_translated.strip()))
                if translated and not contains_urdu_script(translated):
                    break
            return strip_urdu_script(translated) or refusal_for_language(
                user_language)
        except Exception as e:
            err = str(e)
            logger.error(f"LLM call failed: {err}", exc_info=True)
            if "timeout" in err.lower() or "504" in err:
                return fallback_message(user_language, "timeout")
            return fallback_message(user_language, "generic")


rag_service = RAGService()
