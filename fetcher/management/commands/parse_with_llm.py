# fetcher/management/commands/parse_with_llm.py
import os
from pathlib import Path
try:
    # If OPENAI_API_KEY is not set in environment, try a few local fallbacks
    if not os.getenv("OPENAI_API_KEY"):
        # 1) user's home file: ~/.openai_api_key
        home_key = Path.home() / ".openai_api_key"
        if home_key.exists():
            with open(home_key, "r") as f:
                v = f.read().strip()
                if v:
                    os.environ["OPENAI_API_KEY"] = v
        # 2) project .env (if present)
        proj_env = Path(__file__).resolve().parent.parent.parent / ".env"
        if not os.getenv("OPENAI_API_KEY") and proj_env.exists():
            try:
                from dotenv import load_dotenv
                load_dotenv(proj_env)
            except Exception:
                # python-dotenv not available — ignore
                pass
except Exception:
    # Any errors here should not break the management command; fall back to env vars
    pass
import json
import time
import logging
import re
from collections import deque

from django.core.management.base import BaseCommand
from django.db import transaction

from fetcher.models import Event

# Choose provider: "openai" or "gemini"
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# ---------- Rate limiting ----------
CALL_TIMES = deque()
MAX_CALLS_PER_MINUTE = int(os.getenv("LLM_CALLS_PER_MIN", "8"))
WINDOW_SECONDS = 60


def throttle_llm_calls():
    """Ensure we don't exceed MAX_CALLS_PER_MINUTE."""
    now = time.time()

    # Drop old timestamps
    while CALL_TIMES and now - CALL_TIMES[0] > WINDOW_SECONDS:
        CALL_TIMES.popleft()

    if len(CALL_TIMES) >= MAX_CALLS_PER_MINUTE:
        wait = WINDOW_SECONDS - (now - CALL_TIMES[0])
        if wait > 0:
            logger.info(f"Rate limit reached, sleeping for {wait:.1f}s")
            time.sleep(wait)

    CALL_TIMES.append(time.time())


# ---------- OpenAI ----------
def call_openai_chat(system_prompt: str, user_prompt: str, model: str = "gpt-4o-mini", max_tokens: int = 2000):
    from openai import OpenAI
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set in environment")

    client = OpenAI(api_key=api_key)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=0.0,
    )

    return resp.choices[0].message.content


# ---------- Gemini (cached model) ----------
GEMINI_MODEL = None


def get_gemini_model():
    global GEMINI_MODEL
    if GEMINI_MODEL is not None:
        return GEMINI_MODEL

    import google.generativeai as genai

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY not set in environment")

    genai.configure(api_key=api_key)

    preferred_models = [
        "models/gemini-2.5-flash",
        "models/gemini-2.5-pro",
        "models/gemini-flash-latest",
        "models/gemini-pro-latest",
    ]
    available_models = [
        m.name
        for m in genai.list_models()
        if "generateContent" in m.supported_generation_methods
    ]
    model_name = next((m for m in preferred_models if m in available_models), available_models[0])
    GEMINI_MODEL = genai.GenerativeModel(model_name)
    return GEMINI_MODEL


def call_gemini_chat(system_prompt: str, user_prompt: str):
    import json as _json

    model = get_gemini_model()
    full_prompt = f"{system_prompt}\n\n{user_prompt}"
    response = model.generate_content(full_prompt)

    if hasattr(response, "text"):
        text = response.text or ""
    else:
        text = str(response)

    return text


# ---------- Prompts for BATCH MODE ----------
SYSTEM_PROMPT_BATCH = (
    "You are a precise extractor.\n"
    "You will receive multiple items of raw hackathon page text, each labeled ITEM 1, ITEM 2, etc.\n"
    "For EACH item, extract the following fields:\n"
    "  - title (string or empty)\n"
    "  - tagline (string or empty)\n"
    "  - participants (integer or null)\n"
    "  - deadline (string or null)\n"
    "  - location (string or null)\n"
    "  - prize (string or null)\n"
    "  - host (string or null)\n"
    "  - categories (array of strings)\n"
    "  - description (string or empty)\n\n"
    "Return a SINGLE JSON array, with one object per item, in the SAME order as the items are given.\n"
    "Example shape:\n"
    "[\n"
    "  {\"title\": \"...\", \"tagline\": \"...\", \"participants\": 100, \"deadline\": \"...\", "
    "\"location\": \"...\", \"prize\": \"...\", \"host\": \"...\", \"categories\": [\"...\"], "
    "\"description\": \"...\"},\n"
    "  {\"title\": \"...\", ...}\n"
    "]\n\n"
    "If any field is missing, use null or empty string appropriately.\n"
    "Return STRICTLY valid JSON with no comments, no extra text."
)

