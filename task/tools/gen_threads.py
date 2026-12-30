#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/gen_threads.py —— 城市观鸟社区论坛「苔檐羽讯」的素材与前端数据生成脚本。

口径（合同两处说法的合并读法）：
  1. 先用本脚本里的固定参数写出 02-inputs/threads.csv（20 个主题、60 个楼层行）；
  2. 再读回这份 threads.csv，由它派生：
       - 02-inputs/images/<thread_id>.svg      20 张主题配图（版块、标签、楼层数都来自 CSV）
       - 02-inputs/参考图-版块列表.svg          版块列表页设计稿示意
       - 02-inputs/参考图-帖子详情.svg          帖子详情页设计稿示意
       - 03-reference/assets/threads.js        前端直接加载的数据（CSV 逐行 + 配图 base64 内嵌）
  全程不取随机数、不读系统时间、不联网；复跑产物逐字节相同。
  楼层正文不在 CSV 的七列里（合同固定列名），由本脚本按 (thread_id, floor) 从下方固定文案表取出，
  写进 threads.js；CSV 与 threads.js 的七列逐行一致。

用法：
  python tools/gen_threads.py                # 写入仓库（默认输出到 task/ 目录）
  python tools/gen_threads.py --out-dir DIR  # 写到别处（判定脚本用它做复跑比对）
  python tools/gen_threads.py --verify       # 只比对，不写盘；不一致时退出码 1
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

TASK_DIR = Path(__file__).resolve().parents[1]

SITE_NAME = "苔檐羽讯"

# 色板：与 03-reference/assets/site.css 的 :root 变量同值，配图与参考图只用这七个颜色（深浅靠 fill-opacity）。
PAPER = "#f4f1e6"
CARD = "#fcfbf6"
INK = "#1e2a24"
MUTE = "#5c6a62"
MOSS = "#2e6b4f"
AMBER = "#c2761c"
LINE = "#d9d3c1"
PALETTE = [PAPER, CARD, INK, MUTE, MOSS, AMBER, LINE]
FONT_STACK = "'Microsoft YaHei','PingFang SC','Hiragino Sans GB','Noto Sans CJK SC',sans-serif"

CSV_HEADER = ["thread_id", "title", "board", "author", "posted_at", "floor", "tags"]
TAG_SEP = "|"

