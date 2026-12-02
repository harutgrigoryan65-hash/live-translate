import json
import math
import os
import re
import time

from google import genai


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_PATH = os.path.join(BASE_DIR, "knowledge_base.json")
# Each knowledge profile is its own base: "default" keeps the original knowledge_base.json,
# other profiles live in knowledge/<name>.json, so one project's notes never leak into another call.
KNOWLEDGE_DIR = os.path.join(BASE_DIR, "knowledge")
DEFAULT_PROFILE = "default"
_current_profile = DEFAULT_PROFILE
# A prepared-answers file may hold this block: its answer is said when no question matches
NO_MATCH_QUESTION = "(no prepared answer fits)"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-2"


WORD_RE = re.compile(r"[A-Za-zА-Яа-я0-9_+#.-]{2,}")
STOP_WORDS = {
    "the", "and", "for", "you", "your", "are", "was", "were", "with", "that",
    "this", "from", "have", "has", "had", "what", "why", "how", "when", "where",
    "who", "which", "about", "tell", "me", "my", "our", "their", "they", "them",
    "как", "что", "это", "для", "или", "если", "меня", "мне", "мой", "моя",
    "мои", "про", "при", "где", "когда", "почему", "какой", "какая", "какие",
}


def profile_slug(name):
    slug = re.sub(r"[^\w-]+", "-", (name or "").strip(), flags=re.UNICODE).strip("-")
    return slug[:60] or DEFAULT_PROFILE


def profile_path(name):
    slug = profile_slug(name)
    if slug == DEFAULT_PROFILE:
        return os.path.join(BASE_DIR, "knowledge_base.json")
    return os.path.join(KNOWLEDGE_DIR, f"{slug}.json")


def list_profiles():
    names = [DEFAULT_PROFILE]
    if os.path.isdir(KNOWLEDGE_DIR):
        names += sorted(
            os.path.splitext(name)[0]
            for name in os.listdir(KNOWLEDGE_DIR)
            if name.endswith(".json") and os.path.splitext(name)[0] != DEFAULT_PROFILE
        )
    return names


def set_profile(name):
    """Switch every load/save in this module to the profile's file. Unknown names fall back to default."""
    global KNOWLEDGE_PATH, _current_profile
    slug = profile_slug(name)
    if slug not in list_profiles():
        slug = DEFAULT_PROFILE
    _current_profile = slug
    KNOWLEDGE_PATH = profile_path(slug)
    return slug


def current_profile():
    return _current_profile


def create_profile(name):
    slug = profile_slug(name)
    path = profile_path(slug)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump({"version": 1, "sources": [], "chunks": []}, file, indent=2)
    return slug


def load_knowledge():
    if not os.path.exists(KNOWLEDGE_PATH):
        return {"version": 1, "sources": [], "chunks": []}
    try:
        with open(KNOWLEDGE_PATH, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "sources": [], "chunks": []}
    data.setdefault("version", 1)
    data.setdefault("sources", [])
    data.setdefault("chunks", [])
    return data


def save_knowledge(data):
    # через временный файл: ответ в это время может читать базу из другого потока
    temp_path = f"{KNOWLEDGE_PATH}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
    os.replace(temp_path, KNOWLEDGE_PATH)


def read_text_file(path):
    for encoding in ("utf-8", "utf-8-sig", "cp1251", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as file:
                return file.read()
        except UnicodeDecodeError:
            continue
    with open(path, "r", encoding="utf-8", errors="replace") as file:
        return file.read()


def normalize_text(text):
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text):
    words = [word.lower() for word in WORD_RE.findall(text or "")]
    return [word for word in words if word not in STOP_WORDS and len(word) > 1]


def embedding_prompt(text, kind):
    if kind == "query":
        return (
            "Represent this interview question for retrieving relevant personal "
            "experience, portfolio, resume, and life-history facts.\n\nQuery:\n"
            + normalize_text(text)
        )
    return (
        "Represent this personal knowledge-base document chunk for retrieval. "
        "It may contain resume facts, portfolio projects, work experience, "
        "life history, achievements, skills, and interview answer material.\n\n"
        "Document chunk:\n"
        + normalize_text(text)
    )


