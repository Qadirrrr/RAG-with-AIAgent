"""Mocked pipeline tests for English/Roman Urdu answer mirroring."""

import asyncio
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class _Message:
    def __init__(self, content=""):
        self.content = content


# Dependency-light stubs: these tests exercise language flow, not the
# installed LangChain/Ollama/database stack.
httpx_stub = types.ModuleType("httpx")
httpx_stub.get = lambda *args, **kwargs: (_ for _ in ()).throw(
    RuntimeError("network disabled in tests"))
sys.modules["httpx"] = httpx_stub

langchain_core = types.ModuleType("langchain_core")
messages_stub = types.ModuleType("langchain_core.messages")
messages_stub.HumanMessage = _Message
messages_stub.AIMessage = _Message
messages_stub.SystemMessage = _Message
tools_stub = types.ModuleType("langchain_core.tools")
tools_stub.tool = lambda fn: fn
sys.modules["langchain_core"] = langchain_core
sys.modules["langchain_core.messages"] = messages_stub
sys.modules["langchain_core.tools"] = tools_stub

settings = SimpleNamespace(
    OLLAMA_MODEL="qwen2.5:7b",
    OLLAMA_BASE_URL="http://localhost:11434",
    RETRIEVAL_K=8,
    AGENT_MAX_STEPS=5,
    ANSWER_CACHE_ENABLED=True,
    ANSWER_CACHE_TTL_SECONDS=86400,
    ANSWER_CACHE_MAX_ENTRIES=500,
)
config_stub = types.ModuleType("app.config")
config_stub.settings = settings
sys.modules["app.config"] = config_stub


@dataclass
class ChatResponse:
    response: str
    sources: list = field(default_factory=list)
    agent_steps: list = field(default_factory=list)


@dataclass
class DocumentSource:
    document_id: str = ""
    document_name: str = ""
    page: object = None
    snippet: str = ""


schemas_stub = types.ModuleType("app.models.schemas")
schemas_stub.ChatResponse = ChatResponse
schemas_stub.DocumentSource = DocumentSource
sys.modules["app.models.schemas"] = schemas_stub


@dataclass
class FakeDoc:
    page_content: str
    metadata: dict = field(default_factory=dict)


class FakeVectorStore:
    def __init__(self):
        self.docs = []

    def similarity_search(self, *args, **kwargs):
        return list(self.docs)


tenant_store = FakeVectorStore()
tenant_stub = types.ModuleType("app.services.tenant_vector_store")
tenant_stub.tenant_vector_store = tenant_store
sys.modules["app.services.tenant_vector_store"] = tenant_stub

global_store = FakeVectorStore()
vector_stub = types.ModuleType("app.services.vector_store")
vector_stub.vector_store_service = global_store
sys.modules["app.services.vector_store"] = vector_stub

storage_stub = types.ModuleType("app.services.storage")
storage_stub.storage_service = SimpleNamespace(
    increment_questions=lambda: None,
    log_activity=lambda *args, **kwargs: None,
)
sys.modules["app.services.storage"] = storage_stub

loader_stub = types.ModuleType("app.services.document_loader")
loader_stub.document_loader_service = SimpleNamespace()
sys.modules["app.services.document_loader"] = loader_stub


class FakeGraph:
    draft = ""
    prompt = ""

    async def ainvoke(self, payload, config=None):
        return {"messages": [_Message(self.draft)]}


def _create_react_agent(model=None, tools=None, prompt=""):
    FakeGraph.prompt = prompt
    return FakeGraph()


langgraph_stub = types.ModuleType("langgraph")
prebuilt_stub = types.ModuleType("langgraph.prebuilt")
prebuilt_stub.create_react_agent = _create_react_agent
sys.modules["langgraph"] = langgraph_stub
sys.modules["langgraph.prebuilt"] = prebuilt_stub

from app.services import rag_agent  # noqa: E402
from app.services.agent_engine import run_agent_answer  # noqa: E402
from app.services.language import (  # noqa: E402
    ANSWER_STYLE_RULE,
    ROMAN_URDU_REFUSAL,
)
from app.services.rag_service import RAGService  # noqa: E402


class FakeLLM:
    def __init__(self, draft, translation_chunks=None,
                 translation_outputs=None):
        self.draft = draft
        self.translation_chunks = translation_chunks or []
        self.translation_outputs = list(translation_outputs or [])
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(("ainvoke", messages))
        if "professional English to Roman Urdu translator" in messages[0].content:
            if self.translation_outputs:
                return _Message(self.translation_outputs.pop(0))
            return _Message("".join(self.translation_chunks))
        return _Message(self.draft)

    async def astream(self, messages):
        self.calls.append(("astream", messages))
        for chunk in self.translation_chunks:
            yield _Message(chunk)


def _service_with_fake_llm(fake):
    service = rag_agent.RAGAgentService()
    service._get_llm = lambda **kwargs: fake
    return service


