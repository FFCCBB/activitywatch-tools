import json
import os
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone, timedelta

BASE = "http://127.0.0.1:5600/api/0"
AW_QT = r"C:\Users\Administrator\AppData\Local\Programs\ActivityWatch\aw-qt.exe"

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return json.load(r)

# 服务没在跑就自动拉起，避免 ConnectionRefusedError
try:
    buckets = get("/buckets/")
except Exception:
    print("ActivityWatch 服务未运行，正在自动启动...")
    if not os.path.isfile(AW_QT):
        raise SystemExit("找不到 aw-qt.exe，请重新安装 ActivityWatch")
    os.startfile(AW_QT)
    for _ in range(25):
        time.sleep(1)
        try:
            buckets = get("/buckets/")
            break
        except Exception:
            pass
    else:
        raise SystemExit("启动超时，请运行 py aw_check.py 查看状态")
    print("服务已恢复")

print("BUCKETS:", list(buckets.keys()))

# category rules
cats = get("/settings/categories") or {}
import re
compiled = []
for cid, c in cats.items():
    rule = (c or {}).get("rule") or {}
    if rule.get("type") == "regex" and rule.get("regex"):
        compiled.append((c.get("title", cid), re.compile(rule["regex"], re.I)))

def categorize(app, title):
    text = f"{app} {title}"
    for name, rx in compiled:
        if rx.search(text):
            return name
    return "其他/未分类"

def events(bucket_id, limit=100000):
    try:
        return get(f"/buckets/{bucket_id}/events?limit={limit}")
    except Exception as e:
        print("ERR events", bucket_id, e)
        return []

def durations(evs):
    """Use the duration field carried by each event."""
    out = []
    for e in evs:
        sec = float(e.get("duration") or 0)
        if sec > 0:
            out.append((sec, e.get("data", {})))
    return out

window_bucket = next((b for b in buckets if "watcher-window" in b), None)
web_bucket = next((b for b in buckets if "watcher-web" in b), None)

app_time = defaultdict(float)
cat_time = defaultdict(float)
total = 0.0
window_spans = durations(events(window_bucket)) if window_bucket else []

for sec, d in window_spans:
    app = d.get("app") or "unknown"
    title = d.get("title") or ""
    app_time[app] += sec
    cat_time[categorize(app, title)] += sec
    total += sec

site_time = defaultdict(float)
web_spans = durations(events(web_bucket)) if web_bucket else []
for sec, d in web_spans:
    url = d.get("url") or ""
    title = d.get("title") or ""
    from urllib.parse import urlparse
    host = urlparse(url).netloc or url[:40] or "(unknown)"
    site_time[host] += sec

def fmt_human(sec):
    if sec < 60:
        return f"{int(sec)}秒"
    if sec < 3600:
        return f"{sec/60:.1f}分钟"
    return f"{sec/3600:.2f}小时"

print("\n=== SUMMARY ===")
print("window tracked:", fmt_human(total), "from", len(window_spans), "spans")
print("\n--- BY CATEGORY ---")
for k, v in sorted(cat_time.items(), key=lambda x: -x[1]):
    pct = v/total*100 if total else 0
    print(f"{k:12s} {fmt_human(v):>10s}  {pct:5.1f}%")
print("\n--- BY APP ---")
for k, v in sorted(app_time.items(), key=lambda x: -x[1])[:20]:
    pct = v/total*100 if total else 0
    print(f"{k[:40]:40s} {fmt_human(v):>10s}  {pct:5.1f}%")
print("\n--- BY SITE ---")
for k, v in sorted(site_time.items(), key=lambda x: -x[1])[:20]:
    print(f"{k[:50]:50s} {fmt_human(v)}")

result = {
    "total_window_sec": total,
    "categories": dict(cat_time),
    "apps": dict(app_time),
    "sites": dict(site_time),
}
with open(r"C:\Users\Administrator\Downloads\aw_report.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print("\nSaved aw_report.json")