# ---------------------------------------------------------------- 固定参数：20 个主题 × 3 层
# (thread_id, title, board, tags, [(作者, 发帖时间, 正文), ...])
THREADS = [
    ("T01", "芦汀湿地今早的鸻鹬小群", "城郊湿地", ["水鸟", "迁徙"], [
        ("苇风", "2026-11-02 06:40", "六点半到芦汀湿地北岸，潮水刚退，泥滩上有十七八只小型鸻鹬在跑，飞行时翼带白色。距离太远，只看清其中三只的黑色胸带。"),
        ("潮间带", "2026-11-02 08:05", "金眶鸻在城郊泥滩很常见。你说的黑色胸带如果完整闭合，也可能是环颈鸻，拍到侧面照就好认了。"),
        ("苇风", "2026-11-02 09:30", "补一张侧面照，胸前黑带没有闭合，眼周黄色明显，按你说的应该是金眶鸻。"),
    ]),
    ("T02", "东岸河口那只一直站着不飞的大鸟", "城郊湿地", ["求鉴定", "水鸟"], [
        ("白眉", "2026-11-05 07:15", "东岸河口老闸口下面站着一只大鸟，灰白羽、腿很长，从七点看到八点没有飞起来一次，隔着水远，认不准。"),
        ("夜鹭守望", "2026-11-05 08:40", "腿很长、灰白羽、站在浅水不动，先排除鹭类。嘴是不是又粗又直？如果是，鹳类的可能性大。"),
        ("白眉", "2026-11-05 10:12", "嘴确实粗直，飞行时脖子是伸直的，尾下白色明显，应该是白鹳一类。"),
    ]),
    ("T03", "苔石滩夜观记录：三种鹭和一只秧鸡", "城郊湿地", ["夜观", "水鸟", "记录贴"], [
        ("夜鹭守望", "2026-11-08 21:20", "今晚带手电去苔石滩，沿木栈道走了一趟，记录到三种鹭：苍鹭、夜鹭、白鹭，另外在芦苇边缘听到一声短促的叫声，像是秧鸡。"),
        ("晨雾", "2026-11-08 22:05", "夜鹭在栈道下面那几棵树上一直有，白鹭这个季节少了。你听到的叫声如果连续两三声，可能是黑水鸡。"),
        ("夜鹭守望", "2026-11-08 22:47", "又听了一次，是单声短促，尾下有白色斑块，飞起来的时候看到了，记成秧鸡更稳妥，下次带录音笔。"),
    ]),
    ("T04", "河口涨潮前后的鸟况差别有多大", "城郊湿地", ["水鸟", "记录贴"], [
        ("观潮", "2026-11-12 06:10", "连续两周在东岸河口记录涨潮前后的鸟况，退潮后两小时鸟最多，涨到一半时鹭类会往上游飞，鸻鹬基本看不见了。"),
        ("潮间带", "2026-11-12 07:50", "和我这边一致。潮位到一半以后泥滩被淹，鸻鹬只能落到内侧的浅水塘，那边更容易走近。"),
        ("观潮", "2026-11-12 09:02", "今天试着往内侧浅水塘走，果然有十几只鸻鹬，混在一群白鹭里，警戒距离大约三十米。"),
    ]),
    ("T05", "芦汀湿地冬季水面结冰后还剩哪些鸟", "城郊湿地", ["水鸟", "越冬"], [
        ("芦花", "2026-12-03 08:25", "十二月初芦汀湿地北岸开始结冰，早上只剩中间一块开阔水面，鸟都挤在那儿，清点了一下有四十多只，种类比秋天少。"),
        ("河湾客", "2026-12-03 10:15", "结冰以后绿头鸭和斑嘴鸭会留在开阔水面，鹭类会往河口跑。你那边有没有看到天鹅？"),
        ("芦花", "2026-12-03 12:40", "有一只灰色大鸟在冰缘附近游，体型比鸭子大得多，脖子不长，没看清是不是天鹅，明天带单筒去。"),
    ]),
    ("T06", "青榆公园的乌鸫今年换巢了吗", "公园绿地", ["留鸟", "记录贴"], [
        ("青榆树下", "2026-11-14 07:40", "去年乌鸫在青榆公园东门的樟树上做巢，今年同一棵树上没见到，园区修剪过枝条，不知道它们挪到哪儿去了。"),
        ("松果", "2026-11-14 08:30", "修剪过的树它们一般不再用。我这边在北堤林带的紫薇丛里见过两只叼泥的，可能搬过去了。"),
        ("青榆树下", "2026-11-14 17:05", "今天绕到北堤林带看了一圈，紫薇丛里果然有巢的痕迹，两只成鸟在附近跳，巢材是泥和枯草。"),
    ]),
    ("T07", "梧桐里绿地拍到一对灰喜鹊在育雏", "公园绿地", ["育雏", "记录贴"], [
        ("灰羽", "2026-11-18 06:55", "梧桐里绿地中间的朴树上有一对灰喜鹊在育雏，亲鸟每隔十几分钟回巢一次，衔的都是青虫，幼鸟叫声很尖。"),
        ("檐角", "2026-11-18 08:12", "灰喜鹊在城市绿地里育雏很常见，别靠太近，巢下两米内它们会放弃喂食。"),
        ("灰羽", "2026-11-18 09:40", "保持在十五米外用长焦拍的，没有靠近。幼鸟大概三只，尾羽还没长齐。"),
    ]),
    ("T08", "公园松林里的戴胜最近常在哪片草坪", "公园绿地", ["留鸟", "求鉴定"], [
        ("栗背", "2026-11-21 15:20", "青榆公园西南角那片松林里，最近总有一只头顶有扇形羽冠的鸟在草坪上翻土，飞行时翅膀黑白相间，是戴胜吗？"),
        ("白眉", "2026-11-21 16:02", "头顶扇形羽冠加黑白相间的翅膀，是戴胜。它在草坪上翻土是在找虫子，冬天草地不喷药的话会一直在。"),
        ("栗背", "2026-11-21 17:30", "谢谢。刚才又看到了，它把冠羽张开又收拢，喙很长，弯着往土里探。"),
    ]),
    ("T09", "河湾绿道清晨五点半的鸟浪", "公园绿地", ["迁徙", "记录贴"], [
        ("晨雾", "2026-11-25 05:35", "河湾绿道清晨五点半，天刚亮，柳树林里有一阵很密的鸟浪，混着柳莺、山雀和两只鹀，持续了不到二十分钟就散了。"),
        ("苇风", "2026-11-25 06:20", "十一月下旬的鸟浪多是柳莺混群。你说的鹀如果头顶有栗色纵纹，可能是田鹀。"),
        ("晨雾", "2026-11-25 07:10", "两只鹀头顶都有栗色纵纹，尾上无白斑，按田鹀记。另外柳莺里有一只体型明显偏小，没认出来。"),
    ]),
    ("T10", "青榆公园湖心岛上的夜鹭群", "公园绿地", ["水鸟", "夜观"], [
        ("夜鹭守望", "2026-11-28 20:40", "青榆公园湖心岛上有一小群夜鹭，傍晚六点前后从岛上起飞往南去，天黑前回岛，白天都在岛上的树里站着。"),
        ("观潮", "2026-11-28 21:15", "湖心岛那几棵乌桕树上是它们的固定栖位，冬天叶子落了更容易数，我数过最多十四只。"),
        ("夜鹭守望", "2026-11-28 21:50", "今晚数到十一只，比你说的少三只，可能有几只换到北堤林带去了。"),
    ]),
    ("T11", "城市公园里的猛禽：红隼悬停观察记", "公园绿地", ["猛禽", "记录贴"], [
        ("北堤", "2026-12-06 16:10", "北堤林带外侧的草地上，一只红隼悬停了将近两分钟，尾羽末端黑色横带很明显，翅膀尖收得很紧，像钉在半空。"),
        ("栗背", "2026-12-06 17:00", "红隼悬停时尾羽会散成扇形，头部固定不动，这是它在找田鼠。城市草地上常见。"),
        ("北堤", "2026-12-06 17:45", "补一个细节：它悬停高度大约十五米，落下来两次都扑空，第二次抓到一只褐色的东西带走了。"),
    ]),
    ("T12", "阳台挂喂鸟器三个月，来了哪些食客", "阳台喂鸟", ["喂食", "记录贴"], [
        ("豆荚", "2026-11-16 18:30", "阳台挂喂鸟器三个月，来的主要是白头鹎和麻雀，偶尔有两只大山雀，冬天以后灰喜鹊也来抢过一次。"),
        ("檐角", "2026-11-16 19:20", "三个月就有大山雀很不错了。你挂的高度如果在一米五以上，麻雀会少一些。"),
        ("豆荚", "2026-11-16 20:05", "挂在两米一。麻雀确实少了，但灰喜鹊来得更勤，喂食器的顶棚被它踩坏过一次。"),
    ]),
    ("T13", "窗台上的白头鹎一家与我的距离", "阳台喂鸟", ["喂食", "育雏"], [
        ("檐角", "2026-11-22 07:25", "窗台外沿的绿萝丛里，白头鹎一家做了巢，离玻璃不到半米，我每天开窗都尽量轻，它们还是照常进出。"),
        ("灰羽", "2026-11-22 08:10", "半米太近了，育雏期最好把窗帘拉上一半，减少人影晃动，不然亲鸟会推迟喂食。"),
        ("檐角", "2026-11-22 09:00", "已经拉上一半了。今天早上亲鸟每八分钟回巢一次，幼鸟比上周安静，说明喂得顺。"),
    ]),
    ("T14", "喂鸟器清洁不彻底会不会传染疾病", "阳台喂鸟", ["喂食", "求助"], [
        ("松果", "2026-11-29 19:45", "喂鸟器每周洗一次，但角落里的谷壳总清不干净，最近有两只麻雀在喂食以后站在栏杆上发抖，清洁不彻底会传染吗？"),
        ("河湾客", "2026-11-29 20:30", "谷壳和粪便混在一起容易长霉，鸟的呼吸道很敏感。建议两周一次用淡肥皂水刷洗，晾干再装料。"),
        ("松果", "2026-11-29 21:15", "明白了，改成两周洗一次并彻底晾干。另外那两只麻雀观察了两天，状态恢复正常，应该不是生病。"),
    ]),
    ("T15", "朝南阳台冬天能留住哪些小鸟", "阳台喂鸟", ["喂食", "越冬"], [
        ("石滩", "2026-12-08 09:15", "朝南阳台冬天晒得到太阳，想知道能留住哪些小鸟。目前只有麻雀和白头鹎，喂的是小米和碎花生。"),
        ("豆荚", "2026-12-08 10:05", "朝南阳台冬天能留住的基本就是留鸟。想吸引山雀可以加一点葵花籽，但别放整粒花生，小鸟吞不下去。"),
        ("石滩", "2026-12-08 11:30", "换成葵花籽三天，今天来了两只大山雀，站在喂食杆上啄得很稳。"),
    ]),
    ("T16", "双筒望远镜 8×42 与 10×42 的取舍", "器材与记录", ["器材", "求助"], [
        ("林间雾", "2026-11-19 20:10", "在 8×42 和 10×42 之间犹豫。主要在湿地和公园用，步行多，背着走一上午，哪种更合适？"),
        ("北堤", "2026-11-19 21:00", "湿地开阔、距离远，10×42 的收益明显；公园林带里 8×42 的视野和亮度更好。步行多的话重量差别不大。"),
        ("林间雾", "2026-11-19 21:40", "我主要在湿地，先选 10×42，试用了朋友的 8×42 确实在林子里更舒服，但湿地里总觉得不够远。"),
    ]),
    ("T17", "观鸟记录表怎么排才便于回看", "器材与记录", ["记录贴", "求助"], [
        ("苔痕", "2026-11-26 21:05", "记录表目前按日期排，回看某个版块或者某种鸟的时候要翻很久，想问大家怎么排字段。"),
        ("观潮", "2026-11-26 21:50", "我按「日期｜地点｜版块｜鸟种｜数量｜行为｜天气」排，地点和版块放前面，回看时先按地点筛。"),
        ("苔痕", "2026-11-26 22:30", "把版块放到第二列以后好找多了，再加一列「记录人」方便和别人对账。"),
    ]),
    ("T18", "长焦相机在阴天的对焦设置", "器材与记录", ["器材", "记录贴"], [
        ("灰羽", "2026-12-01 18:20", "阴天在公园拍鸟，长焦端对焦总是来回拉风箱，快门一慢就糊。大家的设置是怎么配的？"),
        ("林间雾", "2026-12-01 19:05", "阴天先把 ISO 提到八百到一千六，快门守住六百分之一秒，对焦用单点加连续追焦，鸟小的时候把对焦框调小。"),
        ("灰羽", "2026-12-01 20:00", "按这个改了，ISO 一千二、快门六百分之一，对焦框缩小到中等，糊片少了一大半。"),
    ]),
    ("T19", "城市观鸟的记录本：纸质还是表格", "器材与记录", ["记录贴", "器材"], [
        ("河湾客", "2026-12-10 20:35", "用纸质本子记了半年，冬天戴手套写字不方便，想换电子表格，又怕丢。大家怎么选？"),
        ("苔痕", "2026-12-10 21:15", "我两样都用：出门带纸本，回来当天誊到表格，表格按地点和鸟种建两张表，回看靠筛选。"),
        ("河湾客", "2026-12-10 21:55", "誊写这一步我照做，表格里加了一列「天气」，冬天回看能解释不少数量波动。"),
    ]),
    ("T20", "雨后林带里的鸟声怎么录才干净", "器材与记录", ["记录贴", "器材"], [
        ("晨雾", "2026-12-15 19:30", "雨后北堤林带里鸟声很多，用手机录出来风声和滴水声盖过了鸟叫，有什么办法录得干净一点？"),
        ("灰羽", "2026-12-15 20:10", "把手机放在齐胸高的位置，麦克风朝上，用毛套或者一只旧袜子挡风，录的时候别走动。"),
        ("晨雾", "2026-12-15 20:50", "试了一次，袜子挡风有效，滴水声还是明显，录到三声连续的短叫，像是鹪鹩。"),
    ]),
]

