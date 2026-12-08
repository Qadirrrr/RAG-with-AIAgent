"""LangGraph agent engine for chatbots in "agent" mode.

A ReAct agent (langgraph.prebuilt.create_react_agent) is built per
answer, bound ONLY with the tools in that chatbot's `tools_enabled`
allowlist. Every tool closes over the chatbot's own workspace_id and
agent_id, which are fixed at build time on the server; the model can
never pass or change them, so a tool can only ever touch its own
chatbot's knowledge and documents.

Safety: all tools are read-only (knowledge search, document list,
calculator, clock). There are no write or destructive tools, so no
approval flow is needed for sensitive actions. There is deliberately
no web, shell, file system or HTTP tool.

Failure behaviour: run_agent_answer raises on any error (including
graph recursion limits and timeouts) and the caller in
services/rag_agent.py falls back to the normal RAG answer path, so a
broken agent run never surfaces as a 500.
"""
import ast
import asyncio
import operator
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool

from app.config import settings
from app.models.schemas import ChatResponse, DocumentSource

ALL_TOOL_NAMES = ("knowledge_search", "list_documents", "calculator", "current_datetime")
DEFAULT_TOOLS_ENABLED = ",".join(ALL_TOOL_NAMES)

# Hard cap on one agent run, on top of the per-answer step limit.
AGENT_TIMEOUT_SECONDS = 120


def parse_tools_enabled(raw: Optional[str]) -> List[str]:
    """Parse the comma-separated allowlist stored on the chatbot.

    Unknown names are dropped; an empty or missing value means no
    tools (the agent then answers like a plain RAG chatbot).
    """
    if not raw:
        return []
    names = []
    for part in str(raw).split(","):
        name = part.strip()
        if name in ALL_TOOL_NAMES and name not in names:
            names.append(name)
    return names


# ---------------------------------------------------------------------------
# Safe calculator: AST walk over numbers and arithmetic operators only.
# Names, calls, attributes, subscripts and everything else are rejected,
# so expressions like __import__('os') or open('x') can never run.
# ---------------------------------------------------------------------------
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_POW_EXPONENT = 100  # keep ** from building gigantic numbers


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("Only numbers are allowed.")
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_POW_EXPONENT:
            raise ValueError("Exponent too large.")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError("Only numbers, + - * / % ** and parentheses are allowed.")


def calculate_expression(expression: str) -> str:
    """Evaluate a simple arithmetic expression, or return an error string."""
    try:
        tree = ast.parse(str(expression), mode="eval")
        result = _eval_node(tree)
    except Exception as e:
        return f"Error: could not calculate that expression. {e}"
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    return str(result)


def _now_text() -> str:
    now_utc = datetime.now(timezone.utc)
    try:
        now_karachi = now_utc.astimezone(ZoneInfo("Asia/Karachi"))
        karachi_part = now_karachi.strftime("%Y-%m-%d %H:%M:%S Asia/Karachi (PKT)")
    except Exception:
        karachi_part = "unavailable"
    return f"Current date and time: {now_utc.strftime('%Y-%m-%d %H:%M:%S UTC')} / {karachi_part}."


