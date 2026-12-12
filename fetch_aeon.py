import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

# 関東圏の主要イオンシネマ一覧（公式サイトの正確なURLスラッグに修正済み）
AEON_THEATERS = [
    # 千葉県
    {"slug": "makuhari", "id": "makuhari", "name": "イオンシネマ 幕張新都心", "area": "千葉"},
    {"slug": "ichikawa", "id": "ichikawa", "name": "イオンシネマ 市川妙典", "area": "千葉"},
    {"slug": "tsudanuma", "id": "tsudanuma", "name": "イオンシネマ 津田沼South", "area": "千葉"},
    {"slug": "chiba", "id": "chiba", "name": "イオンシネマ 千葉ニュータウン", "area": "千葉"},
    {"slug": "choshi", "id": "choshi", "name": "イオンシネマ 銚子", "area": "千葉"},
    # 東京都
    {"slug": "itabashi", "id": "itabashi", "name": "イオンシネマ 板橋", "area": "東京"},
    {"slug": "chofu", "id": "chofu", "name": "イオンシネマ シアタス調布", "area": "東京"},
    {"slug": "tama", "id": "tama", "name": "イオンシネマ 多摩センター", "area": "東京"},
    {"slug": "musashino", "id": "musashino", "name": "イオンシネマ むさし村山", "area": "東京"},
    {"slug": "hinode", "id": "hinode", "name": "イオンシネマ 日の出", "area": "東京"},
    # 神奈川・埼玉
    {"slug": "minatomirai", "id": "minatomirai", "name": "イオンシネマ みなとみらい", "area": "神奈川"},
    {"slug": "kohoku", "id": "kohoku", "name": "イオンシネマ 港北ニュータウン", "area": "神奈川"},
    {"slug": "shinyurigaoka", "id": "shinyurigaoka", "name": "イオンシネマ 新百合ヶ丘", "area": "神奈川"},
    {"slug": "koshigaya", "id": "koshigaya", "name": "イオンシネマ 越谷レイクタウン", "area": "埼玉"},
    {"slug": "urawa", "id": "urawa", "name": "イオンシネマ 浦和美園", "area": "埼玉"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def parse_aeon_schedule(body_text):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []
    current_title = None
    pending_start = None
    pending_duration = None

    for i, line in enumerate(lines):
        # 1. 「上映時間：140分」の行を検出し、1つ前の行を作品名として取得
        dur_match = re.match(r"^上映時間[：:]\s*(\d+)\s*分$", line)
        if dur_match and i > 0:
            prev = lines[i - 1]
            # レーティング表記（R15+等）が挟まっている場合はさらに1つ前を作品名にする
            if re.match(r"^(R15\+|R18\+|PG12|G)$", prev) and i > 1:
                prev = lines[i - 2]
            current_title = prev
            pending_start = None
            continue

        if not current_title:
            continue

        # 2. 開始時刻の行（例: 08:20）と、次の行の終了時刻（例: ~10:40）の2行セットを検出
        start_match = re.match(r"^(\d{1,2}:\d{2})$", line)
        if start_match and i + 1 < len(lines):
            end_match = re.match(r"^[~～〜-]\s*(\d{1,2}:\d{2})$", lines[i + 1])
            if end_match:
                s_min = time_to_minutes(start_match.group(1))
                e_min = time_to_minutes(end_match.group(1))
                if e_min < s_min:
                    e_min += 24 * 60
                pending_start = s_min
                pending_duration = e_min - s_min
                continue

        # 3. スクリーン名の行（例: スクリーン10 / IMAXレーザー / ULTIRA など）
        if pending_start is not None and re.match(r"^(スクリーン\d+|IMAX.*|ULTIRA.*|4DX.*|GRAN\s*THEATER.*|Dolby.*)", line):
            showtimes.append({
                "movieTitle": current_title,
                "screen": line,
                "startMinutes": pending_start,
                "durationMinutes": pending_duration
            })
            pending_start = None

    return showtimes

def build_aeon_url(slug):
    host = "theater" + "." + "aeoncinema" + "." + "com"
    path = f"/theaters/{slug}/"
    return "https://" + host + path

def main():
    os.makedirs("data/aeon", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        for th in AEON_THEATERS:
            url = build_aeon_url(th["slug"])
            print(f"Fetching {th['name']} ({url})...")
            page = context.new_page()
            # 画像・動画・フォント・広告のみブロック（JSとCSSは許可してスケジュールを描画させる）
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font"]
                       or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                       else route.continue_())
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(5000)

                body_text = page.inner_text("body")
                showtimes = parse_aeon_schedule(body_text)
                print(f" -> Parsed {len(showtimes)} showtimes.")

                if showtimes:
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "showtimes": showtimes
                    }
                    filepath = f"data/aeon/{th['id']}.json"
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
