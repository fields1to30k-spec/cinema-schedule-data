import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(JST).strftime("%Y-%m-%d")

# 標準的なシネコンの最低作品数（10作品未満で警告）
DEFAULT_MIN_MOVIES = 10

# スクリーン数が少ないミニシアター・小規模館の個別しきい値
THEATER_MIN_MOVIES = {
    "渋谷HUMAXシネマ": 3,
    "TOHOシネマズ シャンテ": 4,
    "YEBISU GARDEN CINEMA": 4,
    "ユナイテッド・シネマ アクアシティお台場": 4,
    "旭サンモールシネマ": 4,
    "池袋HUMAXシネマズ": 5,
    "109シネマズプレミアム新宿": 5,
}


def validate_all(strict=False, target_chain=None, check_today=False):
    pattern = f"data/{target_chain}/*.json" if target_chain else "data/*/*.json"
    json_files = sorted(glob.glob(pattern))
    if not json_files:
        print(f"ERROR: {pattern} に一致するJSONファイルが見つかりません。")
        sys.exit(1)

    warnings = []
    errors = []

    header_target = f" [{target_chain}]" if target_chain else ""
    print(f"=== スケジュールデータ検証レポート ({TODAY_STR}){header_target} ===")
    print(f"{'チェーン':<10} | {'劇場名':<28} | {'更新日時':<16} | {'日数':>2} | {'作品数':>4} | {'総回数':>5} | 判定")
    print("-" * 91)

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
        invalid_details = []

        for date_str, shows in dates.items():
            total_showtimes += len(shows)
            for s in shows:
                title = s.get("movieTitle", "")
                s_min = s.get("startMinutes", -1)
                dur = s.get("durationMinutes", -1)
                if not title or not (0 <= s_min <= 1800) or not (1 <= dur <= 480):
                    invalid_items += 1
                    invalid_details.append(f"    詳細: {date_str} / {title} / start={s_min}, dur={dur}")
                else:
                    unique_movies.add(title)

        movie_count = len(unique_movies)
        min_expected = THEATER_MIN_MOVIES.get(theater, DEFAULT_MIN_MOVIES)

        # ステータス判定
        status = "OK"
        if check_today and not str(updated_at).startswith(TODAY_STR):
            status = "WARN(未更新)"
            warnings.append(f"[{chain}] {theater}: updated_at={updated_at} (本日分未反映)")
        elif day_count == 0 or total_showtimes == 0:
            status = "ERROR(0件)"
            errors.append(f"[{chain}] {theater}: スケジュールが0件です")
        elif invalid_items > 0:
            status = f"WARN(不正値{invalid_items}件)"
            warnings.append(f"[{chain}] {theater}: 時間データの異常が {invalid_items} 件あります")
            warnings.extend(invalid_details)
        elif total_showtimes >= 30 and movie_count <= 2:
            status = f"WARN(分離疑い:{movie_count})"
            warnings.append(f"[{chain}] {theater}: 上映{total_showtimes}回に対し作品数が {movie_count} 件のみ（タイトル分離バグ疑い）")
        elif movie_count < min_expected:
            status = f"WARN(作品少:{movie_count})"
            warnings.append(f"[{chain}] {theater}: 作品数が {movie_count} 件しかありません（基準:{min_expected}件以上）")

        print(f"{chain:<10} | {theater:<28} | {str(updated_at):<16} | {day_count:>2} | {movie_count:>4} | {total_showtimes:>5} | {status}")

    print("-" * 91)
    print(f"検証完了: 全 {len(json_files)} 館 / エラー {len(errors)} 件 / 警告 {len(warnings)} 件\n")

    if errors:
        print("【エラー詳細】")
        for e in errors:
            print(f"  - {e}")
    if warnings:
        print("【警告詳細】")
        for w in warnings:
            print(w if w.startswith(" ") else f"  - {w}")

    if strict and (errors or warnings):
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="エラーまたは警告があれば終了コード1を返す")
    parser.add_argument("--chain", type=str, default=None, help="特定のチェーンのみ検証する (例: sunshine)")
    parser.add_argument("--check-today", action="store_true", help="updated_atが本日でない場合にWARN(未更新)を出す")
    args = parser.parse_args()

    validate_all(strict=args.strict, target_chain=args.chain, check_today=args.check_today)
