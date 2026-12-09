"""Question-language handling for chat answers.

Answers mirror the question language: English questions get English
answers, while Roman Urdu, Urdu-script, and mixed Roman Urdu/English
questions get Roman Urdu answers. Roman Urdu is glossed to English for
retrieval, and the grounded answer is composed in English first before
being translated to Roman Urdu for accuracy. Keeping this logic
dependency-free makes it easy to test and avoids circular imports
between the RAG, agent, and vector-store services.
"""

import re
from typing import Optional


ENGLISH_REFUSAL = "I do not have that information."
ROMAN_URDU_REFUSAL = "Mere paas ye maloomat nahi hain."


def refusal_for_language(language: str) -> str:
    """Return the grounded-answer refusal in the user's language."""
    return ROMAN_URDU_REFUSAL if language == "ur" else ENGLISH_REFUSAL


def fallback_message(language: str, kind: str, model: str = "",
                     error: str = "") -> str:
    """Return a user-facing fallback in the question language."""
    if language == "ur":
        if kind == "unavailable":
            model_text = f" `{model}`" if model else ""
            return (
                "AI model is waqt dastiyab nahi hai. Server par Ollama "
                f"chal raha ho aur{model_text} model pull ho, phir dobara "
                "koshish karein."
            )
        if kind == "rate_limit":
            return (
                "AI service ki had poori ho gayi hai. Barah-e-karam kuch "
                "dair baad dobara koshish karein."
            )
        if kind == "timeout":
            return (
                "Jawab mein zyada waqt lag raha hai. Barah-e-karam dobara "
                "koshish karein."
            )
        if kind == "error" and error:
            return f"Jawab banane mein masla aa gaya hai: {error}"
        return "Jawab banane mein masla aa gaya hai. Dobara koshish karein."

    if kind == "unavailable":
        return (
            "The self-hosted Ollama service is not available. Please check "
            "that Ollama is running on the server and that the model "
            f"'{model}' is pulled (ollama pull {model}), then try again."
        )
    if kind == "rate_limit":
        return "AI provider rate limit/quota reached. Please wait a few seconds and try again."
    if kind == "timeout":
        return "The assistant is taking longer than expected. Please try again."
    if kind == "error" and error:
        return f"Error generating answer: {error}"
    return "Something went wrong while generating a response. Please try again."


ENGLISH_ANSWER_NOTE = (
    "The question is in English. Write the whole final answer in "
    "English only, in the same format as the question, even if the "
    "conversation history or agent instructions use another language "
    "or a longer style."
)

ROMAN_URDU_DRAFT_NOTE = (
    "The question is in Roman Urdu, Urdu script, or a mix of Roman "
    "Urdu and English. First compose the complete grounded answer in "
    "English only, in the shortest complete form and the same format "
    "as the question. This English text is only a draft and will be "
    "translated into Roman Urdu afterwards, so do not write Roman "
    "Urdu or Urdu script in the draft."
)

ANSWER_STYLE_RULE = (
    "ANSWER STYLE (MUST FOLLOW): Start with the direct answer. Use "
    "the shortest complete answer that fully answers only what was "
    "asked; a simple question normally needs 1 to 3 short sentences. "
    "No preamble, no repeating the question, no background, no extra "
    "facts, no hedging, and no roundabout explanation. Do not add "
    "related details that were not asked for. When the answer has "
    "two or more commands, items, options, or separate facts, use "
    "clear points so it is easy to understand: one short intro line "
    "if needed, then each point on its own line. Use numbered points "
    "for steps or order, and '- ' bullet points for other items. "
    "Keep each point to one short idea or one command; never join "
    "several points in one paragraph or sentence. A single fact "
    "stays in one short paragraph. Stop as soon as the question is "
    "answered. This "
    "style rule overrides any longer style in the conversation "
    "history or agent instructions."
)

