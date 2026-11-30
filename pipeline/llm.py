"""Writes the Korean text for a story with a language model: a local one (Ollama) or an LLM API.

The model only writes text (headline, map label, summary, relation, place) and, when the rules found
no country, guesses one. Where a story happens and its category come from rules in the pipeline.

Backends (SPINNING_NEWS_LLM or --llm):
  ollama     a local model served by Ollama (default). SPINNING_NEWS_OLLAMA, default http://127.0.0.1:11434
  openai     any OpenAI-compatible Chat Completions API: OpenAI, Gemini, Groq, OpenRouter, Mistral, DeepSeek,
             or a local LM Studio / vLLM / llama.cpp server. SPINNING_NEWS_API_BASE, default https://api.openai.com/v1;
             key in SPINNING_NEWS_API_KEY or OPENAI_API_KEY (not needed for a server on this computer)
  anthropic  the Claude Messages API. Key in SPINNING_NEWS_API_KEY or ANTHROPIC_API_KEY
The model is SPINNING_NEWS_MODEL (or --model): default qwen3:8b for ollama and claude-opus-5-5 for anthropic;
the openai backend needs it set, because every provider names its models differently.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BACKENDS = ("ollama", "openai", "anthropic")
DEFAULT_MODEL = {"ollama": "qwen3:8b", "openai": "", "anthropic": "claude-opus-5-5"}
OLLAMA_URL = os.environ.get("SPINNING_NEWS_OLLAMA", "http://127.0.0.1:11434").rstrip("/")
API_BASE = os.environ.get("SPINNING_NEWS_API_BASE", "https://api.openai.com/v1").rstrip("/")
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

HANGUL = re.compile(r"[가-힣]")
# scripts a Korean answer should never contain (the model sometimes slips into Thai, Cyrillic, Chinese, ...)
FOREIGN = re.compile(r"[Ͱ-ϿЀ-ӿ֐-׿؀-ۿऀ-෿฀-๿぀-ヿ㐀-䶿一-鿿]")
PROMPT_VERSION = "5"
# a Korean word that runs straight into Latin letters ("에스투디아nte스") is a half-done transliteration
MIXED = re.compile(r"[가-힣][A-Za-z]{2,}")
# a lower-case English word ("surrender", "ferry") was left untranslated; names keep their capitals
ENGLISH_WORD = re.compile(r"(?<![A-Za-zÀ-ɏ])[a-z]{4,}(?![A-Za-zÀ-ɏ])")

SYSTEM = """You write Korean text for one news item on a 3D globe news map. Use only the facts in the given text; never add facts.
Fields:
- title: a Korean news headline, at most 40 characters.
- brief: a very short Korean label for the map, at most 14 characters, a noun phrase without quotes (e.g. "후티, 제다 항구 타격").
- summary: one or two Korean sentences, at most 90 characters in total.
- detail: a faithful Korean translation of the whole text, keeping every fact (names, numbers, places, dates), at most 300 characters.
- place: the most specific place in the text (city, region, sea) in Korean, or the country name in Korean.
Names: use the Korean country names and the other Korean names given in the input exactly (they come from Korean
Wikipedia). For other people, parties, organisations and small places, use the usual Korean spelling only when you
are sure of it; otherwise keep the original Latin spelling
(e.g. "Awami League", "Zajira"). Translate every other English word. Write only Korean (Hangul), Latin letters,
digits and punctuation: no Chinese characters. Keep numbers, units and currencies as in the text, and never add
causes, places or details that the text does not give.
- relation: when two countries are involved, a 2-6 character Korean label for what links them in this event (e.g. "정상 방문", "병력 파견", "재판 개최", "무역 협상", "군사 대치"); otherwise "".
- country: ISO 3166-1 alpha-2 code of the country where the event happens, or "" if no single country fits."""
# APIs that may ignore the JSON schema get the shape spelled out as well (Ollama keeps the prompt it was tuned with)
JSON_HINT = "\nAnswer with one JSON object and nothing else, with exactly these string keys: title, brief, summary, detail, place, relation, country."

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "brief": {"type": "string"},
        "summary": {"type": "string"},
        "detail": {"type": "string"},
        "place": {"type": "string"},
        "relation": {"type": "string"},
        "country": {"type": "string"},
    },
    "required": ["title", "brief", "summary", "detail", "place", "relation", "country"],
}

BACKEND = "ollama"
MODEL = DEFAULT_MODEL["ollama"]
# request features a provider rejected once (HTTP 400) are left out for the rest of the run
_plain = set()
# SPINNING_NEWS_API_MIN_INTERVAL: seconds between API requests (e.g. 5 for a free tier with 15 requests a minute)
MIN_INTERVAL = float(os.environ.get("SPINNING_NEWS_API_MIN_INTERVAL") or 0)
_last_call = 0.0
_rate_limited = False


class LLMError(Exception):
    pass


def configure(backend=None, model=None):
    """Picks the backend and model: arguments first, then the environment, then the defaults."""
    global BACKEND, MODEL, _rate_limited
    backend = (backend or os.environ.get("SPINNING_NEWS_LLM") or "ollama").strip().lower()
    if backend not in BACKENDS:
        raise ValueError(f"unknown LLM backend {backend!r} (choose one of {', '.join(BACKENDS)})")
    BACKEND = backend
    MODEL = (model or os.environ.get("SPINNING_NEWS_MODEL") or DEFAULT_MODEL[backend]).strip()
    _plain.clear()
    _rate_limited = False


def is_local():
    """True when the text is written on this computer (Ollama, or an OpenAI-compatible server on localhost)."""
    if BACKEND == "ollama":
        return True
    return BACKEND == "openai" and urllib.parse.urlsplit(API_BASE).hostname in ("localhost", "127.0.0.1", "::1")


def cache_id():
    """Identifies the model in cache keys (Ollama keeps the bare model name its cache was built with)."""
    if BACKEND == "ollama":
        return MODEL
    if BACKEND == "openai":
        return f"openai:{urllib.parse.urlsplit(API_BASE).hostname}:{MODEL}"
    return f"{BACKEND}:{MODEL}"


def _api_key():
    own = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(BACKEND, "")
    return (os.environ.get("SPINNING_NEWS_API_KEY") or os.environ.get(own) or "").strip()


def problem():
    """'' when the model can be used, else what is missing."""
    if BACKEND == "ollama":
        try:
            tags = json.loads(urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5).read().decode("utf-8"))
        except Exception:
            return f"Ollama is not reachable at {OLLAMA_URL} (is it running?)"
        if not any(m.get("name") in (MODEL, MODEL + ":latest") for m in tags.get("models", [])):
            return f"local model {MODEL} is not installed (ollama pull {MODEL})"
        return ""
    if not MODEL:
        return f"set SPINNING_NEWS_MODEL (or --model) for the {BACKEND} backend"
    if not _api_key() and not is_local():
        own = "OPENAI_API_KEY" if BACKEND == "openai" else "ANTHROPIC_API_KEY"
        return f"no API key: set SPINNING_NEWS_API_KEY (or {own})"
    return ""


def available():
    return not problem()


def _clip(text, limit):
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip("\"'“”‘’")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def write_korean(text, context="", countries=(), timeout=180, names=()):
    """-> dict(title, brief, summary, detail, place, relation, country). countries: [(code, korean_name)];
    names: [(english, korean)] for people, places and organisations in the text (from Korean Wikipedia).
    detail (the full Korean translation) is "" when the model's one was unusable; the rest must be usable.
    Asks once more (a little less deterministic) when the first answer is unusable; raises LLMError after that."""
    try:
        return _ask(text, context, countries, names, 0.0, timeout, strict=True)
    except LLMError:
        return _ask(text, context, countries, names, 0.4, timeout, strict=False)


def _flaw(value):
    """What is wrong with a Korean text field, or ''."""
    if FOREIGN.search(value):
        return "foreign script"
    if MIXED.search(value):
        return "half-transliterated word"
    if ENGLISH_WORD.search(value):
        return "untranslated English word"
    return ""


def _ask(text, context, countries, names, temperature, timeout, strict):
    prompt = f"Text: {text}\n"
    if context:
        prompt += f"Topic: {context}\n"
    if countries:
        prompt += "Countries (ISO code = Korean name): " + ", ".join(f"{c} = {n}" if n else c for c, n in countries) + "\n"
    if names:
        prompt += "Korean names (English = Korean): " + ", ".join(f"{e} = {k}" for e, k in names) + "\n"
    try:
        d = {"ollama": _ollama, "openai": _openai, "anthropic": _anthropic}[BACKEND](prompt, temperature, timeout)
    except LLMError:
        raise
    except Exception as exc:
        raise LLMError(f"model call failed: {exc}")
    if not isinstance(d, dict):
        raise LLMError(f"model answer is not a JSON object: {str(d)[:80]!r}")
    out = {
        "title": _clip(d.get("title"), 60),
        "brief": _clip(d.get("brief"), 18),
        "summary": _clip(d.get("summary"), 140),
        "detail": _clip(d.get("detail"), 400),
        "place": _clip(d.get("place"), 30),
        "relation": _clip(d.get("relation"), 12),
        "country": str(d.get("country") or "").strip().upper()[:2],
    }
    # a usable answer is Korean and complete; anything else is dropped by the caller
    for key in ("title", "brief", "summary"):
        if not out[key] or not HANGUL.search(out[key]):
            raise LLMError(f"unusable {key}: {out[key]!r}")
    for key in ("title", "brief", "summary"):
        flaw = _flaw(out[key])
        if flaw:
            raise LLMError(f"{flaw} in {key}: {out[key]!r}")
    # a bad full translation, place or relation is asked for once more; after that it does not cost the
    # story: the panel then shows the summary only, the place falls back to the country, the arc has no label
    for key in ("detail", "place", "relation"):
        flaw = "not Korean" if key == "detail" and not HANGUL.search(out[key]) else _flaw(out[key])
        if flaw:
            if strict:
                raise LLMError(f"{flaw} in {key}: {out[key][:80]!r}")
            out[key] = ""
    if not re.fullmatch(r"[A-Z]{2}", out["country"]):
        out["country"] = ""
    return out


# --------------------------------------------------------------------------- backends
class _HTTPError(LLMError):
    def __init__(self, code, detail):
        super().__init__(f"HTTP {code}: {detail[:300]}")
        self.code = code


def _retry_delay(exc, detail, attempt):
    """Seconds to wait after HTTP 429: the Retry-After header, Gemini's "retryDelay", or a growing pause."""
    after = (exc.headers.get("Retry-After") or "").strip() if exc.headers else ""
    if after.isdigit():
        return min(int(after), 90)
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', detail)
    if m:
        return min(float(m.group(1)) + 1, 90)
    return 10 * 2 ** attempt