MAX_RAW_CHARS_PER_ITEM = int(os.getenv("LLM_MAX_RAW_CHARS", "3000"))
BATCH_SIZE = int(os.getenv("LLM_BATCH_SIZE", "10"))


def build_batch_prompt(raw_texts):
    """Build a user prompt for a batch of items."""
    lines = ["You will receive multiple items. Extract fields for each and return a JSON array.\n"]
    for idx, raw in enumerate(raw_texts, start=1):
        if not raw:
            raw = ""
        if len(raw) > MAX_RAW_CHARS_PER_ITEM:
            raw = raw[:MAX_RAW_CHARS_PER_ITEM] + "... (truncated)"
        lines.append(f"ITEM {idx}:\n```\n{raw}\n```\n")
    return "\n".join(lines)


# ---------- Batch LLM parser ----------
def parse_batch_with_llm(raw_text_list, retries=2, backoff=1.5):
    """
    raw_text_list: list[str] for a batch (e.g. 10 events).
    Returns: list[dict] with same length.
    """
    if not raw_text_list:
        return []

    user_prompt = build_batch_prompt(raw_text_list)

    for attempt in range(retries + 1):
        try:
            throttle_llm_calls()

            if LLM_PROVIDER == "openai":
                answer = call_openai_chat(SYSTEM_PROMPT_BATCH, user_prompt)
            else:
                answer = call_gemini_chat(SYSTEM_PROMPT_BATCH, user_prompt)

            # Try to load JSON directly; assume model followed instructions.
            try:
                parsed_list = json.loads(answer)
            except Exception:
                # Fallback: try to extract JSON array with a regex
                m = re.search(r'\[.*\]', answer, flags=re.S)
                if not m:
                    raise ValueError("No JSON array found in LLM output")
                parsed_list = json.loads(m.group(0))

            if not isinstance(parsed_list, list):
                raise ValueError("LLM output JSON is not a list")

            if len(parsed_list) != len(raw_text_list):
                raise ValueError(
                    f"LLM returned {len(parsed_list)} items for batch of {len(raw_text_list)}"
                )

            # Normalization per item
            normalized = []
            for item in parsed_list:
                if not isinstance(item, dict):
                    item = {}

                # categories -> list[str]
                cats = item.get("categories") or []
                if isinstance(cats, str):
                    cats = [c.strip() for c in cats.split(",") if c.strip()]
                elif isinstance(cats, list):
                    cats = [str(c).strip() for c in cats if str(c).strip()]
                else:
                    cats = []
                item["categories"] = cats

                # participants -> int or None
                p = item.get("participants")
                if isinstance(p, str):
                    digits = re.sub(r'[^\d]', '', p)
                    p = int(digits) if digits else None
                elif isinstance(p, (int, float)):
                    p = int(p)
                else:
                    p = None
                item["participants"] = p

                # ensure string-ish fields are strings or None/empty
                for key in ["title", "tagline", "deadline", "location", "prize", "host", "description"]:
                    v = item.get(key, "")
                    if v is None:
                        item[key] = None if key in ["deadline", "location", "prize", "host"] else ""
                    else:
                        item[key] = str(v)

                normalized.append(item)

            return normalized

        except Exception as e:
            logger.warning("LLM batch parse failed (attempt %s): %s", attempt + 1, e)
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
            else:
                raise

    raise RuntimeError("LLM batch parse exhausted retries")