def extract_embedding(response):
    embeddings = getattr(response, "embeddings", None)
    if embeddings:
        first = embeddings[0]
        values = getattr(first, "values", None)
        if values is not None:
            return [float(value) for value in values]
        if isinstance(first, dict) and "values" in first:
            return [float(value) for value in first["values"]]

    embedding = getattr(response, "embedding", None)
    if embedding:
        values = getattr(embedding, "values", None)
        if values is not None:
            return [float(value) for value in values]
    raise RuntimeError("Gemini embedding response did not contain vector values.")


def _retry_delay(exc):
    """Seconds to wait after a free-tier rate limit (429), from the error text; None for other errors."""
    text = str(exc)
    if "429" not in text and "RESOURCE_EXHAUSTED" not in text:
        return None
    if "PerDay" in text or "per day" in text:
        return None  # дневной лимит: ждать бессмысленно, сразу к следующей модели
    match = re.search(r"retry in ([0-9.]+)s|'retryDelay': '([0-9]+)s'", text)
    seconds = float(next(group for group in match.groups() if group)) if match else 20.0
    return min(65.0, seconds + 1.0)


def _with_rate_limit_retry(call, attempts=4, status_callback=None):
    for attempt in range(attempts):
        try:
            return call()
        except Exception as exc:
            delay = _retry_delay(exc)
            if delay is None or attempt == attempts - 1:
                raise
            if status_callback:
                status_callback(f"rate limit, waiting {delay:.0f}s")
            time.sleep(delay)


def embed_text(api_key, text, model=DEFAULT_EMBEDDING_MODEL, kind="document"):
    if not api_key:
        raise RuntimeError("Google API key нужен для embeddings.")
    client = genai.Client(api_key=api_key)
    response = _with_rate_limit_retry(lambda: client.models.embed_content(
        model=model,
        contents=embedding_prompt(text, kind),
    ))
    return extract_embedding(response)


def embed_texts(api_key, texts, model=DEFAULT_EMBEDDING_MODEL, kind="document", batch_size=40, status_callback=None):
    """Many texts in few requests; waits and retries on the free-tier per-minute limit."""
    if not api_key:
        raise RuntimeError("Google API key нужен для embeddings.")
    client = genai.Client(api_key=api_key)
    vectors = []
    for start in range(0, len(texts), batch_size):
        batch = [embedding_prompt(text, kind) for text in texts[start:start + batch_size]]
        response = _with_rate_limit_retry(
            lambda: client.models.embed_content(model=model, contents=batch),
            status_callback=status_callback,
        )
        values = [list(item.values) for item in (getattr(response, "embeddings", None) or [])]
        if len(values) != len(batch) and len(batch) > 1:
            # gemini-embedding-2 склеивает пачку в один вектор: размечаем по одному тексту
            values = []
            for item in batch:
                single = _with_rate_limit_retry(
                    lambda item=item: client.models.embed_content(model=model, contents=item),
                    status_callback=status_callback,
                )
                values.extend(list(e.values) for e in (getattr(single, "embeddings", None) or [])[:1])
        if len(values) != len(batch):
            raise RuntimeError("Gemini embedding response did not contain a vector for every text.")
        vectors.extend([float(value) for value in vector] for vector in values)
        if status_callback:
            status_callback(f"embedded {len(vectors)} of {len(texts)}")
    return vectors


def cosine_similarity(left, right):
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def chunk_text(text, max_chars=1200, overlap=160):
    text = normalize_text(text)
    if not text:
        return []

    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            boundary = max(text.rfind(". ", start, end), text.rfind("\n", start, end))
            if boundary > start + max_chars * 0.55:
                end = boundary + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def parse_prepared_blocks(text):
    """Blocks "Question: ...\nPrepared answer: ..." (or Q:/A:) separated by blank lines -> [(question, answer)]."""
    blocks = []
    for block in re.split(r"\n\s*\n", text or ""):
        match = re.match(
            r"^\s*(?:question|q)\s*:\s*(.+?)\s*\n\s*(?:prepared answer|answer|a)\s*:\s*(.+)$",
            block.strip(),
            re.S | re.I,
        )
        if match:
            blocks.append((normalize_text(match.group(1)), normalize_text(match.group(2))))
    return blocks


