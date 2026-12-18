import argparse
import concurrent.futures
import csv
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse, urlunparse

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

THEATER_PATTERN = re.compile(
    r"TheaterInfo\(\s*"
    r"chain:\s*'([^']+)',\s*"
    r"id:\s*'([^']+)',\s*"
    r"name:\s*'([^']+)',\s*"
    r"area:\s*'([^']+)',\s*"
    r"officialUrl:\s*'([^']+)',\s*"
    r"\)",
    re.S,
)


def load_theaters(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        text = f.read()
    return [
        {
            "chain": m[0],
            "id": m[1],
            "name": m[2],
            "area": m[3],
            "url": m[4],
        }
        for m in THEATER_PATTERN.findall(text)
    ]


def toggle_www(url):
    p = urlparse(url)
    host = p.netloc
    if host.startswith("www."):
        new_host = host[4:]
    elif host.count(".") <= 2 and not host.startswith(("hlo.",)):
        new_host = "www." + host
    else:
        return None
    return urlunparse((p.scheme, new_host, p.path, p.params, p.query, p.fragment))


def is_ssl_error(exc):
    if isinstance(exc, ssl.SSLError):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, ssl.SSLError)


def probe(url, timeout=12, verify_ssl=True):
    ctx = ssl.create_default_context()
    if not verify_ssl:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ja,en;q=0.8",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            final_url = resp.geturl()
            code = getattr(resp, "status", resp.getcode())
            return ("OK", code, final_url, "")
    except urllib.error.HTTPError as e:
        final_url = e.geturl() if hasattr(e, "geturl") else url
        return (f"HTTP_{e.code}", e.code, final_url, str(e.reason))
    except Exception as e:
        if is_ssl_error(e):
            reason = getattr(e, "reason", e)
            return ("SSL_ERROR", "", "", str(reason))
        reason = getattr(e, "reason", e)
        return ("CONN_ERROR", "", "", str(reason))


def normalize_url(u):
    return (u or "").strip().rstrip("/")


def check_one(item, timeout):
    url = item["url"]
    status, code, final_url, detail = probe(url, timeout=timeout, verify_ssl=True)
    alt_url = ""
    alt_status = ""
    alt_final = ""
    suggestion = ""

    # 検索ページのままになっているプレースホルダーをマーク
    if "tohotheater.jp/theater/find.html" in url:
        status = "PLACEHOLDER"

    if status == "OK" and normalize_url(final_url) != normalize_url(url):
        status = "REDIRECT"
        suggestion = final_url

    # SSLエラー時は、検証オフの遷移先と www. あり/なし の両方を試す
    if status == "SSL_ERROR":
        insecure_st, insecure_code, insecure_final, _ = probe(
            url, timeout=timeout, verify_ssl=False
        )
        if insecure_final:
            alt_final = insecure_final
            detail = f"{detail} | insecure={insecure_st}({insecure_code})->{insecure_final}"

    if status in ("SSL_ERROR", "CONN_ERROR", "HTTP_404"):
        toggled = toggle_www(url)
        if toggled:
            t_st, t_code, t_final, _ = probe(toggled, timeout=timeout, verify_ssl=True)
            alt_url = toggled
            alt_status = f"{t_st}({t_code})" if t_code else t_st
            if t_st == "OK":
                suggestion = t_final or toggled
                alt_final = t_final

    return {
        **item,
        "status": status,
        "http_code": code,
        "final_url": final_url,
        "alt_url": alt_url,
        "alt_status": alt_status,
        "alt_final": alt_final,
        "suggestion": suggestion,
        "detail": detail,
    }


def main():
    parser = argparse.ArgumentParser(description="Check officialUrl entries in lib/config.dart")
    parser.add_argument(
        "--config",
        default="lib/config.dart" if os.path.exists("lib/config.dart") else "config.dart",
        help="Path to config.dart (default: lib/config.dart or config.dart)",
    )
    parser.add_argument("--out", default="url_check_report.csv", help="Output CSV path")
    parser.add_argument("--timeout", type=int, default=12, help="Timeout seconds per request")
    parser.add_argument("--workers", type=int, default=8, help="Parallel worker count")
    parser.add_argument("--all", action="store_true", help="Print OK entries too")
    args = parser.parse_args()

    if not os.path.exists(args.config):
        print(f"ERROR: {args.config} が見つかりません。--config でパスを指定してください。")
        sys.exit(1)

    theaters = load_theaters(args.config)
    print(f"Checking {len(theaters)} URLs from {args.config} ...", flush=True)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(check_one, item, args.timeout) for item in theaters]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())

    # config.dart の順番を維持
    order = {(t["chain"], t["id"]): i for i, t in enumerate(theaters)}
    results.sort(key=lambda r: order.get((r["chain"], r["id"]), 9999))

    fieldnames = [
        "chain", "id", "area", "name", "status", "http_code",
        "url", "final_url", "alt_url", "alt_status", "suggestion", "detail",
    ]
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    problems = [r for r in results if r["status"] != "OK"]
    print(f"\n=== 診断結果: 全 {len(results)} 館 / OK {len(results) - len(problems)} 館 / 要確認 {len(problems)} 館 ===")
    print(f"CSV保存先: {args.out}\n")

    for r in (results if args.all else problems):
        line = f"[{r['status']}] {r['chain']}/{r['id']} ({r['area']} {r['name']}) | {r['url']}"
        if r["suggestion"]:
            line += f"  ==> 候補: {r['suggestion']}"
        elif r["alt_status"]:
            line += f"  | www切替({r['alt_url']}): {r['alt_status']}"
        if r["detail"] and r["status"] in ("SSL_ERROR", "CONN_ERROR"):
            line += f"  | 詳細: {r['detail'][:120]}"
        print(line)

    if any(r["status"] == "HTTP_403" for r in problems):
        print("\n※ HTTP_403 / HTTP_429 はボット対策による拒否で、通常のブラウザでは開ける場合があります。")


if __name__ == "__main__":
    main()
