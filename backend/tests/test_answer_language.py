"""Focused tests for same-language English/Roman Urdu answers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.language import (  # noqa: E402
    ANSWER_STYLE_RULE,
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


def test_detects_qadir_roman_urdu_spellings():
    questions = [
        "Mujha ye btao k Push msg kiya ha",
        "Push msg kesa integrate hoga?",
        "Qadir kon ha mujha roman urdu ma btao",
        "mujha ONU huawei ki commands do",
        "mera naam kia hai?",
        "ye kesy hoga?",
        "PushMsgs integrate kesa hoga?",
        "قادر کون ہے؟",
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


def test_basic_replies_mirror_question_language():
    assert basic_conversation_reply("hello") == (
        "Hello! How can I help you today?"
    )
    assert basic_conversation_reply("salaam") == (
        "Wa alaikum assalam! Main aap ki kya madad kar sakta hoon?"
    )
    assert basic_conversation_reply("shukriya") == (
        "Khush aamdeed! Kya main aap ki mazeed madad kar sakta hoon?"
    )
    assert basic_conversation_reply("aap kaise hain?") == (
        "Main theek hoon, shukriya! Main aap ki kya madad kar sakta hoon?"
    )
    assert basic_conversation_reply(
        "hello", agent_greeting="Salaam, main aapki madad kar sakta hoon."
    ) == "Hello! How can I help you today?"
    assert basic_conversation_reply(
        "salaam", agent_greeting="Salaam, main aapki madad kar sakta hoon."
    ) == "Salaam, main aapki madad kar sakta hoon."
    assert basic_conversation_reply(
        "tum kon ho?",
        agent_name="Qadir Assistant",
        agent_description="Main aapke sawalon ke jawab deta hoon.",
    ) == (
        "Main Qadir Assistant hoon. "
        "Main aapke sawalon ke jawab deta hoon."
    )
    assert basic_conversation_reply("Allah Hafiz") == (
        "Allah Hafiz! Aap ka din acha guzre."
    )


def test_refusals_and_fallbacks_mirror_language():
    assert refusal_for_language("en") == ENGLISH_REFUSAL
    assert refusal_for_language("ur") == ROMAN_URDU_REFUSAL
    assert ENGLISH_REFUSAL.count(".") == 1
    assert ROMAN_URDU_REFUSAL.count(".") == 1
    for message in ("hello", "salaam", "shukriya", "Allah Hafiz"):
        reply = basic_conversation_reply(message)
        assert reply is not None
        assert reply.count(".") + reply.count("!") <= 2
    assert "dastiyab nahi" in fallback_message(
        "ur", "unavailable", model="qwen2.5:14b")
    assert "not available" in fallback_message(
        "en", "unavailable", model="qwen2.5:14b")


def test_prompts_require_grounded_complete_sentences():
    for agent_mode in (False, True):
        english_prompt = build_answer_system_prompt(
            "Qadir Assistant",
            instructions="Answer in Roman Urdu.",
            agent_mode=agent_mode,
            user_language="en",
        )
        assert "whole final answer in English only" in english_prompt
        assert "same format as the question" in english_prompt
        assert ENGLISH_REFUSAL in english_prompt

        roman_prompt = build_answer_system_prompt(
            "Qadir Assistant",
            instructions="Answer in English.",
            agent_mode=agent_mode,
            user_language="ur",
        )
        assert "First compose the complete grounded answer in English only" in roman_prompt
        assert "shortest complete form and the same format" in roman_prompt
        assert "will be translated into Roman Urdu" in roman_prompt
        assert ENGLISH_REFUSAL in roman_prompt

        for prompt in (english_prompt, roman_prompt):
            assert ANSWER_STYLE_RULE in prompt
            assert "Start with the direct answer" in prompt
            assert "shortest complete answer" in prompt
            assert "1 to 3 short sentences" in prompt
            assert "No preamble, no repeating the question" in prompt
            assert "no background, no extra facts" in prompt
            assert "no roundabout explanation" in prompt
            assert "two or more commands, items, options" in prompt
            assert "each point on its own line" in prompt
            assert "one short idea or one command" in prompt
            assert "single fact" in prompt
            assert "clear points so it is easy to understand" in prompt
            assert "Stop as soon as the question is answered" in prompt
            assert "complete, proper sentences" in prompt
            assert "NEVER copy raw lines or fragments" in prompt
            assert "NEVER mention documents" in prompt
            assert "NUMBERED list" in prompt
            assert "wrap it in backticks" in prompt
            assert "markdown link [text](url)" in prompt


def test_translation_prompt_preserves_facts_and_format():
    system_prompt, user_prompt = roman_urdu_translation_messages(
        "1. Run `ollama pull qwen2.5:14b`.\n"
        "2. Open [PushMsgs](https://pushmsgs.duckdns.org)."
    )
    assert "Preserve every fact" in system_prompt
    assert "same order, brevity, sentence count, and format" in system_prompt
    assert "do not expand the answer" in system_prompt
    assert "Do not add an introduction or closing line" in system_prompt
    assert "numbered steps" in system_prompt
    assert "put each one on its own bullet point" in system_prompt
    assert "backticked commands" in system_prompt
    assert "markdown links [text](url)" in system_prompt
    assert "complete, proper Roman Urdu sentences" in system_prompt
    assert "Use Latin letters only for every word" in system_prompt
    assert "Never write Urdu or Arabic script anywhere" in system_prompt
    retry_prompt, _ = roman_urdu_translation_messages(
        "ONU commands:", retry=True)
    assert "previous translation contained Urdu script" in retry_prompt
    assert "Do not include even one Urdu" in retry_prompt
    assert "Never end a sentence with 'hota hai'" in system_prompt
    assert "raw header, contact line, fragment" in system_prompt
    assert "Never mention documents" in system_prompt
    assert user_prompt.startswith("English answer:\n1. Run")


def test_normalizes_urdu_script_leaks_in_roman_urdu():
    leaked = (
        "ONU kam karnay k\u06d2 li\u06d2 `display ont info` "
        "command hai."
    )
    assert normalize_roman_urdu_text(leaked) == (
        "ONU kam karnay ke liye `display ont info` command hai."
    )


def test_urdu_script_detection_and_stripping():
    leaked = "ONU \u06a9\u06cc commands: `display ont info`"
    assert contains_urdu_script(leaked)
    assert strip_urdu_script(leaked) == "ONU commands: `display ont info`"
    assert not contains_urdu_script("ONU ki commands hain.")
