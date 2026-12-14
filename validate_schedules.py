import glob
import json
import os
import sys
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(JST).strftime("%Y-%m-%d")

# 最低限期待する作品数のしきい値（これ未満だと「取得漏れ疑い」として警告）
MIN_EXPECTED_MOVIES = 15

def validate_all(strict=False):
    json_files = sorted(glob.glob("data/*/*.json"))
    if not json_files:
        print("ERROR: data/ 配下にJSONファイルが見つかりません。")
        sys.exit(1)

    warnings = []
    errors = []

    print(f"=== スケジュールデータ検証レポート ({TODAY_STR}) ===")
    print(f"{'チェーン':<10} | {'劇場名':<28} | {'更新日':<10} | {'日数':>2} | {'作品数':>4} | {'総回数':>5} | 判定")
    print("-" * 85)

    for path in json_files:
        chain = os.path.basename(os.path.dirname(path))
        filename = os.path.basename(path)

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            errors.append(f"[{chain}/{filename}] JSON読み込みエラー: {e}")
            continue

        theater = data.get("theater", filename)
        updated_at = data.get("updated_at", "不明")
        dates = data.get("dates", {})
        day_count = len(dates)

        # 全日程のユニーク作品数と総上映回数を集計
        unique_movies = set()
        total_showtimes = 0
        invalid_items = 0

        for date_str, shows in dates.items():
            total_showtimes += len(shows)
            for s in shows:
                title = s.get("movieTitle", "")
                s_min = s.get("startMinutes", -1)
                dur = s.get("durationMinutes", -1)
                if not title or not (0 <= s_min <= 1800) or not (20 <= dur <= 360):
                    invalid_items += 1
                else:
                    unique_movies.add(title)

        movie_count = len(unique_movies)

        # ステータス判定
        status = "OK"
        if updated_at != TODAY_STR:
            status = "WARN(未更新)"
            warnings.append(f"[{chain}] {theater}: updated_at={updated_at} (本日分未反映)")
        elif day_count == 0 or total_showtimes == 0:
            status = "ERROR(0件)"
            errors.append(f"[{chain}] {theater}: スケジュールが0件です")
        elif invalid_items > 0:
            status = f"WARN(不正値{invalid_items}件)"
            warnings.append(f"[{chain}] {theater}: 時間データの異常が {invalid_items} 件あります")
        elif movie_count < MIN_EXPECTED_MOVIES:
            status = f"WARN(作品少:{movie_count})"
            warnings.append(f"[{chain}] {theater}: 作品数が {movie_count} 件しかありません（取得漏れ疑い）")

        print(f"{chain:<10} | {theater:<28} | {updated_at:<10} | {day_count:>2} | {movie_count:>4} | {total_showtimes:>5} | {status}")

    print("-" * 85)
    print(f"検証完了: 全 {len(json_files)} 館 / エラー {len(errors)} 件 / 警告 {len(warnings)} 件\n")

    if errors:
        print("【エラー詳細】")
        for e in errors:
            print(f"  - {e}")
    if warnings:
        print("【警告詳細】")
        for w in warnings:
            print(f"  - {w}")

    if strict and (errors or warnings):
        sys.exit(1)

if __name__ == "__main__":
    # --strict を付けて実行すると警告やエラー時にGitHub Actionsを失敗ステータスにする
    strict_mode = "--strict" in sys.argv
    validate_all(strict=strict_mode)
