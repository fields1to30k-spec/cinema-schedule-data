import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

JST = timezone(timedelta(hours=9))

THEATERS = [
    {"id": "narita", "name": "成田HUMAXシネマズ", "area": "千葉", "url": "https://eiga.com/theater/12/120501/3179/"},
    {"id": "ikebukuro", "name": "池袋HUMAXシネマズ", "area": "東京", "url": "https://eiga.com/theater/13/130501/3051/"},
    {"id": "shibuya", "name": "渋谷HUMAXシネマ", "area": "東京", "url": "https://eiga.com/theater/13/130301/3041/"},
    {"id": "yokosuka", "name": "横須賀HUMAXシネマズ", "area": "神奈川", "url": "https://eiga.com/theater/14/140306/3305/"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


def fetch_html(url: str) -> str:
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=20) as res:
        return res.read().decode("utf-8", errors="ignore")


def parse_schedule(html: str, theater: dict) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    schedules_by_date = {}

    date_tabs = soup.select(".theater-schedule-nav li, .schedule-tab li, [data-date]")
    available_dates = []
    for tab in date_tabs:
        d = tab.get("data-date") or tab.get("id", "")
        m = re.search(r"(20\d{2})[-/]?(\d{2})[-/]?(\d{2})", d)
        if m:
            available_dates.append(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")

    if not available_dates:
        today = datetime.now(JST).date()
        available_dates = [(today + timedelta(days=i)).isoformat() for i in range(7)]

    movie_blocks = soup.select(".theater-movie-item, .movie-schedule-block, section.movie")
    for block in movie_blocks:
        title_el = block.select_one("h2, h3, .movie-title, .title")
        if not title_el:
            continue
        title = title_el.get_text(strip=True)

        format_tags = [el.get_text(strip=True) for el in block.select(".format, .spec, .label")]
        spec = " / ".join(dict.fromkeys(t for t in format_tags if t))

        day_cols = block.select(".schedule-day, .day-column, td[data-date]")
        if day_cols:
            for idx, col in enumerate(day_cols):
                d_attr = col.get("data-date")
                if d_attr and re.match(r"\d{4}-\d{2}-\d{2}", d_attr):
                    date_str = d_attr[:10]
                elif idx < len(available_dates):
                    date_str = available_dates[idx]
                else:
                    continue

                times = []
                for t_el in col.select(".time, .showtime, a, span"):
                    txt = t_el.get_text(" ", strip=True)
                    m = re.search(r"(\d{1,2}:\d{2})\s*[〜~-]\s*(\d{1,2}:\d{2})", txt)
                    if m:
                        times.append({
                            "start": m.group(1).zfill(5),
                            "end": m.group(2).zfill(5),
                            "spec": spec,
                        })
                    else:
                        m_single = re.search(r"\b(\d{1,2}:\d{2})\b", txt)
                        if m_single and "終了" not in txt:
                            times.append({
                                "start": m_single.group(1).zfill(5),
                                "end": "",
                                "spec": spec,
                            })

                if times:
                    schedules_by_date.setdefault(date_str, []).append({
                        "title": title,
                        "spec": spec,
                        "times": times,
                    })

    return {
        "chain": "humax",
        "id": theater["id"],
        "name": theater["name"],
        "area": theater["area"],
        "updated_at": datetime.now(JST).isoformat(),
        "schedules": schedules_by_date,
    }


def main():
    out_dir = os.path.join("data", "humax")
    os.makedirs(out_dir, exist_ok=True)

    for theater in THEATERS:
        try:
            html = fetch_html(theater["url"])
            data = parse_schedule(html, theater)
            out_path = os.path.join(out_dir, f"{theater['id']}.json")
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"[OK] {theater['name']} -> {out_path}")
        except Exception as e:
            print(f"[ERROR] {theater['name']}: {e}")
        time.sleep(1.0)


if __name__ == "__main__":
    main()
