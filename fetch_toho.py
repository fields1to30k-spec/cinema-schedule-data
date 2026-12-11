import json
import re
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

MONTH_DAY = f"{NOW_JST.month}/{NOW_JST.day}"
WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]
WEEKDAY_STR = f"({WEEKDAYS[NOW_JST.weekday()]})"
TODAY_HEADER = f"{NOW_JST.month}月{NOW_JST.day}日"

# ★ここにブラウザのアドレスバーから直接コピーしたURLを貼ってください★
SCHEDULE_URL = "https://hlo.tohotheater.jp/net/schedule/018/TNPI2000J01.do"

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

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        page.goto(SCHEDULE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        # 今日の日付タブ（12/12 (土)）をJavaScriptで直接探してクリック
        clicked_text = page.evaluate("""([md, wd]) => {
            const all = Array.from(document.querySelectorAll('*'));
            // 一番内側の小さな要素（文字数30文字以下）を探す
            const target = all.reverse().find(el => {
                const t = (el.innerText || '').trim();
                return t.includes(md) && t.includes(wd) && t.length <= 30 && el.offsetParent !== null;
            });
            if (target) {
                target.click();
                return target.innerText.trim();
            }
            return null;
        }""", [MONTH_DAY, WEEKDAY_STR])

        print("Clicked tab result:", repr(clicked_text))
        page.wait_for_timeout(4000)

        body_text = page.inner_text("body")
        browser.close()

    showtimes = parse_visible_schedule(body_text)
    print(f"Parsed {len(showtimes)} showtimes for {TODAY_HEADER}.")

    if showtimes:
        output = {
            "theater": "TOHOシネマズ ららぽーと船橋",
            "updated_at": TODAY_STR,
            "showtimes": showtimes
        }
        with open("funabashi.json", "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print("Successfully updated funabashi.json!")
    else:
        print("No showtimes found for today.")

if __name__ == "__main__":
    main()

