import argparse
import json
import os
import random
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

TJOY_THEATERS = [
    {"url": "https://eiga.com/theater/12/120102/3204/", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉"},
    {"url": "https://eiga.com/theater/13/130401/3207/", "id": "shinjuku", "name": "新宿バルト9", "area": "東京"},
    {"url": "https://eiga.com/theater/13/130302/3209/", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京"},
    {"url": "https://eiga.com/theater/13/130503/3213/", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京"},
    {"url": "https://eiga.com/theater/14/140101/3206/", "id": "yokohama", "name": "横浜ブルク13", "area": "神奈川"},
    {"url": "https://eiga.com/theater/14/140102/3215/", "id": "totsuka", "name": "T・ジョイ横浜", "area": "神奈川"},
    {"url": "https://eiga.com/theater/11/110101/3211/", "id": "saitama", "name": "こうのすシネマ", "area": "埼玉"},
    {"url": "https://eiga.com/theater/11/110202/3216/", "id": "emi", "name": "T・ジョイ エミテラス所沢", "area": "埼玉"},
]

def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"

def expand_all_movies(page):
    selectors = [
        "button:has-text('もっと見る')",
        "a:has-text('もっと見る')",
        "button:has-text('すべて表示')",
        "a:has-text('すべて表示')",
        "button:has-text('全作品')",
        "a:has-text('全作品')",
        ".js-more-btn",
    ]
    for sel in selectors:
        btns = page.locator(sel)
        for i in range(btns.count()):
            try:
                btn = btns.nth(i)
                if btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(1000)
            except Exception:
                pass

    height = page.evaluate("document.body.scrollHeight")
    for y in range(0, height + 1000, 800):
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(250)
    page.wait_for_timeout(1000)

def extract_all_dates_from_page(page):
    expand_all_movies(page)

    dates_map = {}
    seen = set()

    all_links = page.locator("a[href*='/movie/']")
    link_count = all_links.count()

    processed_containers = set()
    movie_count = 0

    for idx in range(link_count):
        link = all_links.nth(idx)
        href = link.get_attribute("href") or ""
        if not re.search(r"/movie/\d+/?$", href):
            continue

        title = link.inner_text().strip()
        if not title or title in ["作品情報", "詳細を見る", "予告編"] or len(title) > 100:
            continue

        container = None
        for depth in range(1, 6):
            cand = link.locator(f"xpath=ancestor::*[{depth}]")
            if cand.count() == 0:
                break
            txt = cand.inner_text()
            if re.search(r"\d{1,2}/\d{1,2}\s*[（(][月火水木金土日][）)]", txt):
                if len(txt) < 15000:
                    container = cand
                    break

        if container is None:
            continue

        block_text = container.inner_text()
        block_sig = (title, block_text[:80])
        if block_sig in processed_containers:
            continue
        processed_containers.add(block_sig)
        movie_count += 1

        lines = [l.strip() for l in block_text.splitlines() if l.strip()]

        duration = 120
        for l in lines[:10]:
            dur_m = re.search(r"(\d{2,3})\s*分", l)
            if dur_m:
                duration = int(dur_m.group(1))
                break

        current_screen = "通常上映"
        current_date = None

        for line in lines:
            if line == title:
                continue

            if re.match(r"^(IMAX|4DX|MX4D|Dolby.*|3D|字幕|吹替|ScreenX|ULTRA 4DX)$", line, re.IGNORECASE):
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
                        key = (current_date, title, current_screen, s_min)
                        if key not in seen:
                            seen.add(key)
                            dates_map.setdefault(current_date, []).append({
                                "movieTitle": title,
                                "screen": current_screen,
                                "startMinutes": s_min,
                                "durationMinutes": duration
                            })

    print(f"   (Debug) Extracted {movie_count} distinct movies.", flush=True)
    return dates_map, movie_count

def fetch_single_theater(browser, th):
    url = th["url"]
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        locale="ja-JP"
    )
    page = context.new_page()
    page.route("**/*", lambda route: route.abort()
               if route.request.resource_type in ["image", "media", "font"]
               else route.continue_())
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        dates_map, _ = extract_all_dates_from_page(page)
        return dates_map
    except Exception as e:
        print(f"   -> Error for {th['name']}: {e}", flush=True)
        return {}
    finally:
        try:
            page.close()
            context.close()
        except Exception:
            pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", type=str, default=None, help="Target theater id (e.g. shinjuku)")
    args = parser.parse_args()

    targets = [t for t in TJOY_THEATERS if t["id"] == args.id] if args.id else TJOY_THEATERS

    os.makedirs("data/tjoy", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for idx, th in enumerate(targets):
            print(f"[{idx+1}/{len(targets)}] Fetching {th['name']} ({th['url']})...", flush=True)
            dates_map = fetch_single_theater(browser, th)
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
                filepath = f"data/tjoy/{th['id']}.json"
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(output, f, ensure_ascii=False, indent=2)

            if idx < len(targets) - 1:
                time.sleep(random.uniform(5.0, 8.0))

        browser.close()

if __name__ == "__main__":
    main()