# ---------- Django Management Command ----------
class Command(BaseCommand):
    help = 'Parse Event.raw_data using LLM in batches and populate structured fields.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=0, help='Number of rows to process (0 = all)')
        parser.add_argument('--dry-run', action='store_true', help='Do not save changes')
        parser.add_argument('--resume', action='store_true', help='Only process rows not yet parsed (name is empty)')

    def handle(self, *args, **options):
        limit = options['limit']
        dry_run = options['dry_run']
        resume = options['resume']

        qs = Event.objects.all().order_by('id')
        if resume:
            qs = qs.filter(name__isnull=True) | qs.filter(name__exact="")

        if limit and limit > 0:
            qs = qs[:limit]

        events = list(qs)
        total = len(events)

        if total == 0:
            self.stdout.write("No events to process.")
            return

        self.stdout.write(f"Processing {total} events in batches of {BATCH_SIZE}...")

        processed, failed = 0, 0

        for start in range(0, total, BATCH_SIZE):
            batch_events = events[start:start + BATCH_SIZE]
            raw_list = [(e.raw_data or "") for e in batch_events]

            try:
                # If we're doing a dry-run locally and no LLM API key is present,
                # avoid calling external LLMs and use a local heuristic parser instead.
                use_local_fallback = False
                if dry_run:
                    if LLM_PROVIDER == "openai" and not os.getenv("OPENAI_API_KEY"):
                        use_local_fallback = True
                    if LLM_PROVIDER != "openai" and not os.getenv("GOOGLE_API_KEY"):
                        use_local_fallback = True

                if use_local_fallback:
                    # Local fallback: use the project's cleaner to produce a compatible shape
                    from fetcher.utils.cleaner import parse_hackathon_text

                    parsed_list = []
                    for raw in raw_list:
                        parsed = parse_hackathon_text(raw or "")
                        # Normalize participants to int or None
                        p = parsed.get("participants")
                        if isinstance(p, str):
                            digits = re.sub(r'[^\d]', '', p)
                            p_val = int(digits) if digits else None
                        elif isinstance(p, (int, float)):
                            p_val = int(p)
                        else:
                            p_val = None

                        # Normalize categories to list[str]
                        cats = parsed.get("categories") or []
                        if isinstance(cats, str):
                            cats = [c.strip() for c in cats.split(",") if c.strip()]
                        elif isinstance(cats, list):
                            cats = [str(c).strip() for c in cats if str(c).strip()]
                        else:
                            cats = []

                        # Ensure shape matches LLM output expectations
                        parsed_list.append({
                            "title": parsed.get("title"),
                            "tagline": parsed.get("tagline"),
                            "participants": p_val,
                            "deadline": parsed.get("deadline"),
                            "location": parsed.get("location"),
                            "prize": parsed.get("prize"),
                            "host": parsed.get("host"),
                            "categories": cats,
                            "description": parsed.get("description") or "",
                        })
                else:
                    parsed_list = parse_batch_with_llm(raw_list)
            except Exception as exc:
                logger.exception("Batch parsing failed for ids=%s", [e.id for e in batch_events])
                failed += len(batch_events)
                continue

            if dry_run:
                for e, parsed in zip(batch_events, parsed_list):
                    self.stdout.write(f"DRY id={e.id} parsed={parsed}")
            else:
                try:
                    with transaction.atomic():
                        for e, parsed in zip(batch_events, parsed_list):
                            e.name = parsed.get("title") or e.name
                            e.tagline = parsed.get("tagline") or e.tagline
                            if parsed.get("participants") is not None:
                                e.participants = parsed.get("participants")
                            e.deadline = parsed.get("deadline") or e.deadline
                            e.location = parsed.get("location") or e.location
                            e.prize = parsed.get("prize") or e.prize
                            e.host = parsed.get("host") or e.host
                            cats = parsed.get("categories") or []
                            if cats:
                                e.categories = ", ".join(cats)
                            e.description = parsed.get("description") or e.description
                            e.save()
                except Exception:
                    logger.exception("Failed saving batch for ids=%s", [e.id for e in batch_events])
                    failed += len(batch_events)
                    continue

            processed += len(batch_events)
            self.stdout.write(f"Processed {processed}/{total}")

        self.stdout.write(self.style.SUCCESS(f'Done. Processed={processed} Failed={failed}'))













