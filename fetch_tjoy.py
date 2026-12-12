import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

# 関東圏のT・ジョイ / バルト9系列一覧（公式サイトの正確なURLスラッグ）
TJOY_THEATERS = [
    # 東京都
    {"slug": "shinjuku_wald9", "id": "shinjuku_wald9", "name": "新宿バルト9", "area": "東京"},
    {"slug": "tjoy-prince-shinagawa", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京"},
    {"slug": "t-joy_seibu_oizumi", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京"},
    # 神奈川県
    {"slug": "yokohama_burg13", "id": "yokohama_burg13", "name": "横浜ブルク13", "area": "神奈川"},
    {"slug": "t-joy_yokohama", "id": "yokohama", "name": "T・ジョイ横浜", "area": "神奈川"},
    # 千葉県
    {"slug": "t-joy_soga", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉"},
    # 埼玉県
    {"slug": "t-joy_emiterrace_tokorozawa", "id": "tokorozawa", "name": "T・ジョイ エミテラス所沢", "area": "埼玉"},
    {"slug": "kounosu-cinema", "id": "kounosu", "name": "こうのすシネマ", "area": "埼玉"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def parse_tjoy_schedule(body_text):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []
    current_title = None
    pending_screen = None

    for i, line in enumerate(lines):
        # ページ後半の「今からスグみる！」「イベントスケジュール」以降は別タブの重複データなので解析を終了
        if current_title and re.match(r"^\d{1,2}/\d{1,2}\s*[\(（][月火水木金土日][\)）]$", line):
            break

        # 1. 「（本編：151分）」の行を検出し、直前の作品名を取得
        dur_match = re.search(r"本編[：:]\s*(\d+)\s*分", line)
        if dur_match and i > 0:
            prev = lines[i - 1]
            # 英語原題やサブタイトル行（半角英数字・記号のみ）が挟まっている場合は1つ前を作品名とする
            if i > 1 and re.match(r"^[ -~]+$", prev) and not re.match(r"^[A-Z0-9\s\-]+$", prev):
                prev = lines[i - 2]
            current_title = prev
            pending_screen = None
            continue

        if not current_title:
            continue

        # 2. スクリーン名の行を検出（例: シアター１ / シアター1 / IMAX など）
        if re.match(r"^(シアター[0-9０-９]+|スクリーン[0-9０-９]+|IMAX.*|Dolby.*|SCREENX.*|T-LEX.*)", line):
            normalized_screen = line.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
            pending_screen = normalized_screen
            continue

        # 3. 上映時間枠の行を検出（例: 10:40 ～ 12:40）
        time_match = re.match(r"^(\d{1,2}:\d{2})\s*[~～〜-]\s*(\d{1,2}:\d{2})$", line)
        if time_match and pending_screen:
            s_min = time_to_minutes(time_match.group(1))
            e_min = time_to_minutes(time_match.group(2))
            if e_min < s_min:
                e_min += 24 * 60
            showtimes.append({
                "movieTitle": current_title,
                "screen": pending_screen,
                "startMinutes": s_min,
                "durationMinutes": e_min - s_min
            })

    return showtimes

def build_tjoy_url(slug):
    host = "tjoy" + "." + "jp"
    path = f"/{slug}"
    return "https://" + host + path

def main():
    os.makedirs("data/tjoy", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        for th in TJOY_THEATERS:
            url = build_tjoy_url(th["slug"])
            print(f"Fetching {th['name']} ({url})...")
            page = context.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font"]
                       or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                       else route.continue_())
            try:
                # 通信が落ち着くまで待機（T・ジョイのスケジュールはAjaxで後から読み込まれるため）
                page.goto(url, wait_until="networkidle", timeout=60000)
                try:
                    page.wait_for_selector("text=本編：", timeout=15000)
                except Exception:
                    page.wait_for_timeout(5000)

                # 劇場名要素（.js-theater-name や見出し）ではなくページ全体のテキストから取得
                body_text = page.evaluate("() => document.body.innerText")
                showtimes = parse_tjoy_schedule(body_text)
                print(f" -> Parsed {len(showtimes)} showtimes.")

                if not showtimes:
                    # 0件だった場合の原因調査用に先頭と中盤のテキストをログに出す
                    sample = [l.strip() for l in body_text.splitlines() if l.strip()][:30]
                    print(f" -> Debug sample lines: {sample}")

                if showtimes:
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "showtimes": showtimes
                    }
                    filepath = f"data/tjoy/{th['id']}.json"
                    with open(filepath, "w", encoding="utf-8") as f:
                        json.dump(output, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f" -> Error for {th['name']}: {e}")
            finally:
                page.close()

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
