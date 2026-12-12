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

        const isNoiseText = (t) => {
            if (!t) return true;
            if (/^(作品情報を見る|作品情報|レビュー|予告編|フォトギャラリー|ニュース|特集|インタビュー|チェックイン|Filmarks|映画\\.com|コピー|印刷|すべてのスケジュールを見る|T・ジョイ.*|新宿バルト.*|横浜ブルク.*|こうのすシネマ|映画館情報・割引情報|映画\\.com注目特集|国内映画ランキング|注目作品ランキング)$/.test(t)) return true;
            if (/^\\d+\\.\\d+$/.test(t)) return true;
            return false;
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

            // 2. テーブルの直前の見出し(h2/h3/h4)をDOMツリー上で逆順に遡って特定する
            // （再上映作品で「作品情報を見る」リンクが無い場合でも、直近の h2 が確実に作品タイトルになる）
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
                        // 後ろ側にある見出しから確認
                        for (let i = headings.length - 1; i >= 0; i--) {
                            const hText = (headings[i].innerText || '').trim();
                            if (!isNoiseText(hText)) {
                                title = hText;
                                break;
                            }
                        }
                    }

                    if (title) {
                        // 見出しのコンテナ内テキスト（公開日・分数・ScreenX等の仕様）も取得
                        metaLines.unshift(prev.innerText || '');
                        break;
                    } else {
                        // 見出しに到達するまでの兄弟要素（例：同一作品内の「ScreenX Dolby Atmos」テーブル見出し等）も収集
                        metaLines.unshift(prev.innerText || '');
                    }
                    prev = prev.previousElementSibling;
                }
                if (title) break;
                cur = cur.parentElement;
            }

            if (!title) continue;

            // 3. 本日の列の各行(tr)からセルテキストと行見出しを取得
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

        # 分数の記載がない再上映作品などはデフォルト115分
        dur_match = re.search(r"(\d{2,3})\s*分", meta)
        duration = int(dur_match.group(1)) if dur_match else 115

        # テーブル直前の仕様ラベル（例：魔法使いの夜の「ScreenX Dolby Atmos」や「字幕」「吹替」）
        # ※作品タイトル直下の通常版メタ情報と、2つ目テーブル直前の特殊仕様ラベルを区別するため
        # metaLinesのうちテーブル直近の仕様行も優先的に検出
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
