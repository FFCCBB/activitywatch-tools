"""后台音乐监测 watcher —— 补上 ActivityWatch 的盲区。

原理：aw-watcher-window 只记录"前台窗口"，酷狗/网易云最小化播放时不可见。
本脚本每秒检测音乐播放器进程是否存在，写入独立 bucket aw-watcher-music_<host>。

运行：必须用 pythonw.exe 无窗口启动（开机自启 bat 已配置），不弹控制台、不闪窗口。
状态日志写入同目录 aw_music_watcher.log（仅在状态变化时追加，平时不产生输出）。

数据格式：{"status": "playing"/"stopped", "app": "kugou.exe"}
aw-server 会自动把连续相同状态合并成 event，和原生 watcher 一致。
"""
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

SERVER = "http://127.0.0.1:5600/api/0"
HOSTNAME = socket.gethostname()
BUCKET = f"aw-watcher-music_{HOSTNAME}"
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aw_music_watcher.log")
CREATE_NO_WINDOW = 0x08000000

# 常见音乐播放器进程名（小写匹配）
MUSIC_PROCS = {
    "kugou.exe": "酷狗音乐",
    "cloudmusic.exe": "网易云音乐",
    "qqmusic.exe": "QQ音乐",
    "spotify.exe": "Spotify",
    "wmplayer.exe": "Windows Media Player",
    "music.ui.exe": "Groove 音乐",
}


def log(msg):
    """写文件日志，代替 print —— pythonw 下 print 会抛异常。"""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def running_music_processes():
    """返回当前运行中的音乐播放器 [(进程名, 显示名)]"""
    try:
        r = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, encoding="gbk", errors="ignore",
            timeout=8, creationflags=CREATE_NO_WINDOW,
        )
        found = []
        for ln in r.stdout.splitlines():
            name = ln.split('","')[0].strip('"').lower()
            for key, label in MUSIC_PROCS.items():
                if name == key and (key, label) not in found:
                    found.append((key, label))
        return found
    except Exception:
        return []


def ensure_bucket():
    payload = json.dumps({
        "id": BUCKET,
        "type": "music",
        "client": "aw-music-watcher",
        "hostname": HOSTNAME,
        "name": "后台音乐监测",
    }).encode()
    req = urllib.request.Request(
        SERVER + "/buckets/" + BUCKET, data=payload, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=5).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code in (409, 304):  # bucket 已存在
            return True
        log(f"create bucket failed: {e.code}")
        return False
    except Exception as e:
        log(f"server unreachable: {e}")
        return False


def send_heartbeat(data):
    payload = json.dumps({
        "data": data,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration": 0.0,
    }).encode()
    req = urllib.request.Request(
        SERVER + "/buckets/" + BUCKET + "/heartbeat?pulsetime=5",
        data=payload, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=5).read()
        return True
    except Exception:
        return False


def main():
    log("=== 监测器启动 ===")
    if not ensure_bucket():
        log("无法连接 aw-server，退出")
        return

    last_state = None
    while True:
        procs = running_music_processes()
        if procs:
            state = {"status": "playing", "app": procs[0][0], "label": procs[0][1]}
        else:
            state = {"status": "stopped"}

        if state != last_state:
            if state["status"] == "playing":
                log(f"检测到播放: {state['label']} ({state['app']})")
            else:
                log("播放结束")
            last_state = state

        send_heartbeat(state)
        time.sleep(1.0)


if __name__ == "__main__":
    main()