# 楼层正文表：key = (thread_id, floor)，与 THREADS 同步（生成时做一致性断言）。
BODY = {}
for _tid, _title, _board, _tags, _floors in THREADS:
    for _i, (_author, _at, _body) in enumerate(_floors, start=1):
        BODY[(_tid, _i)] = _body


# ---------------------------------------------------------------- 小工具
def esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def svg_text(x, y, s, size=12, fill=INK, opacity=None, weight=None, anchor=None):
    attrs = [f'x="{x}"', f'y="{y}"', f'font-size="{size}"', f'fill="{fill}"']
    if opacity is not None:
        attrs.append(f'fill-opacity="{opacity}"')
    if weight:
        attrs.append(f'font-weight="{weight}"')
    if anchor:
        attrs.append(f'text-anchor="{anchor}"')
    attrs.append(f'font-family="{FONT_STACK}"')
    return f'<text {" ".join(attrs)}>{esc(s)}</text>'


def wrap(text: str, width: int):
    """按固定字数硬折行（参考图里的正文示意用）。"""
    return [text[i:i + width] for i in range(0, len(text), width)] or [""]


# ---------------------------------------------------------------- CSV
def build_csv_rows():
    rows = []
    for tid, title, board, tags, floors in THREADS:
        for i, (author, posted_at, _body) in enumerate(floors, start=1):
            rows.append({
                "thread_id": tid,
                "title": title,
                "board": board,
                "author": author,
                "posted_at": posted_at,
                "floor": str(i),
                "tags": TAG_SEP.join(tags),
            })
    return rows


