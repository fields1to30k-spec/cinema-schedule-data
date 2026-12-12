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

# 関東圏のT・ジョイ / バルト9系列一覧（映画.comの劇場ページURLパス）
TJOY_THEATERS = [
    # 東京都
    {"eiga_path": "/theater/13/130201/3016/", "id": "shinjuku_wald9", "name": "新宿バルト9", "area": "東京"},
    {"eiga_path": "/theater/13/130703/3080/", "id": "shinagawa", "name": "T・ジョイ PRINCE 品川", "area": "東京"},
    {"eiga_path": "/theater/13/130601/3074/", "id": "oizumi", "name": "T・ジョイ SEIBU 大泉", "area": "東京"},
    # 神奈川県
    {"eiga_path": "/theater/14/140102/3242/", "id": "yokohama_burg13", "name": "横浜ブルク13", "area": "神奈川"},
    {"eiga_path": "/theater/14/140105/3304/", "id": "yokohama", "name": "T・ジョイ横浜", "area": "神奈川"},
    # 千葉県
    {"eiga_path": "/theater/12/120104/3155/", "id": "soga", "name": "T・ジョイ蘇我", "area": "千葉"},
    # 埼玉県
    {"eiga_path": "/theater/11/110313/3327/", "id": "tokorozawa", "name": "T・ジョイ エミテラス所沢", "area": "埼玉"},
    {"eiga_path": "/theater/11/110208/3254/", "id": "kounosu", "name": "こうのすシネマ", "area": "埼玉"},
]

def time_to_minutes(t_str):
    h, m = map(int, t_str.split(":"))
    return h * 60 + m

def extract_eigacom_via_dom(page, today_md):
    raw_items = page.evaluate("""(todayMd) => {
        const results = [];
        const tables = Array.from(document.querySelectorAll('table'));

        // 「作品情報を見る」やレビュー等のナビゲーション文言を除外するヘルパー
        const isNoiseText = (t) => {
            if (!t) return true;
            if (/^(作品情報を見る|作品情報|レビュー|予告編|フォトギャラリー|ニュース|特集|インタビュー|チェックイン|Filmarks|映画\\.com)$/.test(t)) return true;
            if (/^\\d+\\.\\d+$/.test(t)) return true; // 評価点数 (3.8 など)
            return false;
        };

        const extractTitleFromElement = (el) => {
            if (!el) return '';
            // 1. 見出しタグ (h2, h3, h4) 内のテキストやリンクを最優先
            const headings = Array.from(el.querySelectorAll('h2, h3, h4'));
            for (const h of headings) {
                const txt = (h.innerText || '').trim();
                if (!isNoiseText(txt)) return txt;
            }
            // 2. /movie/数字/ へのリンクのうち、ノイズ文言を除いた最初のもの
            const links = Array.from(el.querySelectorAll('a[href*="/movie/"]'));
            for (const a of links) {
                const txt = (a.innerText || '').trim();
                if (!isNoiseText(txt)) return txt;
            }
            return '';
        };

        for (const table of tables) {
            const tableText = table.innerText || '';
            if (!/\\d{1,2}:\\d{2}/.test(tableText)) continue;

            // 1. 本日の列インデックスを特定
            let targetCol = 0;
            const ths = Array.from(table.querySelectorAll('th'));
            if (ths.length > 0) {
                const idx = ths.findIndex(th => (th.innerText || '').includes(todayMd));
                if (idx >= 0) targetCol = idx;
            }

            // 2. テーブルの親コンテナまたは直前の兄弟要素から正しい作品名を取得
            let title = '';
            let metaText = '';
            let container = table.parentElement;

            for (let depth = 0; depth < 5 && container; depth++) {
                // コンテナ内のユニークな作品ID (/movie/12345/) の数を数える
                const movieIds = new Set(
                    Array.from(container.querySelectorAll('a[href*="/movie/"]'))
                        .map(a => {
                            const m = a.getAttribute('href').match(/\\/movie\\/(\\d+)/);
                            return m ? m[1] : null;
                        })
                        .filter(Boolean)
                );

                if (movieIds.size === 1) {
                    title = extractTitleFromElement(container);
                    metaText = container.innerText || '';
                    if (title) break;
                } else if (movieIds.size > 1) {
                    // 複数作品を含む親まで到達した場合は、テーブルの直前の兄弟要素を遡って探す
                    let prev = table.previousElementSibling;
                    while (prev) {
                        const found = extractTitleFromElement(prev);
                        if (found) {
                            title = found;
                            metaText = (prev.innerText || '') + '\\n' + (prev.previousElementSibling ? prev.previousElementSibling.innerText : '');
                            break;
                        }
                        metaText = (prev.innerText || '') + '\\n' + metaText;
                        prev = prev.previousElementSibling;
                    }
                    break;
                }
                container = container.parentElement;
            }

            if (!title) continue;

            // 3. 本日の列のセルテキストを抽出
            const rows = Array.from(table.querySelectorAll('tr'));
            const cellTexts = [];
            for (const row of rows) {
                const tds = Array.from(row.querySelectorAll('td'));
                if (tds.length > targetCol) {
                    cellTexts.push(tds[targetCol].innerText || '');
                }
            }

            results.push({
                title: title,
                metaText: metaText,
                cellTexts: cellTexts
            });
        }
        return results;
    }""", today_md)

    showtimes = []
    for item in raw_items:
        title = item["title"].strip()
        meta = item["metaText"]

        dur_match = re.search(r"(\d{2,3})\s*分", meta)
        duration = int(dur_match.group(1)) if dur_match else 120

        specs = []
        for kw in ["Dolby Cinema", "Dolby Atmos", "IMAX", "4DX", "MX4D", "SCREENX", "3D", "字幕", "吹替"]:
            if kw in meta and kw not in title:
                specs.append(kw)
        screen_label = "・".join(dict.fromkeys(specs)) if specs else "上映回"

        for c_text in item["cellTexts"]:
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
    os.makedirs("data/tjoy", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ja-JP"
        )

        for th in TJOY_THEATERS:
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
                    filepath = f"data/tjoy/{th['id']}.json"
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
