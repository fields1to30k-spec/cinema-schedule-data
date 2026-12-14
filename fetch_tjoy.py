import argparse
from playwright.sync_api import sync_playwright

def main():
    url = "https://eiga.com/theater/12/120102/3204/"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            locale="ja-JP"
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        print("TITLE:", page.title(), flush=True)
        # 日付（MM/DD）を含む要素の周辺HTML構造を2作品分だけ出力
        sample_html = page.evaluate("""() => {
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            const hits = [];
            while ((node = walker.nextNode())) {
                if (/\\d{1,2}\\/\\d{1,2}\\s*[（(][月火水木金土日][）)]/.test(node.nodeValue)) {
                    let el = node.parentElement;
                    for (let i = 0; i < 4 && el && el.parentElement; i++) {
                        el = el.parentElement;
                    }
                    if (el && !hits.includes(el.outerHTML)) {
                        hits.push(el.outerHTML);
                        if (hits.length >= 2) break;
                    }
                }
            }
            return hits.join('\\n=== NEXT BLOCK ===\\n');
        }""")
        print(sample_html[:4000], flush=True)
        browser.close()

if __name__ == "__main__":
    main()
