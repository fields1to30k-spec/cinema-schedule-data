import re
from playwright.sync_api import sync_playwright

PREFS = {
    "11": "埼玉",
    "12": "千葉",
    "13": "東京",
    "14": "神奈川",
}

TARGETS = [
    "T・ジョイ蘇我",
    "新宿バルト9",
    "T・ジョイ PRINCE 品川",
    "T・ジョイ SEIBU 大泉",
    "横浜ブルク13",
    "T・ジョイ横浜",
    "こうのすシネマ",
    "T・ジョイ エミテラス所沢",
]

def norm(s):
    return re.sub(r"[\s・．.－-]", "", s).lower()

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()

        found_urls = {}
        for code, pref_name in PREFS.items():
            url = f"https://eiga.com/theater/{code}/"
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)

            links = page.evaluate("""() => {
                return Array.from(document.querySelectorAll("a[href*='/theater/']")).map(a => ({
                    href: a.getAttribute('href'),
                    text: (a.innerText || '').trim()
                }));
            }""")

            for item in links:
                href = item["href"] or ""
                if not re.search(r"/theater/\d+/\d+/\d+/?$", href):
                    continue
                t_norm = norm(item["text"])
                for target in TARGETS:
                    if norm(target) in t_norm or t_norm in norm(target):
                        full = href if href.startswith("http") else f"https://eiga.com{href}"
                        found_urls[target] = (full, item["text"])

        print("=== 発見された最新URL一覧 ===", flush=True)
        for target in TARGETS:
            print(f"  {target}: {found_urls.get(target, 'NOT FOUND')}", flush=True)

        # 新宿バルト9のページを開いて、作品ブロックのHTML構造を1つ出力
        if "新宿バルト9" in found_urls:
            shinjuku_url = found_urls["新宿バルト9"][0]
            page.goto(shinjuku_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)
            print(f"\n=== 新宿バルト9 ページタイトル: {page.title()} ===", flush=True)
            movie_block_html = page.evaluate("""() => {
                // /movie/ リンクを含む最初のスケジュールブロックを探す
                const link = document.querySelector("a[href*='/movie/']");
                if (!link) return "NO MOVIE LINK";
                let el = link.parentElement;
                for (let i = 0; i < 5 && el && el.parentElement; i++) {
                    if (el.innerText && el.innerText.includes(':')) {
                        return el.outerHTML;
                    }
                    el = el.parentElement;
                }
                return link.parentElement.outerHTML;
            }""")
            print(movie_block_html[:3500], flush=True)

        browser.close()

if __name__ == "__main__":
    main()
