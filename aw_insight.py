"""ActivityWatch 洞察视图 —— 本地数据服务。

启动：py aw_insight.py
然后浏览器打开 http://127.0.0.1:5678/

做的事：
  1. 从 aw-server (5600) 拉取 window/web/music 事件
  2. 用 app + 标题 + URL 域名分类
  3. 把碎片事件合并成"章节叙事"，并计算切换密度
  4. 以 JSON 提供给前端可视化页面

无需第三方依赖，服务不在时自动拉起 ActivityWatch。
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "http://127.0.0.1:5600/api/0"
AW_QT = r"C:\Users\Administrator\AppData\Local\Programs\ActivityWatch\aw-qt.exe"
HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_TZ = timezone(timedelta(hours=8))

# 有序分类规则，先匹配先归类（与 aw_report_v2.py 保持一致）
RULES = [
    ("算法题", r"(?i)(leetcode|力扣|nowcoder|牛客|codeforces|atcoder|算法题|刷题|algorithm)"),
    ("看短剧", r"(?i)(短剧|红果|番茄短剧|short.?drama|iqiyi|爱奇艺|youku|腾讯视频|v\.qq\.com|芒果TV|mgtv|bilibili|哔哩哔哩)"),
    ("看抖音", r"(?i)(抖音|douyin|tiktok|快手|kuaishou)"),
    ("听音乐", r"(?i)(kugou|酷狗|cloudmusic|网易云|qqmusic|QQ音乐|spotify|music\.163|y\.qq\.com)"),
    ("微信", r"(?i)(weixin|wechat|微信|wxwork|企业微信)"),
    ("聊天", r"(?i)(qq|钉钉|dingtalk|discord|slack|teams|telegram|飞书|feishu|腾讯会议|zoom)"),
    ("健身", r"(?i)(健身|keep|fitness|workout|gym|strava|咕咚|乐刻|超级猩猩)"),
    ("饮食", r"(?i)(饮食|外卖|美团|饿了么|meituan|ele\.me|大众点评|dianping|食谱|薄荷健康)"),
    ("写项目", r"(?i)(pycharm|jetbrains|intellij|vscode|visual studio code|code\.exe|trae|cursor|git bash|windowsterminal|powershell|cmd\.exe|terminal|python|node|npm|git|docker|postman|navicat|datagrip|数据库)"),
    ("看文档", r"(?i)(pdf|word|wps|typora|notepad|记事本|思源|siyuan|obsidian|语雀|yuque|notion|腾讯文档|docs\.qq\.com|飞书文档|石墨文档|excel|ppt)"),
    ("学习", r"(?i)(学习|课程|教程|网课|coursera|udemy|慕课|mooc|知乎|掘金|juejin|CSDN|博客|blog|docs|开发文档|api|github|stackoverflow|leshu8)"),
    ("AI 助手", r"(?i)(workbuddy|chatgpt|claude|deepseek|通义|豆包|kimi|copilot|gemini)"),
    ("网页浏览", r"(?i)(msedge|chrome|firefox|brave|浏览器|browser)"),
]
COMPILED = [(n, re.compile(p)) for n, p in RULES]

COLORS = {
    "看短剧": "#ff5d73", "看抖音": "#ff9f43", "写项目": "#38d9c4",
    "AI 助手": "#a78bfa", "学习": "#5aa9ff", "看文档": "#4ade80",
    "微信": "#fbbf24", "聊天": "#f472b6", "听音乐": "#c084fc",
    "健身": "#fb7185", "饮食": "#facc15", "算法题": "#22d3ee",
    "网页浏览": "#7dd3fc", "其他": "#64748b",
}
POEM = {
    "看短剧": "沉浸剧集", "看抖音": "指尖划过短视频", "写项目": "进入心流",
    "AI 助手": "与 AI 对话", "学习": "汲取新知", "看文档": "埋首文档",
    "微信": "回复消息", "聊天": "与人闲谈", "听音乐": "听着歌",
    "健身": "挥洒汗水", "饮食": "补充能量", "算法题": "啃一道算法题",
    "网页浏览": "四处逛逛", "其他": "短暂停留",
}


def categorize(app, title, url=""):
    text = f"{app} {title} {url}"
    for name, rx in COMPILED:
        if rx.search(text):
            return name
    return "其他"


def get(path, timeout=15):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.load(r)


def ensure_service():
    try:
        return get("/buckets/", 5)
    except Exception:
        pass
    if os.path.isfile(AW_QT):
        os.startfile(AW_QT)
        for _ in range(25):
            time.sleep(1)
            try:
                return get("/buckets/", 5)
            except Exception:
                pass
    raise RuntimeError("ActivityWatch 服务不可用")


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def host_of(url):
    if not url or url == "?":
        return ""
    h = urllib.parse.urlparse(url).netloc
    return h or url[:40]


def build_data():
    buckets = ensure_service()
    key = lambda frag: next((b for b in buckets if frag in b), None)
    wb, eb, mb = key("watcher-window"), key("watcher-web"), key("music")

    web_events = []
    if eb:
        try:
            web_events = get(f"/buckets/{eb}/events?limit=100000")
        except Exception:
            pass
    web_sorted = sorted(
        [(e.get("timestamp", ""), e.get("data", {}).get("url", "")) for e in web_events],
        key=lambda x: x[0],
    )
    web_ts = [x[0] for x in web_sorted]

    import bisect
    raw = []
    if wb:
        for e in get(f"/buckets/{wb}/events?limit=100000"):
            dur = float(e.get("duration") or 0)
            d = e.get("data", {})
            ts = e.get("timestamp", "")
            url = ""
            if ts and web_ts:
                i = bisect.bisect_right(web_ts, ts) - 1
                if i >= 0:
                    url = web_sorted[i][1]
            app = d.get("app") or "?"
            title = d.get("title") or ""
            cat = categorize(app, title, url)
            raw.append({
                "t0": ts, "dur": dur, "app": app, "title": title,
                "url": url, "host": host_of(url), "cat": cat,
            })
    raw.sort(key=lambda e: e["t0"])

    # 计算每段的本地时间与结束时间
    for e in raw:
        t0 = parse_ts(e["t0"])
        e["local0"] = t0.astimezone(LOCAL_TZ).isoformat()
        e["hour"] = t0.astimezone(LOCAL_TZ).hour + t0.astimezone(LOCAL_TZ).minute / 60
        e["t1"] = (t0 + timedelta(seconds=e["dur"])).isoformat()

    # 章节聚合：按 2 分钟时间块取主导类别，连续同类块合并成一章。
    # 这样刷短剧时短暂切到 AI 助手问一句，不会被切碎成独立章节。
    BLOCK = 120
    chapters = []
    if raw:
        t_begin = parse_ts(raw[0]["t0"])
        t_last = parse_ts(raw[-1]["t1"])
        n_blocks = max(1, int((t_last - t_begin).total_seconds() // BLOCK) + 1)
        blocks = [{"cats": defaultdict(float), "apps": defaultdict(float),
                   "hosts": defaultdict(float), "events": 0} for _ in range(n_blocks)]
        for e in raw:
            if e["dur"] <= 0:
                continue
            # 长事件按时间跨度分摊到覆盖的每个块，避免 58 分钟的事件
            # 只落在起始块、导致后续块被当成空档、章节时间轴错乱。
            t0 = parse_ts(e["t0"])
            i0 = max(0, int((t0 - t_begin).total_seconds() // BLOCK))
            i1 = min(n_blocks - 1, int((t0 + timedelta(seconds=e["dur"]) - t_begin).total_seconds() // BLOCK))
            if i1 < i0:
                i1 = i0
            for idx in range(i0, i1 + 1):
                bs = t_begin + timedelta(seconds=idx * BLOCK)
                be = bs + timedelta(seconds=BLOCK)
                overlap = min(t0 + timedelta(seconds=e["dur"]), be) - max(t0, bs)
                sec = overlap.total_seconds()
                if sec <= 0:
                    continue
                b = blocks[idx]
                b["cats"][e["cat"]] += sec
                b["apps"][e["app"]] += sec
                if e["host"]:
                    b["hosts"][e["host"]] += sec
                b["events"] += 1

        for i, b in enumerate(blocks):
            if not b["cats"]:
                continue
            cat = max(b["cats"], key=b["cats"].get)
            start_ts = (t_begin + timedelta(seconds=i * BLOCK)).isoformat()
            end_ts = (t_begin + timedelta(seconds=(i + 1) * BLOCK)).isoformat()
            if chapters and chapters[-1]["cat"] == cat:
                last = chapters[-1]
                last["end_ts"] = end_ts
                last["events"] += b["events"]
                last["sec"] += sum(b["cats"].values())
                for k, v in b["apps"].items():
                    last["apps"][k] = last["apps"].get(k, 0) + v
                for k, v in b["hosts"].items():
                    last["hosts"][k] = last["hosts"].get(k, 0) + v
            else:
                chapters.append({
                    "cat": cat, "start_ts": start_ts, "end_ts": end_ts,
                    "sec": sum(b["cats"].values()), "events": b["events"],
                    "apps": dict(b["apps"]), "hosts": dict(b["hosts"]),
                })
        for c in chapters:
            c["start_local"] = parse_ts(c["start_ts"]).astimezone(LOCAL_TZ).isoformat()
            c["end_local"] = parse_ts(c["end_ts"]).astimezone(LOCAL_TZ).isoformat()

    for c in chapters:
        c["title"] = POEM.get(c["cat"], "短暂停留")
        c["top_app"] = max(c["apps"], key=c["apps"].get) if c["apps"] else ""
        c["top_host"] = max(c["hosts"], key=c["hosts"].get) if c["hosts"] else ""
        c["start_hm"] = parse_ts(c["start_local"]).strftime("%H:%M") if "T" in c["start_local"] else ""
        c["end_hm"] = parse_ts(c["end_local"]).strftime("%H:%M") if "T" in c["end_local"] else ""
        c["color"] = COLORS.get(c["cat"], "#64748b")
        c["sec"] = round(c["sec"], 1)

    # 事件补上颜色与本地小时，供前端河流图用
    view_events = []
    for e in raw:
        if e["dur"] <= 0:
            continue
        view_events.append({
            "t0": e["t0"], "t1": e["t1"], "dur": round(e["dur"], 1),
            "app": e["app"], "title": e["title"], "host": e["host"],
            "cat": e["cat"], "color": COLORS.get(e["cat"], "#64748b"),
            "hour": round(e["hour"], 3),
        })

    # 统计
    total = sum(e["dur"] for e in view_events)
    cat_sec = defaultdict(float)
    for e in view_events:
        cat_sec[e["cat"]] += e["dur"]
    cats = [
        {"name": k, "sec": round(v, 1), "pct": round(v / total * 100, 1) if total else 0,
         "color": COLORS.get(k, "#64748b")}
        for k, v in sorted(cat_sec.items(), key=lambda x: -x[1])
    ]
    short = sum(1 for e in view_events if e["dur"] < 30)
    longs = [e for e in view_events if e["dur"] >= 180]

    # 15 分钟切换密度
    density = defaultdict(lambda: {"switches": 0, "cat": defaultdict(float)})
    for e in view_events:
        h = parse_ts(e["t0"]).astimezone(LOCAL_TZ)
        slot = h.replace(minute=(h.minute // 15) * 15, second=0, microsecond=0)
        k = slot.strftime("%H:%M")
        density[k]["switches"] += 1
        density[k]["cat"][e["cat"]] += e["dur"]
    dens_list = []
    for k in sorted(density):
        d = density[k]
        top = max(d["cat"], key=d["cat"].get) if d["cat"] else "其他"
        dens_list.append({"slot": k, "switches": d["switches"], "top": top,
                          "color": COLORS.get(top, "#64748b")})

    # 音乐（并行活动）
    music = []
    if mb:
        try:
            for e in get(f"/buckets/{mb}/events?limit=100000"):
                d = e.get("data", {})
                if d.get("status") == "playing":
                    music.append({"label": d.get("label", d.get("app", "音乐")),
                                  "sec": round(float(e.get("duration") or 0), 1)})
        except Exception:
            pass

    if view_events:
        t0 = parse_ts(view_events[0]["t0"]).astimezone(LOCAL_TZ)
        t1 = parse_ts(view_events[-1]["t1"]).astimezone(LOCAL_TZ)
        span = f"{t0.strftime('%H:%M')} – {t1.strftime('%H:%M')}"
        date = t0.strftime("%Y-%m-%d")
    else:
        span, date = "-", datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

    return {
        "generated": datetime.now(LOCAL_TZ).strftime("%H:%M:%S"),
        "date": date, "span": span,
        "events": view_events, "chapters": chapters, "cats": cats,
        "density": dens_list, "music": music,
        "stats": {
            "total_sec": round(total, 1),
            "count": len(view_events),
            "chapters": len(chapters),
            "short_ratio": round(short / len(view_events) * 100, 1) if view_events else 0,
            "long_count": len(longs),
            "avg_sec": round(total / len(view_events), 1) if view_events else 0,
        },
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/data":
            try:
                body = json.dumps(build_data(), ensure_ascii=False).encode()
                code = 200
            except Exception as ex:
                body = json.dumps({"error": str(ex)}, ensure_ascii=False).encode()
                code = 500
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ("/", "/index.html"):
            file = os.path.join(HERE, "aw_insight.html")
            if os.path.isfile(file):
                with open(file, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        self.send_response(404)
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = 5678
    print("ActivityWatch 洞察视图")
    print(f"  数据服务: http://127.0.0.1:{port}/api/data")
    print(f"  页面地址: http://127.0.0.1:{port}/")
    try:
        os.startfile(f"http://127.0.0.1:{port}/")
    except Exception:
        pass
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