ROMAN_URDU_TRANSLATION_PROMPT = (
    "You are a professional English to Roman Urdu translator. "
    "Translate ONLY the finished English answer provided by the user "
    "into clean, professional Roman Urdu. Output only the Roman Urdu "
    "translation, with no explanation, preamble, or extra text.\n"
    "STRICT RULES (MUST FOLLOW):\n"
    "1. Preserve every fact, name, date, number, and detail exactly. "
    "Do not add, remove, or change any fact. Keep the same order, "
    "brevity, sentence count, and format; do not expand the answer "
    "with background, extra facts, or explanation.\n"
    "2. Preserve the paragraph and list structure exactly: keep "
    "numbered steps numbered in the same order, keep '- ' bullet "
    "points, keep each item short, and keep line breaks where they "
    "separate points. If the English answer has two or more "
    "commands, items, options, or separate facts in one paragraph, "
    "put each one on its own bullet point. Do not add an "
    "introduction or closing line.\n"
    "3. Keep technical and product names exactly as written. Preserve "
    "backticked commands, code, file paths, and technical identifiers "
    "exactly inside backticks. Preserve markdown links [text](url) "
    "and bare URLs exactly, and never put a URL inside backticks.\n"
    "4. Write complete, proper Roman Urdu sentences in natural word "
    "order and correct sequence. Use professional spellings such as "
    "'hai', 'hain', 'mein', 'aap', 'kya', 'kaise', 'ke liye', and "
    "'chahiye'. Use Latin letters only for every word, including "
    "headings. Never write Urdu or Arabic script anywhere in the "
    "answer.\n"
    "5. Use 'hai' or 'hain' for present facts. For completed work, use "
    "forms such as 'kiya hai', 'banaya hai', or 'istemal kiya gaya "
    "hai'. Never end a sentence with 'hota hai' or 'hoti hai' unless "
    "the English answer explicitly describes a general habit.\n"
    "6. Never pass through a raw header, contact line, fragment, '|' "
    "separated text, or symbol dump unchanged. Render any such draft "
    "content as a proper complete Roman Urdu sentence.\n"
    "7. Never mention documents, files, sources, translation, or that "
    "you are translating anything. Start directly with the answer."
)


_ROMAN_URDU_SCRIPT_LEAKS = str.maketrans({
    "\u06d2": "e",   # bari ye, as in k + bari ye for "ke"
    "\u06cc": "i",   # choti ye
    "\u06be": "h",   # do chashmi he
    "\u06c1": "h",   # gol he
    "\u0679": "t",   # teh
    "\u0688": "d",   # dal
    "\u0691": "r",   # reh
    "\u06ba": "n",   # noon ghunna
    "\u0640": "",    # tatweel
    "\u200c": "",    # zero-width non-joiner
    "\u200d": "",    # zero-width joiner
})


def normalize_roman_urdu_text(text: str) -> str:
    """Repair Urdu-script characters leaked into Roman Urdu output.

    The model occasionally writes a Roman stem with an Urdu suffix,
    for example "k" + bari ye and "li" + bari ye instead of
    "ke liye". Normalising the finished translation keeps the final
    answer in Latin letters without changing commands or URLs.
    """
    if not text:
        return text
    normalized = re.sub(r"([A-Za-z])i\u06d2", r"\1iye", text)
    normalized = normalized.translate(_ROMAN_URDU_SCRIPT_LEAKS)
    normalized = re.sub(r"[\u064b-\u065f\u0670]", "", normalized)
    return normalized


_URDU_SCRIPT_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF"
    r"\uFB50-\uFDFF\uFE70-\uFEFF]"
)


def contains_urdu_script(text: str) -> bool:
    """True when text contains Urdu/Arabic-script characters."""
    return bool(text and _URDU_SCRIPT_RE.search(text))


def strip_urdu_script(text: str) -> str:
    """Remove any remaining Urdu/Arabic script from Roman Urdu text."""
    if not text:
        return text
    stripped = _URDU_SCRIPT_RE.sub("", text)
    stripped = re.sub(r"[ \t]+([,.;:!?])", r"\1", stripped)
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    stripped = re.sub(r"\n[ \t]+", "\n", stripped)
    return stripped.strip()


def roman_urdu_translation_messages(english_answer: str,
                                    retry: bool = False):
    """System/user text for translating a finished English answer."""
    system_prompt = ROMAN_URDU_TRANSLATION_PROMPT
    if retry:
        system_prompt += (
            "\nCORRECTION: The previous translation contained Urdu "
            "script. Rewrite the whole answer in Roman Urdu using "
            "Latin letters only. Do not include even one Urdu or "
            "Arabic-script character."
        )
    return (
        system_prompt,
        f"English answer:\n{english_answer}",
    )

COMPLETE_SENTENCES_RULE = (
    "COMPLETE SENTENCES (MUST FOLLOW): Always answer in complete, "
    "proper sentences in your own words. NEVER copy raw lines or "
    "fragments from the Facts verbatim — no headers, no contact "
    "lines, no '|' separated text, no symbol dumps. If the Facts "
    "contain a header or fragment, turn it into a proper sentence. "
    "Short means short COMPLETE sentences, never fragments."
)