def _assert_answer_style(prompt):
    assert ANSWER_STYLE_RULE in prompt
    assert "1 to 3 short sentences" in prompt
    assert "no roundabout explanation" in prompt


def _assert_translation_brevity(prompt):
    assert "same order, brevity, sentence count, and format" in prompt
    assert "do not expand the answer" in prompt


def _set_tenant_docs():
    rag_agent.clear_answer_cache()
    tenant_store.docs = [FakeDoc(
        "PushMsgs is a web push notification service.",
        {"agent_id": "agent-1", "document_name": "PushMsgs"},
    )]


def test_roman_urdu_normal_chat_drafts_then_translates():
    _set_tenant_docs()
    fake = FakeLLM(
        "PushMsgs is a web push notification service.",
        ["PushMsgs aik web push notification service hai."],
    )
    service = _service_with_fake_llm(fake)
    result = asyncio.run(service.answer_question(
        "Mujha btao PushMsgs kiya hai?",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    assert result.response == "PushMsgs aik web push notification service hai."
    assert [call[0] for call in fake.calls] == ["ainvoke", "ainvoke"]
    assert "First compose the complete grounded answer in English only" in (
        fake.calls[0][1][0].content)
    _assert_answer_style(fake.calls[0][1][0].content)
    _assert_translation_brevity(fake.calls[1][1][0].content)
    assert "PushMsgs is a web push notification service." in (
        fake.calls[1][1][1].content)


def test_english_normal_chat_is_one_pass():
    _set_tenant_docs()
    fake = FakeLLM("PushMsgs is a web push notification service.")
    service = _service_with_fake_llm(fake)
    result = asyncio.run(service.answer_question(
        "What is PushMsgs?",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    assert result.response == "PushMsgs is a web push notification service."
    assert [call[0] for call in fake.calls] == ["ainvoke"]
    _assert_answer_style(fake.calls[0][1][0].content)


def test_roman_urdu_streaming_streams_translation_after_draft():
    _set_tenant_docs()
    fake = FakeLLM(
        "PushMsgs is a web push notification service.",
        ["PushMsgs aik ", "web push notification service hai."],
    )
    service = _service_with_fake_llm(fake)

    async def collect():
        return [token async for token in service.stream_answer(
            "Mujha btao PushMsgs kiya hai?",
            agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
            agent_id="agent-1",
        )]

    assert "".join(asyncio.run(collect())) == (
        "PushMsgs aik web push notification service hai.")
    assert [call[0] for call in fake.calls] == ["ainvoke", "ainvoke"]
    _assert_answer_style(fake.calls[0][1][0].content)
    assert "professional English to Roman Urdu translator" in (
        fake.calls[1][1][0].content)
    _assert_translation_brevity(fake.calls[1][1][0].content)


def test_english_streaming_is_direct():
    _set_tenant_docs()
    fake = FakeLLM(
        "unused draft",
        ["PushMsgs is ", "a web push notification service."],
    )
    service = _service_with_fake_llm(fake)

    async def collect():
        return [token async for token in service.stream_answer(
            "What is PushMsgs?",
            agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
            agent_id="agent-1",
        )]

    assert "".join(asyncio.run(collect())) == (
        "PushMsgs is a web push notification service.")
    assert [call[0] for call in fake.calls] == ["astream"]
    _assert_answer_style(fake.calls[0][1][0].content)


def test_roman_urdu_refusal_when_no_facts():
    tenant_store.docs = []
    fake = FakeLLM("unused")
    service = _service_with_fake_llm(fake)
    result = asyncio.run(service.answer_question(
        "Mujha btao PushMsgs kiya hai?",
        agent_config={"name": "Assistant"},
        agent_id="agent-1",
    ))
    assert result.response == ROMAN_URDU_REFUSAL
    assert fake.calls == []


def test_agent_mode_roman_urdu_final_answer():
    _set_tenant_docs()
    FakeGraph.draft = "PushMsgs is a web push notification service."
    fake = FakeLLM(
        "unused",
        ["PushMsgs aik web push notification service hai."],
    )
    result = asyncio.run(run_agent_answer(
        llm=fake,
        question="Mujha btao PushMsgs kiya hai?",
        agent_config={
            "name": "Assistant",
            "workspace_id": "workspace-1",
            "tools_enabled": "knowledge_search",
        },
        agent_id="agent-1",
    ))
    assert result.response == "PushMsgs aik web push notification service hai."
    assert "First compose the complete grounded answer in English only" in (
        FakeGraph.prompt)
    _assert_answer_style(FakeGraph.prompt)
    assert [call[0] for call in fake.calls] == ["ainvoke"]
    _assert_translation_brevity(fake.calls[0][1][0].content)


def test_legacy_rag_roman_urdu_and_greeting():
    global_store.docs = [FakeDoc(
        "PushMsgs is a web push notification service.")]
    fake = FakeLLM(
        "PushMsgs is a web push notification service.",
        ["PushMsgs aik web push notification service hai."],
    )
    service = RAGService()
    service._get_llm = lambda: fake
    assert asyncio.run(service.answer("salaam")).startswith("Wa alaikum")
    assert asyncio.run(service.answer(
        "Mujha btao PushMsgs kiya hai?")) == (
            "PushMsgs aik web push notification service hai.")
    assert [call[0] for call in fake.calls] == ["ainvoke", "ainvoke"]
    _assert_answer_style(fake.calls[0][1][0].content)
    _assert_translation_brevity(fake.calls[1][1][0].content)


def test_qwen_14b_allowlist_and_fallback():
    original_model = settings.OLLAMA_MODEL
    original_pulled = rag_agent._get_pulled_model_names
    try:
        settings.OLLAMA_MODEL = "qwen2.5:14b"
        rag_agent._get_pulled_model_names = lambda: {
            "qwen2.5:14b", "bge-m3"}
        assert rag_agent.is_model_allowed("ollama", "qwen2.5:14b")
        assert rag_agent.resolve_chat_model("qwen2.5:14b") == "qwen2.5:14b"
        assert rag_agent.resolve_chat_model("qwen2.5:7b") == "qwen2.5:14b"
    finally:
        settings.OLLAMA_MODEL = original_model
        rag_agent._get_pulled_model_names = original_pulled


def test_roman_urdu_translation_repairs_urdu_script_leaks():
    leaked = "ONU k\u06d2 li\u06d2 `display ont info` command hai."
    fake = FakeLLM("unused", [leaked])
    assert asyncio.run(rag_agent._translate_draft_to_roman_urdu(
        fake, "The command for ONU is `display ont info`.")) == (
            "ONU ke liye `display ont info` command hai.")

    streaming_fake = FakeLLM("unused", [
        "ONU k", "\u06d2 li", "\u06d2 `display ont info` command hai."])

    async def collect():
        return [token async for token in
                rag_agent._stream_roman_urdu_translation(
                    streaming_fake,
                    "The command for ONU is `display ont info`.")]

    assert "".join(asyncio.run(collect())) == (
        "ONU ke liye `display ont info` command hai.")


def test_full_urdu_script_translation_is_retried():
    fake = FakeLLM(
        "unused",
        translation_outputs=[
            "ONU \u06a9\u06cc \u0645\u0631\u0627\u0642\u0628\u062a "
            "\u06a9\u06d2 commands:\n- `display ont info`",
            "ONU ki monitoring ki commands:\n- `display ont info`",
        ],
    )
    result = asyncio.run(rag_agent._translate_draft_to_roman_urdu(
        fake, "ONU monitoring commands:\n- `display ont info`"))
    assert result == "ONU ki monitoring ki commands:\n- `display ont info`"
    assert len(fake.calls) == 2
    assert "previous translation contained Urdu script" in (
        fake.calls[1][1][0].content)


def test_repeated_question_uses_answer_cache():
    _set_tenant_docs()
    first_fake = FakeLLM("PushMsgs is a web push notification service.")
    first = asyncio.run(_service_with_fake_llm(first_fake).answer_question(
        "What is PushMsgs?",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    second_fake = FakeLLM("This must not be generated.")
    second = asyncio.run(_service_with_fake_llm(second_fake).answer_question(
        "  what is pushmsgs  ",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    assert first.response == second.response
    assert len(first_fake.calls) == 1
    assert second_fake.calls == []


def test_changed_context_bypasses_answer_cache():
    _set_tenant_docs()
    first_fake = FakeLLM("Old answer.")
    asyncio.run(_service_with_fake_llm(first_fake).answer_question(
        "What is PushMsgs?",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    tenant_store.docs = [FakeDoc(
        "PushMsgs now sends browser notifications.",
        {"agent_id": "agent-1", "document_name": "PushMsgs"},
    )]
    second_fake = FakeLLM("New answer.")
    second = asyncio.run(_service_with_fake_llm(second_fake).answer_question(
        "What is PushMsgs?",
        agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
        agent_id="agent-1",
    ))
    assert second.response == "New answer."
    assert len(second_fake.calls) == 1


def test_repeated_streaming_question_uses_answer_cache():
    _set_tenant_docs()
    first_fake = FakeLLM(
        "unused draft",
        ["PushMsgs is ", "a web push notification service."],
    )

    async def collect(service):
        return [token async for token in service.stream_answer(
            "What is PushMsgs?",
            agent_config={"name": "Assistant", "model": "qwen2.5:14b"},
            agent_id="agent-1",
        )]

    first = "".join(asyncio.run(collect(_service_with_fake_llm(first_fake))))
    second_fake = FakeLLM("unused", ["must not stream"])
    second = "".join(asyncio.run(collect(_service_with_fake_llm(second_fake))))
    assert first == second == "PushMsgs is a web push notification service."
    assert len(first_fake.calls) == 1
    assert second_fake.calls == []