def build_tools(workspace_id: str, agent_id: str, show_citations: bool = False,
                tools_enabled: Optional[str] = None) -> Tuple[List, Dict[str, Any]]:
    """Build the allowlisted tools for ONE chatbot.

    workspace_id and agent_id are captured in the closures here, on the
    server, from the authenticated request's chatbot row. The model
    only supplies the tool arguments (a query, an expression), never
    the tenant ids.

    Returns (tools, state) where state collects citation sources from
    knowledge searches when show_citations is on.
    """
    state: Dict[str, Any] = {"sources": [], "_seen_sources": set()}

    def _record_sources(docs):
        if not show_citations:
            return
        for doc in docs:
            meta = doc.metadata or {}
            name = meta.get("document_name") or "Document"
            if name in state["_seen_sources"]:
                continue
            state["_seen_sources"].add(name)
            state["sources"].append(DocumentSource(
                document_id=str(meta.get("document_id") or ""),
                document_name=name,
                page=meta.get("page"),
                snippet=(doc.page_content or "")[:200],
            ))

    @tool
    def knowledge_search(query: str) -> str:
        """Search this chatbot's own uploaded knowledge for text relevant to the query. Use this before answering questions about the business, its documents, plans, prices or policies."""
        from app.services.tenant_vector_store import tenant_vector_store
        try:
            docs = tenant_vector_store.similarity_search(agent_id, query, k=settings.RETRIEVAL_K)
        except Exception:
            return "No knowledge was found for that query."
        if not docs:
            return "No knowledge was found for that query."
        _record_sources(docs)
        parts = []
        for doc in docs:
            text = (doc.page_content or "").strip()
            if text:
                parts.append(text)
        return "\n\n".join(parts) if parts else "No information was found for that query."

    @tool
    def list_documents() -> str:
        """List the documents uploaded to this chatbot's knowledge base, with their processing status."""
        from app.db import Document, SessionLocal
        db = SessionLocal()
        try:
            rows = db.query(Document).filter(
                Document.agent_id == agent_id,
                Document.workspace_id == workspace_id,
            ).order_by(Document.created_at.asc()).all()
        finally:
            db.close()
        if not rows:
            return "This chatbot has no documents yet."
        return "\n".join(f"- {row.filename} (status: {row.status})" for row in rows)

    @tool
    def calculator(expression: str) -> str:
        """Calculate a simple arithmetic expression, for example '2 * (3 + 4)' or '19 * 12'. Only numbers and + - * / % ** with parentheses are supported."""
        return calculate_expression(expression)

    @tool
    def current_datetime() -> str:
        """Get the current date and time (UTC and Pakistan time)."""
        return _now_text()

    registry = {
        "knowledge_search": knowledge_search,
        "list_documents": list_documents,
        "calculator": calculator,
        "current_datetime": current_datetime,
    }
    allowed = parse_tools_enabled(
        tools_enabled if tools_enabled is not None else DEFAULT_TOOLS_ENABLED)
    return [registry[name] for name in allowed], state


def _extract_text(content: Any) -> str:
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
    return str(content or "")


