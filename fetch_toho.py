from playwright.sync_api import sync_playwright

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        page.goto("https://tohotheater.jp", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        # 「劇場を探す」をクリック
        page.get_by_text("劇場を探す").first.click()
        page.wait_for_timeout(2000)

        # 「ららぽーと船橋」を探してクリック
        funabashi = page.get_by_text("ららぽーと船橋").first
        funabashi.scroll_into_view_if_needed()
        funabashi.click()
        page.wait_for_timeout(5000)

        print("=== CURRENT URL ===", page.url)
        print("=== TITLE ===", page.title())
        body_text = page.inner_text("body")
        print("=== SCHEDULE TEXT SAMPLE ===")
        # 時間割が載っている中盤〜後半の文字をログに出す
        print(body_text[500:3500])
        browser.close()

if __name__ == "__main__":
    main()
