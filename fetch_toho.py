import json
import re
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(JST).strftime("%Y-%m-%d")

# TOHOシネマズ ららぽーと船橋（劇場コード: 018）の正式スケジュールURL
THEATER_URL = "https://tohotheater.jp"

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def main():
    showtimes = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        page.goto(THEATER_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        # デバッグ用：取得できたページタイトルと文字数をログに出す
        print("Page title:", page.title())
        body_text = page.inner_text("body")
        print("Body length:", len(body_text))

        # 作品ブロックを解析
        items = page.query_selector_all(".schedule-body-section-item")
        print("Found items:", len(items))

        for item in items:
            title_el = item.query_selector(".schedule-body-title")
            if not title_el:
                continue
            title = title_el.inner_text().strip()

            screens = item.query_selector_all(".schedule-screen")
            for sc in screens:
                sc_name_el = sc.query_selector(".schedule-screen-title")
                sc_name = sc_name_el.inner_text().strip() if sc_name_el else "SCREEN"

                times = sc.query_selector_all(".schedule-item")
                for t in times:
                    txt = t.inner_text()
                    m = re.search(r"(\d{1,2}:\d{2})\s*[～〜-]\s*(\d{1,2}:\d{2})", txt)
                    if m:
                        start_m = time_to_minutes(m.group(1))
                        end_m = time_to_minutes(m.group(2))
                        if end_m < start_m:
                            end_m += 24 * 60
                        showtimes.append({
                            "movieTitle": title,
                            "screen": sc_name,
                            "startMinutes": start_m,
                            "durationMinutes": end_m - start_m
                        })
        browser.close()

    if showtimes:
        output = {
            "theater": "TOHOシネマズ ららぽーと船橋",
            "updated_at": TODAY_STR,
            "showtimes": showtimes
        }
        with open("funabashi.json", "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"Updated {len(showtimes)} showtimes.")
    else:
        print("No showtimes parsed; keeping existing data.")

if __name__ == "__main__":
    main()