async def run_agent_answer(llm, question: str, history: Optional[List[Dict[str, str]]] = None,
                           agent_config: Optional[Dict[str, Any]] = None,
                           agent_id: Optional[str] = None) -> ChatResponse:
    """Run the LangGraph ReAct agent for one question.

    Raises on any failure (agent build, model, tools, recursion limit,
    timeout); the caller falls back to the plain RAG answer path.
    """
    from langgraph.prebuilt import create_react_agent

    agent_config = agent_config or {}
    workspace_id = agent_config.get("workspace_id") or ""
    show_citations = bool(agent_config.get("show_citations"))
    agent_name = agent_config.get("name") or "AI Assistant"
    # Answer language mirrors the user's message (Roman Urdu in ->
    # Roman Urdu out); the stored agent Language field is ignored
    # for answers on purpose (owner's order, 2026-12-08).
    from app.services.rag_agent import (COMPLETE_SENTENCES_RULE,
                                       ROMAN_URDU_DRAFT_NOTE,
                                       detect_user_language,
                                       language_note_for, refusal_for)
    language = detect_user_language(question)
    instructions = agent_config.get("instructions") or ""
    max_steps = max(1, int(getattr(settings, "AGENT_MAX_STEPS", 5) or 5))

    tools, state = build_tools(
        workspace_id=workspace_id,
        agent_id=agent_id or "",
        show_citations=show_citations,
        tools_enabled=agent_config.get("tools_enabled"),
    )

    if not tools:
        raise ValueError("No tools enabled for agent mode; falling back to RAG.")

    # Pre-fetch relevant RAG knowledge for this chatbot so the agent has
    # immediate grounded context on the first turn (faster + never misses
    # uploaded documents even if the LLM skips calling knowledge_search).
    pre_context = ""
    if agent_id:
        try:
            from app.services.tenant_vector_store import tenant_vector_store
            pre_docs = tenant_vector_store.similarity_search(agent_id, question, k=settings.RETRIEVAL_K)
            if pre_docs:
                parts = []
                seen_src = set()
                for d in pre_docs:
                    txt = (d.page_content or "").strip()
                    if txt:
                        parts.append(txt)
                    if show_citations:
                        meta = d.metadata or {}
                        name = meta.get("document_name") or "Document"
                        if name not in seen_src and name not in state["_seen_sources"]:
                            seen_src.add(name)
                            state["_seen_sources"].add(name)
                            state["sources"].append(DocumentSource(
                                document_id=str(meta.get("document_id") or ""),
                                document_name=name,
                                page=meta.get("page"),
                                snippet=txt[:200],
                            ))
                pre_context = "\n\n".join(parts)
        except Exception:
            pre_context = ""

    # Roman Urdu two-pass: the agent composes in English (pass 1, no
    # Roman Urdu rendering instruction); the finished answer is
    # translated in pass 2 below. English is single-pass, unchanged.
    compose_language = "en" if language == "ur" else language
    lang_note = language_note_for(compose_language)
    refusal_sentence = refusal_for(compose_language)
    custom = f"\nChatbot instructions: {instructions}" if instructions else ""
    system_prompt = (
        f"You are {agent_name}, a professional and helpful assistant."
        f"{custom}\n"
        f"{lang_note}\n"
        "STRICT RULES (MUST FOLLOW):\n"
        "1. You must answer ONLY and EXCLUSIVELY using the Facts provided or retrieved from knowledge_search.\n"
        f"2. If the question cannot be answered directly from the provided Facts, you MUST say: '{refusal_sentence}' Do NOT attempt to answer using external or general knowledge.\n"
        "3. NEVER use pre-trained world knowledge, general facts, or assumptions outside the Facts.\n"
        "4. Include exact names, numbers, dates, and details from the Facts.\n"
        "5. Answer directly and professionally as if you know the facts. NEVER mention documents, files, sources, or that you are reading or looking at anything, and NEVER use phrases like 'According to the document', 'According to the given document', 'Based on the provided documents', 'Based on the documents', 'As per the document', 'The document says', 'The document states', 'From your documents', 'In the uploaded documents', 'As mentioned in the document', 'Based on', 'According to', 'From the provided knowledge' or 'In the document'. Start directly with the answer.\n"
        "6. Format cleanly with short paragraphs or bullet points. Keep the answer as short as the question allows: a simple 'what is X' question gets a short 2-4 line definition. Answer ONLY what was asked; do NOT volunteer extra facts (repository names, server IPs, the full tech stack, related features) unless the question asks for them — completeness means covering what was asked fully, not listing everything in the Facts. A question that asks for a list or commands still gets the full list.\n"
        "7. When the answer includes a command, CLI instruction, file path, or technical identifier, wrap it in backticks (for example `display ont autofind all`) and write the plain-language description after it as normal text, so the command stands out from its description. NEVER put a URL or link inside backticks.\n"
        "8. When the answer includes a URL or link, write it as a markdown link [text](url) or as a bare URL, NEVER inside backticks, so it stays clickable and copyable.\n"
        "9. Use simple, easy words and short sentences. For steps, use a NUMBERED list (1. 2. 3.) with ONE short line per step — no long explanations inside a step. Keep the whole answer easy to read at a glance. In Roman Urdu, use simple, natural Roman Urdu with correct, natural word order — no garbled or awkward phrasing.\n"
        f"{COMPLETE_SENTENCES_RULE}"
    )

    if language == "ur":
        system_prompt += ROMAN_URDU_DRAFT_NOTE

    graph = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    messages: List[Any] = []
    if history:
        for msg in history[-6:]:
            if msg.get("role") == "user":
                messages.append(HumanMessage(content=msg.get("content", "")))
            elif msg.get("role") == "assistant":
                messages.append(AIMessage(content=msg.get("content", "")))
    if pre_context:
        messages.append(HumanMessage(content=f"Facts:\n{pre_context}\n\nQuestion:\n{question}"))
    else:
        messages.append(HumanMessage(content=question))

    # Each tool round trip costs about 2 graph steps, so the recursion
    # limit is derived from the configured max tool steps.
    result = await asyncio.wait_for(
        graph.ainvoke({"messages": messages},
                      config={"recursion_limit": max_steps * 2 + 3}),
        timeout=AGENT_TIMEOUT_SECONDS,
    )

    from app.services.rag_agent import clean_meta_prefix

    output_text = ""
    out_messages = result.get("messages") if isinstance(result, dict) else None
    if out_messages:
        output_text = _extract_text(out_messages[-1].content)
    output_text = clean_meta_prefix(output_text.strip())
    if not output_text or output_text == refusal_for("en"):
        output_text = refusal_for(language)
    elif language == "ur":
        # Pass 2: translate the finished English answer; the FINAL
        # Roman Urdu text is returned (and saved by the caller).
        from app.services.rag_agent import translate_to_roman_urdu
        try:
            translated = await translate_to_roman_urdu(llm, output_text)
            if translated:
                output_text = translated
        except Exception:
            pass  # keep the English draft rather than failing the answer

    return ChatResponse(
        response=output_text,
        sources=state["sources"] if show_citations else [],
        agent_steps=[],
    )

