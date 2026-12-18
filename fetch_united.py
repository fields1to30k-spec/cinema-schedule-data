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

UNITED_THEATERS = [
    # 千葉県
    {"url": "", "id": "makuhari", "name": "ユナイテッド・シネマ 幕張", "area": "千葉", "pref_code": "12", "keyword_sets": [["ユナイテッド", "幕張"], ["シネプレックス", "幕張"]]},
    {"url": "https://eiga.com/theater/12/120201/3293/", "id": "matsudo", "name": "ユナイテッド・シネマ テラスモール松戸", "area": "千葉", "pref_code": "12", "keyword_sets": [["ユナイテッド", "テラスモール松戸"], ["ユナイテッド", "松戸"]]},
    # 東京都
    {"url": "https://eiga.com/theater/13/130708/3079/", "id": "toyosu", "name": "ユナイテッド・シネマ 豊洲", "area": "東京", "pref_code": "13", "keyword_sets": [["ユナイテッド", "豊洲"]]},
    {"url": "https://eiga.com/theater/13/130702/3273/", "id": "odaiba", "name": "ユナイテッド・シネマ アクアシティお台場", "area": "東京", "pref_code": "13", "keyword_sets": [["ユナイテッド", "お台場"]]},
    {"url": "https://eiga.com/theater/13/130602/3057/", "id": "toshimaen", "name": "ユナイテッド・シネマ としまえん", "area": "東京", "pref_code": "13", "keyword_sets": [["ユナイテッド", "としまえん"]]},
    {"url": "https://eiga.com/theater/13/130608/3261/", "id": "ebisu", "name": "YEBISU GARDEN CINEMA", "area": "東京", "pref_code": "13", "keyword_sets": [["YEBISU"]]},
    # 神奈川県
    {"url": "", "id": "minatomirai", "name": "ローソン・ユナイテッドシネマ STYLE-S みなとみらい", "area": "神奈川", "pref_code": "14", "keyword_sets": [["ユナイテッド", "みなとみらい"], ["STYLE-S", "みなとみらい"]]},
    {"url": "https://eiga.com/theater/14/140302/3141/", "id": "hiratsuka", "name": "シネプレックス平塚", "area": "神奈川", "pref_code": "14", "keyword_sets": [["シネプレックス", "平塚"], ["ユナイテッド", "平塚"]]},
    # 埼玉県
    {"url": "https://eiga.com/theater/11/110101/3181/", "id": "urawa", "name": "ユナイテッド・シネマ 浦和", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "浦和"]]},
    {"url": "", "id": "kasukabe", "name": "ユナイテッド・シネマ 春日部", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "春日部"]]},
    {"url": "https://eiga.com/theater/11/110306/3200/", "id": "iruma", "name": "ユナイテッド・シネマ 入間", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "入間"]]},
    {"url": "https://eiga.com/theater/11/110304/3198/", "id": "niza", "name": "ユナイテッド・シネマ 新座", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "新座"]]},
    {"url": "https://eiga.com/theater/11/110305/3197/", "id": "wakaba", "name": "ユナイテッド・シネマ わかば", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "わかば"], ["シネプレックス", "わかば"]]},
    {"url": "https://eiga.com/theater/11/110307/3199/", "id": "minamifuruya", "name": "ユナイテッド・シネマ ウニクス南古谷", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "南古谷"]]},
    {"url": "https://eiga.com/theater/11/110203/3186/", "id": "satte", "name": "シネプレックス幸手", "area": "埼玉", "pref_code": "11", "keyword_sets": [["シネプレックス", "幸手"], ["ユナイテッド", "幸手"]]},
    {"url": "https://eiga.com/theater/11/110204/3188/", "id": "kamisato", "name": "ユナイテッド・シネマ ウニクス上里", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "上里"]]},
    {"url": "https://eiga.com/theater/11/110209/3320/", "id": "chichibu", "name": "ユナイテッド・シネマ ウニクス秩父", "area": "埼玉", "pref_code": "11", "keyword_sets": [["ユナイテッド", "秩父"]]},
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
    # 別劇場のURLに飛んでしまっているケースを検知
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
        r".*HUMAX.*|.*T・ジョイ.*|.*バルト.*|.*ブルク.*|.*ユナイテッド.*|.*シネプレックス.*|.*YEBISU.*)$"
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

        # 2. 「〇〇分」を含むメタ行を起点に上4行からタイトルを検出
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

    print(f"   (Debug) Page='{page.title()[:25]}...' -> {len(extracted_movies)} movies.", flush=True)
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
    valid_files = {f"{th['id']}.json" for th in UNITED_THEATERS}
    for path in glob.glob("data/united/*.json"):
        if os.path.basename(path) not in valid_files:
            print(f"Removing stale file: {path}", flush=True)
            os.remove(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", type=str, default=None, help="Target theater id (e.g. hiratsuka)")
    args = parser.parse_args()

    os.makedirs("data/united", exist_ok=True)
    if not args.id:
        cleanup_stale_files()

    targets = [t for t in UNITED_THEATERS if t["id"] == args.id] if args.id else UNITED_THEATERS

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
                filepath = f"data/united/{th['id']}.json"
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(output, f, ensure_ascii=False, indent=2)

            if idx < len(targets) - 1:
                time.sleep(random.uniform(3.0, 5.0))

        browser.close()


if __name__ == "__main__":
    main()
