# AI Fetcher — Web Data Fetcher (Hackathon Scraper)

Lightweight Django + Playwright project that scrapes event/hackathon listings from arbitrary websites (e.g. Devpost), parses structured fields, stores results in SQLite, and exposes a simple REST API + minimal frontend.

## Key features
- Load JavaScript-heavy pages via Playwright (Chromium)
- Scroll / click "load more" to collect dynamically loaded items
- Auto-detect repeating "card" elements and extract text, title, date, location, register link
- Store parsed events in SQLite using Django ORM
- REST API to trigger scraping and read stored events
- Minimal UI: `templates/scraper.html`

## Repo layout
- `manage.py` — Django CLI
- `ai_fetcher/` — Django project settings, urls, wsgi/asgi
- `fetcher/` — Django app
  - `models.py`, `serializers.py`, `views.py`, `urls.py`
  - `utils/scraper.py` — Playwright-based scraping logic
  - `management/commands/parse_with_llm.py` — optional AI parsing command
- `templates/scraper.html` — simple frontend
- `db.sqlite3` — local DB (development)
- `test_pw.py`, `devpost.html` — helpers / debug files

## Requirements
- Python 3.9+ (project used `aiweb` conda env)
- pip
- Playwright + browsers
- Recommended packages:
  - django
  - djangorestframework
  - django-cors-headers
  - playwright
  - python-dateutil

## Quick setup (Windows)
1. Create & activate venv (or use conda):
   - venv: `python -m venv venv`  
     `venv\Scripts\activate`
   - or conda: `conda activate aiweb`

2. Install packages:
```bash
pip install django djangorestframework django-cors-headers playwright python-dateutil
```

3. Install Playwright browsers:
```bash
python -m playwright install chromium
```

4. Migrate DB:
```bash
python manage.py makemigrations
python manage.py migrate
```

5. (Optional) If you see DisallowedHost errors, add host to `ALLOWED_HOSTS` in `ai_fetcher/settings.py`:
```py
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'kubernetes.docker.internal', '*']  # dev only
```

6. Run server:
```bash
python manage.py runserver
```

## API endpoints
- GET `/api/events/` — list all saved events
- POST `/api/events/scrape/` — trigger scraping for a URL

POST body (JSON):
```json
{ "url": "https://devfolio.co/hackathons" }
```

Response: JSON with `message` and `data`. Use `Content-Type: application/json`. If using the browser-based UI, open the page that renders `templates/scraper.html` (add a simple view/URL to serve it if needed).

## Frontend
`templates/scraper.html` contains a tiny UI that:
- POSTs to `/api/events/scrape/`
- Shows stored results from `/api/events/`

To render it from Django, add a simple view or a `TemplateView` in `fetcher/urls.py`.

## Common troubleshooting
- 405 Method Not Allowed: you requested GET — `/api/events/scrape/` accepts POST only.
- 400 Bad request syntax ('{'): missing `Content-Type: application/json` header. Ensure headers set.
- DisallowedHost: add the hostname to `ALLOWED_HOSTS`.
- Playwright returns empty results: increase wait times, ensure `extract_*` helper functions exist in `fetcher/utils/scraper.py`, inspect `page.content()` for debugging selectors.
- If scraper raises `name 'extract_date' is not defined` — ensure the helper functions (`extract_date`, `extract_location`) are defined and imported in `scraper.py`.

## Development notes / next steps
- Add a `requirements.txt` for reproducible installs.
- Harden `ALLOWED_HOSTS` and CORS for production.
- Add rate-limiting / queueing for long-running scrapes.
- Add tests for `scraper.py` (unit + integration with Playwright).
- (Optional) Integrate LLM-based normalizer for freeform fields (the project includes a management command scaffold).

## Useful commands
- Run migrations: `python manage.py migrate`
- Flush DB (dev): `python manage.py flush`
- Run server: `python manage.py runserver`
- Install Playwright browsers: `python -m playwright install`

License: project currently unlicensed — add an appropriate LICENSE file.
