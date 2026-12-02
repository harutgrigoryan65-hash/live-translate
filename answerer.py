import json
import os

from google import genai
from google.genai import types


QUESTION_STARTS = (
    "what ",
    "why ",
    "how ",
    "when ",
    "where ",
    "who ",
    "which ",
    "can ",
    "could ",
    "should ",
    "would ",
    "do ",
    "does ",
    "did ",
    "is ",
    "are ",
    "am ",
    "will ",
    "как ",
    "что ",
    "почему ",
    "зачем ",
    "когда ",
    "где ",
    "кто ",
    "какой ",
    "какая ",
    "какие ",
    "можно ",
    "можешь ",
    "нужно ",
    "стоит ",
)


# Запасные модели по порядку: у каждой свой бесплатный лимит. Проверено 27.11.2026 на бесплатном ключе:
# отвечают 3.5-flash, 3-flash-preview и lite-модели; 3.6/3.7/3.8-flash висят ~24 с и падают (504), их нет.
# gemini-2.0-flash и gemini-1.5-flash сняты (404).
FALLBACK_MODELS = (
    "gemini-3.5-flash", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite",
)
# для перевода хватает лёгких моделей, они быстрее и не тратят лимит основной
LIGHT_MODELS = (
    "gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite",
    "gemini-3.5-flash", "gemini-3-flash-preview", "gemini-2.5-flash",
)


def _try_next_model(exc):
    """Лимит, перегрузка, таймаут или снятая модель: следующая модель может ответить."""
    text = str(exc)
    return any(mark in text for mark in (
        "429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED", "404", "NOT_FOUND",
        "timed out", "Timeout",
    ))


def _client(key, timeout_seconds=60):
    """Клиент без своих повторов: при лимите он ждал минутами, а нам надо сразу к следующей модели."""
    return genai.Client(api_key=key, http_options=types.HttpOptions(
        timeout=timeout_seconds * 1000, retry_options=types.HttpRetryOptions(attempts=1)))


def looks_like_question(english_text, russian_text):
    text = f"{english_text or ''} {russian_text or ''}".strip()
    if not text:
        return False
    lowered = text.lower().lstrip()
    return "?" in text or lowered.startswith(QUESTION_STARTS)


def get_api_keys(api_key=None):
    raw_key = api_key or os.getenv("GOOGLE_API_KEY", "")
    if isinstance(raw_key, list):
        return [k.strip() for k in raw_key if k and k.strip()]
    if isinstance(raw_key, str):
        return [k.strip() for k in raw_key.replace("\n", ",").split(",") if k and k.strip()]
    return []


def generate_answer(
    *,
    api_key=None,
    model="gemini-2.5-flash",
    english_text="",
    russian_text="",
    recent_context="",
    rag_context="",
    custom_prompt="",
    answer_language="ru",
):
    keys = get_api_keys(api_key)
    if not keys:
        raise RuntimeError("Google API key не задан для answer model.")

    prompt = f"""
You are a real-time meeting and conversation assistant.
Answer the latest question directly, accurately, and naturally from the user's perspective (first person "I").

CRITICAL RULES:
1. SENTENCE COMPLETION: ALWAYS complete every sentence cleanly with final punctuation (., ?, !). NEVER cut off mid-sentence or leave thoughts incomplete.
2. TECHNICAL DETAILS: Include all essential technical reasons, root causes, assumptions, or blockers from the user status so the answer is fully informative and accurate.
3. LANGUAGE MATCHING: Respond in the language of the question (English if question is English, Russian if Russian). Do NOT output language codes or prefixes like "en " or "ru ".
4. CONCISE & DIRECT: Keep response to 1-4 complete, well-formed sentences.
5. NO AI MENTIONS: Do not state that you are an AI or reading a transcript.

User status & custom prompt context:
{custom_prompt.strip() or "-"}

Recent session context:
{recent_context.strip() or "-"}

User knowledge base:
{rag_context.strip() or "-"}

English speech:
{english_text.strip() or "-"}

Russian translation:
{russian_text.strip() or "-"}
""".strip()

    models_to_try = [model]
    for fallback in FALLBACK_MODELS:
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    last_exception = None
    for key in keys:
        client = _client(key)
        for m in models_to_try:
            try:
                response = client.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.3,
                        max_output_tokens=1024,
                    ),
                )
                text = (response.text or "").strip()
                if text:
                    return text
            except Exception as exc:
                last_exception = exc
                if _try_next_model(exc):
                    continue
                break

    if last_exception:
        raise last_exception
    return ""


def translate_texts(api_key=None, texts=(), model="gemini-2.5-flash-lite", language="Russian"):
    """Перевод списка коротких текстов одним запросом, порядок сохраняется."""
    texts = list(texts)
    if not texts:
        return []
    keys = get_api_keys(api_key)
    if not keys:
        raise RuntimeError("Google API key не задан для перевода.")
    prompt = (
        f"Translate each item of this JSON array into natural spoken {language}. "
        "Keep product names, API paths, error codes and numbers as they are. "
        "Return only a JSON array of strings with the same length and order.\n\n"
        + json.dumps(texts, ensure_ascii=False)
    )
    models_to_try = [model] + [m for m in LIGHT_MODELS if m != model]
    last_exception = None
    for key in keys:
        client = _client(key)
        for m in models_to_try:
            try:
                options = dict(temperature=0.1, max_output_tokens=8192, response_mime_type="application/json")
                if m == "gemini-2.5-flash":
                    options["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                response = client.models.generate_content(
                    model=m, contents=prompt, config=types.GenerateContentConfig(**options)
                )
                result = json.loads(response.text or "[]")
                if isinstance(result, list) and len(result) == len(texts) and all(isinstance(x, str) for x in result):
                    return [x.strip() for x in result]
                last_exception = RuntimeError(f"translation returned {len(result) if isinstance(result, list) else 'no'} items")
            except Exception as exc:
                last_exception = exc
                if _try_next_model(exc):
                    continue
                break
    raise last_exception or RuntimeError("translation failed")


def generate_standup_summary(
    *,
    api_key=None,
    model="gemini-2.5-flash",
    transcript_text="",
    summary_language="ru",
):
    keys = get_api_keys(api_key)
    if not keys:
        raise RuntimeError("Google API key не задан для генерации саммари.")

    prompt = f"""
You are an executive assistant analyzing a meeting/standup transcript.
Create a structured Daily Standup / Meeting Summary in language code: {summary_language}.

Use the following Markdown layout:

## 📌 Ключевые моменты встречи / Key Highlights
- ...

## 📝 Обновления участников / Status Updates
- ...

## 🚨 Блокеры и проблемы / Blockers & Risks
- ...

## 📋 Дальнейшие шаги / Action Items
- ...

Meeting Transcript:
{transcript_text.strip() or "No transcript available."}
""".strip()

    models_to_try = [model]
    for fallback in FALLBACK_MODELS:
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    last_exception = None
    for key in keys:
        client = _client(key)
        for m in models_to_try:
            try:
                response = client.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.3,
                        max_output_tokens=1024,
                    ),
                )
                text = (response.text or "").strip()
                if text:
                    return text
            except Exception as exc:
                last_exception = exc
                if _try_next_model(exc):
                    continue
                break

    if last_exception:
        raise last_exception
    return ""