def validate_rows(rows):
    assert len(rows) == 60, f"楼层行数应为 60，实得 {len(rows)}"
    tids = []
    for r in rows:
        for key in CSV_HEADER:
            v = r[key]
            assert v != "", f"{r['thread_id']} 的 {key} 为空"
            for bad in (",", '"', "\n", "\r"):
                assert bad not in v, f"{r['thread_id']} 的 {key} 含非法字符 {bad!r}"
        if r["thread_id"] not in tids:
            tids.append(r["thread_id"])
    assert len(tids) == 20, f"主题数应为 20，实得 {len(tids)}"
    by_thread = {}
    for r in rows:
        by_thread.setdefault(r["thread_id"], []).append(int(r["floor"]))
    for tid, floors in by_thread.items():
        assert floors == [1, 2, 3], f"{tid} 的楼层应为 1,2,3，实得 {floors}"
    boards = {}
    for tid in tids:
        board = next(r["board"] for r in rows if r["thread_id"] == tid)
        boards[board] = boards.get(board, 0) + 1
    assert boards.get("城郊湿地") == 5, f"城郊湿地应正好 5 个主题，实得 {boards.get('城郊湿地')}"
    assert sum(boards.values()) == 20
    for r in rows:
        tags = r["tags"].split(TAG_SEP)
        assert 1 <= len(tags) <= 3, f"{r['thread_id']} 的标签数应在 1–3"


def csv_bytes(rows) -> bytes:
    lines = [",".join(CSV_HEADER)]
    for r in rows:
        lines.append(",".join(r[k] for k in CSV_HEADER))
    return ("\n".join(lines) + "\n").encode("utf-8")


def read_csv(data: bytes):
    """读回 CSV（由它派生配图、参考图与 threads.js）。"""
    lines = data.decode("utf-8").split("\n")
    assert lines[-1] == "", "CSV 应以换行结尾"
    header = lines[0].split(",")
    assert header == CSV_HEADER, f"CSV 表头应为 {CSV_HEADER}，实得 {header}"
    rows = []
    for line in lines[1:-1]:
        parts = line.split(",")
        assert len(parts) == len(CSV_HEADER), f"CSV 行字段数不对：{line!r}"
        rows.append(dict(zip(CSV_HEADER, parts)))
    return rows


