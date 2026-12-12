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
    # ブラウザのDOM構造を直接解析して、各作品テーブルから本日列のスケジュールを抽出
    raw_items = page.evaluate("""(todayMd) => {
        const results = [];
        const tables = Array.from(document.querySelectorAll('table'));

        for (const table of tables) {
            // テーブル内に時刻表記 (例: 10:30) が含まれるものだけ対象にする
            const tableText = table.innerText || '';
            if (!/\\d{1,2}:\\d{2}/.test(tableText)) continue;

            // 1. 本日の列インデックスを特定（thに日付があれば一致する列、なければ0列目）
            let targetCol = 0;
            const ths = Array.from(table.querySelectorAll('th'));
            if (ths.length > 0) {
                const idx = ths.findIndex(th => (th.innerText || '').includes(todayMd));
                if (idx >= 0) targetCol = idx;
            }

            // 2. テーブルの親要素や直前の兄弟要素を辿って作品名・上映時間・仕様を取得
            let title = '';
            let metaText = '';
            let container = table.parentElement;
            for (let depth = 0; depth < 5 && container; depth++) {
                // 作品ページへのリンク (/movie/数字) を探す
                const movieLinks = Array.from(container.querySelectorAll('a[href*="/movie/"]'))
                    .map(a => (a.innerText || '').trim())
                    .filter(t => t.length > 0 && !/^(作品情報|レビュー|予告編|フォトギャラリー|ニュース)$/.test(t));

                if (movieLinks.length === 1) {
                    title = movieLinks[0];
                    metaText = container.innerText || '';
                    break;
                } else if (movieLinks.length > 1) {
                    // 複数作品を含む大きな親コンテナまで遡ってしまった場合は、テーブル直前の要素から探す
                    let prev = table.previousElementSibling;
                    while (prev) {
                        const link = prev.querySelector('a[href*="/movie/"]') || (prev.matches('a[href*="/movie/"]') ? prev : null);
                        if (link && link.innerText.trim()) {
                            title = link.innerText.trim();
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

            // 3. テーブルの各行(tr)から targetCol 番目のセル(td)のテキストを取得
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

        # 本編時間の抽出（例: 119分）
        dur_match = re.search(r"(\d{2,3})\s*分", meta)
        duration = int(dur_match.group(1)) if dur_match else 120

        # 上映仕様の抽出（Dolby Cinema / IMAX / 4DX / MX4D / 字幕 / 吹替 などがあれば表示）
        specs = []
        for kw in ["Dolby Cinema", "Dolby Atmos", "IMAX", "4DX", "MX4D", "SCREENX", "3D", "字幕", "吹替"]:
            if kw in meta and kw not in title:
                specs.append(kw)
        screen_label = "・".join(dict.fromkeys(specs)) if specs else "上映回"

        # セル内のすべての時刻（例: 8:10 や 26:20～28:30）を抽出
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

                if not showtimes:
                    # デバッグ用: ページ内のtable数と最初のtableのHTML断片を確認
                    debug_info = page.evaluate("""() => {
                        const tables = document.querySelectorAll('table');
                        return {
                            tableCount: tables.length,
                            firstTableHtml: tables.length > 0 ? tables[0].outerHTML.slice(0, 400) : 'none'
                        };
                    }""")
                    print(f" -> Debug DOM info: {debug_info}")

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