# Detection is deliberately a plain word-list match: no extra model or
# dependency is needed just to recognise the question language. Mixed
# Roman Urdu/English questions are treated as Roman Urdu for retrieval.
_ROMAN_URDU_WORDS = frozenset({
    "kya", "kiya", "kia", "hai", "hain", "mera", "meri", "mere",
    "ye", "yeh", "wo", "woh", "kaise", "kaisa", "kaisi", "kesa",
    "kesy", "kaisay", "batao", "bata", "bataen", "bataye", "batayen",
    "btayen", "btaye", "btao", "bta", "shukriya", "salaam", "salam",
    "salamalaikum", "assalamoalaikum", "aoa", "mujhe", "mujha", "mjhy",
    "mujhy", "tum", "tumhara", "tumhari", "tumhare", "aap", "aapka",
    "aapki", "apka", "apki", "ka", "ki", "ke", "ko", "mein", "ma",
    "hoon", "hun", "ho", "tha", "thi", "karo", "karna", "kare",
    "karein", "kar", "kr", "krna", "kyun", "kiun", "kab", "kahan",
    "kidhar", "kon", "kaun", "acha", "achha", "theek", "thk", "nahi",
    "nahin", "nhi", "bhi", "aur", "se", "kis", "kisko", "kisne",
    "de", "lo", "ja", "aa", "raha", "rahi", "rahe", "rha", "rhi",
    "rhe", "gaya", "gayi", "gaye", "chahiye", "chahye", "sakta",
    "sakti", "sakte", "hoga", "hogi", "honge", "naam", "umar",
    "kaam", "allah", "hafiz", "khuda", "kuch", "koi", "sab", "kabhi",
    "abhi", "aaj", "kal", "phir", "bohat", "bahut", "bht", "boht",
    "zyada", "jab", "tab", "konsa", "konsi", "kitna", "kitni",
    "idhar", "udhar",
    # Collision-prone words stay excluded on purpose: "main", "the",
    # "do", "par", and "ha" (laughter false-positive risk).
})
def detect_user_language(text: str) -> str:
    """Return "ur" for Roman Urdu/Urdu script questions, else "en"."""
    if not text:
        return "en"
    if _URDU_SCRIPT_RE.search(text):
        return "ur"
    words = set(re.findall(r"[a-z]+", text.lower()))
    return "ur" if words & _ROMAN_URDU_WORDS else "en"


# Roman Urdu question words do not match English document words, so the
# keyword half of retrieval would score near zero and filler words would
# dilute the vector query. This small gloss maps question words to
# English and drops filler; names, commands, and numbers pass through.
_ROMAN_URDU_GLOSS = {
    "kiya": "what", "kya": "what", "kia": "what",
    "hai": "is", "ha": "is", "hain": "are",
    "kaise": "how", "kaisa": "how", "kaisi": "how",
    "kesa": "how", "kesy": "how", "kaisay": "how",
    "kab": "when", "kahan": "where", "kidhar": "where",
    "kon": "who", "kaun": "who", "kyun": "why", "kiun": "why",
    "kitna": "how many", "kitne": "how many", "kitni": "how many",
    "batao": "tell", "bata": "tell", "bataen": "tell",
    "bataye": "tell", "batayen": "tell", "btayen": "tell",
    "btaye": "tell", "btao": "tell", "bta": "tell",
    "karo": "do", "karna": "do", "kare": "do", "karein": "do",
    "kar": "do", "kr": "do", "krna": "do",
    "naam": "name", "umar": "age", "kaam": "work",
}
_ROMAN_URDU_FILLER = frozenset({
    "mujha", "mujhe", "mjhy", "mujhy", "ma", "mein", "roman", "urdu",
    "ye", "yeh", "wo", "woh", "mera", "meri", "mere", "tum",
    "tumhara", "tumhari", "tumhare", "aap", "aapka", "aapki", "apka",
    "apki", "ka", "ki", "ke", "ko", "se", "bhi", "aur", "de", "lo",
    "k", "tha", "thi", "hoon", "hun", "ho", "raha", "rahi", "rahe",
    "rha", "rhi", "rhe", "kuch", "koi", "sab", "kabhi", "abhi",
    "phir", "bohat", "bahut", "bht", "boht", "zyada", "acha", "achha",
    "theek", "thk", "nahi", "nahin", "nhi", "sakta", "sakti",
    "sakte", "hoga", "hogi", "honge", "kis", "kisko", "kisne",
    "chahiye", "chahye",
})


