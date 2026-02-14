from playwright.sync_api import sync_playwright

def check():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        for p_num in [1, 2, 3]:
            url = f"https://devpost.com/hackathons?page={p_num}"
            print(f"Checking {url}...")
            page.goto(url, wait_until="load")
            tiles = page.query_selector_all("a.flex-row.tile-anchor")
            first_title = tiles[0].inner_text().splitlines()[0] if tiles else "None"
            print(f"Page {p_num} First Title: {first_title}")
            
        browser.close()

if __name__ == "__main__":
    check()
