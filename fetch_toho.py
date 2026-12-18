import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

THEATERS = [
    {"code": "018", "id": "funabashi", "name": "TOHOシネマズ ららぽーと船橋", "area": "千葉"},
    {"code": "003", "id": "ichikawa", "name": "TOHOシネマズ 市川コルトンプラザ", "area": "千葉"},
    {"code": "028", "id": "yachiyo", "name": "TOHOシネマズ 八千代緑が丘", "area": "千葉"},
    {"code": "035", "id": "nagareyama", "name": "TOHOシネマズ 流山おおたかの森", "area": "千葉"},
    {"code": "077", "id": "kashiwa", "name": "TOHOシネマズ 柏", "area": "千葉"},  # TODO: config.dart は 075（要確認）
    {"code": "081", "id": "hibiya", "name": "TOHOシネマズ 日比谷", "area": "東京"},
    {"code": "041", "id": "chanter", "name": "TOHOシネマズ シャンテ", "area": "東京"},
    {"code": "076", "id": "shinjuku", "name": "TOHOシネマズ 新宿", "area": "東京"},
    {"code": "084", "id": "ikebukuro", "name": "TOHOシネマズ 池袋", "area": "東京"},
    {"code": "073", "id": "nihonbashi", "name": "TOHOシネマズ 日本橋", "area": "東京"},
    {"code": "080", "id": "ueno", "name": "TOHOシネマズ 上野", "area": "東京"},
    {"code": "090", "id": "oimachi", "name": "TOHOシネマズ 大井町", "area": "東京"},
    {"code": "040", "id": "nishiarai", "name": "TOHOシネマズ 西新井", "area": "東京"},
    {"code": "036", "id": "yokohama", "name": "TOHOシネマズ ららぽーと横浜", "area": "神奈川"},
    {"code": "007", "id": "ebina", "name": "TOHOシネマズ 海老名", "area": "神奈川"},  # TODO: config.dart は 006（要確認）
    {"code": "066", "id": "kamiooka", "name": "TOHOシネマズ 上大岡", "area": "神奈川"},
    {"code": "075", "id": "fujimi", "name": "TOHOシネマズ ららぽーと富士見", "area": "埼玉"},  # TODO: config.dart は 077（要確認）
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"

def parse_visible_schedule(body_text, target_month, target_day):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []
    current_title = None
    pending_start = None
    pending_duration = None
    started_target = False
    target_header = f"{target_month}月{target_day}日"

    for line in lines:
        if re.search(rf"(?<!\d){re.escape(target_header)}\([月火水木金土日]\)", line):
            started_target = True
            continue

        if not started_target:
            continue

        if re.match(r"^\d{1,2}月\d{1,2}日\([月火水木金土日]\)$", line) and target_header not in line:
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
    os.makedirs("data/toho", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()

        for th in THEATERS:
            url = build_theater_url(th["code"])
            print(f"Fetching {th['name']} ({th['code']})...", flush=True)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                print(f"   (Debug) Title='{page.title()[:40]}'", flush=True)

                available_tabs = page.evaluate(r"""() => {
                    const results = [];
                    const seen = new Set();
                    const all = Array.from(document.querySelectorAll('*'));
                    for (const el of all) {
                        if (el.offsetParent === null) continue;
                        const t = (el.innerText || '').trim();
                        const m = t.match(/^(\d{1,2})\/(\d{1,2})\s*\([月火水木金土日]\)$/);
                        if (m) {
                            const key = m[1] + '/' + m[2];
                            if (!seen.has(key)) {
                                seen.add(key);
                                results.push({
                                    md: key,
                                    month: parseInt(m[1], 10),
                                    day: parseInt(m[2], 10)
                                });
                            }
                        }
                    }
                    return results;
                }""")

                if not available_tabs:
                    available_tabs = [{
                        "md": f"{NOW_JST.month}/{NOW_JST.day}",
                        "month": NOW_JST.month,
                        "day": NOW_JST.day
                    }]

                dates_map = {}
                for tab in available_tabs:
                    md = tab["md"]
                    m_num = tab["month"]
                    d_num = tab["day"]
                    date_str = resolve_date_str(m_num, d_num)

                    page.evaluate(r"""(targetMd) => {
                        const re = new RegExp('^' + targetMd + '\\s*\\([月火水木金土日]\\)');
                        const all = Array.from(document.querySelectorAll('*'));
                        const target = all.reverse().find(el => {
                            const t = (el.innerText || '').trim();
                            return re.test(t) && t.length <= 20 && el.offsetParent !== null;
                        });
                        if (target) target.click();
                    }""", md)

                    page.wait_for_timeout(2500)
                    body_text = page.inner_text("body")
                    day_showtimes = parse_visible_schedule(body_text, m_num, d_num)
                    if day_showtimes:
                        dates_map[date_str] = day_showtimes
                    print(f"   - {date_str}: {len(day_showtimes)} showtimes", flush=True)

                if dates_map:
                    first_key = sorted(dates_map.keys())[0]
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "dates": dates_map,
                        "showtimes": dates_map[first_key]
                    }
                    filepath = f"data/toho/{th['id']}.json"
                    with open(filepath, "w", encoding="utf-8") as f:
                        json.dump(output, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f" -> Error for {th['name']}: {e}", flush=True)

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
