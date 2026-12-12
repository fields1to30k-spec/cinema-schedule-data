import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

# まずは幕張新都心1館だけで実際のテキスト構造を確認する
AEON_THEATERS = [
    {"slug": "makuhari", "id": "makuhari", "name": "イオンシネマ 幕張新都心", "area": "千葉"},
]

def build_aeon_url(slug):
    host = "theater" + "." + "aeoncinema" + "." + "com"
    path = f"/theaters/{slug}/"
    return "https://" + host + path

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        # イオンシネマはJSでスケジュールを描画するため、CSSやスクリプトは一切ブロックしない
        url = build_aeon_url("makuhari")
        print("Accessing:", url)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        # スケジュール描画完了までしっかり待機
        page.wait_for_timeout(8000)

        body_text = page.inner_text("body")
        print("=== BODY LENGTH ===", len(body_text))
        print("=== AEON TEXT SAMPLE ===")
        # 時間割が載っている中盤のテキストを3000文字表示
        print(body_text[200:3200])
        browser.close()

if __name__ == "__main__":
    main()
