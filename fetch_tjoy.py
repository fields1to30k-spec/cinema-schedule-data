import argparse
import glob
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
    {"url": "https://eiga.com/theater/12/120102/3204/", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉", "pref_code": "12"},
    {"url": "https://eiga.com/theater/13/130401/3207/", "id": "shinjuku", "name": "新宿バルト9", "area": "東京", "pref_code": "13"},
    {"url": "https://eiga.com/theater/13/130302/3209/", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京", "pref_code": "13"},
    {"url": "https://eiga.com/theater/13/130503/3213/", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京", "pref_code": "13"},
    {"url": "https://eiga.com/theater/14/140101/3206/", "id": "yokohama", "name": "横浜ブルク13", "area": "神奈川", "pref_code": "14"},
    {"url": "https://eiga.com/theater/14/140102/3215/", "id": "totsuka", "name": "T・ジョイ横浜", "area": "神奈川", "pref_code": "14"},
    {"url": "https://eiga.com/theater/11/110101/3211/", "id": "saitama", "name": "こうのすシネマ", "area": "埼玉", "pref_code": "11"},
    {"url": "https://eiga.com/theater/11/110202/3216/", "id": "emi", "name": "T・ジョイ エミテラス所沢", "area": "埼玉", "pref_code": "11"},
]

def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"

def normalize_name(s):
    return re.sub(r"[\s・．.－-]", "", s).lower()

def find_latest_theater_url(page, th):
    """映画館検索トップにリダイレクトされた場合、都道府県一覧から最新の劇場URLを検索する"""
    pref_url = f"https://eiga.com/theater/{th['pref_code']}/"
    print(f"   -> Redirected to search top. Searching latest URL in {pref_url}...", flush=True)
    page.goto(pref_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2000)

    target_norm = normalize_name(th["name"])
    links = page.locator("a[href*='/theater/']")
    for i in range(links.count()):
        link = links.nth(i)
        href = link.get_attribute("href") or ""
        if not re.search(r"/theater/\d+/\d+/\d+/?$", href):
            continue
        text = link.inner_text().strip()
        if text and (target_norm in normalize_name(text) or normalize_name(text) in target_norm):
            full_url = href if href.startswith("http") else f"https://eiga.com{href}"
            print(f"   -> Found latest URL: {full_url} ({text})", flush=True)
            return full_url
    return None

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

    # DOM構造（見出しタグ h2/h3 やセクション単位）から各作品ブロックを直接分離抽出する
    # テキスト行スキャンと違い、タイトル行が見落とされて前作品に吸い込まれるのを防ぐ
    blocks = page.evaluate("""() => {
        const results = [];
        const headings = Array.from(document.querySelectorAll('h2, h3'));
        for (const h of headings) {
            const title = (h.innerText || '').trim().split('\n')[0].trim();
            if (!title || title.length > 100) continue;
            if (['上映スケジュール', '鑑賞料金', 'アクセス', '劇場情報', '施設案内', '近くの映画館', '映画館情報', '注目作品', 'ランキング'].includes(title)) continue;

            // 見出しの親要素を辿り、日付表記(MM/DD)を含み、かつ次の見出しを含まない最小のコンテナを探す
            let container = h.parentElement;
            let foundText = null;
            for (let depth = 0; depth < 6 && container; depth++) {
                const txt = container.innerText || '';
                const innerHeadings = container.querySelectorAll('h2, h3').length;
                if (innerHeadings > 1) break;
                if (/\d{1,2}\/\d{1,2}\s*[（(][月火水木金土日][）)]/.test(txt)) {
                    foundText = txt;
                    break;
                }
                container = container.parentElement;
            }
            if (foundText) {
                results.push({ title, text: foundText });
            }
        }
        return results;
    }""")

    dates_map = {}
    seen = set()
    extracted_movies = set()

    for block in blocks:
        title = block["title"]
        lines = [line.strip() for line in block["text"].splitlines() if line.strip()]

        duration = 120
        for line in lines[:10]:
            if len(line) <= 60:
                dur_m = re.search(r"(\d{2,3})\s*分", line)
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
                            extracted_movies.add(title)
                            dates_map.setdefault(current_date, []).append({
                                "movieTitle": title,
                                "screen": current_screen,
                                "startMinutes": s_min,
                                "durationMinutes": duration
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

        if "映画館検索" in page.title():
            latest_url = find_latest_theater_url(page, th)
            if latest_url:
                page.goto(latest_url, wait_until="domcontentloaded", timeout=60000)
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

def cleanup_stale_files():
    """正規の8劇場ID以外の古い残骸JSONファイルを削除する"""
    valid_files = {f"{th['id']}.json" for th in TJOY_THEATERS}
    for path in glob.glob("data/tjoy/*.json"):
        if os.path.basename(path) not in valid_files:
            print(f"Removing stale file: {path}", flush=True)
            os.remove(path)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", type=str, default=None, help="Target theater id (e.g. shinjuku)")
    args = parser.parse_args()

    os.makedirs("data/tjoy", exist_ok=True)
    if not args.id:
        cleanup_stale_files()

    targets = [t for t in TJOY_THEATERS if t["id"] == args.id] if args.id else TJOY_THEATERS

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
                time.sleep(random.uniform(4.0, 6.0))

        browser.close()

if __name__ == "__main__":
    main()
