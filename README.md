# ActivityWatch 自定义监测工具集

一组配合 [ActivityWatch](https://activitywatch.net/) 使用的脚本，补齐原生监测的盲区，并把原始事件聚合成**贴合日常活动的使用分布**（算法题、写项目、看短剧、看抖音、听音乐、微信、学习、看文档……）。

> ActivityWatch 本体是开源软件（MPL-2.0，[GitHub](https://github.com/ActivityWatch/activitywatch)）。本仓库只包含在其之上编写的辅助脚本。

## 脚本一览

| 脚本 | 作用 |
|---|---|
| `aw_check.py` | 状态检测：4 个核心进程、5600 端口、各数据桶事件数与新鲜度；服务不在会**自动拉起** |
| `aw_music_watcher.py` | 后台音乐监测器（原生最大盲区），独立 watcher，常驻运行 |
| `aw_report_v2.py` | **主力报告脚本**：13 类活动分类 + 按应用/网站/音乐聚合，输出终端表格和 `aw_report.json` |
| `aw_insight.py` + `aw_insight.html` | **可视化洞察视图**（见下），浏览器打开，五层视图讲清一天的故事 |
| `aw_report.py` | 早期版本报告脚本，仅作历史保留 |
| `parse_aw_i18n.py` | 从面板前端 JS 中提取中文菜单名（排查界面用） |

## 快速使用

```bash
# 1. 检测监测是否正常工作（服务不在会自动启动）
py aw_check.py

# 2. 生成使用分布报告（同样会自动恢复服务）
py aw_report_v2.py

# 3. 打开可视化洞察视图（自动启动本地服务并打开浏览器）
py aw_insight.py
# 然后访问 http://127.0.0.1:5678/
```

## 可视化洞察视图

原生 Timeline 把每一次窗口切换画成一根碎条，数据密集却看不出重点。洞察视图解决了这个**信噪比问题**——核心是把 180+ 个碎片事件还原成十几个「章节」。

五个区域：

1. **Hero 一句话**：直接告诉你这一天最核心的事实（总时长、最大占用类别、碎片化率）
2. **时间之河**：Stream Graph，河面宽度 = 专注时长，颜色 = 类别。大片红色/橙色就是沉浸时段，细碎尖刺就是反复切换
3. **一日罗盘**：24 小时环形图，亮弧的位置显示你一天的作息轮廓
4. **一天的章节**：按 2 分钟时间块取主导类别、连续同类合并——刷剧时短暂切到微信问一句不会再被切成独立章节
5. **切换节奏 + 背景音轨**：15 分钟粒度的切换密度柱状图；音乐作为并行活动单独统计

技术上：`aw_insight.py` 是零依赖的本地 HTTP 服务（端口 5678），从 aw-server 的 REST API 读数据、聚合后以 JSON 给前端；`aw_insight.html` 是纯 SVG 渲染，无 CDN 依赖，断网可用，每 60 秒自动刷新。

报告终端输出示例：

```
============================================================
ActivityWatch 使用分布  2026-12-07 22:10
============================================================
窗口监测总时长: 2.4 小时  |  数据源: 4 个 bucket

--- 按活动类别 ---
  看抖音         1.1 小时   46.2%
  看短剧         58.4 分钟   40.5%
  ...
--- 按网站域名 ---
  douyin.com                      1.1 小时
  ...
--- 后台音乐（并行活动，未计入总量）---
  酷狗音乐         35.2 分钟
```

Web 面板：`http://127.0.0.1:5600/`（**必须用 http**，https 会 SSL 握手失败）。活动分布看 `#/activity`，时间线看 `#/timeline`。

## 后台音乐监测器

ActivityWatch 原生的 `aw-watcher-window` 只记录**前台窗口**，酷狗/网易云最小化播放时完全不可见。`aw_music_watcher.py` 补上这块：

- 每秒检测播放器进程是否存在（`tasklist`），写入独立 bucket `aw-watcher-music_<hostname>`
- 支持酷狗、网易云、QQ 音乐、Spotify、Windows Media Player、Groove
- **必须用 `pythonw.exe` 启动**（无控制台窗口）：用 `python.exe` 会弹窗并每秒刷新，多实例时会疯狂闪烁抢焦点
- 状态日志写入 `aw_music_watcher.log`，仅在播放状态变化时追加，平时零输出
- 开机自启：在 `shell:startup` 放一个 bat：

```bat
@echo off
start "" /B "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\pythonw.exe" "C:\Users\Administrator\Downloads\aw_music_watcher.py"
```

> 注意：这是"进程存在 = 在听"的**近似判断**，播放器开着但暂停时仍会计入。精确方案需读 Windows 媒体会话 API（WinRT），当前环境 Python 侧缺少依赖包。

## 分类原理

核心在 `aw_report_v2.py` 的 `RULES`：一组**有序正则**，先匹配先归类。匹配文本 = `app + window title + URL 域名`。

原生 ActivityWatch 的分类只匹配 app 和窗口标题，不看 URL——所以 `leetcode.cn`、`douyin.com` 这类如果标题不带关键词就抓不到。本脚本把 URL 域名补进来，并采用二分查找把时间最接近的 web 事件 URL 关联到窗口事件上。

规则顺序（先具体后宽泛）：算法题 → 看短剧 → 看抖音 → 听音乐 → 微信 → 聊天 → 健身 → 饮食 → 写项目 → 看文档 → 学习 → AI 助手 → 网页浏览 → 其他。

音乐作为**并行活动**单独统计，不计入总量——听歌写代码不会互相抢时间。

## 监测底层原理

| 数据源 | 机制 |
|---|---|
| 应用/窗口 | `aw-watcher-window` 每秒调 Win32 `GetForegroundWindow` / `GetWindowText` / `GetWindowThreadProcessId`，取进程名作 app；**不截屏、不读屏幕内容** |
| 离开检测 | `aw-watcher-afk` 用 `GetLastInputInfo` 与 `GetTickCount64` 算键鼠空闲时长，超阈值（默认 180s）判为 AFK；**只看键鼠动静，不判断人是否真在** |
| 浏览器网址 | Edge/Chrome 扩展 `aw-watcher-web`（ID `nglaklhklhcoonedhgnpgddginnjdadi`），用 `chrome.tabs.query({active:true})` 拿 URL 和标题 POST 给本地服务——窗口 watcher 读不到 URL |
| 后台音乐 | 本项目的 `aw_music_watcher.py`，进程检测 |

各 watcher 通过心跳上报：`POST /api/0/buckets/<id>/heartbeat?pulsetime=5`，aw-server 把连续相同状态**合并成一条 event**（只延长 `duration`），落到 SQLite `peewee-sqlite.v2.db`。报告脚本读 `GET /api/0/buckets/<id>/events` 再按 `duration` 聚合。

## 已知局限

- **健身、饮食**是线下活动，电脑没有信号源（键鼠/窗口/网址都不涉及），无法自动监测。可用 ActivityWatch 自带的「秒表」视图手动计时。
- **后台音乐**是进程级近似判断，见上。
- 报告脚本里的安装路径（`C:\Users\Administrator\...`）是硬编码的，**换机器需自行修改** `AW_QT` 和输出路径。

## 环境

- ActivityWatch v0.14.3 Classic，`aw-qt` / watcher = Python 3.9 + PyQt6，`aw-server` = Flask 2.3.3 + Peewee/SQLite
- 本仓库脚本用 Python 3.12（系统 Python），仅依赖标准库，无需 `pip install`
