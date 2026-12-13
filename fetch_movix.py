import os
from playwright.sync_api import sync_playwright

def build_movix_url(slug):
    base = "https://smt-cinema.com"
    folder = "/site/"
    return base + folder + slug + "/"

def main():
    os.makedirs("data/movix", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        url = build_movix_url("kashiwanoha")
        print(f"Fetching MOVIX柏の葉 ({url})...")
        page = context.new_page()
        page.route("**/*", lambda route: route.abort()
                   if route.request.resource_type in ["image", "media", "font"]
                   or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                   else route.continue_())
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4500)
            print("Final URL:", page.url)
            body_text = page.inner_text("body")
            print("--- Body sample start ---")
            print(body_text[500:2500])
            print("--- Body sample end ---")
        except Exception as e:
            print(f"Error: {e}")
        finally:
            page.close()

        browser.close()

if __name__ == "__main__":
    main()
