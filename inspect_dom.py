from playwright.sync_api import sync_playwright

def inspect():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto("https://devpost.com/hackathons?status[]=open&status[]=upcoming", wait_until="load")
        page.wait_for_timeout(3000)
        
        # Check if there is a specific scrollable element
        has_load_more = page.query_selector("text='Load more'") or page.query_selector("text='Show more'")
        print(f"Load more button: {bool(has_load_more)}")
        
        # Check scroll height
        height = page.evaluate("document.body.scrollHeight")
        print(f"Initial scroll height: {height}")
        
        # Scroll and check height again
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(3000)
        new_height = page.evaluate("document.body.scrollHeight")
        print(f"New scroll height: {new_height}")
        
        browser.close()

if __name__ == "__main__":
    inspect()