def group_threads(rows):
    """把 60 行按主题聚合，保持 CSV 里的主题先后顺序。"""
    order = []
    groups = {}
    for r in rows:
        tid = r["thread_id"]
        if tid not in groups:
            order.append(tid)
            groups[tid] = {
                "thread_id": tid,
                "title": r["title"],
                "board": r["board"],
                "tags": r["tags"].split(TAG_SEP),
                "floors": [],
            }
        groups[tid]["floors"].append({
            "floor": int(r["floor"]),
            "author": r["author"],
            "posted_at": r["posted_at"],
        })
    return [groups[t] for t in order]


# ---------------------------------------------------------------- 主题配图（只用色板颜色）
def scene_wetland():
    return [
        f'<rect width="320" height="200" fill="{MOSS}" fill-opacity="0.10"/>',
        f'<rect x="0" y="118" width="320" height="82" fill="{MOSS}" fill-opacity="0.22"/>',
        f'<path d="M0 134 q20 -8 40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0" fill="none" stroke="{MOSS}" stroke-opacity="0.55" stroke-width="2"/>',
        f'<path d="M0 154 q20 -8 40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0" fill="none" stroke="{MOSS}" stroke-opacity="0.40" stroke-width="2"/>',
        f'<g fill="none" stroke="{MOSS}" stroke-opacity="0.80" stroke-width="3" stroke-linecap="round">',
        '<path d="M40 120 C 38 92 44 72 52 50"/>',
        '<path d="M58 120 C 56 98 62 80 72 62"/>',
        '<path d="M76 120 C 76 102 82 86 92 72"/>',
        '</g>',
        f'<ellipse cx="53" cy="46" rx="4" ry="13" fill="{MOSS}" fill-opacity="0.80" transform="rotate(18 53 46)"/>',
        f'<ellipse cx="74" cy="58" rx="4" ry="12" fill="{MOSS}" fill-opacity="0.70" transform="rotate(22 74 58)"/>',
        f'<g fill="{INK}" fill-opacity="0.82">',
        '<ellipse cx="216" cy="110" rx="27" ry="15"/>',
        '<path d="M236 104 C 244 90 246 80 242 70 L 252 70 C 256 82 254 94 246 110 Z"/>',
        '<circle cx="250" cy="68" r="7"/>',
        '<path d="M256 66 L 284 70 L 256 73 Z"/>',
        '</g>',
        f'<g fill="none" stroke="{INK}" stroke-opacity="0.82" stroke-width="2.4" stroke-linecap="round">',
        '<path d="M210 124 L 208 150"/>',
        '<path d="M222 124 L 224 150"/>',
        '</g>',
    ]


def scene_park():
    return [
        f'<rect width="320" height="200" fill="{MOSS}" fill-opacity="0.08"/>',
        f'<rect x="0" y="130" width="320" height="70" fill="{MOSS}" fill-opacity="0.24"/>',
        f'<rect x="70" y="96" width="8" height="38" fill="{INK}" fill-opacity="0.45"/>',
        f'<circle cx="74" cy="84" r="30" fill="{MOSS}" fill-opacity="0.38"/>',
        f'<circle cx="98" cy="96" r="22" fill="{MOSS}" fill-opacity="0.30"/>',
        f'<rect x="204" y="102" width="7" height="32" fill="{INK}" fill-opacity="0.45"/>',
        f'<circle cx="207" cy="92" r="24" fill="{MOSS}" fill-opacity="0.34"/>',
        f'<g fill="{INK}" fill-opacity="0.82">',
        '<ellipse cx="152" cy="124" rx="19" ry="11"/>',
        '<circle cx="168" cy="114" r="7"/>',
        '<path d="M174 113 L 192 116 L 174 119 Z"/>',
        '<path d="M136 126 L 118 132 L 138 133 Z"/>',
        '</g>',
        f'<g fill="none" stroke="{INK}" stroke-opacity="0.82" stroke-width="2" stroke-linecap="round">',
        '<path d="M148 134 L 147 146"/>',
        '<path d="M157 134 L 158 146"/>',
        '</g>',
    ]


def scene_balcony():
    return [
        f'<rect width="320" height="200" fill="{AMBER}" fill-opacity="0.10"/>',
        f'<rect x="36" y="22" width="150" height="122" fill="{PAPER}" stroke="{LINE}" stroke-width="4"/>',
        f'<path d="M111 22 V144 M36 83 H186" fill="none" stroke="{LINE}" stroke-width="3"/>',
        f'<path d="M250 0 V50" fill="none" stroke="{INK}" stroke-opacity="0.50" stroke-width="2"/>',
        f'<path d="M224 50 L 276 50 L 263 34 L 237 34 Z" fill="{AMBER}" fill-opacity="0.75"/>',
        f'<rect x="229" y="50" width="42" height="36" fill="{CARD}" stroke="{LINE}" stroke-width="3"/>',
        f'<rect x="223" y="86" width="54" height="6" fill="{INK}" fill-opacity="0.55"/>',
        f'<g fill="{INK}" fill-opacity="0.82">',
        '<ellipse cx="204" cy="96" rx="15" ry="9"/>',
        '<circle cx="216" cy="88" r="6"/>',
        '<path d="M221 87 L 236 89 L 221 92 Z"/>',
        '<path d="M192 98 L 178 103 L 193 104 Z"/>',
        '<ellipse cx="252" cy="118" rx="14" ry="8"/>',
        '<circle cx="263" cy="111" r="5"/>',
        '<path d="M267 110 L 280 112 L 267 115 Z"/>',
        '<path d="M241 120 L 228 124 L 242 125 Z"/>',
        '</g>',
    ]


