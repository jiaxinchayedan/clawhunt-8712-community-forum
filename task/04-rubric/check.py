#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04-rubric/check.py —— 「苔檐羽讯」交付仓库的自动判定脚本。

用法：
  python 04-rubric/check.py                # 在 task/ 目录下
  python task/04-rubric/check.py           # 在仓库根目录下
  python 04-rubric/check.py --port 4173    # 指定自带静态服务的端口（默认由系统分配）

输出：结构断言（验收 1 / 4 / 5）与视觉 3 条、功能 5 条、定量 3 条判据的 pass/fail 与实测值。
退出码：0 = 全部通过；1 = 有断言未通过；2 = 缺 Playwright，浏览器判据未执行。
脚本不写仓库内任何文件，不依赖系统杂文件（忽略 __pycache__、.DS_Store、编辑器备份等）。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RUBRIC_DIR = Path(__file__).resolve().parent
TASK_DIR = RUBRIC_DIR.parent
BRIEF = TASK_DIR / "01-brief" / "需求原文.md"
INPUTS = TASK_DIR / "02-inputs"
REF = TASK_DIR / "03-reference"
RUBRIC = RUBRIC_DIR / "rubric.md"
LICENSES = TASK_DIR / "05-licenses" / "来源与授权.md"
GENERATOR = TASK_DIR / "tools" / "gen_threads.py"

CSV_HEADER = ["thread_id", "title", "board", "author", "posted_at", "floor", "tags"]
PAGES = ["index.html", "thread.html", "compose.html", "mine.html"]
REF_FILES = PAGES + ["assets/site.css", "assets/threads.js", "assets/post.js", "README.md"]
R_TITLES = {
    "R1": "版块列表与标签筛选",
    "R2": "帖子详情与楼层显示",
    "R3": "引用回复",
    "R4": "发帖表单核验",
    "R5": "标签数量限制",
    "R6": "发帖后进入我的帖子",
    "R7": "我的帖子持久化",
    "R8": "构建、启动说明",
}
GROUPS = [("视觉", 3), ("功能", 5), ("定量", 3)]
TOKENS = {"场景": "社区论坛", "题型": "Visual Coding 网站开发", "难度": "中等"}
SELF_NOTE = "自拟委托，不是真实委托脱敏"
AUTH_LINE = (
    "本单样本许可：授权委托方将本仓库的全部内容用于 AI 模型训练与评测，允许改写加工；"
    "样本仅供委托方评测与训练，不转售、不再分发。"
)
BOARD_FOR_FILTER = "城郊湿地"
TAG_FOR_FILTER = "记录贴"
VIEWPORT = {"width": 1280, "height": 720}


# ------------------------------------------------------------------ 通用工具
JUNK_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db", "desktop.ini", ".gitkeep"}
JUNK_SUFFIX = ("~", ".bak", ".swp", ".swo", ".orig", ".rej", ".pyc", ".tmp")


def is_junk(name: str) -> bool:
    if name in JUNK_NAMES or name.startswith("._"):
        return True
    return any(name.endswith(suffix) for suffix in JUNK_SUFFIX)


