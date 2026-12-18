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
    {"url": "https://eiga.com/theater/12/120104/3155/", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉", "pref_code": "12", "keyword_sets": [["T・ジョイ", "蘇我"], ["ジョイ", "蘇我"]]},
    {"url": "https://eiga.com/theater/13/130201/3016/", "id": "shinjuku", "name": "新宿バルト9", "area": "東京", "pref_code": "13", "keyword_sets": [["バルト9"], ["バルト９"]]},
    {"url": "https://eiga.com/theater/13/130703/3080/", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京", "pref_code": "13", "keyword_sets": [["T・ジョイ", "品川"], ["ジョイ", "品川"]]},
    {"url": "https://eiga.com/theater/13/130601/3074/", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京", "pref_code": "13", "keyword_sets": [["T・ジョイ", "大泉"], ["ジョイ", "大泉"]]},
    {"url": "https://eiga.com/theater/14/140102/3242/", "id": "yokohama", "name": "横浜ブルク13", "area": "神奈川", "pref_code": "14", "keyword_sets": [["ブルク13"], ["ブルク１３"]]},
    {"url": "https://eiga.com/theater/14/140105/3304/", "id": "totsuka", "name": "T・ジョイ横浜", "area": "神奈川", "pref_code": "14", "keyword_sets": [["T・ジョイ", "横浜"], ["ジョイ", "横浜"]]},
    {"url": "https://eiga.com/theater/11/110208/3254/", "id": "saitama", "name": "こうのすシネマ", "area": "埼玉", "pref_code": "11", "keyword_sets": [["こうのす"]]},
    {"url": "", "id": "emi", "name": "T・ジョイ エミテラス所沢", "area": "埼玉", "pref_code": "11", "keyword_sets": [["T・ジョイ", "所沢"], ["エミテラス", "所沢"], ["エミテラス"]]},
]


def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"


def matches_any_keyword_set(text, keyword_sets):
    normalized = re.sub(r"\s+", "", text or "").lower()
    for kw_list in keyword_sets:
        if all(kw.lower() in normalized for kw in kw_list):
            return True
    return False


def find_theater_url_by_keywords(page, pref_code, keyword_sets):
    pref_url = f"https://eiga.com/theater/{pref_code}/"
    print(f"   -> Searching {keyword_sets} in {pref_url}...", flush=True)
    page.goto(pref_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2000)

    links = page.evaluate("""() => {
        return Array.from(document.querySelectorAll("a[href*='/theater/']")).map(a => ({
            href: a.getAttribute('href') || '',
            text: (a.innerText || '').trim()
        }));
    }""")
    for kw_list in keyword_sets:
        for item in links:
            if re.search(r"/theater/\d+/\d+/\d+/?$", item["href"]) and matches_any_keyword_set(item["text"], [kw_list]):
                full = item["href"] if item["href"].startswith("http") else f"https://eiga.com{item['href']}"
                print(f"   -> Found URL: {full} ({item['text']})", flush=True)
                return full
    print(f"   -> No match on {pref_url} (title='{page.title()}', links={len(links)})", flush=True)
    return None


def is_wrong_theater_page(page, keyword_sets):
    title = page.title()
    if "映画館検索" in title:
        return True
    if not matches_any_keyword_set(title, keyword_sets):
        return True
    return False


def extract_all_dates_from_page(page):
    ignore_exact = {
        "作品情報", "作品情報を見る", "詳細を見る", "予告編", "レビュー", "動画",
        "コピー 印刷 すべてのスケジュールを見る", "すべてのスケジュールを見る"
    }

    link_titles = set(page.evaluate(r"""() => {
        const res = [];
        for (const a of document.querySelectorAll("a[href*='/movie/']")) {
            const href = a.getAttribute('href') || '';
            if (/\/movie\/\d+/.test(href)) {
                const t = (a.innerText || '').trim();
                if (t && t.length >= 2 && t.length <= 80) {
                    res.push(t);
                }
            }
        }
        return res;
    }""")) - ignore_exact

    body_text = page.inner_text("body")
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    dates_map = {}
    seen = set()
    extracted_movies = set()

    current_title = None
    current_duration = 120
    current_screen = "通常上映"
    current_date = None

    noise_re = re.compile(
        r"^(上映スケジュール|鑑賞料金|アクセス|地図|劇場情報|施設案内|近くの映画館|映画館情報|"
        r"すべて|字幕|吹替|3D|IMAX|4DX|MX4D|Dolby.*|ScreenX|ULTRA 4DX|絞り込み|"
        r"作品情報.*|.*すべてのスケジュールを見る.*|"
        r".*HUMAX.*|.*T・ジョイ.*|.*バルト.*|.*ブルク.*|.*ユナイテッド.*|"
        r".*こうのすシネマ.*|.*エミテラス.*|.*イオンシネマ.*|.*シネマサンシャイン.*|.*109シネマズ.*)$"
    )

    for i, line in enumerate(lines):
        if line in ignore_exact:
            continue

        # 1. /movie/ リンクテキスト（作品タイトル）と一致したら即切り替え
        if line in link_titles and not noise_re.match(line):
            current_title = line
            current_duration = 120
            current_screen = "通常上映"
            current_date = None
            continue

        # 2. 「〇〇分」を含むメタ行（例: '12月4日公開148分G', '118分'）を起点に上4行からタイトルを検出
        dur_m = re.search(r"(\d{2,3})\s*分", line)
        if dur_m and len(line) <= 60 and not re.search(r"\d{1,2}:\d{2}", line):
            for back in range(1, 5):
                if i - back >= 0:
                    cand = lines[i - back]
                    if (
                        cand not in ignore_exact
                        and not re.match(r"^[\d.]+$|^－$|^\[|^\(|^（", cand)
                        and not re.match(r"^\d{1,2}/\d{1,2}", cand)
                        and not re.search(r"\d{1,2}:\d{2}", cand)
                        and not noise_re.match(cand)
                        and 1 <= len(cand) <= 80
                    ):
                        current_title = cand
                        current_screen = "通常上映"
                        current_date = None
                        break
            current_duration = int(dur_m.group(1))
            continue

        if not current_title:
            continue

        # 上映方式（Dolby Cinema, IMAX, 4DX など）
        if re.match(r"^(IMAX|4DX|MX4D|Dolby.*|3D|字幕|吹替|ScreenX|ULTRA 4DX)$", line, re.IGNORECASE):
            current_screen = line
            continue

        # 日付行（例: 12/15（火））
        date_m = re.match(r"^(\d{1,2})/(\d{1,2})\s*[（(][月火水木金土日][）)]$", line)
        if date_m:
            current_date = resolve_date_str(int(date_m.group(1)), int(date_m.group(2)))
            continue

        # 上映開始時刻リスト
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

    print(f"   (Debug) Page='{page.title()[:25]}...' -> {len(extracted_movies)} movies: {list(extracted_movies)[:5]}", flush=True)
    return dates_map


def fetch_single_theater(browser, th):
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        locale="ja-JP"
    )
    page = context.new_page()
    page.route("**/*", lambda route: route.abort()
               if route.request.resource_type in ["image", "media", "font", "stylesheet"]
               else route.continue_())
    try:
        url = th["url"]
        if url:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)

        # 未設定や別劇場ページへの遷移を検知したら都道府県一覧から最新URLを再検索
        if not url or is_wrong_theater_page(page, th["keyword_sets"]):
            latest_url = find_theater_url_by_keywords(page, th["pref_code"], th["keyword_sets"])
            if not latest_url:
                print(f"   -> Could not find URL for {th['name']}", flush=True)
                return {}
            page.goto(latest_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)

            if is_wrong_theater_page(page, th["keyword_sets"]):
                print(f"   -> WARN: Page title mismatch after search for {th['name']}: '{page.title()}'", flush=True)
                return {}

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
            print(f"[{idx+1}/{len(targets)}] Fetching {th['name']}...", flush=True)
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
                time.sleep(random.uniform(3.0, 5.0))

        browser.close()


if __name__ == "__main__":
    main()
