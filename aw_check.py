"""ActivityWatch 状态与数据检测工具。

用法：
    py aw_check.py

做的事：
  1. 检查 4 个核心进程是否在跑
  2. 检查本地服务 5600 端口，不在就自动启动
  3. 列出每个 bucket 的事件数、最新事件时间、数据新鲜度
  4. 给出累积时长和结论
"""
import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

BASE = "http://127.0.0.1:5600/api/0"
AW_QT = r"C:\Users\Administrator\AppData\Local\Programs\ActivityWatch\aw-qt.exe"
EXPECTED = ["aw-qt", "aw-server", "aw-watcher-afk", "aw-watcher-window"]


def http(path, timeout=8):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.load(r)


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fmt_ago(sec):
    if sec < 0:
        return "刚刚"
    if sec < 60:
        return f"{int(sec)} 秒前"
    if sec < 3600:
        return f"{int(sec // 60)} 分钟前"
    if sec < 86400:
        return f"{sec / 3600:.1f} 小时前"
    return f"{sec / 86400:.1f} 天前"


def fmt_dur(sec):
    if sec < 60:
        return f"{int(sec)} 秒"
    if sec < 3600:
        return f"{sec / 60:.1f} 分钟"
    return f"{sec / 3600:.2f} 小时"


def running_processes():
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, encoding="gbk", errors="ignore", timeout=10,
        ).stdout
        names = [ln.split('","')[0].strip('"').lower() for ln in out.splitlines() if ln]
        # tasklist 返回 aw-qt.exe 这类带后缀的名字，统一去掉 .exe
        names = [n[:-4] if n.endswith(".exe") else n for n in names]
        return {n for n in names if n.startswith("aw-")}
    except Exception:
        return set()


def main():
    print("=" * 56)
    print("ActivityWatch 状态检测  " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 56)

    # 1. 进程
    procs = running_processes()
    print("\n[1] 进程")
    for name in EXPECTED:
        mark = "运行中" if name in procs else "未运行"
        print(f"    {name:22s} {mark}")

    # 2. 服务，不可用则自动拉起
    print("\n[2] 本地服务")
    try:
        buckets = http("/buckets/")
        print("    5600 端口：在线")
    except Exception as e:
        print(f"    5600 端口：不可用（{type(e).__name__}），尝试自动启动...")
        if not os.path.isfile(AW_QT):
            print(f"    找不到 {AW_QT}，请重新安装 ActivityWatch")
            return
        os.startfile(AW_QT)
        buckets = None
        for _ in range(25):
            time.sleep(1)
            try:
                buckets = http("/buckets/")
                break
            except Exception:
                pass
        if buckets is None:
            print("    自动启动失败，请手动双击桌面 ActivityWatch 图标")
            return
        print("    已自动启动并连接成功")

    # 3. 数据
    print(f"\n[3] 数据桶（共 {len(buckets)} 个）")
    now = datetime.now(timezone.utc)
    fresh_count = 0
    total_sec = 0.0
    fresh_map = {}
    for bid in sorted(buckets):
        try:
            evs = http(f"/buckets/{bid}/events?limit=100000")
        except Exception as e:
            print(f"    {bid}: 读取失败 {e}")
            continue
        cnt = len(evs)
        sec = sum(float(e.get("duration") or 0) for e in evs)
        total_sec += sec
        if evs:
            # ActivityWatch 事件按时间倒序返回，第一条才是最新
            latest = parse_ts(evs[0]["timestamp"])
            age = (now - latest).total_seconds()
            fresh = age < 300
            fresh_map[bid] = fresh
            fresh_count += 1 if fresh else 0
            if fresh:
                tag = "新鲜"
            elif "watcher-afk" in bid:
                tag = "状态未变"   # AFK 只在离开/返回切换时写事件
            elif "watcher-web" in bid:
                tag = "浏览器未用"  # web watcher 只在标签页变化时写事件
            else:
                tag = "已停滞"
            print(f"    {bid}")
            print(f"        事件 {cnt} 条 | 累计 {fmt_dur(sec)} | 最新 {fmt_ago(age)} [{tag}]")
        else:
            print(f"    {bid}: 暂无事件")

    # 4. 结论
    print("\n[4] 结论")
    missing = [n for n in EXPECTED if n not in procs]
    if missing:
        print(f"    ! 进程缺失：{', '.join(missing)}（若服务在线，可能由其他方式启动）")
    window_ok = any("watcher-window" in b and f for b, f in fresh_map.items())
    if window_ok:
        print("    OK 窗口监测持续写入中 —— 数据采集正常")
    else:
        print("    ! 窗口监测没有新数据，检查托盘图标是否被退出")
    stale_web = any("watcher-web" in b for b in fresh_map) and not any(
        "watcher-web" in b and f for b, f in fresh_map.items())
    stale_afk = any("watcher-afk" in b for b in fresh_map) and not any(
        "watcher-afk" in b and f for b, f in fresh_map.items())
    if stale_web:
        print("    · 浏览器近期无新事件：正常，没打开新标签页时不会写入")
    if stale_afk:
        print("    · AFK 近期无新事件：正常，离开/返回状态没变化时不写入")
    print(f"    累计记录时长：{fmt_dur(total_sec)}")
    print("\n提示：想看分类分布，运行 py aw_report.py")
    print("=" * 56)


if __name__ == "__main__":
    main()
