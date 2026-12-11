import json
import re
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(JST).strftime("%Y-%m-%d")

# TOHOシネマズ ららぽーと船橋（劇場コード: 018）
THEATER_URL = "https://tohotheater.jp"

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        page.goto(THEATER_URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(5000)

        print("=== URL ===", page.url)
        print("=== TITLE ===", page.title())
        body_text = page.inner_text("body")
        print("=== BODY SAMPLE ===")
        # 最初の2000文字をログに表示して構造を確認する
        print(body_text[:2000])
        browser.close()

if __name__ == "__main__":
    main()