def scene_gear():
    return [
        f'<rect width="320" height="200" fill="{INK}" fill-opacity="0.06"/>',
        f'<rect x="52" y="34" width="122" height="142" rx="6" fill="{PAPER}" stroke="{LINE}" stroke-width="3"/>',
        f'<rect x="52" y="34" width="14" height="142" fill="{MOSS}" fill-opacity="0.55"/>',
        f'<g fill="none" stroke="{MUTE}" stroke-opacity="0.40" stroke-width="2">',
        '<path d="M80 62 H160"/>',
        '<path d="M80 84 H160"/>',
        '<path d="M80 106 H160"/>',
        '<path d="M80 128 H140"/>',
        '<path d="M80 150 H150"/>',
        '</g>',
        f'<circle cx="226" cy="116" r="27" fill="{CARD}" stroke="{INK}" stroke-opacity="0.70" stroke-width="4"/>',
        f'<circle cx="278" cy="116" r="27" fill="{CARD}" stroke="{INK}" stroke-opacity="0.70" stroke-width="4"/>',
        f'<rect x="246" y="108" width="14" height="14" fill="{INK}" fill-opacity="0.70"/>',
        f'<circle cx="226" cy="116" r="12" fill="{MOSS}" fill-opacity="0.25"/>',
        f'<circle cx="278" cy="116" r="12" fill="{MOSS}" fill-opacity="0.25"/>',
        f'<path d="M214 38 L 264 38 L 274 46 L 214 46 Z" fill="{AMBER}" fill-opacity="0.80"/>',
        f'<path d="M264 38 L 274 46 L 264 46 Z" fill="{INK}" fill-opacity="0.70"/>',
    ]


SCENES = {
    "城郊湿地": scene_wetland,
    "公园绿地": scene_park,
    "阳台喂鸟": scene_balcony,
    "器材与记录": scene_gear,
}


def thread_image_svg(thread) -> bytes:
    tid = thread["thread_id"]
    board = thread["board"]
    tags = thread["tags"]
    floor_count = len(thread["floors"])
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200" role="img" aria-label="{esc(tid + " " + board)} 主题配图">',
        f'<rect width="320" height="200" fill="{CARD}"/>',
    ]
    p += SCENES[board]()
    p.append(f'<rect x="10" y="10" width="56" height="26" rx="5" fill="{CARD}" fill-opacity="0.90"/>')
    p.append(svg_text(38, 29, tid, size=18, fill=INK, anchor="middle"))
    p.append(f'<rect x="244" y="10" width="66" height="26" rx="5" fill="{CARD}" fill-opacity="0.90"/>')
    p.append(svg_text(277, 29, f"{floor_count} 层", size=18, fill=INK, anchor="middle"))
    for i in range(floor_count):
        p.append(f'<rect x="{244 + i * 16}" y="42" width="12" height="6" rx="2" fill="{MOSS}" fill-opacity="0.70"/>')
    p.append(f'<rect x="0" y="160" width="320" height="40" fill="{CARD}" fill-opacity="0.94"/>')
    p.append(f'<line x1="0" y1="160" x2="320" y2="160" stroke="{LINE}" stroke-width="1"/>')
    x = 10
    for tag in tags:
        w = 20 + 18 * len(tag)
        p.append(f'<rect x="{x}" y="168" width="{w}" height="24" rx="12" fill="{AMBER}" fill-opacity="0.18"/>')
        p.append(svg_text(f"{x + w / 2:.1f}", 186, tag, size=18, fill=INK, anchor="middle"))
        x += w + 8
    p.append('</svg>')
    return ("\n".join(p) + "\n").encode("utf-8")


# ---------------------------------------------------------------- 两张参考图
def _header_bar():
    return [
        f'<rect x="0" y="0" width="1280" height="64" fill="{CARD}"/>',
        f'<line x1="0" y1="64" x2="1280" y2="64" stroke="{LINE}" stroke-width="2"/>',
        svg_text(40, 41, SITE_NAME, size=20, fill=INK, weight="bold"),
        svg_text(900, 41, "版块列表", size=16, fill=MOSS, weight="bold"),
        f'<rect x="900" y="52" width="64" height="3" fill="{MOSS}"/>',
        svg_text(1010, 41, "发帖", size=16, fill=MUTE),
        svg_text(1110, 41, "我的帖子", size=16, fill=MUTE),
    ]