def chunk_paragraphs(text, max_chars=1200):
    """Keep paragraphs whole: join them up to max_chars, split only a paragraph that is longer."""
    paragraphs = [normalize_text(part) for part in re.split(r"\n\s*\n", text or "")]
    chunks, current = [], ""
    for paragraph in filter(None, paragraphs):
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(chunk_text(paragraph, max_chars=max_chars))
        elif current and len(current) + 2 + len(paragraph) > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def add_text_file(path, api_key=None, embedding_model=DEFAULT_EMBEDDING_MODEL, status_callback=None):
    """Добавить файл в профиль. Файл с тем же именем заменяет прежний: неизменённые блоки берут готовые
    эмбеддинги и русский перевод из прежней версии, размечаются только новые (бережём дневной лимит).
    Кроме основной модели блоки размечаются запасной (EMBEDDING_FALLBACKS[0]), если у неё есть лимит."""
    text = read_text_file(path)
    blocks = parse_prepared_blocks(text)
    if blocks:
        items = [{"text": f"Question: {q}\nPrepared answer: {a}", "question": q, "answer": a} for q, a in blocks]
    else:
        items = [{"text": chunk} for chunk in chunk_paragraphs(text)]
    chunks = [item["text"] for item in items]
    data = load_knowledge()
    name = os.path.basename(path)
    old_ids = {source["id"] for source in data["sources"] if source.get("name") == name}
    previous = {chunk["text"]: chunk for chunk in data["chunks"] if chunk.get("source_id") in old_ids}
    data["sources"] = [source for source in data["sources"] if source["id"] not in old_ids]
    data["chunks"] = [chunk for chunk in data["chunks"] if chunk.get("source_id") not in old_ids]
    source_id = f"src-{int(time.time() * 1000)}"
    source = {
        "id": source_id,
        "name": name,
        "path": os.path.abspath(path),
        "added_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "chars": len(text),
        "chunks": len(chunks),
        "embedding_model": embedding_model,
        "kind": "prepared answers" if blocks else "text",
    }

    def reuse(chunk_text, model):
        old = previous.get(chunk_text)
        return chunk_vector(old, model) if old else None

    vectors = {}
    for model, required in [(embedding_model, True)] + [(m, False) for m in EMBEDDING_FALLBACKS[:1] if m != embedding_model]:
        found = [reuse(chunk, model) for chunk in chunks]
        missing = [i for i, vector in enumerate(found) if vector is None]
        if missing:
            try:
                fresh = embed_texts(api_key, [chunks[i] for i in missing], model=model, kind="document")
                for i, vector in zip(missing, fresh):
                    found[i] = vector
            except Exception as exc:
                # основная модель обязательна, если старых эмбеддингов нет совсем; запасная по возможности
                if required and not previous:
                    raise
                if not _try_next_embedding_model(exc) and required:
                    raise
        vectors[model] = found
    data["sources"].append(source)
    for index, chunk in enumerate(chunks):
        if status_callback:
            status_callback(index + 1, len(chunks))
        record = {
            "source_id": source_id,
            "source_name": source["name"],
            "index": index,
            "text": chunk,
            "tokens": tokenize(chunk),
            "embedding": vectors[embedding_model][index],
            "embedding_model": embedding_model,
        }
        extra = {model: found[index] for model, found in vectors.items()
                 if model != embedding_model and found[index] is not None}
        if extra:
            record["embeddings"] = extra
        if "answer" in items[index]:
            record["question"] = items[index]["question"]
            record["answer"] = items[index]["answer"]
            old = previous.get(chunk)
            if old and old.get("answer_ru") and old.get("answer") == record["answer"]:
                record["answer_ru"] = old["answer_ru"]
        data["chunks"].append(record)
    save_knowledge(data)
    return source


def rebuild_embeddings(api_key=None, embedding_model=DEFAULT_EMBEDDING_MODEL, status_callback=None):
    data = load_knowledge()
    chunks = data["chunks"]
    vectors = embed_texts(api_key, [chunk.get("text", "") for chunk in chunks], model=embedding_model, kind="document")
    for index, chunk in enumerate(chunks):
        if status_callback:
            status_callback(index + 1, len(chunks))
        chunk["embedding"] = vectors[index]
        chunk["embedding_model"] = embedding_model
    for source in data["sources"]:
        source["embedding_model"] = embedding_model
    save_knowledge(data)
    return data


