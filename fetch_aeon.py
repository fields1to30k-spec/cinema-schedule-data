import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

AEON_THEATERS = [
    {"slug": "makuhari", "id": "makuhari", "name": "イオンシネマ 幕張新都心", "area": "千葉"},
    {"slug": "ichikawa", "id": "ichikawa", "name": "イオンシネマ 市川妙典", "area": "千葉"},
    {"slug": "chiba", "id": "chiba", "name": "イオンシネマ 千葉ニュータウン", "area": "千葉"},
    {"slug": "choshi", "id": "choshi", "name": "イオンシネマ 銚子", "area": "千葉"},
    {"slug": "itabashi", "id": "itabashi", "name": "イオンシネマ 板橋", "area": "東京"},
    {"slug": "chofu", "id": "chofu", "name": "イオンシネマ シアタス調布", "area": "東京"},
    {"slug": "tama", "id": "tama", "name": "イオンシネマ 多摩センター", "area": "東京"},
    {"slug": "musashimurayama", "id": "musashimurayama", "name": "イオンシネマ むさし村山", "area": "東京"},
    {"slug": "minatomirai", "id": "minatomirai", "name": "イオンシネマ みなとみらい", "area": "神奈川"},
    {"slug": "kohoku", "id": "kohoku", "name": "イオンシネマ 港北ニュータウン", "area": "神奈川"},
    {"slug": "shinyurigaoka", "id": "shinyurigaoka", "name": "イオンシネマ 新百合ヶ丘", "area": "神奈川"},
    {"slug": "koshigaya", "id": "koshigaya", "name": "イオンシネマ 越谷レイクタウン", "area": "埼玉"},
    {"slug": "urawamisono", "id": "urawamisono", "name": "イオンシネマ 浦和美園", "area": "埼玉"},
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
        dur_match = re.search(r"上映時間[：:]\s*(\d+)\s*分", line)
        if dur_match:
            before_dur = re.sub(r"上映時間[：:].*$", "", line).strip()
            if before_dur:
                current_title = before_dur
            elif i > 0:
                prev = lines[i - 1]
                if re.match(r"^(R15\+|R18\+|PG12|G)$", prev) and i > 1:
                    prev = lines[i - 2]
                current_title = prev
            pending_start = None
            continue

        if not current_title:
            continue

        time_match = re.search(r"(\d{1,2}:\d{2})\s*[~～〜-]\s*(\d{1,2}:\d{2})", line)
        if time_match:
            s_min = time_to_minutes(time_match.group(1))
            e_min = time_to_minutes(time_match.group(2))
            if e_min < s_min:
                e_min += 24 * 60
            pending_start = s_min
            pending_duration = e_min - s_min

            sc_inline = re.search(r"(スクリーン\s*[0-9０-９]+|ULTIRA|IMAX|4DX|GRAN\s*THEATER)", line)
            if sc_inline:
                showtimes.append({
                    "movieTitle": current_title,
                    "screen": sc_inline.group(1).strip(),
                    "startMinutes": pending_start,
                    "durationMinutes": pending_duration
                })
                pending_start = None
            continue

        screen_match = re.match(r"^(スクリーン\s*[0-9０-９]+|ULTIRA|IMAX|4DX|GRAN\s*THEATER.*)", line)
        if screen_match and pending_start is not None:
            showtimes.append({
                "movieTitle": current_title,
                "screen": screen_match.group(1).strip(),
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
        page = context.new_page()

        # 広告やトラッキング通信をブロックしてタイムアウトを防止し高速化
        page.route("**/*", lambda route: route.abort()
                   if route.request.resource_type in ["image", "media", "font"]
                   or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                   else route.continue_())

        for idx, th in enumerate(AEON_THEATERS):
            url = build_aeon_url(th["slug"])
            print(f"Fetching {th['name']} ({url})...")
            try:
                # networkidleではなくdomcontentloadedに変更してタイムアウト回避
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4000)

                md_str = f"{NOW_JST.month}/{NOW_JST.day}"
                page.evaluate("""(md) => {
                    const all = Array.from(document.querySelectorAll('a, button, li, div'));
                    const target = all.reverse().find(el => {
                        const t = (el.innerText || '').trim();
                        return t.includes(md) && t.length <= 20 && el.offsetParent !== null;
                    });
                    if (target) target.click();
                }""", md_str)
                page.wait_for_timeout(3000)

                body_text = page.inner_text("body")
                if idx == 0:
                    print("=== AEON SAMPLE TEXT ===")
                    print(body_text[:2000])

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

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
