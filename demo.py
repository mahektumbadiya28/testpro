import logging
from playwright.sync_api import sync_playwright

# =========================
# LOGGING CONFIG
# =========================
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ============================================================
# CHANGEABLE SETTINGS (SAFE TO MODIFY)
# ============================================================

HEADLESS = True           # True = no browser UI | False = visible browser
MAX_SCROLLS = 6           # How many times to scroll the listing page
SCROLL_WAIT_MS = 3000     # Wait time after each scroll (Devpost is slow)
DETAIL_WAIT_MS = 1500     # Wait after opening each hackathon page

DEVPOST_BASE = "https://devpost.com"

# ============================================================
# DO NOT CHANGE BELOW UNLESS YOU KNOW WHY
# ============================================================


def scrape_details(page, url):
    """
    Visit a single hackathon page and extract:
      - register_url (join hackathon link)
      - full_raw (page body text)
    """

    page.goto(url, wait_until="load", timeout=80000)
    page.wait_for_timeout(DETAIL_WAIT_MS)

    btn = None

    # Most specific CTA button
    try:
        btn = page.query_selector(
            "div.register-primary-cta a.button.radius.expand.mb-3"
        )
    except Exception:
        btn = None

    # Fallback: any CTA button
    if not btn:
        try:
            btn = page.query_selector("a.button.radius.expand.mb-3")
        except Exception:
            btn = None

    # Fallback: text-based match
    if not btn:
        try:
            btn = page.locator("a:has-text('Join hackathon')").first
        except Exception:
            btn = None

    link = btn.get_attribute("href") if btn else None

    # Normalize relative URLs
    if link and link.startswith("/"):
        link = DEVPOST_BASE + link

    # Ignore Devpost account signup links
    if link and "users/register" in link:
        link = None

    raw = page.inner_text("body").strip()

    return {
        "register_url": link,
        "full_raw": raw[:3000],  # keep it LLM-friendly
    }


def scrape_website(base_url):
    """
    Scrapes Devpost listing pages by clicking "Show more":
      1. Repeatedly clicks "Show more" until all items are loaded.
      2. Collects all unique hackathon URLs.
      3. Visits each unique page for details.
    """

    results = []
    seen_urls = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)

        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            )
        )

        list_page = context.new_page()
        detail_page = context.new_page()

        # Step 1: Navigate to listing
        logger.info(f"Opening listing page: {base_url}")
        try:
            list_page.goto(base_url, wait_until="load", timeout=90000)
            list_page.wait_for_timeout(3000)
        except Exception as e:
            logger.error(f"Failed to load listing page: {e}")
            browser.close()
            return []

        logger.info("Loading all items by clicking 'Show more'...")
        
        while True:
            # Check current count
            tiles = list_page.query_selector_all("a.flex-row.tile-anchor")
            curr_count = len(tiles)
            logger.info(f"Currently loaded: {curr_count} items")

            # Try to find and click "Show more"
            # Devpost uses an <a> tag with "Show more (N)" text
            show_more = list_page.locator("a:has-text('Show more')").first
            
            if show_more.is_visible():
                try:
                    logger.info("Clicking 'Show more'...")
                    show_more.scroll_into_view_if_needed()
                    show_more.click()
                    # Wait for count to increase
                    list_page.wait_for_timeout(3000)
                except Exception as e:
                    logger.warning(f"Click failed or timed out: {e}")
                    break
            else:
                logger.info("No 'Show more' button visible. All items loaded.")
                break

        # Step 2: Collect all UNIQUE hackathon links
        to_scrape = []
        final_tiles = list_page.query_selector_all("a.flex-row.tile-anchor")
        
        for tile in final_tiles:
            try:
                href = tile.get_attribute("href")
                if not href:
                    continue
                if href.startswith("/"):
                    href = DEVPOST_BASE + href
                
                if href not in seen_urls:
                    seen_urls.add(href)
                    card_text = tile.inner_text().strip()
                    to_scrape.append((href, card_text))
            except Exception:
                continue

        logger.info(f"Found {len(to_scrape)} unique hackathons. Starting detail extraction...")

        # Step 3: Visit each unique hackathon page
        for idx, (hack_url, card_text) in enumerate(to_scrape, start=1):
            logger.info(
                f"[{idx}/{len(to_scrape)}] Scraping details: {hack_url}"
            )

            try:
                details = scrape_details(detail_page, hack_url)
            except Exception as e:
                logger.warning(
                    f"Failed to scrape {hack_url}: {e}"
                )
                details = {
                    "register_url": None,
                    "full_raw": card_text,
                }

            results.append({
                "name": "",                 # fill via LLM later
                "date": None,
                "location": None,
                "prize": None,
                "source": "Devpost",
                "url": hack_url,
                "raw_data": details["full_raw"],
                "register_url": details["register_url"],
                "card_text": card_text,
            })

        browser.close()

    logger.info(f"TOTAL hackathons scraped: {len(results)}")
    return results


if __name__ == "__main__":
    import json
    
    # Target URL with filters for better data
    TARGET_URL = f"{DEVPOST_BASE}/hackathons?status[]=open&status[]=upcoming"
    
    print(f"\n🚀 Starting ROBUST FULL Scraper for {TARGET_URL}...\n")
    
    scraped_data = scrape_website(TARGET_URL)
    
    # Save results to a file for review
    with open("results.json", "w") as f:
        json.dump(scraped_data, f, indent=4)
    
    print(f"\n✅ Done! Scraped {len(scraped_data)} hackathons.")
    print(f"📄 Results saved to 'results.json'\n")
    
    # Print a summary of the first 5
    if scraped_data:
        print("Preview of the first 5:")
        for hack in scraped_data[:5]:
            # Use the first line as the name
            name = hack['card_text'].splitlines()[0] if hack['card_text'] else "Unknown"
            print(f"- {name[:50]}... ({hack['url']})")
