import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

MOVIX_THEATERS = [
    # 千葉県
    {"id": "kashiwanoha", "slug": "kashiwanoha", "name": "MOVIX柏の葉", "area": "千葉"},
    # 東京都
    {"id": "piccadilly", "slug": "shinjuku", "name": "新宿ピカデリー", "area": "東京"},
    {"id": "marunouchi", "slug": "marunouchi", "name": "丸の内ピカデリー", "area": "東京"},
    {"id": "kameari", "slug": "kameari", "name": "MOVIX亀有", "area": "東京"},
    {"id": "akishima", "slug": "akishima", "name": "MOVIX昭島", "area": "東京"},
    # 神奈川県
    {"id": "hashimoto", "slug": "hashimoto", "name": "MOVIX橋本", "area": "神奈川"},
    # 埼玉県
    {"id": "saitama", "slug": "saitama", "name": "MOVIXさいたま", "area": "埼玉"},
    {"id": "kawaguchi", "slug": "kawaguchi", "name": "MOVIX川口", "area": "埼玉"},
    # 茨城県
    {"id": "tsukuba", "slug": "tsukuba", "name": "MOVIXつくば", "area": "茨城"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def resolve_date_str(month, day):
    year = NOW_JST.year
    if NOW_JST.month == 12 and month == 1:
        year += 1
    return f"{year}-{month:02d}-{day:02d}"

def parse_movix_schedule(body_text):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []
    current_title = None
    current_screen = None

    for i, line in enumerate(lines):
        # 1. 「（本編：○○分）」を基準にタイトルを特定
        if re.search(r"[（\(]本編[：:]\s*\d+\s*分[）\)]", line) and i > 0:
            prev = lines[i - 1]
            # 英語サブタイトル等が付いている場合は1つ上の行の日本語タイトルを優先
            if i >= 2 and lines[i - 2] not in ["NEW", "LAST", "バリアフリー", "特別興行", "Next", "Previous"] and not re.match(r"^\d{1,2}/\d{1,2}", lines[i - 2]):
                # 2つ上が作品タイトル本体かチェック（直前がバッジでなければ2つ上がタイトル）
                if lines[i - 2] in prev or len(lines[i - 2]) >= 2:
                    # 実際のページ構造では「タイトル」→「バッジ(任意)」→「タイトル+英語名 (本編：XX分)」の順
                    candidate = lines[i - 2]
                    if candidate in ["NEW", "LAST", "バリアフリー", "特別興行"] and i >= 3:
                        candidate = lines[i - 3]
                    if candidate not in ["Next", "Previous", "作品詳細", "×販売終了", "◎余裕あり"] and not re.match(r"^\d{1,2}:\d{2}", candidate):
                        prev = candidate
            # タイトル行に「（本編：XX分）」がくっついている場合の除去
            current_title = re.sub(r"\s*[（\(]本編[：:]\s*\d+\s*分[）\)].*$", "", prev).strip()
            current_screen = None
            continue

        if not current_title:
            continue

        # 2. スクリーン名（MOVIXでは時間の「前」に出現する）
        if re.match(r"^(シアター\d+|スクリーン\d+|IMAX.*|DOLBY.*|Dolby.*|3面.*|プラチナ.*|SMT.*)", line) and len(line) <= 25:
            current_screen = line
            continue

        # 3. 上映時間（"8:20 ～11:00" のように1行にまとまっているケースと2行に分かれるケース両方に対応）
        time_range_match = re.match(r"^(\d{1,2}:\d{2})\s*[~～〜-]\s*(\d{1,2}:\d{2})$", line)
        if time_range_match and current_screen:
            s_min = time_to_minutes(time_range_match.group(1))
            e_min = time_to_minutes(time_range_match.group(2))
            if e_min < s_min:
                e_min += 24 * 60
            showtimes.append({
                "movieTitle": current_title,
                "screen": current_screen,
                "startMinutes": s_min,
                "durationMinutes": e_min - s_min
            })
            current_screen = None
            continue

        start_match = re.match(r"^(\d{1,2}:\d{2})$", line)
        if start_match and i + 1 < len(lines) and current_screen:
            end_match = re.match(r"^[~～〜-]\s*(\d{1,2}:\d{2})$", lines[i + 1])
            if end_match:
                s_min = time_to_minutes(start_match.group(1))
                e_min = time_to_minutes(end_match.group(1))
                if e_min < s_min:
                    e_min += 24 * 60
                showtimes.append({
                    "movieTitle": current_title,
                    "screen": current_screen,
                    "startMinutes": s_min,
                    "durationMinutes": e_min - s_min
                })
                current_screen = None

    return showtimes

def build_movix_url(slug):
    base = "https://www.smt-cinema.com"
    folder = "/site/"
    return base + folder + slug + "/"

def main():
    os.makedirs("data/movix", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

            locale="ja-JP"
        )

        for th in MOVIX_THEATERS:
            url = build_movix_url(th["slug"])
            print(f"Fetching {th['name']} ({url})...")
            page = context.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font"]
                       or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                       else route.continue_())
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4500)
                print("Final URL:", page.url)
                body_text = page.inner_text("body")
                print("Body sample:", body_text[:600])
                break # 1劇場だけで止める


                available_tabs = page.evaluate("""() => {
                    const results = [];
                    const seen = new Set();
                    const all = Array.from(document.querySelectorAll('*'));
                    for (const el of all) {
                        if (el.offsetParent === null) continue;
                        const t = (el.innerText || '').trim().replace(/\s+/g, '');
                        const m = t.match(/(\d{1,2})[\/月](\d{1,2})日?\([月火水木金土日]\)/);
                        if (m && t.length <= 25) {
                            const key = m[1] + '/' + m[2];
                            if (!seen.has(key)) {
                                seen.add(key);
                                results.push({
                                    raw: t,
                                    month: parseInt(m[1], 10),
                                    day: parseInt(m[2], 10)
                                });
                            }
                        }
                    }
                    return results;
                }""")

                dates_map = {}
                if not available_tabs:
                    body_text = page.inner_text("body")
                    day_showtimes = parse_movix_schedule(body_text)
                    if day_showtimes:
                        dates_map[TODAY_STR] = day_showtimes
                else:
                    for tab in available_tabs:
                        date_str = resolve_date_str(tab["month"], tab["day"])
                        page.evaluate("""(targetRaw) => {
                            const all = Array.from(document.querySelectorAll('*'));
                            const target = all.reverse().find(el => {
                                if (el.offsetParent === null) return false;
                                const t = (el.innerText || '').trim().replace(/\s+/g, '');
                                return t === targetRaw;
                            });
                            if (target) target.click();
                        }""", tab["raw"])
                        page.wait_for_timeout(2500)
                        body_text = page.inner_text("body")
                        day_showtimes = parse_movix_schedule(body_text)
                        if day_showtimes:
                            dates_map[date_str] = day_showtimes
                        print(f"   - {date_str}: {len(day_showtimes)} showtimes")

                if dates_map:
                    first_key = sorted(dates_map.keys())[0]
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "dates": dates_map,
                        "showtimes": dates_map[first_key]
                    }
                    filepath = f"data/movix/{th['id']}.json"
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