def ref_board_list_svg(threads, boards, tags) -> bytes:
    p = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720" role="img" aria-label="参考图 版块列表">',
        f'<rect width="1280" height="720" fill="{PAPER}"/>',
    ]
    p += _header_bar()
    # 左侧版块栏
    p.append(f'<rect x="40" y="92" width="220" height="560" rx="8" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>')
    p.append(svg_text(60, 128, "版块", size=16, fill=INK, weight="bold"))
    p.append(f'<rect x="56" y="142" width="188" height="30" rx="6" fill="{MOSS}" fill-opacity="0.14"/>')
    p.append(svg_text(68, 163, f"全部　{len(threads)}", size=14, fill=MOSS, weight="bold"))
    y = 190
    for board in boards:
        count = sum(1 for t in threads if t["board"] == board)
        p.append(svg_text(68, y, f"{board}　{count}", size=14, fill=INK))
        y += 34
    p.append(f'<line x1="56" y1="{y - 10}" x2="244" y2="{y - 10}" stroke="{LINE}" stroke-width="1"/>')
    p.append(svg_text(60, y + 18, "点版块或标签筛选", size=13, fill=MUTE))
    # 标签行
    p.append(svg_text(300, 116, "标签", size=14, fill=MUTE))
    x = 348
    for tag in tags:
        w = 20 + 14 * len(tag)
        p.append(f'<rect x="{x}" y="98" width="{w}" height="26" rx="13" fill="{AMBER}" fill-opacity="0.18"/>')
        p.append(svg_text(f"{x + w / 2:.1f}", 116, tag, size=13, fill=INK, anchor="middle"))
        x += w + 10
    p.append(svg_text(300, 152, f"共 {len(threads)} 个主题", size=13, fill=MUTE))
    # 主题卡片（取前 4 个主题示意）
    cy = 172
    for t in threads[:4]:
        p.append(f'<rect x="300" y="{cy}" width="940" height="96" rx="8" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>')
        p.append(f'<rect x="316" y="{cy + 12}" width="120" height="72" rx="4" fill="{MOSS}" fill-opacity="0.16"/>')
        p.append(svg_text(376, cy + 54, "配图", size=13, fill=MUTE, anchor="middle"))
        p.append(svg_text(456, cy + 36, t["title"], size=18, fill=INK, weight="bold"))
        first = t["floors"][0]
        p.append(svg_text(456, cy + 58, f'{t["board"]} · {first["author"]} · {first["posted_at"]} · {len(t["floors"])} 层', size=13, fill=MUTE))
        tx = 456
        for tag in t["tags"]:
            w = 20 + 13 * len(tag)
            p.append(f'<rect x="{tx}" y="{cy + 66}" width="{w}" height="20" rx="10" fill="{AMBER}" fill-opacity="0.18"/>')
            p.append(svg_text(f"{tx + w / 2:.1f}", cy + 80, tag, size=12, fill=INK, anchor="middle"))
            tx += w + 8
        cy += 108
    p.append(svg_text(300, 664, "参考图 · 版块列表（设计稿示意，版块数与主题数取自 threads.csv）", size=13, fill=MUTE))
    p.append('</svg>')
    return ("\n".join(p) + "\n").encode("utf-8")


def ref_thread_detail_svg(thread) -> bytes:
    p = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720" role="img" aria-label="参考图 帖子详情">',
        f'<rect width="1280" height="720" fill="{PAPER}"/>',
    ]
    p += _header_bar()
    first = thread["floors"][0]
    p.append(svg_text(40, 96, f'版块列表 › {thread["board"]} › {thread["thread_id"]}', size=13, fill=MUTE))
    p.append(svg_text(40, 134, thread["title"], size=24, fill=INK, weight="bold"))
    p.append(svg_text(40, 160, f'{thread["board"]} · 楼主 {first["author"]} · {first["posted_at"]} · {len(thread["floors"])} 层', size=13, fill=MUTE))
    x = 40
    for tag in thread["tags"]:
        w = 20 + 14 * len(tag)
        p.append(f'<rect x="{x}" y="170" width="{w}" height="24" rx="12" fill="{AMBER}" fill-opacity="0.18"/>')
        p.append(svg_text(f"{x + w / 2:.1f}", 187, tag, size=13, fill=INK, anchor="middle"))
        x += w + 8
    cy = 210
    for f in thread["floors"]:
        body = BODY[(thread["thread_id"], f["floor"])]
        p.append(f'<rect x="40" y="{cy}" width="1200" height="112" rx="8" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>')
        p.append(svg_text(60, cy + 30, f'{f["floor"]} 楼', size=13, fill=AMBER, weight="bold"))
        p.append(svg_text(110, cy + 30, f'{f["author"]} · {f["posted_at"]}', size=13, fill=MUTE))
        p.append(f'<rect x="1120" y="{cy + 14}" width="100" height="26" rx="6" fill="{CARD}" stroke="{MOSS}" stroke-width="2"/>')
        p.append(svg_text(1170, cy + 32, "引用", size=13, fill=MOSS, anchor="middle"))
        for i, line in enumerate(wrap(body, 62)[:2]):
            p.append(svg_text(60, cy + 62 + i * 26, line, size=16, fill=INK))
        cy += 124
    p.append(f'<rect x="40" y="{cy}" width="1200" height="96" rx="8" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>')
    p.append(f'<rect x="60" y="{cy + 14}" width="1160" height="30" rx="4" fill="{MOSS}" fill-opacity="0.10"/>')
    p.append(svg_text(72, cy + 34, f'引用 {thread["floors"][-1]["floor"]} 楼 · {thread["floors"][-1]["author"]}：{wrap(BODY[(thread["thread_id"], thread["floors"][-1]["floor"])], 40)[0]}', size=13, fill=MUTE))
    p.append(f'<rect x="60" y="{cy + 52}" width="1040" height="30" rx="4" fill="{PAPER}" stroke="{LINE}" stroke-width="1"/>')
    p.append(f'<rect x="1116" y="{cy + 52}" width="104" height="30" rx="6" fill="{MOSS}"/>')
    p.append(svg_text(1168, cy + 72, "提交回复", size=13, fill=CARD, anchor="middle"))
    p.append(svg_text(40, 700, "参考图 · 帖子详情（设计稿示意，楼层取自 threads.csv）", size=13, fill=MUTE))
    p.append('</svg>')
    return ("\n".join(p) + "\n").encode("utf-8")