def gloss_query_for_retrieval(query: str) -> str:
    """Return an English gloss of a Roman Urdu question for retrieval.

    English questions pass through unchanged. The original question is
    still the one answered; only retrieval uses the gloss. Pure
    Urdu-script questions have no Latin words to gloss, so they are
    returned unchanged for the multilingual embedding model.
    """
    if detect_user_language(query) != "ur":
        return query
    words = re.findall(r"[a-z0-9]+", (query or "").lower())
    glossed = []
    for word in words:
        if word in _ROMAN_URDU_GLOSS:
            glossed.extend(_ROMAN_URDU_GLOSS[word].split())
        elif word in _ROMAN_URDU_FILLER:
            continue
        else:
            glossed.append(word)
    return " ".join(glossed).strip() or query


def question_with_english_gloss(question: str) -> str:
    """Original question plus a retrieval-style English word gloss.

    The gloss is only a comprehension hint for Roman Urdu spellings;
    the original wording remains authoritative.
    """
    gloss = gloss_query_for_retrieval(question)
    if gloss == question:
        return question
    return (
        f"{question}\n\n"
        f"English meaning of the question words: {gloss}"
    )


def build_answer_system_prompt(agent_name: str, instructions: str = "",
                               agent_mode: bool = False,
                               user_language: str = "en") -> str:
    """Build the shared grounded-answer prompt for RAG and agent mode.

    English questions produce the final English answer directly.
    Roman Urdu questions produce an English draft here; callers then
    translate that finished draft into Roman Urdu.
    """
    name = (agent_name or "").strip() or "AI Assistant"
    custom = f"\nAgent instructions: {instructions}" if instructions else ""
    if agent_mode:
        grounding_rules = [
            "Answer ONLY and EXCLUSIVELY using the Facts provided or retrieved from knowledge_search.",
            f"If the question cannot be answered directly from the provided Facts, you MUST say: '{ENGLISH_REFUSAL}' Do NOT attempt to answer using external or general knowledge.",
            "NEVER use pre-trained world knowledge, general facts, or assumptions outside the Facts.",
        ]
    else:
        grounding_rules = [
            "Answer using ONLY the Facts provided below. Do not invent names, dates, numbers, skills or details that are not in the Facts, and do not answer from general knowledge when the Facts do not cover the question.",
            f"Say '{ENGLISH_REFUSAL}' ONLY when the Facts contain nothing relevant to the question at all. If the Facts contain the answer, answer it from the Facts even when it takes a small obvious step to connect them: a question about 'my name' is answered by the name shown in the Facts, a question about 'my skills' by the skills listed in them, and a question about a person or topic in the Facts by what the Facts say about them. Never refuse when the answer is in the Facts.",
        ]

    rules = grounding_rules + [
        "Include exact names, dates, numbers, skills, and details directly as stated in the Facts.",
        "Answer directly and professionally as if you know the facts. NEVER mention documents, files, sources, or that you are reading or looking at anything, and NEVER use phrases like 'According to the document', 'According to the given document', 'Based on the provided documents', 'Based on the documents', 'As per the document', 'The document says', 'The document states', 'From your documents', 'In the uploaded documents', 'As mentioned in the document', 'Based on', 'According to', 'From the provided knowledge' or 'In the document'. Start directly with the answer.",
        ANSWER_STYLE_RULE,
        "FORMAT FOR READABILITY: If there are two or more commands, items, options, or separate facts, write one short intro line if needed, then put each point on its own line. For steps or order, number them (1. 2. 3.); for other points, start each line with '- '. Keep one idea or one command per point. Never join points with '•', commas, or 'and' in one running sentence. A single fact stays in one short paragraph.",
        "When the answer includes a command, CLI instruction, file path, or technical identifier, wrap it in backticks (for example `display ont autofind all`) and write the plain-language description after it as normal text, so the command stands out from its description. NEVER put a URL or link inside backticks.",
        "When the answer includes a URL or link, write it as a markdown link [text](url) (for example [PushMsgs dashboard](https://pushmsgs.duckdns.org)) or as a bare URL, NEVER inside backticks, so it stays clickable and copyable.",
        "Use simple, easy words and short sentences. For steps, use a NUMBERED list (1. 2. 3.) with ONE short line per step. Keep the whole answer easy to read at a glance.",
    ]
    numbered_rules = "\n".join(
        f"{index}. {rule}" for index, rule in enumerate(rules, start=1)
    )
    language_note = (
        ROMAN_URDU_DRAFT_NOTE if user_language == "ur"
        else ENGLISH_ANSWER_NOTE
    )
    return (
        f"You are {name}, a professional and helpful assistant."
        f"{custom}\n"
        f"{language_note}\n"
        "STRICT RULES (MUST FOLLOW):\n"
        f"{numbered_rules}\n"
        f"{COMPLETE_SENTENCES_RULE}"
    )