def clear_knowledge():
    data = {"version": 1, "sources": [], "chunks": []}
    save_knowledge(data)
    return data


def knowledge_stats():
    data = load_knowledge()
    chars = sum(source.get("chars", 0) for source in data["sources"])
    embedded = sum(1 for chunk in data["chunks"] if chunk.get("embedding"))
    return {
        "sources": len(data["sources"]),
        "chunks": len(data["chunks"]),
        "embedded_chunks": embedded,
        "chars": chars,
        "path": KNOWLEDGE_PATH,
    }


def retrieve_context(
    query,
    api_key=None,
    embedding_model=DEFAULT_EMBEDDING_MODEL,
    limit=5,
    min_similarity=0.42,
):
    data = load_knowledge()
    chunks_with_embeddings = [
        chunk for chunk in data["chunks"]
        if chunk.get("embedding") and chunk.get("embedding_model") == embedding_model
    ]
    if not query.strip() or not chunks_with_embeddings:
        return "", []

    query_embedding = embed_text(api_key, query, model=embedding_model, kind="query")
    scored = []
    for chunk in chunks_with_embeddings:
        score = cosine_similarity(query_embedding, chunk.get("embedding"))
        scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    selected = []
    for score, chunk in scored[:limit]:
        if score < min_similarity:
            continue
        enriched = dict(chunk)
        enriched["score"] = score
        selected.append(enriched)
    context_parts = []
    for chunk in selected:
        context_parts.append(
            f"Source: {chunk.get('source_name')} #{chunk.get('index', 0) + 1} "
            f"(similarity: {chunk.get('score', 0):.3f})\n{chunk.get('text', '')}"
        )
    return "\n\n".join(context_parts), selected


def prepared_fallback(field="answer"):
    """The answer (or its "answer_ru" translation) of the "(no prepared answer fits)" block, if there is one."""
    for chunk in load_knowledge()["chunks"]:
        if chunk.get("answer") and chunk.get("question", "").lower() == NO_MATCH_QUESTION:
            return chunk.get(field, "")
    return ""


def untranslated_answers():
    """Готовые ответы текущего профиля без русского перевода, без повторов."""
    seen, result = set(), []
    for chunk in load_knowledge()["chunks"]:
        answer = chunk.get("answer")
        if answer and not chunk.get("answer_ru") and answer not in seen:
            seen.add(answer)
            result.append(answer)
    return result


def save_answer_translations(translations):
    """{ответ: перевод} -> поле answer_ru у всех блоков с этим ответом."""
    if not translations:
        return
    data = load_knowledge()
    for chunk in data["chunks"]:
        if chunk.get("answer") in translations:
            chunk["answer_ru"] = translations[chunk["answer"]]
    save_knowledge(data)


# запасные модели эмбеддингов: у каждой свой бесплатный лимит; база размечается ими заранее
EMBEDDING_FALLBACKS = ("gemini-embedding-2", "gemini-embedding-2-preview")
# порог близости и разрыв до второго ответа для "✓": у разных моделей разные числа
# gemini-embedding-2, 27.11 на 26 вопросах: настоящие 0.776-0.884 (16 из 17 выше порога, все верные),
# посторонние и обрывки не выше 0.763; разрыв до второго у неё ничего не различает
EMBEDDING_THRESHOLDS = {"gemini-embedding-001": (0.80, 0.004), "gemini-embedding-2": (0.77, 0.0)}
KEYWORD_MIN_SCORE = 6.0


def _try_next_embedding_model(exc):
    text = str(exc)
    return any(mark in text for mark in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "404", "NOT_FOUND"))


def chunk_vector(chunk, model):
    if chunk.get("embedding_model") == model and chunk.get("embedding"):
        return chunk["embedding"]
    return (chunk.get("embeddings") or {}).get(model)