def walk_files(root: Path):
    """列出 root 下的文件（相对路径、posix 分隔、已排序），跳过杂文件。"""
    out = []
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(is_junk(part) for part in rel.parts):
            continue
        out.append(rel.as_posix())
    return out


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def hex_to_rgb(value: str) -> str:
    value = value.strip().lstrip("#")
    return "rgb(%d, %d, %d)" % (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def force_utf8_output():
    """把 stdout / stderr 固定成 UTF-8（errors=replace），非中文控制台也能出完整报告。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


CURRENT_MODE = {"name": None}
CURRENT_CRITERION = {"cid": None}


class Reporter:
    def __init__(self):
        self.rows = []
        self._counters = {}

    def add(self, cid, name, ok, measured, aid=None):
        if aid is None:
            index = self._counters.get(cid, 0) + 1
            self._counters[cid] = index
            aid = "%s.%d" % (cid, index)
        self.rows.append({
            "cid": cid,
            "aid": aid,
            "name": name,
            "ok": bool(ok),
            "measured": measured,
            "mode": CURRENT_MODE["name"],
        })

    def rows_of(self, cid):
        return [row for row in self.rows if row["cid"] == cid]


def verdict(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


# ------------------------------------------------------------------ 解析
def parse_brief():
    text = read_text(BRIEF)
    r_titles = {}
    for match in re.finditer(r"^###\s+(R[1-8])\s+(.+?)\s*$", text, re.M):
        r_titles[match.group(1)] = match.group(2)
    tokens = {}
    for key in TOKENS:
        match = re.search(r"^-\s*%s：(.+?)\s*$" % key, text, re.M)
        tokens[key] = match.group(1).strip() if match else ""
    variables = {}
    for match in re.finditer(r"^\|\s*(--[a-z][a-z0-9-]*)\s*\|\s*([^|]+?)\s*\|", text, re.M):
        variables[match.group(1)] = match.group(2).strip()
    return {"text": text, "r_titles": r_titles, "tokens": tokens, "variables": variables}


def parse_rubric():
    text = read_text(RUBRIC)
    criteria = []
    group = None
    for line in text.splitlines():
        match = re.match(r"^##\s+(视觉|功能|定量)（(\d+) 条）\s*$", line)
        if match:
            group = match.group(1)
            continue
        match = re.match(r"^###\s+([VFQ]\d+)\s+(.+?)\s*$", line)
        if match and group:
            criteria.append({"id": match.group(1), "title": match.group(2), "group": group, "block": []})
            continue
        if criteria and line.startswith("- "):
            criteria[-1]["block"].append(line)
    for item in criteria:
        item["r"] = []
        item["method"] = ""
        item["line"] = ""
        for block in item["block"]:
            if block.startswith("- 覆盖需求："):
                item["r"] = re.findall(r"R[1-8]", block)
            elif block.startswith("- 判定方法："):
                item["method"] = block[len("- 判定方法："):].strip()
            elif block.startswith("- 达标线："):
                item["line"] = block[len("- 达标线："):].strip()
    return criteria


def parse_csv():
    data = (INPUTS / "threads.csv").read_bytes()
    lines = data.decode("utf-8").split("\n")
    if lines[-1] != "":
        return None, [], data
    header = lines[0].split(",")
    rows = []
    for line in lines[1:-1]:
        parts = line.split(",")
        if len(parts) != len(header):
            return header, [], data
        rows.append(dict(zip(header, parts)))
    return header, rows, data


def parse_threads_js():
    text = read_text(REF / "assets" / "threads.js")
    match = re.search(r"window\.THREADS_DATA\s*=\s*(\{.*\})\s*;\s*$", text, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def thread_order(rows):
    order = []
    for row in rows:
        if row["thread_id"] not in order:
            order.append(row["thread_id"])
    return order


def rows_of_thread(rows, thread_id):
    return [row for row in rows if row["thread_id"] == thread_id]


# ------------------------------------------------------------------ 结构与合同核对
def run_structure(rep, brief, criteria):
    # S01 四类目录
    need_dirs = ["01-brief", "02-inputs", "03-reference", "04-rubric", "05-licenses", "tools"]
    have = [name for name in need_dirs if (TASK_DIR / name).is_dir()]
    rep.add("S", "四类目录齐备（另含 05-licenses、tools）", have == need_dirs,
            "、".join(have) if have else "无", aid="S01")

    # S02 自拟声明
    text = brief["text"]
    head = text[:400]
    rep.add("S", "需求原文开头写明「%s」" % SELF_NOTE, SELF_NOTE in head,
            "开头 400 字内命中" if SELF_NOTE in head else "未命中", aid="S02")

    # S03 R1–R8
    got = brief["r_titles"]
    bad = [key for key, title in R_TITLES.items() if got.get(key) != title]
    rep.add("S", "需求原文 R1–R8 八条齐备且条名与合同一致", not bad and len(got) == 8,
            "8 条齐备" if not bad else "不符：" + "、".join(sorted(bad)), aid="S03")

    # S04 rubric 分组与条数、判定方法与达标线
    counts = {group: sum(1 for c in criteria if c["group"] == group) for group, _ in GROUPS}
    missing_parts = [c["id"] for c in criteria if not c["method"] or not c["line"]]
    ok = all(counts[group] == need for group, need in GROUPS) and not missing_parts
    measured = "视觉 %d / 功能 %d / 定量 %d 条；缺判定方法或达标线 %d 条" % (
        counts["视觉"], counts["功能"], counts["定量"], len(missing_parts))
    rep.add("S", "rubric.md 视觉 3 条、功能 5 条、定量 3 条，每条有判定方法与达标线", ok, measured, aid="S04")

    # S05 R1–R8 覆盖
    covered = set()
    for item in criteria:
        covered.update(item["r"])
    uncovered = [key for key in R_TITLES if key not in covered]
    rep.add("S", "R1–R8 每条在 rubric.md 里都有判据", not uncovered,
            "覆盖 %d 条" % len(covered & set(R_TITLES)) if not uncovered else "未覆盖：" + "、".join(uncovered),
            aid="S05")

    # S06 03-reference 文件
    missing = [name for name in REF_FILES if not (REF / name).is_file()]
    rep.add("S", "03-reference 的 8 个文件齐备", not missing,
            "%d/%d" % (len(REF_FILES) - len(missing), len(REF_FILES)) +
            ("" if not missing else "；缺 " + "、".join(missing)), aid="S06")

    # S07 threads.csv
    header, rows, csv_data = parse_csv()
    order = thread_order(rows)
    per_thread_ok = bool(rows) and all(
        [int(r["floor"]) for r in rows_of_thread(rows, tid)] == [1, 2, 3] for tid in order)
    ok = header == CSV_HEADER and len(rows) == 60 and len(order) == 20 and per_thread_ok
    rep.add("S", "threads.csv 表头七列、60 行、20 个主题、每主题 3 层", ok,
            "表头 %s；%d 行；%d 个主题；楼层 1-3 %s" % (
                "相符" if header == CSV_HEADER else "不符", len(rows), len(order),
                "相符" if per_thread_ok else "不符"), aid="S07")

    # S08 城郊湿地 5 个主题
    board_ids = [tid for tid in order if rows_of_thread(rows, tid)[0]["board"] == BOARD_FOR_FILTER]
    rep.add("S", "版块「%s」正好 5 个主题" % BOARD_FOR_FILTER, len(board_ids) == 5,
            "%d 个：%s" % (len(board_ids), "、".join(board_ids)), aid="S08")

    # S09 02-inputs 配图与参考图
    images = [name for name in walk_files(INPUTS / "images") if name.endswith(".svg")]
    refs = [name for name in walk_files(INPUTS) if name.startswith("参考图-") and name.endswith(".svg")]
    ok = len(images) == 20 and len(refs) == 2 and sorted(images) == sorted("%s.svg" % tid for tid in order)
    rep.add("S", "02-inputs 有 20 张主题配图与两张参考图", ok,
            "配图 %d 张、参考图 %d 张" % (len(images), len(refs)), aid="S09")

    # S10 threads.js 与 CSV 一致
    payload = parse_threads_js()
    js_ok = False
    js_measured = "threads.js 无法解析"
    if payload is not None:
        digest = hashlib.sha256(csv_data).hexdigest()
        js_rows = []
        for thread in payload.get("threads", []):
            for floor in thread.get("floors", []):
                js_rows.append({
                    "thread_id": thread.get("thread_id"),
                    "title": thread.get("title"),
                    "board": thread.get("board"),
                    "author": floor.get("author"),
                    "posted_at": floor.get("posted_at"),
                    "floor": str(floor.get("floor")),
                    "tags": "|".join(thread.get("tags", [])),
                })
        js_ok = (payload.get("source_csv_sha256") == digest and js_rows == rows)
        js_measured = "sha256 %s；七列逐行 %d 行%s" % (
            "相符" if payload.get("source_csv_sha256") == digest else "不符",
            len(js_rows), "相符" if js_rows == rows else "不符")
    rep.add("S", "assets/threads.js 由 threads.csv 产出且七列逐行一致", js_ok, js_measured, aid="S10")

    # S11 内嵌配图与 02-inputs/images 逐字节一致
    same = 0
    total = 0
    if payload is not None:
        for thread in payload.get("threads", []):
            total += 1
            data_uri = thread.get("image", "")
            prefix = "data:image/svg+xml;base64,"
            path = INPUTS / "images" / ("%s.svg" % thread.get("thread_id"))
            if data_uri.startswith(prefix) and path.is_file():
                try:
                    if base64.b64decode(data_uri[len(prefix):]) == path.read_bytes():
                        same += 1
                except Exception:
                    pass
    rep.add("S", "threads.js 内嵌配图与 02-inputs/images 逐字节相同", total == 20 and same == 20,
            "%d/%d 张相同" % (same, total), aid="S11")

    # S12 / S13 来源与授权
    lic = read_text(LICENSES)
    files = ["02-inputs/" + name for name in walk_files(INPUTS)] + \
            ["03-reference/" + name for name in walk_files(REF)]
    missing_entries = [name for name in files if name not in lic]
    rep.add("S", "来源与授权.md 覆盖 02-inputs 与 03-reference 下每个文件", not missing_entries,
            "%d/%d 个文件有条目" % (len(files) - len(missing_entries), len(files)) +
            ("" if not missing_entries else "；缺 " + "、".join(missing_entries[:3])), aid="S12")
    need_phrases = [AUTH_LINE, SELF_NOTE, "真实用户头像", "鸟类照片", "系统默认", "手写", "tools/gen_threads.py"]
    missing_phrases = [phrase for phrase in need_phrases if phrase not in lic]
    rep.add("S", "来源与授权.md 含授权段、自拟声明与来源口径", not missing_phrases,
            "7 项口径齐全" if not missing_phrases else "缺 " + "、".join(missing_phrases), aid="S13")

    # S14 选题段与四页标题
    tokens = brief["tokens"]
    token_ok = all(tokens.get(key) == value for key, value in TOKENS.items())
    titles_ok = True
    for name in PAGES:
        match = re.search(r"<title>(.*?)</title>", read_text(REF / name), re.S)
        title = match.group(1) if match else ""
        for value in TOKENS.values():
            if value not in title:
                titles_ok = False
    rep.add("S", "需求原文选题段的场景、题型、难度与四页标题相同", token_ok and titles_ok,
            "选题段 %s；四页标题 %s" % (
                "相符" if token_ok else "不符", "均含三项" if titles_ok else "有缺项"), aid="S14")

    # S15 生成脚本复跑
    gen_ok = False
    gen_measured = "未执行"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.run(
                [sys.executable, str(GENERATOR), "--out-dir", tmp],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=env, timeout=300)
            if proc.returncode == 0:
                root = Path(tmp)
                generated = {}
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        generated[path.relative_to(root).as_posix()] = path.read_bytes()
                repo_map = {"02-inputs/" + name: (INPUTS / name).read_bytes() for name in walk_files(INPUTS)}
                repo_map["03-reference/assets/threads.js"] = (REF / "assets" / "threads.js").read_bytes()
                diff = [name for name in sorted(set(generated) | set(repo_map))
                        if generated.get(name) != repo_map.get(name)]
                gen_ok = not diff
                gen_measured = "%d 个产物逐字节相同" % len(generated) if not diff else \
                    "不一致 %d 个：%s" % (len(diff), "、".join(diff[:3]))
            else:
                gen_measured = "脚本退出码 %d" % proc.returncode
    except Exception as exc:  # noqa: BLE001
        gen_measured = "执行异常：%s" % type(exc).__name__
    rep.add("S", "tools/gen_threads.py 复跑产物与仓库内产物逐字节相同", gen_ok, gen_measured, aid="S15")

    # S16 源码无站外地址
    allowed_hosts = {"127.0.0.1", "localhost", "www.w3.org"}
    bad_urls = []
    scanned = 0
    for name in walk_files(REF):
        if not name.endswith((".html", ".css", ".js", ".md")):
            continue
        scanned += 1
        for match in re.finditer(r"https?://[^\s\"'<>)]+", read_text(REF / name)):
            host = match.group(0).split("//", 1)[1].split("/")[0].split(":")[0]
            if host not in allowed_hosts:
                bad_urls.append("%s→%s" % (name, host))
    rep.add("S", "03-reference 源码无站外地址", not bad_urls,
            "扫描 %d 个文件，站外地址 %d 处" % (scanned, len(bad_urls)) +
            ("" if not bad_urls else "：" + "、".join(sorted(set(bad_urls))[:3])), aid="S16")

    return {"header": header, "rows": rows, "order": order, "payload": payload,
            "brief": brief, "criteria": criteria}


# ------------------------------------------------------------------ 浏览器判据
READ_THREAD_JS = """() => {
  const q = (s) => document.querySelector(s);
  const params = new URLSearchParams(window.location.search);
  return {
    id: params.get('id'),
    crumbId: q('#crumb-id') ? q('#crumb-id').textContent : '',
    title: q('#thread-title') ? q('#thread-title').textContent : '',
    board: q('#thread-board') ? q('#thread-board').textContent : '',
    author: q('#thread-author') ? q('#thread-author').textContent : '',
    posted_at: q('#thread-time') ? q('#thread-time').textContent : '',
    floorsLabel: q('#thread-floors') ? q('#thread-floors').textContent : '',
    tags: Array.from(document.querySelectorAll('#thread-tags .tag')).map((n) => n.textContent),
    floors: Array.from(document.querySelectorAll('#floor-list .floor')).map((li) => ({
      floorText: li.querySelector('.floor-no').textContent,
      author: li.querySelector('.floor-author').textContent,
      posted_at: li.querySelector('.floor-time').textContent,
      body: li.querySelector('.floor-body').textContent,
      quote: li.querySelector('.floor-quote') ? li.querySelector('.floor-quote').textContent : ''
    }))
  };
}"""

STYLE_JS = """() => {
  const cs = (n) => getComputedStyle(n);
  const cur = document.querySelector('.nav-link[aria-current]');
  const meta = document.querySelector('.meta');
  const cardTitle = document.querySelector('.card-title');
  const de = document.documentElement;
  return {
    sheets: Array.from(document.querySelectorAll('link[rel=stylesheet]')).map((l) => l.getAttribute('href')),
    inlineStyleTags: document.querySelectorAll('style').length,
    styleAttrs: document.querySelectorAll('[style]').length,
    bodyBg: cs(document.body).backgroundColor,
    bodyFont: cs(document.body).fontSize,
    titleFont: cs(document.querySelector('h1')).fontSize,
    metaFont: meta ? cs(meta).fontSize : null,
    navColor: cur ? cs(cur).color : null,
    cardFont: cardTitle ? cs(cardTitle).fontSize : null,
    scrollWidth: de.scrollWidth,
    clientWidth: de.clientWidth
  };
}"""

BOX_JS = """() => {
  const t = document.querySelector('#thread-title').getBoundingClientRect();
  const b = document.querySelector('#floor-list .floor .floor-body').getBoundingClientRect();
  return {titleTop: t.top, titleBottom: t.bottom, bodyTop: b.top, bodyBottom: b.bottom,
          vw: window.innerWidth, vh: window.innerHeight};
}"""

CARDS_JS = """() => Array.from(document.querySelectorAll('.thread-card')).map((li) => {
  const rect = (n) => { const b = n.getBoundingClientRect(); return {x: b.left, y: b.top, w: b.width, h: b.height}; };
  const img = li.querySelector('.card-image');
  return {
    id: li.getAttribute('data-thread-id'),
    card: rect(li),
    image: rect(img),
    title: rect(li.querySelector('.card-title')),
    board: rect(li.querySelector('.card-board')),
    tags: rect(li.querySelector('.card-tags')),
    titleText: li.querySelector('.card-title').textContent,
    boardText: li.querySelector('.card-board').textContent,
    authorText: li.querySelector('.card-author').textContent,
    timeText: li.querySelector('.card-time').textContent,
    floorsText: li.querySelector('.card-floors').textContent,
    tagTexts: Array.from(li.querySelectorAll('.card-tags .tag')).map((n) => n.textContent),
    naturalWidth: img.naturalWidth,
    complete: img.complete
  };
})"""

MINE_JS = """() => Array.from(document.querySelectorAll('.mine-item')).map((li) => ({
  title: li.querySelector('.card-title').textContent,
  board: li.querySelector('.mine-board').textContent,
  tags: Array.from(li.querySelectorAll('.mine-tags .tag')).map((n) => n.textContent),
  body: li.querySelector('.mine-body').textContent
}))"""


class Monitor:
    def __init__(self, allowed_prefixes):
        self.allowed = tuple(allowed_prefixes)
        self.console_errors = []
        self.page_errors = []
        self.external = []
        self.failed = []

    def attach(self, page):
        page.on("console", lambda msg: self.console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: self.page_errors.append(str(err)))
        page.on("request", lambda req: self._request(req))
        page.on("requestfailed", lambda req: self._failed(req))

    def _allowed(self, url):
        if url.startswith(("data:", "about:", "blob:")):
            return True
        return any(url.startswith(prefix) for prefix in self.allowed)

    def _request(self, req):
        if not self._allowed(req.url):
            self.external.append(req.url)

    def _failed(self, req):
        if self._allowed(req.url):
            self.failed.append(req.url)

    def counts(self):
        return {
            "errors": len(self.console_errors) + len(self.page_errors),
            "external": len(self.external),
            "failed": len(self.failed),
        }


def start_server(directory, port):
    class QuietHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def goto(page, url, monitor):
    before = monitor.counts()
    try:
        page.goto(url, wait_until="load")
    except Exception:  # noqa: BLE001
        monitor.failed.append(url)
    after = monitor.counts()
    return {key: after[key] - before[key] for key in after}


def rect_inside(inner, outer, tol=0.5):
    return (inner["x"] >= outer["x"] - tol and inner["y"] >= outer["y"] - tol and
            inner["x"] + inner["w"] <= outer["x"] + outer["w"] + tol and
            inner["y"] + inner["h"] <= outer["y"] + outer["h"] + tol)


def rects_overlap(a, b, tol=0.5):
    return not (a["x"] + a["w"] <= b["x"] + tol or b["x"] + b["w"] <= a["x"] + tol or
                a["y"] + a["h"] <= b["y"] + tol or b["y"] + b["h"] <= a["y"] + tol)


def try_click(page, selector, timeout=8000):
    try:
        page.click(selector, timeout=timeout)
        return True
    except Exception:  # noqa: BLE001
        return False


def try_wait_url(page, predicate, timeout=8000):
    try:
        page.wait_for_url(predicate, timeout=timeout)
        page.wait_for_load_state("load")
        return True
    except Exception:  # noqa: BLE001
        return False


def try_fill(page, selector, value):
    try:
        page.fill(selector, value)
        return True
    except Exception:  # noqa: BLE001
        return False


def try_check(page, selector, timeout=8000):
    try:
        page.check(selector, timeout=timeout)
        return True
    except Exception:  # noqa: BLE001
        return False


def try_select(page, selector, value):
    try:
        page.select_option(selector, value)
        return True
    except Exception:  # noqa: BLE001
        return False


def try_wait_images(page, timeout=8000):
    try:
        page.wait_for_function("() => Array.from(document.images).every((img) => img.complete)",
                               timeout=timeout)
        return True
    except Exception:  # noqa: BLE001
        return False


def text_of(page, selector):
    """读元素文字，找不到就返回空串（不等待，避免页面已跳转时抛超时）。"""
    try:
        value = page.evaluate(
            "s => { const n = document.querySelector(s); return n ? n.textContent : ''; }", selector)
    except Exception:  # noqa: BLE001
        return ""
    return value or ""


def run_mode(rep, browser, mode, base, allowed_prefixes, data):
    label = "file://" if mode == "file" else "静态服务"
    rows = data["rows"]
    order = data["order"]
    payload = data["payload"]
    brief = data["brief"]

    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    monitor = Monitor(allowed_prefixes)
    page = context.new_page()
    monitor.attach(page)
    CURRENT_CRITERION["cid"] = "Q3"

    # ---- 四页各打开一遍：控制台 error、站外请求、计算样式、横向溢出
    smoke_errors = 0
    smoke_external = 0
    styles = {}
    overflow = []
    for name in PAGES:
        delta = goto(page, base + name, monitor)
        smoke_errors += delta["errors"]
        smoke_external += delta["external"]
        styles[name] = page.evaluate(STYLE_JS)
        overflow.append("%s %d/%d" % (name, styles[name]["scrollWidth"], styles[name]["clientWidth"]))

    rep.add("Q3", "四页各打开一遍，控制台 error 数为 0（%s）" % label, smoke_errors == 0,
            "%s：四页合计 error %d 条" % (label, smoke_errors))
    rep.add("Q3", "四页各打开一遍，站外请求数为 0（%s）" % label, smoke_external == 0,
            "%s：四页合计站外请求 %d 个" % (label, smoke_external))

    # ---- V2 四页共用色板与字号
    CURRENT_CRITERION["cid"] = "V2"
    expect_bg = hex_to_rgb(brief["variables"].get("--paper", "#000000"))
    expect_nav = hex_to_rgb(brief["variables"].get("--moss", "#000000"))
    expect_body = brief["variables"].get("--fs-body", "")
    expect_title = brief["variables"].get("--fs-title", "")
    expect_small = brief["variables"].get("--fs-small", "")
    expect_card = brief["variables"].get("--fs-card", "")

    sheets_ok = all(styles[name]["sheets"] == ["assets/site.css"] and
                    styles[name]["inlineStyleTags"] == 0 and styles[name]["styleAttrs"] == 0
                    for name in PAGES)
    rep.add("V2", "四页各只引 assets/site.css 且无内联样式（%s）" % label, sheets_ok,
            "%s：四页样式表均为 assets/site.css，内联 <style> 0 个、style 属性 0 个" % label)

    values_ok = True
    for name in PAGES:
        item = styles[name]
        if not (item["bodyBg"] == expect_bg and item["bodyFont"] == expect_body and
                item["titleFont"] == expect_title and item["metaFont"] == expect_small and
                item["navColor"] == expect_nav):
            values_ok = False
    first = styles[PAGES[0]]
    rep.add("V2", "四页计算样式彼此相同且等于色板与字号取值（%s）" % label, values_ok,
            "%s：底色 %s、正文 %s、主标题 %s、次要文字 %s、当前导航色 %s" % (
                label, first["bodyBg"], first["bodyFont"], first["titleFont"], first["metaFont"],
                first["navColor"]))

    card_font = styles["index.html"]["cardFont"]
    rep.add("V2", "版块列表页卡片标题字号等于 --fs-card（%s）" % label, card_font == expect_card,
            "%s：卡片标题 %s" % (label, card_font))

    # ---- V1 帖子详情同屏与不溢出
    CURRENT_CRITERION["cid"] = "V1"
    goto(page, base + "thread.html?id=%s" % order[1], monitor)
    box = page.evaluate(BOX_JS)
    same_screen = (box["vw"] == VIEWPORT["width"] and box["vh"] == VIEWPORT["height"] and
                   box["titleTop"] >= 0 and box["bodyBottom"] <= box["vh"] and
                   box["titleBottom"] <= box["bodyTop"])
    rep.add("V1", "标题与首层正文同屏可见（%s）" % label, same_screen,
            "%s：标题 %d–%dpx、首层正文 %d–%dpx、视口 %d×%d" % (
                label, round(box["titleTop"]), round(box["titleBottom"]), round(box["bodyTop"]),
                round(box["bodyBottom"]), box["vw"], box["vh"]))
    no_overflow = all(styles[name]["scrollWidth"] <= styles[name]["clientWidth"] for name in PAGES)
    rep.add("V1", "1280 宽度下页面不溢出（%s）" % label, no_overflow,
            "%s：scrollWidth/clientWidth %s" % (label, "、".join(overflow)))

    # ---- V3 版块列表卡片
    CURRENT_CRITERION["cid"] = "V3"
    goto(page, base + "index.html", monitor)
    try_wait_images(page)
    cards = page.evaluate(CARDS_JS)
    rendered = sum(1 for card in cards if card["complete"] and card["naturalWidth"] > 0)
    rep.add("V3", "20 张主题配图全部渲染成功（%s）" % label, rendered == 20 and len(cards) == 20,
            "%s：%d/%d 张 naturalWidth > 0" % (label, rendered, len(cards)))

    bad_cards = []
    for card in cards:
        parts = {key: card[key] for key in ("image", "title", "board", "tags")}
        if not all(rect_inside(parts[key], card["card"]) for key in parts):
            bad_cards.append(card["id"] + "（越出卡片）")
            continue
        keys = sorted(parts)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                if rects_overlap(parts[keys[i]], parts[keys[j]]):
                    bad_cards.append("%s（%s 与 %s 重叠）" % (card["id"], keys[i], keys[j]))
    rep.add("V3", "每张卡片的配图、标题、版块名、标签都在卡片内且两两不重叠（%s）" % label,
            not bad_cards and len(cards) == 20,
            "%s：%d 张卡片，违规 %d 处" % (label, len(cards), len(bad_cards)) +
            ("" if not bad_cards else "：" + "、".join(bad_cards[:3])))

    csv_by_tid = {tid: rows_of_thread(rows, tid) for tid in order}
    field_bad = []
    for card in cards:
        csv_rows = csv_by_tid.get(card["id"], [])
        if not csv_rows:
            field_bad.append("%s（CSV 无此主题）" % card["id"])
            continue
        first = csv_rows[0]
        if (card["titleText"] != first["title"] or card["boardText"] != first["board"] or
                card["authorText"] != first["author"] or card["timeText"] != first["posted_at"] or
                card["floorsText"] != "%d 层" % len(csv_rows) or
                "|".join(card["tagTexts"]) != first["tags"]):
            field_bad.append(card["id"])
    rep.add("V3", "20 张卡片显示的标题、版块、作者、发帖时间、楼层数与标签与 CSV 一致（%s）" % label,
            not field_bad and len(cards) == 20,
            "%s：%d/20 张卡片相符" % (label, 20 - len(field_bad)) +
            ("" if not field_bad else "；不符 " + "、".join(field_bad[:3])))

    # ---- Q1 / Q2 20 个详情页
    CURRENT_CRITERION["cid"] = "Q1"
    observed = []
    floor_counts = {}
    floor_labels = {}
    head_author = {}
    head_time = {}
    for tid in order:
        goto(page, base + "thread.html?id=%s" % tid, monitor)
        info = page.evaluate(READ_THREAD_JS)
        floor_counts[tid] = len(info["floors"])
        floor_labels[tid] = info["floorsLabel"]
        head_author[tid] = info["author"]
        head_time[tid] = info["posted_at"]
        for floor in info["floors"]:
            match = re.match(r"^(\d+) 楼$", floor["floorText"])
            observed.append({
                "thread_id": info["crumbId"],
                "title": info["title"],
                "board": info["board"],
                "author": floor["author"],
                "posted_at": floor["posted_at"],
                "floor": match.group(1) if match else floor["floorText"],
                "tags": "|".join(info["tags"]),
                "body": floor["body"],
            })

    count_ok = all(floor_counts[tid] == len(rows_of_thread(rows, tid)) for tid in order)
    rep.add("Q1", "20 个主题显示的楼层数与 CSV 行数相符（%s）" % label,
            count_ok and len(observed) == 60,
            "%s：%d/20 个主题相符，合计 %d 层" % (label, sum(
                1 for tid in order if floor_counts[tid] == len(rows_of_thread(rows, tid))), len(observed)))

    label_ok_count = sum(1 for tid in order
                         if floor_labels[tid] == "%d 层" % len(rows_of_thread(rows, tid)))
    rep.add("Q1", "详情页显示的「N 层」与 CSV 行数相符（%s）" % label, label_ok_count == 20,
            "%s：%d/20 个主题相符" % (label, label_ok_count))

    mismatches = []
    CURRENT_CRITERION["cid"] = "Q2"
    for index, (expected, actual) in enumerate(zip(rows, observed)):
        for key in CSV_HEADER:
            if expected[key] != actual[key]:
                mismatches.append("第 %d 行 %s：CSV %r / 页面 %r" % (index + 1, key, expected[key], actual[key]))
                break
    if len(observed) != len(rows):
        mismatches.append("行数：CSV %d / 页面 %d" % (len(rows), len(observed)))
    rep.add("Q2", "前端读出的 60 个楼层与 threads.csv 逐行相符（%s）" % label, not mismatches,
            "%s：比对 %d 行，不一致 %d 处" % (label, min(len(rows), len(observed)), len(mismatches)) +
            ("" if not mismatches else "；首处 " + mismatches[0]))

    body_bad = 0
    if payload is not None:
        expected_bodies = []
        for thread in payload.get("threads", []):
            for floor in thread.get("floors", []):
                expected_bodies.append(floor.get("body"))
        if len(expected_bodies) != len(observed):
            body_bad = abs(len(expected_bodies) - len(observed)) or 1
        else:
            body_bad = sum(1 for a, b in zip(expected_bodies, observed) if a != b["body"])
    else:
        body_bad = len(observed)
    rep.add("Q2", "楼层正文与 assets/threads.js 一致（%s）" % label, body_bad == 0,
            "%s：%d/%d 层正文相符" % (label, len(observed) - body_bad, len(observed)))

    head_bad = [tid for tid in order
                if head_author[tid] != rows_of_thread(rows, tid)[0]["author"]
                or head_time[tid] != rows_of_thread(rows, tid)[0]["posted_at"]]
    rep.add("Q2", "详情页显示的楼主与发帖时间等于该主题第 1 层的 author 与 posted_at（%s）" % label,
            not head_bad,
            "%s：%d/20 个主题相符" % (label, 20 - len(head_bad)) +
            ("" if not head_bad else "；不符 " + "、".join(head_bad[:3])))

    # ---- F1 版块与标签筛选
    CURRENT_CRITERION["cid"] = "F1"
    goto(page, base + "index.html", monitor)
    try_click(page, '.board-item[data-board="%s"]' % BOARD_FOR_FILTER)
    ids = page.eval_on_selector_all(".thread-card", "els => els.map((e) => e.getAttribute('data-thread-id'))")
    expected_board = [tid for tid in order if rows_of_thread(rows, tid)[0]["board"] == BOARD_FOR_FILTER]
    count_text = text_of(page, "#list-count") or ""
    ok = ids == expected_board and len(ids) == 5 and count_text.startswith("共 5 个主题")
    rep.add("F1", "按版块「%s」筛出 5 个主题（%s）" % (BOARD_FOR_FILTER, label), ok,
            "%s：筛出 %d 个（%s），计数文字「%s」" % (label, len(ids), "、".join(ids), count_text.strip()))

    try_click(page, '.tag-chip[data-tag="%s"]' % TAG_FOR_FILTER)
    ids2 = page.eval_on_selector_all(".thread-card", "els => els.map((e) => e.getAttribute('data-thread-id'))")
    expected_tag = [tid for tid in expected_board
                    if TAG_FOR_FILTER in rows_of_thread(rows, tid)[0]["tags"].split("|")]
    rep.add("F1", "再叠加标签「%s」结果与 CSV 一致（%s）" % (TAG_FOR_FILTER, label), ids2 == expected_tag,
            "%s：剩 %d 个（%s）" % (label, len(ids2), "、".join(ids2)))

    try_click(page, '.tag-chip[data-tag=""]')
    ids3 = page.eval_on_selector_all(".thread-card", "els => els.map((e) => e.getAttribute('data-thread-id'))")
    try_click(page, '.board-item[data-board=""]')
    ids4 = page.eval_on_selector_all(".thread-card", "els => els.map((e) => e.getAttribute('data-thread-id'))")
    rep.add("F1", "点「全部标签」与「全部」后恢复（%s）" % label,
            ids3 == expected_board and ids4 == order,
            "%s：全部标签后 %d 个、全部版块后 %d 个" % (label, len(ids3), len(ids4)))

    # ---- F2 打开第 2 个主题
    CURRENT_CRITERION["cid"] = "F2"
    try_click(page, '.board-item[data-board="%s"]' % BOARD_FOR_FILTER)
    try_click(page, ".thread-card:nth-child(2) .card-link")
    try_wait_url(page, lambda url: "thread.html" in url)
    page.wait_for_load_state("load")
    info = page.evaluate(READ_THREAD_JS)
    second = expected_board[1] if len(expected_board) > 1 else ""
    csv_rows = rows_of_thread(rows, second) if second else []
    title_ok = (bool(csv_rows) and info["id"] == second and info["title"] == csv_rows[0]["title"]
                and info["board"] == csv_rows[0]["board"])
    rep.add("F2", "从筛选结果打开第 2 个主题（%s）" % label, title_ok,
            "%s：打开 %s「%s」" % (label, info["id"], info["title"]))

    floors_ok = True
    numbers = []
    for index, floor in enumerate(info["floors"]):
        match = re.match(r"^(\d+) 楼$", floor["floorText"])
        number = int(match.group(1)) if match else -1
        numbers.append(number)
        if index < len(csv_rows):
            if (number != index + 1 or floor["author"] != csv_rows[index]["author"] or
                    floor["posted_at"] != csv_rows[index]["posted_at"]):
                floors_ok = False
        else:
            floors_ok = False
    floors_ok = floors_ok and numbers == [1, 2, 3]
    rep.add("F2", "楼层号从 1 起连续递增，作者与时间与 CSV 相符（%s）" % label, floors_ok,
            "%s：楼层号 %s，共 %d 层" % (label, "、".join(str(n) for n in numbers), len(info["floors"])))

    # ---- F3 引用第 3 层
    CURRENT_CRITERION["cid"] = "F3"
    third = info["floors"][2] if len(info["floors"]) > 2 else {"author": "", "body": ""}
    try_click(page, '.floor[data-floor="3"] .btn-quote')
    quote_visible = page.is_visible("#quote-box")
    quote_text = (text_of(page, "#quote-text") or "").strip()
    quote_ok = (quote_visible and quote_text.startswith("引用 3 楼 · %s：" % third["author"]) and
                third["body"][:20] in quote_text)
    rep.add("F3", "点第 3 层「引用」后回复区出现引用块（%s）" % label, quote_ok,
            "%s：引用块%s，内容「%s」" % (label, "可见" if quote_visible else "不可见", quote_text[:34]))

    reply_text = "同意楼上的看法，明天早上我带单筒去河口再确认一次。"
    try_fill(page, "#reply-body", reply_text)
    try_click(page, '#reply-form button[type="submit"]')
    after = page.evaluate(READ_THREAD_JS)
    last = after["floors"][-1] if after["floors"] else {}
    reply_ok = (len(after["floors"]) == 4 and last.get("quote", "").startswith("引用 3 楼 · %s：" % third["author"])
                and last.get("body") == reply_text)
    rep.add("F3", "提交回复后楼层数加 1 且新楼层保留引用（%s）" % label, reply_ok,
            "%s：楼层 %d → %d，新楼层引用「%s」" % (
                label, len(info["floors"]), len(after["floors"]), str(last.get("quote", ""))[:24]))

    page.reload(wait_until="load")
    back = page.evaluate(READ_THREAD_JS)
    back_quotes = sum(1 for floor in back["floors"] if floor.get("quote"))
    quote_box_visible = page.is_visible("#quote-box")
    back_ok = (len(back["floors"]) == len(rows_of_thread(rows, second)) and back_quotes == 0
               and not quote_box_visible)
    rep.add("F3", "刷新详情页后楼层数回到 CSV 的层数且无引用块（%s）" % label, back_ok,
            "%s：刷新后 %d 层、楼层引用块 %d 处、回复区引用框%s" % (
                label, len(back["floors"]), back_quotes, "可见" if quote_box_visible else "不可见"))

    # ---- F4 发帖表单核验与标签上限
    CURRENT_CRITERION["cid"] = "F4"
    goto(page, base + "compose.html", monitor)
    try_click(page, '#compose-form button[type="submit"]')
    error_visible = page.is_visible("#compose-error")
    error_text = (text_of(page, "#compose-error") or "").strip()
    fields_ok = error_visible and all(word in error_text for word in ("标题", "正文", "版块", "标签"))
    rep.add("F4", "空表提交被拦下并提示缺项（%s）" % label, fields_ok,
            "%s：提示「%s」" % (label, error_text[:40]))

    title_value = "北堤林带今早的柳莺混群"
    body_value = "早上七点在北堤林带走了一趟，柳莺和山雀混群，大约二十只。"
    four_tags = ["水鸟", "迁徙", "记录贴", "夜观"]
    three_tags = ["水鸟", "迁徙", "记录贴"]

    def fill_form(tags):
        try_fill(page, "#post-title", title_value)
        try_select(page, "#post-board", "公园绿地")
        for tag in tags:
            try_check(page, 'input[name="tags"][value="%s"]' % tag)

    fill_form(four_tags)
    tag_style = page.evaluate("""() => {
      const node = document.querySelector('#tag-count');
      const cs = getComputedStyle(node);
      return {color: cs.color, weight: cs.fontWeight, text: node.textContent};
    }""")
    amber = hex_to_rgb(brief["variables"].get("--amber", "#000000"))
    color_ok = (tag_style["color"] == amber and tag_style["weight"] == "700"
                and "4 / 3" in tag_style["text"])
    rep.add("F4", "选到第 4 个标签时计数提示为琥珀色加粗（%s）" % label, color_ok,
            "%s：计数「%s」颜色 %s、字重 %s" % (
                label, tag_style["text"].strip(), tag_style["color"], tag_style["weight"]))
    try_fill(page, "#post-body", body_value)
    try_click(page, '#compose-form button[type="submit"]')
    stayed = "compose.html" in page.url
    limit_text = (text_of(page, "#compose-error") or "").strip()
    goto(page, base + "mine.html", monitor)
    mine_count = page.eval_on_selector_all(".mine-item", "els => els.length")
    blocked_ok = stayed and "标签最多 3 个" in limit_text and mine_count == 0
    rep.add("F4", "提交带 4 个标签的帖被拦下（%s）" % label, blocked_ok,
            "%s：%s，提示「%s」，我的帖子 %d 篇" % (
                label, "仍停在发帖页" if stayed else "离开了发帖页", limit_text[:28], mine_count))

    goto(page, base + "compose.html", monitor)
    fill_form(three_tags)
    try_fill(page, "#post-body", body_value)
    try_click(page, '#compose-form button[type="submit"]')
    try_wait_url(page, lambda url: "mine.html" in url)
    page.wait_for_load_state("load")
    three_ok = "mine.html" in page.url
    rep.add("F4", "3 个标签可以提交（%s）" % label, three_ok,
            "%s：提交后进入 %s" % (label, "mine.html" if three_ok else page.url))

    # ---- F5 我的帖子与持久化
    CURRENT_CRITERION["cid"] = "F5"
    before = page.evaluate(MINE_JS)
    count_text = (text_of(page, "#mine-count") or "").strip()
    landed_ok = (len(before) == 1 and before[0]["title"] == title_value and before[0]["board"] == "公园绿地"
                 and before[0]["tags"] == three_tags and before[0]["body"] == body_value
                 and count_text == "共 1 篇")
    rep.add("F5", "发帖成功后进入我的帖子并出现刚发的帖（%s）" % label, landed_ok,
            "%s：%d 篇，标题「%s」，计数「%s」" % (label, len(before), before[0]["title"] if before else "", count_text))

    page.reload(wait_until="load")
    after_reload = page.evaluate(MINE_JS)
    persist_ok = after_reload == before and len(after_reload) == 1
    rep.add("F5", "刷新页面后我的帖子条数与刷新前相同（%s）" % label, persist_ok,
            "%s：刷新前 %d 篇、刷新后 %d 篇，内容%s" % (
                label, len(before), len(after_reload), "一致" if after_reload == before else "不一致"))

    other_page = context.new_page()
    monitor.attach(other_page)
    goto(other_page, base + "mine.html", monitor)
    other = other_page.evaluate(MINE_JS)
    other_page.close()
    rep.add("F5", "另开一个标签页打开我的帖子，帖子仍在（%s）" % label,
            other == before and len(other) == 1,
            "%s：新标签页 %d 篇，内容%s" % (label, len(other), "一致" if other == before else "不一致"))

    goto(page, base + "index.html", monitor)
    list_titles = page.eval_on_selector_all(
        ".thread-card", "els => els.map((e) => e.querySelector('.card-title').textContent)")
    index_ok = len(list_titles) == 20 and title_value not in list_titles
    rep.add("F5", "发帖后再打开版块列表仍是 20 张卡片且不含刚发的标题（%s）" % label, index_ok,
            "%s：列表 %d 张卡片，含刚发标题：%s" % (
                label, len(list_titles), "是" if title_value in list_titles else "否"))

    # ---- Q3 全程汇总
    CURRENT_CRITERION["cid"] = "Q3"
    totals = monitor.counts()
    rep.add("Q3", "全程（含 20 个详情页与操作流程）无控制台 error、无站外请求（%s）" % label,
            totals["errors"] == 0 and totals["external"] == 0 and totals["failed"] == 0,
            "%s：error %d 条、站外请求 %d 个、本地失败请求 %d 个" % (
                label, totals["errors"], totals["external"], totals["failed"]))

    context.close()


def run_browser(rep, data, port):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for mode in ("file", "http"):
                if mode == "file":
                    base = REF.as_uri() + "/"
                    allowed = ["file://"]
                    server = None
                else:
                    server, used_port = start_server(REF, port)
                    base = "http://127.0.0.1:%d/" % used_port
                    allowed = [base]
                try:
                    CURRENT_MODE["name"] = mode
                    run_mode(rep, browser, mode, base, allowed, data)
                finally:
                    if server is not None:
                        server.shutdown()
                        server.server_close()
        finally:
            browser.close()


# ------------------------------------------------------------------ 报告
def file_level_checks(rep, data):
    """与打开方式无关的判据断言：V2 的 :root 取值、V3 的配图用色、Q3 的 README。"""
    brief = data["brief"]
    css = read_text(REF / "assets" / "site.css")
    root = re.search(r":root\s*\{(.*?)\}", css, re.S)
    declared = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", root.group(1))) if root else {}
    expected = brief["variables"]
    colors = {name: value for name, value in expected.items() if re.match(r"^#[0-9a-fA-F]{6}$", value)}
    fonts = {name: value for name, value in expected.items() if re.match(r"^\d+px$", value)}
    bad = [name for name, value in expected.items()
           if declared.get(name, "").strip().lower() != value.lower()]
    ok = not bad and len(colors) == 7 and len(fonts) == 4
    rep.add("V2", "site.css 的 :root 色板与字号取值与需求原文一致", ok,
            "色板 %d 个、字号 %d 档，不符 %d 项" % (len(colors), len(fonts), len(bad)) +
            ("" if not bad else "：" + "、".join(sorted(bad))))

    palette = {value.lower() for value in colors.values()}
    hex_re = re.compile(r"#[0-9a-fA-F]{3,8}\b")
    func_re = re.compile(r"\b(?:rgba?|hsla?)\s*\(", re.I)
    outside = []
    external_refs = []
    svg_files = ["02-inputs/" + name for name in walk_files(INPUTS) if name.endswith(".svg")]
    for rel in svg_files:
        text = read_text(TASK_DIR / rel)
        for value in hex_re.findall(text):
            if value.lower() not in palette:
                outside.append("%s→%s" % (rel, value))
        if func_re.search(text):
            outside.append("%s→rgb()/hsl() 颜色" % rel)
        for match in re.finditer(r"https?://[^\s\"'<>)]+", text):
            host = match.group(0).split("//", 1)[1].split("/")[0].split(":")[0]
            if host != "www.w3.org":
                external_refs.append("%s→%s" % (rel, host))
        if "<image" in text:
            external_refs.append("%s→<image>" % rel)
    rep.add("V3", "20 张配图与两张参考图全文只用色板颜色（含属性、style 属性与 <style> 块）且无外链引用",
            not outside and not external_refs and len(svg_files) == 22,
            "扫描 %d 个 SVG，色板外颜色 %d 处、外链 %d 处" % (len(svg_files), len(outside), len(external_refs)) +
            ("" if not outside else "：" + "、".join(sorted(set(outside))[:3])))

    readme = read_text(REF / "README.md")
    need = ["无需构建", "双击", "python -m http.server 4173 --directory 03-reference", "04-rubric/check.py",
            "pip install playwright", "playwright install chromium"]
    missing = [item for item in need if item not in readme]
    rep.add("Q3", "README.md 写明构建、启动、依赖安装与判定指令", not missing,
            "6 项说明齐全" if not missing else "缺 " + "、".join(missing))


def print_report(rep, criteria):
    print("== 结构与合同核对（验收 1 / 4 / 5）==")
    for row in rep.rows_of("S"):
        print("[%s] %s %s | 实测：%s" % (row["aid"], verdict(row["ok"]), row["name"], row["measured"]))

    criterion_ok = 0
    assertion_total = 0
    assertion_ok = 0
    for group, _need in GROUPS:
        items = [item for item in criteria if item["group"] == group]
        print("== 判据 · %s（%d 条）==" % (group, len(items)))
        for item in items:
            rows = rep.rows_of(item["id"])
            if not rows:
                rows = [{
                    "aid": "%s.0" % item["id"], "name": "判据未落成断言",
                    "ok": False, "measured": "0 条断言",
                }]
            ok = all(row["ok"] for row in rows)
            if ok:
                criterion_ok += 1
            assertion_total += len(rows)
            assertion_ok += sum(1 for row in rows if row["ok"])
            print("[%s] %s %s" % (item["id"], verdict(ok), item["title"]))
            for row in rows:
                print("  [%s] %s %s | 实测：%s" % (row["aid"], verdict(row["ok"]), row["name"], row["measured"]))

    struct_rows = rep.rows_of("S")
    struct_ok = sum(1 for row in struct_rows if row["ok"])
    print("== 汇总 ==")
    print("结构断言：%d/%d PASS" % (struct_ok, len(struct_rows)))
    for group, _need in GROUPS:
        items = [item for item in criteria if item["group"] == group]
        group_ok = 0
        group_asserts = 0
        group_assert_ok = 0
        for item in items:
            rows = rep.rows_of(item["id"])
            group_asserts += len(rows)
            group_assert_ok += sum(1 for row in rows if row["ok"])
            if rows and all(row["ok"] for row in rows):
                group_ok += 1
        print("%s：%d/%d 条 PASS（断言 %d/%d）" % (group, group_ok, len(items), group_assert_ok, group_asserts))
    print("判据合计：%d/%d 条 PASS" % (criterion_ok, len(criteria)))
    print("断言合计：%d/%d PASS" % (assertion_ok + struct_ok, assertion_total + len(struct_rows)))
    all_ok = (criterion_ok == len(criteria) and struct_ok == len(struct_rows) and
              assertion_ok == assertion_total)
    print("结论：全部通过" if all_ok else "结论：存在未通过项")
    return all_ok


def main(argv=None):
    parser = argparse.ArgumentParser(description="苔檐羽讯交付仓库自动判定")
    parser.add_argument("--port", type=int, default=0, help="自带静态服务的端口，缺省由系统分配")
    args = parser.parse_args(argv)

    force_utf8_output()
    rep = Reporter()
    brief = parse_brief()
    criteria = parse_rubric()
    data = run_structure(rep, brief, criteria)

    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        print("== 结构与合同核对（验收 1 / 4 / 5）==")
        for row in rep.rows_of("S"):
            print("[%s] %s %s | 实测：%s" % (row["aid"], verdict(row["ok"]), row["name"], row["measured"]))
        print("缺少 Playwright（%s），浏览器判据未执行；请先 pip install playwright 并 playwright install chromium。"
              % type(exc).__name__)
        return 2

    file_level_checks(rep, data)
    try:
        run_browser(rep, data, args.port)
    except Exception as exc:  # noqa: BLE001
        mode = CURRENT_MODE["name"]
        current = CURRENT_CRITERION["cid"]
        if current:
            rep.add(current, "判定流程中断（%s）" % (mode or "未知方式"), False,
                    "执行中断（%s）" % type(exc).__name__)
        for item in criteria:
            if item["id"] == current:
                continue
            if not any(row.get("mode") == mode for row in rep.rows_of(item["id"])):
                rep.add(item["id"], "判定流程中断（%s）" % (mode or "未知方式"), False,
                        "执行中断（%s）" % type(exc).__name__)

    covered = [item["id"] for item in criteria if rep.rows_of(item["id"])]
    rep.add("S", "rubric.md 的每条判据在 check.py 里都落成断言",
            len(covered) == len(criteria),
            "%d/%d 条判据有断言" % (len(covered), len(criteria)), aid="S17")

    all_ok = print_report(rep, criteria)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
