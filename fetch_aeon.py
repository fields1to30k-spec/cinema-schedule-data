import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")
DATE_PARAM = NOW_JST.strftime("%Y%m%d")

# 関東圏の主要イオンシネマ一覧（スラッグ・保存ID・名称・エリア）
AEON_THEATERS = [
    # 千葉県
    {"slug": "makuhari", "id": "aeon_makuhari", "name": "イオンシネマ 幕張新都心", "area": "千葉"},
    {"slug": "ichikawa", "id": "aeon_ichikawa", "name": "イオンシネマ 市川妙典", "area": "千葉"},
    {"slug": "chiba", "id": "aeon_chiba", "name": "イオンシネマ 千葉ニュータウン", "area": "千葉"},
    {"slug": "choshi", "id": "aeon_choshi", "name": "イオンシネマ 銚子", "area": "千葉"},
    # 東京都
    {"slug": "itabashi", "id": "aeon_itabashi", "name": "イオンシネマ 板橋", "area": "東京"},
    {"slug": "chofu", "id": "aeon_chofu", "name": "イオンシネマ シアタス調布", "area": "東京"},
    {"slug": "tama", "id": "aeon_tama", "name": "イオンシネマ 多摩センター", "area": "東京"},
    {"slug": "musashimurayama", "id": "aeon_musashimurayama", "name": "イオンシネマ むさし村山", "area": "東京"},
    # 神奈川・埼玉
    {"slug": "minatomirai", "id": "aeon_minatomirai", "name": "イオンシネマ みなとみらい", "area": "神奈川"},
    {"slug": "kohoku", "id": "aeon_kohoku", "name": "イオンシネマ 港北ニュータウン", "area": "神奈川"},
    {"slug": "shinyurigaoka", "id": "aeon_shinyurigaoka", "name": "イオンシネマ 新百合ヶ丘", "area": "神奈川"},
    {"slug": "koshigaya", "id": "aeon_koshigaya", "name": "イオンシネマ 越谷レイクタウン", "area": "埼玉"},
    {"slug": "urawamisono", "id": "aeon_urawamisono", "name": "イオンシネマ 浦和美園", "area": "埼玉"},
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
        # イオンシネマは作品名の直後に「上映時間：135分」の行が来る
        dur_match = re.match(r"^上映時間[：:]\s*(\d+)分$", line)
        if dur_match and i > 0:
            # 1つ前の行（R15+やPG12などのレーティング行なら2つ前）を作品名として取得
            prev = lines[i - 1]
            if re.match(r"^(R15\+|R18\+|PG12)$", prev) and i > 1:
                prev = lines[i - 2]
            current_title = prev
            pending_start = None
            continue

        if not current_title:
            continue

        # 時間枠（例: 08:15~09:50 または 08:15～09:50）
        time_match = re.match(r"^(\d{1,2}:\d{2})\s*[~～〜-]\s*(\d{1,2}:\d{2})$", line)
        if time_match:
            s_min = time_to_minutes(time_match.group(1))
            e_min = time_to_minutes(time_match.group(2))
            if e_min < s_min:
                e_min += 24 * 60
            pending_start = s_min
            pending_duration = e_min - s_min
            continue

        # スクリーン名（例: スクリーン7）
        screen_match = re.match(r"^(スクリーン\d+|ULTIRA|IMAX|4DX|GRAN THEATER.*)", line)
        if screen_match and pending_start is not None:
            showtimes.append({
                "movieTitle": current_title,
                "screen": screen_match.group(1),
                "startMinutes": pending_start,
                "durationMinutes": pending_duration
            })
            pending_start = None

    return showtimes

def build_aeon_url(slug):
    host = "theater" + "." + "aeoncinema" + "." + "com"
    path = f"/theaters/{slug}/?date={DATE_PARAM}"
    return "https://" + host + path

def main():
    os.makedirs("data", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()

        for th in AEON_THEATERS:
            url = build_aeon_url(th["slug"])
            print(f"Fetching {th['name']}...")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4000)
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
                    filepath = f"data/{th['id']}.json"
                    with open(filepath, "w", encoding="utf-8") as f:
                        json.dump(output, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f" -> Error for {th['name']}: {e}")

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
