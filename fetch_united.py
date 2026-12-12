import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")
TODAY_MD = f"{NOW_JST.month}/{NOW_JST.day}"

UNITED_THEATERS = [
    # 千葉県
    {"eiga_path": "/theater/12/120102/3156/", "id": "makuhari", "name": "ユナイテッド・シネマ 幕張", "area": "千葉"},
    {"eiga_path": "/theater/12/120201/3293/", "id": "matsudo", "name": "ユナイテッド・シネマ テラスモール松戸", "area": "千葉"},
    # 東京都
    {"eiga_path": "/theater/13/130708/3079/", "id": "toyosu", "name": "ユナイテッド・シネマ 豊洲", "area": "東京"},
    {"eiga_path": "/theater/13/130702/3273/", "id": "odaiba", "name": "ユナイテッド・シネマ アクアシティお台場", "area": "東京"},
    {"eiga_path": "/theater/13/130602/3057/", "id": "toshimaen", "name": "ユナイテッド・シネマ としまえん", "area": "東京"},
    {"eiga_path": "/theater/13/130608/3261/", "id": "ebisu", "name": "YEBISU GARDEN CINEMA", "area": "東京"},
    # 神奈川県
    {"eiga_path": "/theater/14/140102/3324/", "id": "minatomirai", "name": "ローソン・ユナイテッドシネマ STYLE-S みなとみらい", "area": "神奈川"},
    {"eiga_path": "/theater/14/140302/3141/", "id": "hiratsuka", "name": "シネプレックス平塚", "area": "神奈川"},
    # 埼玉県
    {"eiga_path": "/theater/11/110101/3181/", "id": "urawa", "name": "ユナイテッド・シネマ 浦和", "area": "埼玉"},
    {"eiga_path": "/theater/11/110205/3189/", "id": "kasukabe", "name": "ユナイテッド・シネマ 春日部", "area": "埼玉"},
    {"eiga_path": "/theater/11/110306/3200/", "id": "iruma", "name": "ユナイテッド・シネマ 入間", "area": "埼玉"},
    {"eiga_path": "/theater/11/110304/3198/", "id": "niza", "name": "ユナイテッド・シネマ 新座", "area": "埼玉"},
    {"eiga_path": "/theater/11/110305/3197/", "id": "wakaba", "name": "ユナイテッド・シネマ わかば", "area": "埼玉"},
    {"eiga_path": "/theater/11/110307/3199/", "id": "minamifuruya", "name": "ユナイテッド・シネマ ウニクス南古谷", "area": "埼玉"},
    {"eiga_path": "/theater/11/110203/3186/", "id": "satte", "name": "シネプレックス幸手", "area": "埼玉"},
    {"eiga_path": "/theater/11/110204/3188/", "id": "kamisato", "name": "ユナイテッド・シネマ ウニクス上里", "area": "埼玉"},
    {"eiga_path": "/theater/11/110209/3320/", "id": "chichibu", "name": "ユナイテッド・シネマ ウニクス秩父", "area": "埼玉"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def extract_eigacom_via_dom(page, today_md):
    raw_items = page.evaluate("""(todayMd) => {
        const results = [];
        const tables = Array.from(document.querySelectorAll('table'));

        const isNoiseText = (t) => {
            if (!t) return true;
            if (/^(作品情報を見る|作品情報|レビュー|予告編|フォトギャラリー|ニュース|特集|インタビュー|チェックイン|Filmarks|映画\\.com|コピー|印刷|すべてのスケジュールを見る|ユナイテッド・シネマ.*|ローソン・ユナイテッドシネマ.*|シネプレックス.*|YEBISU.*|映画館情報・割引情報|映画\\.com注目特集|国内映画ランキング|注目作品ランキング)$/.test(t)) return true;
            if (/^\\d+\\.\\d+$/.test(t)) return true;
            return false;
        };

        for (const table of tables) {
            const tableText = table.innerText || '';
            if (!/\\d{1,2}:\\d{2}/.test(tableText)) continue;

            let targetCol = 0;
            const ths = Array.from(table.querySelectorAll('th'));
            if (ths.length > 0) {
                const idx = ths.findIndex(th => (th.innerText || '').includes(todayMd));
                if (idx >= 0) targetCol = idx;
            }

            let title = '';
            let metaLines = [];
            let cur = table;

            while (cur && cur !== document.body) {
                let prev = cur.previousElementSibling;
                while (prev) {
                    const headings = prev.matches('h2, h3, h4')
                        ? [prev]
                        : Array.from(prev.querySelectorAll('h2, h3, h4'));

                    if (headings.length > 0) {
                        for (let i = headings.length - 1; i >= 0; i--) {
                            const hText = (headings[i].innerText || '').trim();
                            if (!isNoiseText(hText)) {
                                title = hText;
                                break;
                            }
                        }
                    }

                    if (title) {
                        metaLines.unshift(prev.innerText || '');
                        break;
                    } else {
                        metaLines.unshift(prev.innerText || '');
                    }
                    prev = prev.previousElementSibling;
                }
                if (title) break;
                cur = cur.parentElement;
            }

            if (!title) continue;

            const rows = Array.from(table.querySelectorAll('tr'));
            const cellItems = [];
            for (const row of rows) {
                const tds = Array.from(row.querySelectorAll('td'));
                const rowTh = row.querySelector('th');
                const rowHeader = rowTh ? (rowTh.innerText || '').trim() : '';
                if (tds.length > targetCol) {
                    cellItems.push({
                        text: tds[targetCol].innerText || '',
                        rowHeader: rowHeader
                    });
                }
            }

            results.push({
                title: title,
                metaText: metaLines.join('\\n'),
                cellItems: cellItems
            });
        }
        return results;
    }""", today_md)

    def detect_specs(text):
        norm = (
            text.replace("Ｔ", "T")
            .replace("ｔ", "t")
            .replace("－", "-")
            .replace("ー", "-")
            .replace("―", "-")
            .replace("‐", "-")
            .lower()
        )
        found = []
        if "dolby cinema" in norm or "ドルビーシネマ" in text:
            found.append("Dolby Cinema")
        if "dolby atmos" in norm or "atmos" in norm or "ドルビーアトモス" in text or "アトモス" in text:
            found.append("Dolby Atmos")
        if "imax" in norm:
            found.append("IMAX")
        if "screenx" in norm or "screen x" in norm:
            found.append("ScreenX")
        if "t-lex" in norm or "t-rex" in norm or "tlex" in norm or "trex" in norm:
            found.append("T-LEX")
        if "4dx" in norm:
            found.append("4DX")
        if "mx4d" in norm:
            found.append("MX4D")
        if "3d" in norm:
            found.append("3D")
        if "字幕" in text:
            found.append("字幕")
        if "吹替" in text or "吹き替え" in text:
            found.append("吹替")
        return found

    showtimes = []
    for item in raw_items:
        title = item["title"].strip()
        meta = item["metaText"]

        dur_match = re.search(r"(\d{2,3})\s*分", meta)
        duration = int(dur_match.group(1)) if dur_match else 115
        base_specs = detect_specs(meta)

        for cell in item["cellItems"]:
            c_text = cell["text"]
            row_header = cell["rowHeader"]
            cell_specs = detect_specs(c_text + " " + row_header)
            merged_specs = list(dict.fromkeys(base_specs + cell_specs))
            screen_label = "・".join(merged_specs) if merged_specs else "上映回"

            for m in re.finditer(r"(\d{1,2}:\d{2})(?:\s*[~～〜-]\s*(\d{1,2}:\d{2}))?", c_text):
                s_min = time_to_minutes(m.group(1))
                if m.group(2):
                    e_min = time_to_minutes(m.group(2))
                    if e_min < s_min:
                        e_min += 24 * 60
                    dur = e_min - s_min
                else:
                    dur = duration

                showtimes.append({
                    "movieTitle": title,
                    "screen": screen_label,
                    "startMinutes": s_min,
                    "durationMinutes": dur
                })

    return showtimes

def build_eigacom_url(path):
    host = "eiga" + "." + "com"
    return "https://" + host + path

def main():
    os.makedirs("data/united", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        for th in UNITED_THEATERS:
            url = build_eigacom_url(th["eiga_path"])
            print(f"Fetching {th['name']} ({url})...")
            page = context.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ["image", "media", "font"]
                       or any(ad in route.request.url for ad in ["google-analytics", "googletagmanager", "doubleclick", "facebook", "criteo", "yahoo"])
                       else route.continue_())
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

                showtimes = extract_eigacom_via_dom(page, TODAY_MD)
                print(f" -> Parsed {len(showtimes)} showtimes.")

                if showtimes:
                    output = {
                        "theater": th["name"],
                        "area": th["area"],
                        "updated_at": TODAY_STR,
                        "showtimes": showtimes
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