# ---------------------------------------------------------------- threads.js
def threads_js_bytes(rows, csv_data: bytes, images: dict) -> bytes:
    threads = group_threads(rows)
    boards = []
    tags = []
    for t in threads:
        if t["board"] not in boards:
            boards.append(t["board"])
        for tag in t["tags"]:
            if tag not in tags:
                tags.append(tag)
    payload = {
        "site": SITE_NAME,
        "source_csv_sha256": hashlib.sha256(csv_data).hexdigest(),
        "boards": boards,
        "tags": tags,
        "threads": [],
    }
    for t in threads:
        first = t["floors"][0]
        floors = []
        for f in t["floors"]:
            floors.append({
                "floor": f["floor"],
                "author": f["author"],
                "posted_at": f["posted_at"],
                "body": BODY[(t["thread_id"], f["floor"])],
            })
        payload["threads"].append({
            "thread_id": t["thread_id"],
            "title": t["title"],
            "board": t["board"],
            "tags": t["tags"],
            "author": first["author"],
            "posted_at": first["posted_at"],
            "floor_count": len(floors),
            "image": "data:image/svg+xml;base64," + base64.b64encode(images[t["thread_id"]]).decode("ascii"),
            "floors": floors,
        })
    head = (
        "/* 由 tools/gen_threads.py 依 02-inputs/threads.csv 生成，请勿手改。\n"
        "   七列（thread_id、title、board、author、posted_at、floor、tags）与 CSV 逐行一致；\n"
        "   楼层正文与配图（02-inputs/images/<thread_id>.svg 的 base64）由同一脚本派生。 */\n"
    )
    body = "window.THREADS_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"
    return (head + body).encode("utf-8")


# ---------------------------------------------------------------- 主流程
def build_outputs():
    """返回 {相对 task/ 的路径: bytes}。"""
    rows = build_csv_rows()
    validate_rows(rows)
    data = csv_bytes(rows)
    back = read_csv(data)
    assert back == rows, "读回的 CSV 与生成的行不一致"
    threads = group_threads(back)
    images = {t["thread_id"]: thread_image_svg(t) for t in threads}
    detail_thread = threads[1]  # T02：验收操作里「打开第 2 个」会进这一页
    outputs = {"02-inputs/threads.csv": data}
    for tid, svg in images.items():
        outputs[f"02-inputs/images/{tid}.svg"] = svg
    outputs["02-inputs/参考图-版块列表.svg"] = ref_board_list_svg(threads, _board_order(threads), _tag_order(threads))
    outputs["02-inputs/参考图-帖子详情.svg"] = ref_thread_detail_svg(detail_thread)
    outputs["03-reference/assets/threads.js"] = threads_js_bytes(back, data, images)
    return outputs


def _board_order(threads):
    order = []
    for t in threads:
        if t["board"] not in order:
            order.append(t["board"])
    return order


def _tag_order(threads):
    order = []
    for t in threads:
        for tag in t["tags"]:
            if tag not in order:
                order.append(tag)
    return order


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 threads.csv、主题配图、参考图与 assets/threads.js")
    parser.add_argument("--out-dir", default=None, help="输出根目录（默认 task/ 目录）")
    parser.add_argument("--verify", action="store_true", help="只比对仓库内现有产物，不写盘")
    args = parser.parse_args(argv)

    outputs = build_outputs()
    root = Path(args.out_dir).resolve() if args.out_dir else TASK_DIR

    if args.verify:
        bad = []
        for rel, data in outputs.items():
            path = root / rel
            if not path.exists() or path.read_bytes() != data:
                bad.append(rel)
        if bad:
            print("复跑比对不一致：" + "、".join(sorted(bad)))
            return 1
        print(f"复跑比对一致：{len(outputs)} 个产物逐字节相同")
        return 0

    for rel, data in outputs.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print(f"已写入 {len(outputs)} 个产物：threads.csv 60 行 / 20 张配图 / 2 张参考图 / assets/threads.js")
    return 0


if __name__ == "__main__":
    sys.exit(main())