'''# fetcher/management/commands/parse_with_llm.py
import os
import json
import time
import logging
import re

from django.core.management.base import BaseCommand
from django.db import transaction

from fetcher.models import Event

# Choose provider: "openai" or "gemini"
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# ---------- Helpers ----------
def extract_json(text: str):
    """Find JSON object in text and return as dict, or raise ValueError."""
    if not isinstance(text, str):
        raise TypeError(f"extract_json expected string, got {type(text)}")

    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r'\{.*\}', text, flags=re.S)
    if not m:
        raise ValueError("No JSON object found")
    return json.loads(m.group(0))


# ---------- OpenAI ----------
def call_openai_chat(system_prompt: str, user_prompt: str, model: str = "gpt-4o-mini", max_tokens: int = 800):
    from openai import OpenAI
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set in environment")

    client = OpenAI(api_key=api_key)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=0.0,
    )

    return resp.choices[0].message.content


# ---------- Gemini ----------
def call_gemini_chat(system_prompt: str, user_prompt: str):
    import google.generativeai as genai
    import os, json, re

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY not set in environment")

    genai.configure(api_key=api_key)

    preferred_models = [
        "models/gemini-2.5-flash",
        "models/gemini-2.5-pro",
        "models/gemini-flash-latest",
        "models/gemini-pro-latest",
    ]
    available_models = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
    model_name = next((m for m in preferred_models if m in available_models), available_models[0])
    model = genai.GenerativeModel(model_name)

    full_prompt = f"{system_prompt}\n\n{user_prompt}"
    response = model.generate_content(full_prompt)

    # Safely extract text
    if hasattr(response, "text"):
        text = response.text or ""
    elif isinstance(response, dict):
        text = json.dumps(response)
    else:
        text = str(response)

    # Try parsing JSON
    match = re.search(r'\{.*\}', text, flags=re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            pass

    return {"error": "Failed to parse Gemini output", "raw_text": text[:500]}


# ---------- Prompts ----------
SYSTEM_PROMPT = (
    "You are a precise extractor. Receive the full visible text of a hackathon page, "
    "and output a JSON object only (no extra commentary) with the following fields:\n"
    "title (string or empty), tagline (string or empty), participants (integer or null),\n"
    "deadline (string or null), location (string or null), prize (string or null),\n"
    "host (string or null), categories (array of strings), description (string or empty).\n"
    "If a field is missing, use null or an empty string (participants should be null). "
    "Return strictly valid JSON. Keep categories as a JSON array."
)

USER_TEMPLATE = "Raw page text:\n```\n{raw}\n```\n\nReturn JSON now."


# ---------- Worker ----------
def parse_raw_with_llm(raw_text: str, retries=2, backoff=1.5):
    prompt = USER_TEMPLATE.format(raw=(raw_text[:5000] + "... (truncated)") if len(raw_text) > 5000 else raw_text)
    for attempt in range(retries + 1):
        try:
            # ✅ FIXED SECTION BELOW
            if LLM_PROVIDER == "openai":
                answer = call_openai_chat(SYSTEM_PROMPT, prompt)
                parsed = extract_json(answer)
            else:
                parsed = call_gemini_chat(SYSTEM_PROMPT, prompt)
            # ✅ END FIX

            cats = parsed.get("categories") or []
            if isinstance(cats, str):
                cats = [c.strip() for c in cats.split(",") if c.strip()]
            parsed["categories"] = cats

            p = parsed.get("participants")
            if isinstance(p, str):
                p = re.sub(r'[^\d]', '', p) or None
                p = int(p) if p else None
            if isinstance(p, (int, float)):
                parsed["participants"] = int(p)
            else:
                parsed["participants"] = None

            return parsed
        except Exception as e:
            logger.warning("LLM parse failed (attempt %s): %s", attempt + 1, e)
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
            else:
                raise
    raise RuntimeError("LLM parse exhausted retries")


# ---------- Django Management Command ----------
class Command(BaseCommand):
    help = 'Parse Event.raw_data using LLM and populate structured fields.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=0, help='Number of rows to process (0 = all)')
        parser.add_argument('--dry-run', action='store_true', help='Do not save changes')
        parser.add_argument('--resume', action='store_true', help='Only process rows not yet parsed (name is empty)')

    def handle(self, *args, **options):
        limit = options['limit']
        dry_run = options['dry_run']
        resume = options['resume']

        qs = Event.objects.all().order_by('id')
        if resume:
            qs = qs.filter(name__isnull=True) | qs.filter(name__exact="")
        if limit and limit > 0:
            qs = qs[:limit]

        total = qs.count()
        self.stdout.write(f"Processing {total} events...")
        processed, failed = 0, 0

        for e in qs:
            try:
                parsed = parse_raw_with_llm(e.raw_data or "")
            except Exception as exc:
                logger.exception("Parsing failed for id=%s", e.id)
                failed += 1
                continue

            if dry_run:
                self.stdout.write(f"DRY id={e.id} parsed={parsed}")
            else:
                try:
                    with transaction.atomic():
                        e.name = parsed.get("title") or e.name
                        e.tagline = parsed.get("tagline") or e.tagline
                        e.participants = parsed.get("participants") or e.participants
                        e.deadline = parsed.get("deadline") or e.deadline
                        e.location = parsed.get("location") or e.location
                        e.prize = parsed.get("prize") or e.prize
                        e.host = parsed.get("host") or e.host
                        if parsed.get("categories"):
                            e.categories = ", ".join(parsed.get("categories"))
                        e.description = parsed.get("description") or e.description
                        e.save()
                except Exception:
                    logger.exception("Failed saving for id=%s", e.id)
                    failed += 1
                    continue

            processed += 1
            if processed % 10 == 0:
                self.stdout.write(f"Processed {processed}/{total}")

        self.stdout.write(self.style.SUCCESS(f'Done. Processed={processed} Failed={failed}'))
'''