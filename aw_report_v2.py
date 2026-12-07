"""ActivityWatch 使用分布报告 v2 —— 贴合用户的日常活动。

改进点：
  1. 分类同时看 app + window title + URL 域名（原生只看前两者）
  2. 合并后台音乐 bucket（独立 watcher）
  3. 算法题/写项目/看文档/看短剧/看抖音/健身/饮食/聊天/微信/学习/听音乐/AI 助手
  4. 数据缺失时明确提示，不报一堆 traceback
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

BASE = "http://127.0.0.1:5600/api/0"
AW_QT = r"C:\Users\Administrator\AppData\Local\Programs\ActivityWatch\aw-qt.exe"

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return json.load(r)

# 服务自恢复
try:
    buckets = get("/buckets/")
except Exception:
    print("ActivityWatch 服务未运行，正在自动启动...")
    import os
    os.startfile(AW_QT)
    for _ in range(25):
        time.sleep(1)
        try:
            buckets = get("/buckets/")
            break
        except Exception:
            pass
    else:
        raise SystemExit("启动超时")

# ---- 分类规则：有序，先匹配先归类 ----
# (类别, 匹配 app/title/url 的正则)
RULES = [
    ("算法题",   r"(?i)(leetcode|力扣|nowcoder|牛客|codeforces|atcoder|算法题|刷题|algorithm)"),
    ("看短剧",   r"(?i)(短剧|红果|番茄短剧|short.?drama|iqiyi|爱奇艺|youku|腾讯视频|v\.qq\.com|芒果TV|mgtv|bilibili|哔哩哔哩)"),
    ("看抖音",   r"(?i)(抖音|douyin|tiktok|快手|kuaishou)"),
    ("听音乐",   r"(?i)(kugou|酷狗|cloudmusic|网易云|qqmusic|QQ音乐|spotify|music\.163|y\.qq\.com)"),
    ("微信",     r"(?i)(weixin|wechat|微信|wxwork|企业微信)"),
    ("聊天",     r"(?i)(qq|钉钉|dingtalk|discord|slack|teams|telegram|飞书|feishu|腾讯会议|zoom)"),
    ("健身",     r"(?i)(健身|keep|fitness|workout|gym|strava|咕咚|乐刻|超级猩猩)"),
    ("饮食",     r"(?i)(饮食|外卖|美团|饿了么|meituan|ele\.me|大众点评|dianping|食谱|薄荷健康)"),
    ("写项目",   r"(?i)(pycharm|jetbrains|intellij|vscode|visual studio code|code\.exe|trae|cursor|git bash|windowsterminal|powershell|cmd\.exe|terminal|python|node|npm|git|docker|postman|navicat|datagrip|数据库)"),
    ("看文档",   r"(?i)(pdf|word|wps|typora|notepad|记事本|思源|siyuan|obsidian|语雀|yuque|notion|腾讯文档|docs\.qq\.com|飞书文档|石墨文档|excel|ppt)"),
    ("学习",     r"(?i)(学习|课程|教程|网课|coursera|udemy|慕课|mooc|知乎|掘金|juejin|CSDN|博客|blog|docs|开发文档|api|github|stackoverflow|leshu8)"),
    ("AI 助手",  r"(?i)(workbuddy|chatgpt|claude|deepseek|通义|豆包|kimi|copilot|gemini)"),
    ("网页浏览", r"(?i)(msedge|chrome|firefox|brave|浏览器|browser)"),
]
COMPILED = [(name, re.compile(pat)) for name, pat in RULES]

def categorize(app, title, url=""):
    text = f"{app} {title} {url}"
    for name, rx in COMPILED:
        if rx.search(text):
            return name
    return "其他"

def events(bucket_id):
    try:
        return get(f"/buckets/{bucket_id}/events?limit=100000")
    except Exception:
        return []

def host_of(url):
    h = urllib.parse.urlparse(url).netloc
    return h or (url[:40] if url and url != "?" else "(无网址)")

def fmt(sec):
    if sec < 60:
        return f"{int(sec)}秒"
    if sec < 3600:
        return f"{sec/60:.1f}分钟"
    return f"{sec/3600:.2f}小时"

# ---- 采集各 bucket ----
window_b = next((b for b in buckets if "watcher-window" in b), None)
web_b = next((b for b in buckets if "watcher-web" in b), None)
music_b = next((b for b in buckets if "music" in b.lower()), None)

web_events = events(web_b) if web_b else []
# 建立按时间最近的 URL 映射（用于给窗口事件补 URL）
web_by_ts = sorted(
    [(e.get("timestamp", ""), e.get("data", {})) for e in web_events],
    key=lambda x: x[0],
)

cat_time = defaultdict(float)
app_time = defaultdict(float)
site_time = defaultdict(float)
music_time = defaultdict(float)
total = 0.0

for e in events(window_b) if window_b else []:
    sec = float(e.get("duration") or 0)
    if sec <= 0:
        continue
    d = e.get("data", {})
    app = d.get("app") or "?"
    title = d.get("title") or ""
    # 找同时间段附近的 URL（窗口事件与 web 心跳时间接近）
    url = ""
    ts = e.get("timestamp", "")
    if ts:
        # 二分近似：取时间戳 <= 当前事件且最接近的 web 事件
        lo, hi = 0, len(web_by_ts) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if web_by_ts[mid][0] <= ts:
                url = web_by_ts[mid][1].get("url", "")
                lo = mid + 1
            else:
                hi = mid - 1
    cat = categorize(app, title, url)
    cat_time[cat] += sec
    app_time[app] += sec
    total += sec

for e in web_events:
    sec = float(e.get("duration") or 0)
    if sec > 0:
        site_time[host_of(e.get("data", {}).get("url", ""))] += sec

# 音乐 bucket 单独统计（并行活动，不计入 total）
for e in events(music_b) if music_b else []:
    sec = float(e.get("duration") or 0)
    if sec <= 0:
        continue
    d = e.get("data", {})
    if d.get("status") == "playing":
        music_time[d.get("label", d.get("app", "音乐"))] += sec

print("=" * 60)
print("ActivityWatch 使用分布  " + datetime.now().strftime("%Y-%m-%d %H:%M"))
print("=" * 60)
print(f"窗口监测总时长: {fmt(total)}  |  数据源: {len(buckets)} 个 bucket")

print("\n--- 按活动类别 ---")
for k, v in sorted(cat_time.items(), key=lambda x: -x[1]):
    pct = v / total * 100 if total else 0
    print(f"  {k:10s} {fmt(v):>10s}  {pct:5.1f}%")

print("\n--- 按应用 ---")
for k, v in sorted(app_time.items(), key=lambda x: -x[1])[:15]:
    print(f"  {k[:32]:32s} {fmt(v):>10s}")

print("\n--- 按网站域名 ---")
for k, v in sorted(site_time.items(), key=lambda x: -x[1])[:15]:
    print(f"  {k[:40]:40s} {fmt(v):>10s}")

if music_time:
    print("\n--- 后台音乐（并行活动，未计入总量）---")
    for k, v in sorted(music_time.items(), key=lambda x: -x[1]):
        print(f"  {k:20s} {fmt(v):>10s}")
else:
    print("\n--- 后台音乐 ---")
    print("  暂无数据（后台音乐监测器已就位，播放时会自动记录）")

result = {
    "total_window_sec": total,
    "categories": dict(cat_time),
    "apps": dict(app_time),
    "sites": dict(site_time),
    "music": dict(music_time),
}
with open(r"C:\Users\Administrator\Downloads\aw_report.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print("\n已保存 aw_report.json")
