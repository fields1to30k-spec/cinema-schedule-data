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

def parse_eigacom_schedule(body_text):
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    showtimes = []

    # 映画.comは週間スケジュール表になっており、各作品ごとに
    # [作品名] -> [作品名（重複行）] -> [仕様・上映時間(例: Dolby Cinema 135分 G ...)] -> [12/12] -> [（土）] ... の構造を持つ
    i = 0
    while i < len(lines):
        line = lines[i]

        # ページのフッター付近（劇場情報セクション）に到達したら終了
        if line.startswith("※上映時間・作品が変更になる場合があります") or line.startswith("住所 "):
            break

        # 「12/12」の直後が「（土）」などの曜日表記になっている箇所＝週間表のヘッダ開始位置を検出
        if re.match(r"^\d{1,2}/\d{1,2}$", line) and i + 1 < len(lines) and re.match(r"^[\(（][月火水木金土日][\)）]$", lines[i + 1]):
            # 1. ヘッダ直前の行から「作品名」「仕様（Dolby Cinema等）」「本編時間（〇〇分）」を逆算して取得
            duration = 120
            spec = ""
            title = None

            meta_line = lines[i - 1] if i >= 1 else ""
            dur_match = re.search(r"(\d+)\s*分", meta_line)
            if dur_match:
                duration = int(dur_match.group(1))
                # 「Dolby Cinema 135分 G ...」のように分数の前に上映方式が付いている場合はスクリーン欄に表示
                before_dur = meta_line[:dur_match.start()].strip()
                if before_dur:
                    spec = before_dur
                if i >= 2:
                    title = lines[i - 2]
            else:
                # 分数表記がない作品（例: 「G」のみ等）
                if re.match(r"^(G|PG12|R15\+|R18\+)$", meta_line) and i >= 2:
                    title = lines[i - 2]
                else:
                    title = meta_line

            # 2. 週間ヘッダ（例: 12/12 (土) 〜 12/17 (木)）の列数と、本日が何列目(0始まり)かを確認
            col_dates = []
            j = i
            while j + 1 < len(lines) and re.match(r"^\d{1,2}/\d{1,2}$", lines[j]) and re.match(r"^[\(（][月火水木金土日][\)）]$", lines[j + 1]):
                col_dates.append(lines[j])
                j += 2

            target_col = 0
            if TODAY_MD in col_dates:
                target_col = col_dates.index(TODAY_MD)

            # 3. 週間ヘッダの直後から「すべてのスケジュールを見る」までが各日の上映時間リスト
            # 映画.comでは各日付セルごとに「8:10 10:25 ... 26:20～28:30」のように連続して並ぶ
            day_slots = [[] for _ in range(len(col_dates))]
            current_day_idx = 0

            while j < len(lines) and lines[j] != "すべてのスケジュールを見る":
                slot_line = lines[j]
                # 開始時刻（例: 8:10 または 26:20～28:30）を抽出
                m_time = re.match(r"^(\d{1,2}:\d{2})(?:[~～〜-](\d{1,2}:\d{2}))?$", slot_line)
                if m_time and current_day_idx < len(col_dates):
                    s_min = time_to_minutes(m_time.group(1))
                    # 「26:20～28:30」のように終了時刻が明記されている場合は、その日の最後の枠の合図
                    if m_time.group(2):
                        e_min = time_to_minutes(m_time.group(2))
                        if e_min < s_min:
                            e_min += 24 * 60
                        actual_dur = e_min - s_min
                        day_slots[current_day_idx].append((s_min, actual_dur))
                        current_day_idx += 1
                    else:
                        day_slots[current_day_idx].append((s_min, duration))
                j += 1

            # 4. 本日分のスロットを結果に追加
            if title and target_col < len(day_slots):
                screen_label = spec if spec else "上映回"
                for s_min, dur in day_slots[target_col]:
                    showtimes.append({
                        "movieTitle": title,
                        "screen": screen_label,
                        "startMinutes": s_min,
                        "durationMinutes": dur
                    })

            i = j + 1
            continue

        i += 1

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

                body_text = page.evaluate("() => document.body.innerText")
                showtimes = parse_eigacom_schedule(body_text)
                print(f" -> Parsed {len(showtimes)} showtimes.")

                if not showtimes:
                    sample = [l.strip() for l in body_text.splitlines() if l.strip()][:20]
                    print(f" -> Debug sample lines: {sample}")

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
