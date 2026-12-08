"""Question-language handling for chat answers.

Roman Urdu and Urdu-script questions are understood and glossed to
English for retrieval, but every final answer is written in English.
Keeping this logic dependency-free makes it easy to test and avoids
circular imports between the RAG, agent, and vector-store services.
"""

import re
from typing import Optional


ENGLISH_REFUSAL = "I do not have that information."

ENGLISH_ANSWER_NOTE = (
    "Understand the question even when it is written in Roman Urdu, "
    "Urdu script, or a mix of Roman Urdu and English. Always write "
    "the whole final answer in English only, even if the question, "
    "conversation history, or agent instructions use another language. "
    "Do not answer in Roman Urdu or Urdu script."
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
_URDU_SCRIPT_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]"
)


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
                               agent_mode: bool = False) -> str:
    """Build the shared English-answer prompt for RAG and agent mode."""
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
        "Answer directly and precisely: start with the answer itself. No preamble, no repeating the question, no hedging words ('maybe', 'possibly', 'it seems', 'it appears', 'likely'), and no roundabout explanation. Keep the answer as short as the question allows: a simple 'what is X' question gets a short 2-4 line definition. Answer ONLY what was asked; do NOT volunteer extra facts (repository names, server IPs, the full tech stack, related features) unless the question asks for them. A question that asks for a list or commands still gets the full list.",
        "When the answer contains multiple points, put each point on its own line. For steps, number them (1. 2. 3.); for other points, start each line with '- '. Never join points with '•' on one line and never write a list as one running sentence.",
        "When the answer includes a command, CLI instruction, file path, or technical identifier, wrap it in backticks (for example `display ont autofind all`) and write the plain-language description after it as normal text, so the command stands out from its description. NEVER put a URL or link inside backticks.",
        "When the answer includes a URL or link, write it as a markdown link [text](url) (for example [PushMsgs dashboard](https://pushmsgs.duckdns.org)) or as a bare URL, NEVER inside backticks, so it stays clickable and copyable.",
        "Use simple, easy words and short sentences. For steps, use a NUMBERED list (1. 2. 3.) with ONE short line per step. Keep the whole answer easy to read at a glance.",
    ]
    numbered_rules = "\n".join(
        f"{index}. {rule}" for index, rule in enumerate(rules, start=1)
    )
    return (
        f"You are {name}, a professional and helpful assistant."
        f"{custom}\n"
        f"{ENGLISH_ANSWER_NOTE}\n"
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
    # Roman Urdu spellings are recognised as questions, but the reply
    # below remains English.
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


def _english_description(description: str) -> str:
    """First description sentence, only when it is not Roman Urdu."""
    desc = (description or "").strip()
    if not desc or detect_user_language(desc) == "ur":
        return ""
    first = desc.split(". ")[0].strip()
    if first and not first.endswith("."):
        first += "."
    return first if first and len(first) <= 200 else ""


def basic_conversation_reply(message: str, agent_name: str = "",
                             agent_greeting: str = "",
                             agent_description: str = "") -> Optional[str]:
    """Return an English reply for greetings/small talk, or None.

    Roman Urdu greetings are recognised, but the reply is always in
    English. A stored greeting or description written in Roman Urdu is
    not echoed back; the English default is used instead.
    """
    key = _normalize_basic_message(message)
    if not key:
        return None
    name = (agent_name or "").strip() or "AI Assistant"

    if key in _GREETINGS:
        greeting = (agent_greeting or "").strip()
        if greeting and detect_user_language(greeting) != "ur":
            return greeting
        return "Hello! How can I help you today?"
    if key in _HOW_ARE_YOU:
        return "I'm doing well, thank you! How can I help you today?"
    if key in _WHO_ARE_YOU:
        description = _english_description(agent_description)
        if description:
            return f"I am {name}. {description}"
        return f"I am {name}, an AI assistant. How can I help you today?"
    if key in _WHAT_CAN_YOU_DO:
        description = _english_description(agent_description)
        if description:
            return description
        return "I can answer questions and help with information. What would you like to know?"
    if key in _THANKS:
        return "You're welcome! Is there anything else I can help with?"
    if key in _FAREWELL:
        return "Goodbye! Have a great day!"
    return None
