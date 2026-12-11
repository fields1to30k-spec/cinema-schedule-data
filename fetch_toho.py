from playwright.sync_api import sync_playwright

# ★ここにブラウザからコピーした「ららぽーと船橋 上映スケジュール」のURLを貼ってください★
SCHEDULE_URL = "https://hlo.tohotheater.jp/net/schedule/018/TNPI2000J01.do"

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        page.goto(SCHEDULE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        print("=== TITLE ===", page.title())
        body_text = page.inner_text("body")
        print("=== SCHEDULE TEXT SAMPLE ===")
        # 時間割が並んでいる部分をログに表示
        print(body_text[300:3500])
        browser.close()

if __name__ == "__main__":
    main()
