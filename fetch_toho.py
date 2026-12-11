import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

MONTH_DAY = f"{NOW_JST.month}/{NOW_JST.day}"
WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]
WEEKDAY_STR = f"({WEEKDAYS[NOW_JST.weekday()]})"
TODAY_HEADER = f"{NOW_JST.month}月{NOW_JST.day}日"

# 関東圏の主要TOHOシネマズ一覧
THEATERS = [
    {"code": "018", "id": "funabashi", "name": "TOHOシネマズ ららぽーと船橋", "area": "千葉"},
    {"code": "003", "id": "ichikawa", "name": "TOHOシネマズ 市川コルトンプラザ", "area": "千葉"},
    {"code": "028", "id": "yachiyo", "name": "TOHOシネマズ 八千代緑が丘", "area": "千葉"},
    {"code": "035", "id": "nagareyama", "name": "TOHOシネマズ 流山おおたかの森", "area": "千葉"},
    {"code": "077", "id": "kashiwa", "name": "TOHOシネマズ 柏", "area": "千葉"},
    {"code": "081", "id": "hibiya", "name": "TOHOシネマズ 日比谷", "area": "東京"},
    {"code": "041", "id": "chanter", "name": "TOHOシネマズ シャンテ", "area": "東京"},
    {"code": "076", "id": "shinjuku", "name": "TOHOシネマズ 新宿", "area": "東京"},
    {"code": "084", "id": "ikebukuro", "name": "TOHOシネマズ 池袋", "area": "東京"},
    {"code": "073", "id": "nihonbashi", "name": "TOHOシネマズ 日本橋", "area": "東京"},
    {"code": "080", "id": "ueno", "name": "TOHOシネマズ 上野", "area": "東京"},
    {"code": "090", "id": "oimachi", "name": "TOHOシネマズ 大井町", "area": "東京"},
    {"code": "040", "id": "nishiarai", "name": "TOHOシネマズ 西新井", "area": "東京"},
    {"code": "036", "id": "yokohama", "name": "TOHOシネマズ ららぽーと横浜", "area": "神奈川"},
    {"code": "007", "id": "ebina", "name": "TOHOシネマズ 海老名", "area": "神奈川"},
    {"code": "066", "id": "kamiooka", "name": "TOHOシネマズ 上大岡", "area": "神奈川"},
    {"code": "075", "id": "fujimi", "name": "TOHOシネマズ ららぽーと富士見", "area": "埼玉"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def parse_visible_schedule(body_text):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []
    current_title = None
    pending_start = None
    pending_duration = None
    started_today = False

    for line in lines:
        if TODAY_HEADER in line and "日(" in line:
            started_today = True
            continue

        if not started_today:
            continue

        if re.match(r"^\d{1,2}月\d{1,2}日\([月火水木金土日]\)$", line) and TODAY_HEADER not in line:
            break

        title_match = re.match(r"^(.+?)\s*\[上映時間:\s*(\d+)分\]", line)
        if title_match:
            raw_title = title_match.group(1).strip()
            current_title = re.sub(r"\s+[A-Z0-9\s:.'\-!?/]{4,}$", "", raw_title).strip() or raw_title
            pending_start = None
            continue

        if not current_title:
            continue

        time_match = re.match(r"^(\d{1,2}:\d{2})\s*[～〜-]\s*(\d{1,2}:\d{2})$", line)
        if time_match:
            s_min = time_to_minutes(time_match.group(1))
            e_min = time_to_minutes(time_match.group(2))
            if e_min < s_min:
                e_min += 24 * 60
            pending_start = s_min
            pending_duration = e_min - s_min
            continue

        screen_match = re.match(r"^(スクリーン[０-９0-9]+|TCX|IMAX|MX4D|Dolby.*)", line)
        if screen_match and pending_start is not None:
            screen_name = screen_match.group(1)
            showtimes.append({
                "movieTitle": current_title,
                "screen": screen_name,
                "startMinutes": pending_start,
                "durationMinutes": pending_duration
            })
            pending_start = None

    return showtimes

def build_theater_url(code):
    p1 = "hlo" + "." + "tohotheater" + "." + "jp"
    p2 = f"/net/schedule/{code}/TNPI2000J01.do"
    return "https://" + p1 + p2

def main():
    os.makedirs("data", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()

        for th in THEATERS:
            url = build_theater_url(th["code"])
            print(f"Fetching {th['name']} ({th['code']})...")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

                page.evaluate("""([md, wd]) => {
                    const all = Array.from(document.querySelectorAll('*'));
                    const target = all.reverse().find(el => {
                        const t = (el.innerText || '').trim();
                        return t.includes(md) && t.includes(wd) && t.length <= 30 && el.offsetParent !== null;
                    });
                    if (target) target.click();
                }""", [MONTH_DAY, WEEKDAY_STR])

                page.wait_for_timeout(3000)
                body_text = page.inner_text("body")
                showtimes = parse_visible_schedule(body_text)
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