def add_fallback_embeddings(api_key, model, status_callback=None):
    """Разметить готовые ответы профиля запасной моделью эмбеддингов (поле embeddings[model])."""
    data = load_knowledge()
    todo = [chunk for chunk in data["chunks"] if chunk.get("text") and chunk_vector(chunk, model) is None]
    if not todo:
        return 0
    vectors = embed_texts(api_key, [chunk["text"] for chunk in todo], model=model, kind="document",
                          status_callback=status_callback)
    for chunk, vector in zip(todo, vectors):
        chunk.setdefault("embeddings", {})[model] = vector
    save_knowledge(data)
    return len(todo)


def find_prepared_answer(query, api_key=None, embedding_model=DEFAULT_EMBEDDING_MODEL, limit=3):
    """Best prepared answers for the question, word for word, with similarity.

    Пробует основную модель эмбеддингов, затем запасные (если база ими размечена), затем поиск по словам.
    В каждом результате "method": модель или "keywords".
    None: the current profile has no prepared answers.
    """
    prepared = [
        chunk for chunk in load_knowledge()["chunks"]
        if chunk.get("answer") and chunk.get("question", "").lower() != NO_MATCH_QUESTION
    ]
    if not prepared:
        return None
    if not (query or "").strip():
        return []
    for model in [embedding_model] + [m for m in EMBEDDING_FALLBACKS if m != embedding_model]:
        vectors = [chunk_vector(chunk, model) for chunk in prepared]
        if any(vector is None for vector in vectors):
            continue
        try:
            # без долгого ожидания: на созвоне лучше сразу перейти к следующей модели
            query_embedding = _with_rate_limit_retry(
                lambda: _embed_once(api_key, query, model, "query"), attempts=1)
        except Exception as exc:
            if _try_next_embedding_model(exc):
                continue
            raise
        return _ranked(prepared, [cosine_similarity(query_embedding, vector) for vector in vectors], limit, model)
    return keyword_prepared_answer(query, limit)


def _embed_once(api_key, text, model, kind):
    client = genai.Client(api_key=api_key)
    response = client.models.embed_content(model=model, contents=embedding_prompt(text, kind))
    return list(response.embeddings[0].values)


def _ranked(prepared, scores, limit, method):
    scored = sorted(zip(scores, prepared), key=lambda item: item[0], reverse=True)
    # один и тот же ответ может стоять под разными вопросами: второе место должно быть другим ответом,
    # иначе разрыв между первым и вторым ничего не говорит об уверенности
    results, seen = [], set()
    for score, chunk in scored:
        answer_key = " ".join(chunk["answer"].split()).lower()
        if answer_key in seen:
            continue
        seen.add(answer_key)
        results.append({"score": score, "question": chunk["question"], "answer": chunk["answer"],
                        "answer_ru": chunk.get("answer_ru", ""),
                        "source_name": chunk.get("source_name", "knowledge"), "method": method})
        if len(results) >= limit:
            break
    return results


def prepared_is_confident(results, min_similarity, min_gap, primary_model=None):
    """Готовый ответ подходит: близко к вопросу и заметно ближе второго по близости ответа.

    У посторонних вопросов и обрывков первые два ответа почти равны (разница около 0.001-0.003).
    Пороги из настроек относятся к основной модели; у запасной модели свои, у поиска по словам свой.
    """
    if not results:
        return False
    method = results[0].get("method")
    if method == "keywords":
        return results[0]["score"] >= KEYWORD_MIN_SCORE
    if method and primary_model and method != primary_model:
        if method not in EMBEDDING_THRESHOLDS:
            return False
        min_similarity, min_gap = EMBEDDING_THRESHOLDS[method]
    if results[0]["score"] < min_similarity:
        return False
    return len(results) < 2 or results[0]["score"] - results[1]["score"] >= min_gap


