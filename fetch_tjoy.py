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
                    page.wait_for_timeout(800)
            except Exception:
                pass

    height = page.evaluate("document.body.scrollHeight")
    for y in range(0, height + 1000, 800):
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(200)
    page.wait_for_timeout(800)

def extract_all_dates_from_page(page):
    expand_all_movies(page)
    print(f"   (Debug) Page title: {page.title()}", flush=True)

    # ページ内の /movie/ リンクから「映画ID -> 作品タイトル」の辞書を先に作成
    movie_title_map = {}
    all_links = page.locator("a[href*='/movie/']")
    link_count = all_links.count()
    print(f"   (Debug) Total /movie/ links: {link_count}", flush=True)

    for idx in range(link_count):
        link = all_links.nth(idx)
        href = link.get_attribute("href") or ""
        m = re.search(r"/movie/(\d+)", href)
        if not m:
            continue
        txt = link.inner_text().strip()
        if txt and txt not in ["作品情報", "詳細を見る", "予告編", "レビュー", "動画"] and len(txt) <= 100:
            movie_title_map[txt] = True

    print(f"   (Debug) Candidate movie titles found: {len(movie_title_map)}", flush=True)

    # body全体のテキストから、上記の作品タイトル行をトリガーにして全スケジュールを抽出
    body_text = page.inner_text("body")
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]

    dates_map = {}
    seen = set()
    extracted_movies = set()

    current_title = None
    current_duration = 120
    current_screen = "通常上映"
    current_date = None

    for line in lines:
        # ページ内で確認された映画タイトルと一致したら作品切り替え
        if line in movie_title_map:
            current_title = line
            current_duration = 120
            current_screen = "通常上映"
            current_date = None
            continue

        if not current_title:
            continue

        # 上映時間（〇〇分）の取得（メタ行のみ）
        if len(line) <= 50:
            dur_m = re.search(r"(\d{2,3})\s*分", line)
            if dur_m and ("公開" in line or "分" in line):
                current_duration = int(dur_m.group(1))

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
                    key = (current_date, current_title, current_screen, s_min)
                    if key not in seen:
                        seen.add(key)
                        extracted_movies.add(current_title)
                        dates_map.setdefault(current_date, []).append({
                            "movieTitle": current_title,
                            "screen": current_screen,
                            "startMinutes": s_min,
                            "durationMinutes": current_duration
                        })

    print(f"   (Debug) Extracted {len(extracted_movies)} distinct movies.", flush=True)
    return dates_map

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
        return extract_all_dates_from_page(page)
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
