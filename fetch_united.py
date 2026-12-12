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
    {"url": "https://eiga.com/theater/13/130502/3072/", "id": "toshimaen", "name": "ユナイテッド・シネマ としまえん", "area": "東京"},
    {"url": "https://eiga.com/theater/13/130302/3047/", "id": "ebisu", "name": "YEBISU GARDEN CINEMA", "area": "東京"},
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
    raw_items = page.evaluate(r"""() => {
        const results = [];
        const blocks = Array.from(document.querySelectorAll('div, section, article')).filter(el => {
            const h = el.querySelector('h2, h3, .title');
            const tbl = el.querySelector('table');
            return h && tbl && el.querySelectorAll('table').length === 1;
        });

        for (const block of blocks) {
            const hEl = block.querySelector('h2, h3, .title');
            if (!hEl) continue;
            const title = (hEl.innerText || '').trim().split('\n')[0].trim();
            if (!title || title.length > 100) continue;

            const blockText = block.innerText || '';
            const durMatch = blockText.match(/(\d{2,3})\s*分/);
            const duration = durMatch ? parseInt(durMatch[1], 10) : 120;

            const table = block.querySelector('table');
            if (!table) continue;

            const headers = [];
            const ths = Array.from(table.querySelectorAll('thead th, tr:first-child th, tr:first-child td'));
            ths.forEach((th, idx) => {
                const txt = (th.innerText || '').trim();
                const m = txt.match(/(\d{1,2})\s*[\/月]\s*(\d{1,2})/);
                if (m) {
                    headers.push({
                        colIndex: idx,
                        month: parseInt(m[1], 10),
                        day: parseInt(m[2], 10)
                    });
                }
            });

            if (headers.length === 0) continue;

            const rows = Array.from(table.querySelectorAll('tbody tr, tr'));
            for (const row of rows) {
                const cells = Array.from(row.querySelectorAll('td, th'));
                if (cells.length < 2) continue;

                const firstCellText = (cells[0].innerText || '').trim().replace(/\s+/g, ' ');
                if (firstCellText.match(/^\d{1,2}\s*[\/月]\s*\d{1,2}/)) continue;

                const screen = firstCellText;

                for (const h of headers) {
                    if (h.colIndex >= cells.length) continue;
                    const cellText = (cells[h.colIndex].innerText || '').trim();
                    const times = cellText.match(/\d{1,2}:\d{2}/g);
                    if (!times) continue;

                    for (const t of times) {
                        const [hh, mm] = t.split(':').map(Number);
                        const startMin = hh * 60 + mm;
                        results.push({
                            month: h.month,
                            day: h.day,
                            movieTitle: title,
                            screen: screen,
                            startMinutes: startMin,
                            durationMinutes: duration
                        });
                    }
                }
            }
        }
        return results;
    }""")

    dates_map = {}
    seen = set()
    noise_re = re.compile(r"^(上映スケジュール|鑑賞料金|アクセス|地図|劇場情報|施設案内|.*ユナイテッド.*|.*シネプレックス.*|.*YEBISU.*)$")

    for item in raw_items:
        title = item["movieTitle"].strip()
        if noise_re.match(title):
            continue
        date_str = resolve_date_str(item["month"], item["day"])
        key = (date_str, title, item["screen"], item["startMinutes"])
        if key in seen:
            continue
        seen.add(key)

        dates_map.setdefault(date_str, []).append({
            "movieTitle": title,
            "screen": item["screen"],
            "startMinutes": item["startMinutes"],
            "durationMinutes": item["durationMinutes"]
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
            print(f"Fetching {th['name']} ({url})...")
            page = context.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font", "stylesheet"]
                       else route.continue_())
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

                dates_map = extract_all_dates_from_page(page)
                total_count = sum(len(v) for v in dates_map.values())
                print(f" -> Parsed {len(dates_map)} days ({total_count} showtimes total).")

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
                print(f" -> Error for {th['name']}: {e}")
            finally:
                page.close()

            time.sleep(2)

        browser.close()

if __name__ == "__main__":
    main()
