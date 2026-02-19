import logging
from playwright.sync_api import sync_playwright

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE = "https://devpost.com"


def scrape_details(page, url):
    page.goto(url, wait_until="load", timeout=90000)

    # macOS needs extra hydration time
    page.wait_for_timeout(2500)

    btn = None

    # EXACT selector from your working code
    try:
        page.wait_for_selector(
            "div.register-primary-cta a.button.radius.expand.mb-3",
            timeout=8000
        )
        btn = page.query_selector(
            "div.register-primary-cta a.button.radius.expand.mb-3"
        )
    except:
        pass

    # fallback 1
    if not btn:
        try:
            btn = page.query_selector("a.button.radius.expand.mb-3")
        except:
            pass

    # fallback 2 (FIXED)
    if not btn:
        loc = page.locator("a:has-text('Join hackathon')")
        if loc.count() > 0:
            btn = loc.first

    link = btn.get_attribute("href") if btn else None

    if link and link.startswith("/"):
        link = BASE + link

    if link and "users/register" in link:
        link = None

    raw = page.inner_text("body").strip()

    return {
        "register_url": link,
        "full_raw": raw[:3000],
    }


def scrape_website(url, headless=False, max_scrolls=50, plateau_limit=5):
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)

        # KEEP WINDOWS UA FOR IDENTICAL DOM
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        )

        page = context.new_page()
        page.goto(url, wait_until="load", timeout=90000)
        page.wait_for_timeout(2500)

        prev_count = 0
        plateau = 0

        for i in range(max_scrolls):
            tiles = page.query_selector_all("a.flex-row.tile-anchor")
            curr_count = len(tiles)

            logger.info(f"Scroll {i+1}: {curr_count} tiles")

            if curr_count > prev_count:
                prev_count = curr_count
                plateau = 0
            else:
                plateau += 1
                if plateau >= plateau_limit and curr_count > 0:
                    break

            # KEEP mouse wheel (important)
            page.mouse.wheel(0, 1400)
            page.wait_for_timeout(1500)

        tiles = page.query_selector_all("a.flex-row.tile-anchor")

        cards = []
        for tile in tiles:
            try:
                text = tile.inner_text().strip()
                href = tile.get_attribute("href")
                if text and href:
                    if href.startswith("/"):
                        href = BASE + href
                    cards.append((href, text))
            except:
                continue

        detail_page = context.new_page()

        for i, (hack_url, card_text) in enumerate(cards, 1):
            logger.info(f"[{i}/{len(cards)}] {hack_url}")
            try:
                details = scrape_details(detail_page, hack_url)
            except Exception as e:
                logger.warning(f"Detail failed: {e}")
                details = {"register_url": None, "full_raw": card_text}

            results.append({
                "source": "Devpost",
                "url": hack_url,
                "raw_data": details["full_raw"],
                "register_url": details["register_url"],
                "card_text": card_text,
            })

        browser.close()

    return results