def _post(url, body, headers, timeout):
    global _last_call, _rate_limited
    if _rate_limited:
        raise LLMError("the API's rate limit was reached earlier in this run; the next run tries again")
    for attempt in range(4):
        # free tiers allow only a few requests a minute: keep the calls apart
        wait = MIN_INTERVAL - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(4000).decode("utf-8", "replace").strip()
            if exc.code == 429 and attempt < 3:
                time.sleep(_retry_delay(exc, detail, attempt))
                continue
            if exc.code == 429:
                # still limited (e.g. the daily quota is used up): stop asking for the rest of this run
                _rate_limited = True
            raise _HTTPError(exc.code, detail)


def _json_object(text):
    """The JSON object in a model's text answer (tolerates code fences, <think> blocks and chatter around it)."""
    text = re.sub(r"<think>.*?</think>", "", str(text or ""), flags=re.S).strip()
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise LLMError(f"no JSON object in the answer: {text[:80]!r}")
        try:
            return json.loads(text[start:end + 1])
        except ValueError as exc:
            raise LLMError(f"broken JSON in the answer: {exc}")


def _ollama(prompt, temperature, timeout):
    body = {"model": MODEL, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": temperature, "num_ctx": 2048},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}
    resp = _post(f"{OLLAMA_URL}/api/chat", body, {}, timeout)
    return json.loads(resp["message"]["content"])


def _openai(prompt, temperature, timeout):
    key = _api_key()
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    body = {"model": MODEL, "messages": [{"role": "system", "content": SYSTEM + JSON_HINT},
                                         {"role": "user", "content": prompt}]}
    if "openai" not in _plain:
        body["temperature"] = temperature
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "story", "strict": True, "schema": {**SCHEMA, "additionalProperties": False}}}
    try:
        resp = _post(f"{API_BASE}/chat/completions", body, headers, timeout)
    except _HTTPError as exc:
        # some providers or models reject a JSON schema or a temperature: ask again with the prompt alone
        if exc.code != 400 or "openai" in _plain:
            raise
        _plain.add("openai")
        return _openai(prompt, temperature, timeout)
    content = resp["choices"][0]["message"].get("content")
    if isinstance(content, list):  # some providers answer with a list of parts
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return _json_object(content)


def _anthropic(prompt, temperature, timeout):
    headers = {"x-api-key": _api_key(), "anthropic-version": ANTHROPIC_VERSION}
    # a forced tool call makes the model answer with arguments that follow the schema
    body = {"model": MODEL, "max_tokens": 1024, "system": SYSTEM + JSON_HINT,
            "messages": [{"role": "user", "content": prompt}],
            "tools": [{"name": "write_story", "description": "Korean text for the news item on the map.",
                       "input_schema": SCHEMA}],
            "tool_choice": {"type": "tool", "name": "write_story"}}
    if "anthropic" not in _plain:
        body["temperature"] = temperature
    try:
        resp = _post(ANTHROPIC_URL, body, headers, timeout)
    except _HTTPError as exc:
        if exc.code != 400 or "anthropic" in _plain or "temperature" not in str(exc):
            raise
        _plain.add("anthropic")
        return _anthropic(prompt, temperature, timeout)
    blocks = resp.get("content") or []
    for block in blocks:
        if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
            return block["input"]
    return _json_object("".join(b.get("text", "") for b in blocks if b.get("type") == "text"))


configure()
