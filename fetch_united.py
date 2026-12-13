import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

UNITED_THEATERS = [
    # 千葉県
    {"url": "https://eiga.com/theater/12/120102/3205/", "id": "makuhari", "name": "ユナイテッド・シネマ 幕張", "area": "千葉"},
    {"url": "https://eiga.com/theater/12/120201/3320/", "id": "matsudo", "name": "ユナイテッド・シネマ テラスモール松戸", "area": "千葉"},
    # 東京都
    {"url": "https://eiga.com/theater/13/130601/3070/", "id": "toyosu", "name": "ユナイテッド・シネマ 豊洲", "area": "東京"},
    {"url": "https://eiga.com/theater/13/130601/3071/", "id": "odaiba", "name": "ユナイテッド・シネマ アクアシティお台場", "area": "東京"},
    {"url": "https://" + "eiga.com" + "/theater/13/130602/3057/", "id": "toshimaen", "name": "ユナイテッド・シネマ としまえん", "area": "東京"},
    {"url": "https://" + "eiga.com" + "/theater/13/130608/3261/", "id": "ebisu", "name": "YEBISU GARDEN CINEMA", "area": "東京"},

    # 神奈川県
    {"url": "https://eiga.com/theater/14/140101/3115/", "id": "minatomirai", "name": "ローソン・ユナイテッドシネマ STYLE-S みなとみらい", "area": "神奈川"},
    {"url": "https://eiga.com/theater/14/140302/3301/", "id": "hiratsuka", "name": "シネプレックス平塚", "area": "神奈川"},
    # 埼玉県
    {"url": "https://eiga.com/theater/11/110101/3231/", "id": "urawa", "name": "ユナイテッド・シネマ 浦和", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110301/3232/", "id": "kasukabe", "name": "ユナイテッド・シネマ 春日部", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110202/3233/", "id": "iruma", "name": "ユナイテッド・シネマ 入間", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110103/3234/", "id": "niza", "name": "ユナイテッド・シネマ 新座", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110203/3235/", "id": "wakaba", "name": "ユナイテッド・シネマ わかば", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110201/3236/", "id": "minamifuruya", "name": "ユナイテッド・シネマ ウニクス南古谷", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110302/3237/", "id": "satte", "name": "シネプレックス幸手", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110304/3238/", "id": "kamisato", "name": "ユナイテッド・シネマ ウニクス上里", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110401/3239/", "id": "chichibu", "name": "ユナイテッド・シネマ ウニクス秩父", "area": "埼玉"},
]

def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"

def extract_all_dates_from_page(page):
    body_text = page.inner_text("body")
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    dates_map = {}
    seen = set()

    current_title = None
    current_duration = 120
    current_screen = "通常上映"
    current_date = None
    noise_re = re.compile(r"^(上映スケジュール|鑑賞料金|アクセス|地図|劇場情報|施設案内|近くの映画館|映画館情報|.*HUMAX.*|.*T・ジョイ.*|.*バルト.*|.*ブルク.*|.*ユナイテッド.*)$")

    for i, line in enumerate(lines):
        dur_m = re.search(r"(\d{2,3})\s*分", line)
        if dur_m and ("公開" in line or line.endswith("分") or "G" in line or "PG" in line or "R1" in line):
            for back in range(1, 5):
                if i - back >= 0:
                    cand = lines[i - back]
                    if not re.match(r"^[\d.]+$|^－$|^作品情報", cand) and not noise_re.match(cand) and len(cand) <= 80:
                        current_title = cand
                        current_screen = "通常上映"
                        current_date = None
                        break
            current_duration = int(dur_m.group(1))
            continue

        if not current_title:
            continue

        if re.match(r"^(IMAX|4DX|MX4D|Dolby.*|3D|字幕|吹替)$", line):
            current_screen = line
            continue

        date_m = re.match(r"^(\d{1,2})/(\d{1,2})\s*[（(][月火水木金土日][）)]$", line)
        if date_m:
            current_date = resolve_date_str(int(date_m.group(1)), int(date_m.group(2)))
            continue

        if current_date:
            cleaned_line = re.sub(r"[～〜-]\s*\d{1,2}:\d{2}", "", line)
            start_times = re.findall(r"\b(\d{1,2}:\d{2})\b", cleaned_line)
            if start_times and ("～" in line or "〜" in line or re.match(r"^\d{1,2}:\d{2}", line)):
                for t in start_times:
                    hh, mm = map(int, t.split(":"))
                    s_min = hh * 60 + mm
                    key = (current_date, current_title, current_screen, s_min)
                    if key not in seen:
                        seen.add(key)
                        dates_map.setdefault(current_date, []).append({
                            "movieTitle": current_title,
                            "screen": current_screen,
                            "startMinutes": s_min,
                            "durationMinutes": current_duration
                        })

    return dates_map

def main():
    os.makedirs("data/united", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        for th in UNITED_THEATERS:
            url = th["url"]
            print(f"Fetching {th['name']} ({url})...", flush=True)
            page = context.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font", "stylesheet"]
                       else route.continue_())
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

                dates_map = extract_all_dates_from_page(page)
                total_count = sum(len(v) for v in dates_map.values())
                print(f" -> Parsed {len(dates_map)} days ({total_count} showtimes total).", flush=True)

                if dates_map:
                    first_key = sorted(dates_map.keys())[0]
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "dates": dates_map,
                        "showtimes": dates_map[first_key]
                    }
                    filepath = f"data/united/{th['id']}.json"
                    with open(filepath, "w", encoding="utf-8") as f:
                        json.dump(output, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f" -> Error for {th['name']}: {e}", flush=True)
            finally:
                page.close()

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
