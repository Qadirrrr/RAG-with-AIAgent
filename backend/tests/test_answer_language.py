"""Focused tests for Roman Urdu input with English-only answers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.language import (  # noqa: E402
    ENGLISH_REFUSAL,
    basic_conversation_reply,
    build_answer_system_prompt,
    detect_user_language,
    gloss_query_for_retrieval,
    question_with_english_gloss,
)


def test_detects_qadir_roman_urdu_spellings():
    questions = [
        "Mujha ye btao k Push msg kiya ha",
        "Push msg kesa integrate hoga?",
        "Qadir kon ha mujha roman urdu ma btao",
        "mujha ONU huawei ki commands do",
        "mera naam kia hai?",
        "ye kesy hoga?",
    ]
    assert [detect_user_language(q) for q in questions] == ["ur"] * len(questions)


def test_english_questions_stay_english():
    assert detect_user_language("What is PushMsgs?") == "en"
    assert detect_user_language("How do I integrate this?") == "en"
    assert gloss_query_for_retrieval("What is PushMsgs?") == "What is PushMsgs?"


def test_roman_urdu_gloss_for_retrieval():
    assert gloss_query_for_retrieval(
        "Mujha ye btao k Push msg kiya ha"
    ) == "tell push msg what is"
    assert gloss_query_for_retrieval(
        "Push msg kesa integrate hoga?"
    ) == "push msg how integrate"
    assert gloss_query_for_retrieval(
        "Qadir kon ha mujha roman urdu ma btao"
    ) == "qadir who is tell"
    assert "English meaning of the question words: qadir who is tell" in (
        question_with_english_gloss(
            "Qadir kon ha mujha roman urdu ma btao"
        )
    )


def test_basic_replies_are_english_for_roman_urdu_input():
    assert basic_conversation_reply("salaam") == (
        "Hello! How can I help you today?"
    )
    assert basic_conversation_reply("shukriya") == (
        "You're welcome! Is there anything else I can help with?"
    )
    assert basic_conversation_reply("aap kaise hain?") == (
        "I'm doing well, thank you! How can I help you today?"
    )
    assert basic_conversation_reply(
        "hello", agent_greeting="Salaam, main aapki madad kar sakta hoon."
    ) == "Hello! How can I help you today?"
    assert basic_conversation_reply(
        "tum kon ho?",
        agent_name="Qadir Assistant",
        agent_description="Main aapke sawalon ke jawab deta hoon.",
    ) == "I am Qadir Assistant, an AI assistant. How can I help you today?"


def test_prompt_requires_english_complete_sentences():
    for agent_mode in (False, True):
        prompt = build_answer_system_prompt(
            "Qadir Assistant",
            instructions="Answer in Roman Urdu.",
            agent_mode=agent_mode,
        )
        assert "Always write the whole final answer in English only" in prompt
        assert "Do not answer in Roman Urdu or Urdu script" in prompt
        assert ENGLISH_REFUSAL in prompt
        assert "complete, proper sentences" in prompt
        assert "NEVER copy raw lines or fragments" in prompt
        assert "NEVER mention documents" in prompt
        assert "NUMBERED list" in prompt
        assert "wrap it in backticks" in prompt
        assert "markdown link [text](url)" in prompt
