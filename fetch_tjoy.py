import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

# T・ジョイ公式（KINEZO）の劇場URL一覧
TJOY_THEATERS = [
    {"url": "https://tjoy.jp/t-joy_soga", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉"},
    {"url": "https://tjoy.jp/shinjuku_wald9", "id": "shinjuku", "name": "新宿バルト9", "area": "東京"},
    {"url": "https://tjoy.jp/t-joy_prince_shinagawa", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京"},
    {"url": "https://tjoy.jp/t-joy_seibu_oizumi", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京"},
    {"url": "https://tjoy.jp/yokohama_burg13", "id": "yokohama", "name": "横浜ブルク13", "area": "神奈川"},
    {"url": "https://tjoy.jp/t-joy_yokohama", "id": "totsuka", "name": "T・ジョイ横浜", "area": "神奈川"},
    {"url": "https://tjoy.jp/kounosu_cinema", "id": "saitama", "name": "こうのすシネマ", "area": "埼玉"},
    {"url": "https://tjoy.jp/t-joy_emiterrace_tokorozawa", "id": "emi", "name": "T・ジョイ エミテラス所沢", "area": "埼玉"},
]

def main():
    os.makedirs("data/tjoy", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        # まず1館目（蘇我）と2館目（新宿バルト9）で公式ページのテキスト構造を確認
        for th in TJOY_THEATERS[:2]:
            url = th["url"]
            print(f"=== Testing {th['name']} ({url}) ===", flush=True)
            page = context.new_page()
            try:
                # 公式はJSでスケジュールを描画するためstylesheetはブロックしない
                page.goto(url, wait_until="networkidle", timeout=60000)
                page.wait_for_timeout(3000)

                print(f"Page Title: {page.title()}", flush=True)
                lines = [l.strip() for l in page.inner_text("body").splitlines() if l.strip()]
                print(f"Total lines: {len(lines)}", flush=True)
                for idx, line in enumerate(lines[:120]):
                    print(f"  [{idx:03d}] {line}", flush=True)
            except Exception as e:
                print(f"Error: {e}", flush=True)
            finally:
                page.close()
            time.sleep(3)

        browser.close()

if __name__ == "__main__":
    main()