# ---------------------------------------------------------------- поиск по словам, без Google
# Последняя ступень: когда у всех моделей эмбеддингов кончился лимит или нет сети.
# Тот же способ, что в офлайн-подсказчике qa-finder: слова одного смысла сводятся к одному ключу,
# слова вопроса весят больше слов ответа, длинный ответ весит меньше.
KEYWORD_GROUPS = {
    "auth": "oauth auth authenticate authentication login sign signin connect connection session credential credentials authorize authorise",
    "token": "token tokens expire expires expired expiry expiring lifetime valid validity refresh",
    "dup": "duplicate duplicates duplicated twice double existing match matched matching same",
    "store": "store stored storing storage keep kept retain retention data server servers host hosted hosting located location where eu europe finland hetzner database disk save saved copy copies",
    "del": "delete deleted deletion remove removed purge",
    "read": "read reading ocr recognition ai gpt model llm image images extract extraction",
    "aikey": "key keys apikey openai credit balance",
    "err": "error errors fail fails failed failure 401 403 500 timeout timeouts retry retries down outage",
    "freq": "often frequency rate limit limits poll polling interval every minutes schedule scheduled load",
    "api": "api apis endpoint endpoints rest soap call calls request requests ws services",
    "live": "live production go launch start rollout",
    "doc": "doctor doctors provider providers mrp physician physicians inbox",
    "ref": "referral referring referred consultation specialist specialists",
    "test": "test tests testing sandbox synthetic fake sample samples",
    "log": "log logs logging audit",
    "sec": "security secure encrypt encrypted encryption https tls access password passwords",
    "pat": "patient patients card cards demographic demographics record records chart",
    "fax": "fax faxes document documents pdf page pages",
    "mail": "email emails alert alerts notify notification notifications",
    "split": "split several multiple many",
    "dnd": "national defence defense military dnd forces",
    "site": "website site page pages dashboard",
    "cost": "cost costs price pay paid billing bill",
}
KEYWORD_KEY = {word: key for key, words in KEYWORD_GROUPS.items() for word in words.split()}
KEYWORD_STOP = set((
    "a an the do does did you your we our is are was were be been to of in on for and or it this that how what which "
    "who when why can could would will with at as by from there their they them about if not no any have has i me my "
    "us like just also so then please tell know mean kind sort really ok okay yes well going get got um uh yeah right "
    "sure basically actually maybe thing things gonna wanna want make guess see oh say says said look looks looking "
    "day days question questions quick ask asking wonder wondering curious handle handling deal dealing only one ones "
    "side other others besides later plan planning"
).split())


def _stem(word):
    return re.sub(r"(ing|ed|es|s)$", "", word)


def keyword_tokens(text):
    out = []
    for word in re.sub(r"[^a-z0-9а-яё ]+", " ", str(text or "").lower()).split():
        if word in KEYWORD_STOP:
            continue
        token = KEYWORD_KEY.get(word) or KEYWORD_KEY.get(_stem(word)) or _stem(word)
        if len(token) > 1:
            out.append(token)
    return out


def keyword_prepared_answer(query, limit=3):
    """Готовые ответы по совпадению слов. None: в профиле нет готовых ответов."""
    prepared = [
        chunk for chunk in load_knowledge()["chunks"]
        if chunk.get("answer") and chunk.get("question", "").lower() != NO_MATCH_QUESTION
    ]
    if not prepared:
        return None
    docs = [(chunk, set(keyword_tokens(chunk["question"])), set(keyword_tokens(chunk["answer"]))) for chunk in prepared]
    frequency = {}
    for _, question, answer in docs:
        for token in question | answer:
            frequency[token] = frequency.get(token, 0) + 1
    idf = lambda token: math.log(1 + len(docs) / frequency.get(token, 0.5))
    average = sum(len(answer) for _, _, answer in docs) / len(docs)
    weights = {token: 1 for token in keyword_tokens(query)}
    # в живой речи вопрос обычно в предложении с "?": его слова весят вдвое больше
    for token in keyword_tokens(" ".join(re.findall(r"[^.?!]*\?", query or ""))):
        weights[token] = 2
    scored = []
    for chunk, question, answer in docs:
        norm = 1.6 / (0.6 + len(answer) / average) if average else 1
        score = 0.0
        for token, weight in weights.items():
            if token in question:
                score += 2 * weight * idf(token)
            elif token in answer:
                score += weight * idf(token) * norm * 0.6
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda item: item[0], reverse=True)
    results, seen = [], set()
    for score, chunk in scored:
        key = " ".join(chunk["answer"].split()).lower()
        if key in seen:
            continue
        seen.add(key)
        results.append({"score": score, "question": chunk["question"], "answer": chunk["answer"],
                        "answer_ru": chunk.get("answer_ru", ""), "source_name": chunk.get("source_name", "knowledge"),
                        "method": "keywords"})
        if len(results) >= limit:
            break
    return results