_GREETINGS = {
    "hi", "hello", "hey", "heythere", "hithere", "hellothere",
    "salaam", "salam", "salamalaikum", "assalamoalaikum", "aoa",
    "goodmorning", "goodafternoon", "goodevening",
}
_HOW_ARE_YOU = {
    "howareyou", "howareyoutoday", "howareyoudoing",
    "howareyoudoingtoday",
    # Roman Urdu spellings get Roman Urdu replies below.
    "keseho", "kesayho", "kaiseho", "tumkaiseho", "kesehain",
    "kesayhain", "kaisehain", "aapkaisehain", "kayahalhai",
    "kyahalhai", "kyahaalhai", "kyaaaptheekhain",
}
_WHO_ARE_YOU = {
    "whoareyou", "whatisyourname", "whatsyourname",
    "tumkonho", "aapkonhain", "tumharanamkyahai", "aapkanamkyahai",
}
_WHAT_CAN_YOU_DO = {
    "whatcanyoudo", "whatcanyouhelpwith", "whatcanyouhelpme",
    "howcanyouhelpme", "howcanyouhelp",
    "tumkyakarsakteho", "aapkyakarsaktehain",
}
_THANKS = {
    "thankyou", "thanks", "thanksalot", "thankyousomuch",
    "thankyouverymuch", "shukriya", "bahutshukriya", "bohatshukriya",
}
_FAREWELL = {
    "bye", "goodbye", "allahhafiz", "khudahafiz",
}


def _normalize_basic_message(text: str) -> str:
    """Canonical form of a message for basic-conversation matching."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").strip().lower())


def _description_sentence(description: str, language: str) -> str:
    """First description sentence, only in the requested language."""
    desc = (description or "").strip()
    if not desc or detect_user_language(desc) != language:
        return ""
    first = desc.split(". ")[0].strip()
    if first and not first.endswith("."):
        first += "."
    return first if first and len(first) <= 200 else ""


def basic_conversation_reply(message: str, agent_name: str = "",
                             agent_greeting: str = "",
                             agent_description: str = "") -> Optional[str]:
    """Return a same-language reply for greetings/small talk, or None.

    A stored greeting or description is echoed only when it is already
    in the user's language; otherwise a same-language default is used.
    """
    key = _normalize_basic_message(message)
    if not key:
        return None
    language = detect_user_language(message)
    name = (agent_name or "").strip() or "AI Assistant"

    if key in _GREETINGS:
        greeting = (agent_greeting or "").strip()
        if greeting and detect_user_language(greeting) == language:
            return greeting
        if language == "ur":
            return "Wa alaikum assalam! Main aap ki kya madad kar sakta hoon?"
        return "Hello! How can I help you today?"
    if key in _HOW_ARE_YOU:
        if language == "ur":
            return "Main theek hoon, shukriya! Main aap ki kya madad kar sakta hoon?"
        return "I'm doing well, thank you! How can I help you today?"
    if key in _WHO_ARE_YOU:
        description = _description_sentence(agent_description, language)
        if language == "ur":
            if description:
                return f"Main {name} hoon. {description}"
            return (
                f"Main {name} hoon, aik AI assistant. "
                "Main aap ki kya madad kar sakta hoon?"
            )
        if description:
            return f"I am {name}. {description}"
        return f"I am {name}, an AI assistant. How can I help you today?"
    if key in _WHAT_CAN_YOU_DO:
        description = _description_sentence(agent_description, language)
        if description:
            return description
        if language == "ur":
            return (
                "Main aap ke sawalon ke jawab dene aur maloomat faraham "
                "karne mein madad kar sakta hoon. Aap kya janna chahte hain?"
            )
        return "I can answer questions and help with information. What would you like to know?"
    if key in _THANKS:
        if language == "ur":
            return "Khush aamdeed! Kya main aap ki mazeed madad kar sakta hoon?"
        return "You're welcome! Is there anything else I can help with?"
    if key in _FAREWELL:
        if language == "ur":
            return "Allah Hafiz! Aap ka din acha guzre."
        return "Goodbye! Have a great day!"
    return None
