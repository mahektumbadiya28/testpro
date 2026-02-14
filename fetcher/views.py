import logging

from django.db import transaction
from django.views.decorators.csrf import csrf_exempt

from rest_framework import viewsets, status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.response import Response
from rest_framework.parsers import JSONParser

from .models import Event
from .serializers import EventSerializer
from .utils.scraper import scrape_website
from fetcher.management.commands.parse_with_llm import parse_batch_with_llm, BATCH_SIZE
import os
from fetcher.utils.mongo import upsert_events

logger = logging.getLogger(__name__)


class EventViewSet(viewsets.ModelViewSet):
    """
    Normal CRUD at:
      - GET /api/events/
      - POST /api/events/
      - GET /api/events/<id>/
      - etc.
    """
    queryset = Event.objects.all().order_by("-created_at")
    serializer_class = EventSerializer
    parser_classes = [JSONParser]


@csrf_exempt
@api_view(["POST"])
@authentication_classes([])   # disable DRF SessionAuthentication -> no CSRF
@permission_classes([])       # open endpoint
def scrape_events(request):
    """
    POST /api/events/scrape/

    Body JSON:
    {
        "url": "https://devpost.com/hackathons"
    }
    """
    url = request.data.get("url")
    if not url:
        return Response(
            {"error": "URL is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        # 1) SCRAPE
        scraped_data = scrape_website(url)
        if not isinstance(scraped_data, (list, tuple)):
            raise ValueError("scrape_website() must return a list of dicts")

        if not scraped_data:
            return Response(
                {"message": "Scraper returned no events", "data": []},
                status=status.HTTP_200_OK,
            )

        # 2) PREP RAW TEXTS FOR LLM (or local fallback if no API key)
        raw_texts = [(item.get("raw_data") or "") for item in scraped_data]

        # 3) RUN LLM IN BATCHES OR USE LOCAL FALLBACK PARSER
        parsed_all = []
        total = len(raw_texts)

        # If no LLM API key is present, use the local heuristic parser
        has_openai = bool(os.getenv("OPENAI_API_KEY"))
        has_google = bool(os.getenv("GOOGLE_API_KEY"))
        use_local_fallback = not (has_openai or has_google)

        if use_local_fallback:
            # Local fallback: use fetcher.utils.cleaner.parse_hackathon_text
            from fetcher.utils.cleaner import parse_hackathon_text

        for start in range(0, total, BATCH_SIZE):
            batch_raw = raw_texts[start:start + BATCH_SIZE]
            if use_local_fallback:
                parsed_batch = []
                for raw in batch_raw:
                    parsed = parse_hackathon_text(raw or "")

                    # Normalize participants -> int or None
                    p = parsed.get("participants")
                    if isinstance(p, str):
                        import re
                        digits = re.sub(r'[^\d]', '', p)
                        p_val = int(digits) if digits else None
                    elif isinstance(p, (int, float)):
                        p_val = int(p)
                    else:
                        p_val = None

                    # Normalize categories -> list[str]
                    cats = parsed.get("categories") or []
                    if isinstance(cats, str):
                        cats = [c.strip() for c in cats.split(",") if c.strip()]
                    elif isinstance(cats, list):
                        cats = [str(c).strip() for c in cats if str(c).strip()]
                    else:
                        cats = []

                    parsed_batch.append({
                        "title": parsed.get("title") or "",
                        "tagline": parsed.get("tagline") or "",
                        "participants": p_val,
                        "deadline": parsed.get("deadline") or None,
                        "location": parsed.get("location") or None,
                        "prize": parsed.get("prize") or None,
                        "host": parsed.get("host") or None,
                        "categories": cats,
                        "description": parsed.get("description") or "",
                    })
                parsed_all.extend(parsed_batch)
            else:
                parsed_batch = parse_batch_with_llm(batch_raw)
                parsed_all.extend(parsed_batch)

        if len(parsed_all) != len(scraped_data):
            raise ValueError(
                f"LLM returned {len(parsed_all)} items for {len(scraped_data)} scraped events"
            )

        # 4) MERGE SCRAPED + PARSED AND PREPARE Event OBJECTS
        #    - if same register_url exists => UPDATE that row
        #    - else => CREATE new row

        # Collect all register URLs from this scrape
        reg_urls = []
        for item in scraped_data:
            ru = item.get("register_url")
            if ru:
                reg_urls.append(ru)

        existing_by_reg = {}
        if reg_urls:
            existing = Event.objects.filter(register_url__in=reg_urls)
            existing_by_reg = {e.register_url: e for e in existing}

        events_to_create = []
        events_to_update = []

        for item, parsed in zip(scraped_data, parsed_all):
            title = parsed.get("title") or item.get("name") or ""
            tagline = parsed.get("tagline") or None
            participants = parsed.get("participants")  # already int/None
            deadline = parsed.get("deadline") or item.get("date")
            location = parsed.get("location") or item.get("location")
            prize = parsed.get("prize") or item.get("prize")
            host = parsed.get("host") or item.get("source") or None
            categories_list = parsed.get("categories") or []
            categories = ", ".join(categories_list) if categories_list else None
            description = parsed.get("description") or item.get("card_text") or None

            raw = item.get("raw_data") or ""
            register_url = item.get("register_url")

            if register_url and register_url in existing_by_reg:
                # UPDATE existing row
                e = existing_by_reg[register_url]
                e.name = title[:400]
                e.tagline = tagline[:500] if tagline else None
                e.participants = participants
                e.deadline = str(deadline) if deadline else None
                e.location = location[:200] if location else None
                e.prize = prize[:200] if prize else None
                e.host = host[:200] if host else None
                e.categories = categories
                e.description = description
                e.raw_data = raw
                e.register_url = register_url
                events_to_update.append(e)
            else:
                # CREATE new row
                e = Event(
                    name=title[:400],
                    tagline=tagline[:500] if tagline else None,
                    participants=participants,
                    deadline=str(deadline) if deadline else None,
                    location=location[:200] if location else None,
                    prize=prize[:200] if prize else None,
                    host=host[:200] if host else None,
                    categories=categories,
                    description=description,
                    raw_data=raw,
                    register_url=register_url,
                )
                events_to_create.append(e)

        # 5) SAVE TO DB (create new + update existing)
        with transaction.atomic():
            if events_to_create:
                Event.objects.bulk_create(events_to_create)
            if events_to_update:
                Event.objects.bulk_update(
                    events_to_update,
                    [
                        "name",
                        "tagline",
                        "participants",
                        "deadline",
                        "location",
                        "prize",
                        "host",
                        "categories",
                        "description",
                        "raw_data",
                        "register_url",
                    ],
                )

        # 6) RETURN PARSED EVENTS TO CLIENT
        #    (frontend now reloads from /api/events/, so this is mostly informational)
        combined = list(events_to_create) + list(events_to_update)
        serializer = EventSerializer(combined, many=True)

        # If MongoDB is configured (MONGODB_URI), also upsert the saved events there
        try:
            mongo_result = upsert_events(serializer.data)
        except Exception:
            mongo_result = False

        return Response(
            {
                "message": (
                    f"Scrape+parse done. "
                    f"Created={len(events_to_create)}, Updated={len(events_to_update)}"
                ),
                "data": serializer.data,
                "mongo_synced": bool(mongo_result),
            },
            status=status.HTTP_201_CREATED,
        )

    except Exception as e:
        logger.exception("Error in scrape_events pipeline")
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


'''import logging

from django.db import transaction
from django.views.decorators.csrf import csrf_exempt

from rest_framework import viewsets, status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.response import Response
from rest_framework.parsers import JSONParser

from .models import Event
from .serializers import EventSerializer
from .utils.scraper import scrape_website
from fetcher.management.commands.parse_with_llm import parse_batch_with_llm, BATCH_SIZE

logger = logging.getLogger(__name__)


class EventViewSet(viewsets.ModelViewSet):
    """
    Normal CRUD at:
      - GET /api/events/
      - POST /api/events/
      - GET /api/events/<id>/
      - etc.
    """
    queryset = Event.objects.all().order_by("-created_at")
    serializer_class = EventSerializer
    parser_classes = [JSONParser]


@csrf_exempt
@api_view(["POST"])
@authentication_classes([])   # 🔥 disable SessionAuthentication => no DRF CSRF
@permission_classes([])       # no auth required
def scrape_events(request):
    """
    POST /api/events/scrape/

    Body:
    {
        "url": "https://devpost.com/hackathons"
    }
    """
    url = request.data.get("url")
    if not url:
        return Response(
            {"error": "URL is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        # 1) SCRAPE
        scraped_data = scrape_website(url)
        if not isinstance(scraped_data, (list, tuple)):
            raise ValueError("scrape_website() must return a list of dicts")

        if not scraped_data:
            return Response(
                {"message": "Scraper returned no events", "data": []},
                status=status.HTTP_200_OK,
            )

        # 2) PREPARE RAW TEXTS FOR LLM
        raw_texts = [(item.get("raw_data") or "") for item in scraped_data]

        # 3) RUN LLM IN BATCHES
        parsed_all = []
        total = len(raw_texts)
        for start in range(0, total, BATCH_SIZE):
            batch_raw = raw_texts[start:start + BATCH_SIZE]
            parsed_batch = parse_batch_with_llm(batch_raw)
            parsed_all.extend(parsed_batch)

        if len(parsed_all) != len(scraped_data):
            raise ValueError(
                f"LLM returned {len(parsed_all)} items for {len(scraped_data)} scraped events"
            )

        # 4) MERGE SCRAPED + PARSED AND PREPARE Event OBJECTS
        events_to_create = []
        for item, parsed in zip(scraped_data, parsed_all):
            title = parsed.get("title") or item.get("name") or ""
            tagline = parsed.get("tagline") or None
            participants = parsed.get("participants")  # already int/None
            deadline = parsed.get("deadline") or item.get("date")
            location = parsed.get("location") or item.get("location")
            prize = parsed.get("prize") or item.get("prize")
            host = parsed.get("host") or item.get("source") or None
            categories_list = parsed.get("categories") or []
            categories = ", ".join(categories_list) if categories_list else None
            description = parsed.get("description") or item.get("card_text") or None

            raw = item.get("raw_data") or ""
            register_url = item.get("register_url")

            e = Event(
                name=title[:400],
                tagline=tagline[:500] if tagline else None,
                participants=participants,
                deadline=str(deadline) if deadline else None,
                location=location[:200] if location else None,
                prize=prize[:200] if prize else None,
                host=host[:200] if host else None,
                categories=categories,
                description=description,
                raw_data=raw,
                register_url=register_url,
            )
            events_to_create.append(e)

        # 5) SAVE TO DB
        with transaction.atomic():
            Event.objects.bulk_create(events_to_create)

        # 6) RETURN PARSED EVENTS TO CLIENT
        serializer = EventSerializer(events_to_create, many=True)
        return Response(
            {
                "message": f"Successfully scraped, parsed, and saved {len(events_to_create)} events",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    except Exception as e:
        logger.exception("Error in scrape_events pipeline")
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

'''

'''import logging

from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import JSONParser

from .models import Event
from .serializers import EventSerializer
from .utils.scraper import scrape_website
from fetcher.management.commands.parse_with_llm import parse_batch_with_llm, BATCH_SIZE

logger = logging.getLogger(__name__)

@method_decorator(csrf_exempt, name="dispatch")
class EventViewSet(viewsets.ModelViewSet):
    queryset = Event.objects.all().order_by("-created_at")
    serializer_class = EventSerializer
    parser_classes = [JSONParser]

    @action(detail=False, methods=["post"])
    def scrape(self, request):

        """
        POST /api/events/scrape/

        Body:
        {
            "url": "https://devpost.com/hackathons"
        }

        Steps:
          1. Scrape Devpost listing (your existing Playwright code).
          2. Send raw_data to LLM in batches (parse_batch_with_llm).
          3. Merge scraped + parsed fields.
          4. Save parsed events in DB.
          5. Return parsed events in response.
        """
        url = request.data.get("url")
        if not url:
            return Response(
                {"error": "URL is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # 1) SCRAPE
            scraped_data = scrape_website(url)
            if not isinstance(scraped_data, (list, tuple)):
                raise ValueError("scrape_website() must return a list of dicts")

            if not scraped_data:
                return Response(
                    {"message": "Scraper returned no events", "data": []},
                    status=status.HTTP_200_OK,
                )

            # 2) PREPARE RAW TEXTS FOR LLM
            raw_texts = [(item.get("raw_data") or "") for item in scraped_data]

            # 3) RUN LLM IN BATCHES (REUSING YOUR LOGIC)
            parsed_all = []
            total = len(raw_texts)
            for start in range(0, total, BATCH_SIZE):
                batch_raw = raw_texts[start:start + BATCH_SIZE]
                parsed_batch = parse_batch_with_llm(batch_raw)
                parsed_all.extend(parsed_batch)

            if len(parsed_all) != len(scraped_data):
                raise ValueError(
                    f"LLM returned {len(parsed_all)} items for {len(scraped_data)} scraped events"
                )

            # 4) MERGE SCRAPED + PARSED AND PREPARE Event OBJECTS
            events_to_create = []
            for item, parsed in zip(scraped_data, parsed_all):
                # parsed values (follow SAME field semantics as management command)
                title = parsed.get("title") or item.get("name") or ""
                tagline = parsed.get("tagline") or None
                participants = parsed.get("participants")  # already int/None
                deadline = parsed.get("deadline") or item.get("date")
                location = parsed.get("location") or item.get("location")
                prize = parsed.get("prize") or item.get("prize")
                host = parsed.get("host") or item.get("source") or None
                categories_list = parsed.get("categories") or []
                categories = ", ".join(categories_list) if categories_list else None
                description = parsed.get("description") or item.get("card_text") or None

                raw = item.get("raw_data") or ""
                register_url = item.get("register_url")
                # you also have item["url"] (hack_url) if you want a separate field

                e = Event(
                    name=title[:400],
                    tagline=tagline[:500] if tagline else None,
                    participants=participants,
                    deadline=str(deadline) if deadline else None,
                    location=location[:200] if location else None,
                    prize=prize[:200] if prize else None,
                    host=host[:200] if host else None,
                    categories=categories,
                    description=description,
                    raw_data=raw,
                    register_url=register_url,
                )
                events_to_create.append(e)

            # 5) SAVE TO DB
            with transaction.atomic():
                Event.objects.bulk_create(events_to_create)

            # 6) RETURN PARSED EVENTS TO CLIENT
            serializer = EventSerializer(events_to_create, many=True)
            return Response(
                {
                    "message": f"Successfully scraped, parsed, and saved {len(events_to_create)} events",
                    "data": serializer.data,
                },
                status=status.HTTP_201_CREATED,
            )

        except Exception as e:
            logger.exception("Error in scrape+parse pipeline")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
'''