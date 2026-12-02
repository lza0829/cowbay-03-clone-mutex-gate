#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""甲乙对克隆对撞 —— 克隆互斥闸真双线程现场脚本（cowbay / 影卷）。

演示链（题面收口顺序）：
    清台 → 打快照（活快照一行）→ 甲/乙 Barrier 真双线程对撞
    → 核证吐出 快照号/克隆数/互斥有无/核对点（一绿一红）
    → 揭证：克斥流水 + 按快照号过滤的互斥行 CSV 样张下载
    → 克隆互斥对拍（引用数与克隆册行数同源）
    → 揭证后再双克隆须红（克隆数不增）

真双线程只认本脚本的 threading.Barrier(2) 两路并发；页面连点/顺序两次请求
是另一回事，由 tests/test_单克隆绿.py / test_双克隆红.py 的连点用例覆盖，不得冒充。

用法：
    python3 scripts/甲乙对克隆对撞.py                         # 默认打 http://127.0.0.1:12600
    python3 scripts/甲乙对克隆对撞.py --base-url http://127.0.0.1:12600
    python3 scripts/甲乙对克隆对撞.py --载入夹具 clone_mutex_one
    python3 scripts/甲乙对克隆对撞.py --保存样张 /tmp/cowbay
    python3 scripts/甲乙对克隆对撞.py --自启                  # 无服务时用 backend/.venv 拉起
退出码：全部断言通过 = 0；任一失败 = 1。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

固定落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回"
仓库根 = Path(__file__).resolve().parents[1]
后端目录 = 仓库根 / "backend"
夹具目录 = 仓库根 / "fixtures"

通过数 = 0
失败数 = 0

# 本机演示直连：绕过环境里可能存在的代理（含沙箱/企业代理），避免 127.0.0.1 被代理挂起。
直连opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def 检查(名: str, 条件: bool, 详情: str = "") -> bool:
    global 通过数, 失败数
    if 条件:
        通过数 += 1
        print(f"  [通过] {名}" + (f" —— {详情}" if 详情 else ""))
    else:
        失败数 += 1
        print(f"  [失败] {名}" + (f" —— {详情}" if 详情 else ""))
    return bool(条件)


def _编码目标(路径: str) -> str:
    """中文端点/查询键按 UTF-8 百分号编码；已编码的查询值与 ?=&%:@ 保留。"""
    return urllib.parse.quote(路径, safe="/?=&%:@")


def 请求(base: str, 方法: str, 路径: str, 体=None, 超时: int = 25):
    url = base.rstrip("/") + _编码目标(路径)
    data = None
    headers = {"Accept": "application/json"}
    if 体 is not None:
        data = json.dumps(体, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=方法)
    try:
        with 直连opener.open(req, timeout=超时) as r:
            文本 = r.read().decode("utf-8")
            return r.status, {k.lower(): v for k, v in r.headers.items()}, 文本
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, \
            e.read().decode("utf-8", "replace")
    except Exception as e:  # 连接级异常交给调用方判定/自启
        return -1, {}, repr(e)


def JSON请求(base, 方法, 路径, 体=None, 超时: int = 25):
    st, _h, 文本 = 请求(base, 方法, 路径, 体, 超时=超时)
    try:
        return st, json.loads(文本)
    except Exception:
        return st, {"_原文": 文本}


def 等健康(base: str, 秒: float = 30.0) -> bool:
    截止 = time.time() + 秒
    while time.time() < 截止:
        st, _ = JSON请求(base, "GET", "/健康")
        if st == 200:
            return True
        time.sleep(0.5)
    return False


def 自启服务(base: str):
    """用 backend/.venv（或当前解释器）在后台拉起 uvicorn，返回 Popen。"""
    from urllib.parse import urlparse
    port = urlparse(base).port or 12600
    py = 后端目录 / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        py = Path(sys.executable)
    数据目录 = 后端目录 / "data-run"
    数据目录.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["数据目录"] = str(数据目录)
    env["预置目录"] = str(夹具目录)
    日志 = open(数据目录 / "uvicorn-对撞.log", "ab")
    proc = subprocess.Popen(
        [str(py), "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(后端目录), env=env, stdout=日志, stderr=subprocess.STDOUT,
    )
    print(f"[自启] uvicorn pid={proc.pid} 端口={port} 日志={数据目录/'uvicorn-对撞.log'}")
    return proc


def 双线程对撞(base: str, 快照号: str):
    """Barrier(2) 真双线程：甲乙各持独立 HTTP 请求同时发克隆。"""
    结果: dict = {}
    屏障 = threading.Barrier(2)

    def 跑(入口: str, 键: str):
        try:
            屏障.wait(timeout=15)
            st, 包 = JSON请求(
                base, "POST", f"/{入口}入口克隆", {"快照号": 快照号}, 超时=30
            )
            结果[键] = (st, 包)
        except Exception as e:  # 线程异常带回主线程
            结果[键] = (-1, {"_异常": repr(e)})

    t甲 = threading.Thread(target=跑, args=("甲", "甲"), name="对撞-甲")
    t乙 = threading.Thread(target=跑, args=("乙", "乙"), name="对撞-乙")
    t甲.start()
    t乙.start()
    t甲.join(35)
    t乙.join(35)
    return 结果


def 分类(结果):
    绿, 红, 异 = [], [], []
    for 键, (st, p) in 结果.items():
        if st == 200 and p.get("ok") is True:
            绿.append((键, p))
        elif st == 200 and p.get("ok") is False:
            红.append((键, p))
        else:
            异.append((键, st, p))
    return 绿, 红, 异


def 主流程(base: str, 载入夹具名: str | None, 样张目录: Path | None) -> int:
    print("=" * 72)
    print("影卷 · 克隆互斥闸 · 甲乙对克隆对撞（真双线程 Barrier）")
    print(f"服务地址：{base}")
    print("=" * 72)

    # 0) 健康
    st, 健 = JSON请求(base, "GET", "/健康")
    检查("服务健康 /健康", st == 200 and 健.get("服务") == "影卷", f"HTTP {st}")
    if st != 200:
        print("服务不可达。请先 `docker compose up -d --build` 或在 backend 下启动"
              " uvicorn；也可加 --自启 让本脚本拉起。")
        return 1

    st, 形态 = JSON请求(base, "GET", "/克隆互斥形态")
    检查("证据形态唯一=专账流水，证号前缀=克斥",
          st == 200 and 形态.get("证据形态") == "专账流水"
          and 形态.get("证号前缀") == "克斥"
          and 形态.get("错码") == "克隆互斥",
          json.dumps(形态, ensure_ascii=False))

    # 1) 清台 → 打快照（或载入标准夹具）
    if 载入夹具名:
        st, 载 = JSON请求(base, "POST", "/克隆互斥载入", {"夹具名": 载入夹具名})
        检查(f"载入夹具 {载入夹具名}", st == 200 and 载.get("ok") is True,
              json.dumps(载.get("载入", 载), ensure_ascii=False))
        快照号 = (载.get("核证") or {}).get("快照号")
        if not 快照号 or 快照号 == "全部":
            簿 = JSON请求(base, "GET", "/快照簿")[1]
            快照号 = 簿[0]["快照号"] if 簿 else None
    else:
        st, 清 = JSON请求(base, "POST", "/演示清台", {})
        检查("演示清台", st == 200 and "克隆数" in 清, f"HTTP {st}")
        st, 拍 = JSON请求(base, "POST", "/演示快照", {"卷号": "卷甲"})
        检查("打活快照一行（卷甲）", st == 200 and bool(拍.get("快照号")),
              拍.get("快照号", str(拍)[:120]))
        快照号 = 拍.get("快照号")
    if not 快照号:
        检查("取得现场快照号", False)
        return 1
    print(f"  现场快照号：{快照号}")

    # 2) 第一回合：真双线程对撞
    print("-" * 72)
    print("第一回合：甲/乙两线程 Barrier 同时克隆同一快照 …")
    结果 = 双线程对撞(base, 快照号)
    for 键 in ("甲", "乙"):
        st, p = 结果.get(键, (-1, {}))
        if p.get("ok") is True:
            print(f"  【{键}路】HTTP {st} 绿灯：证号={p.get('证号')} "
                  f"克隆号={p.get('克隆号')} 卷号={p.get('卷号')} 入口={p.get('入口')}")
        else:
            print(f"  【{键}路】HTTP {st} 红灯：错码={p.get('错码')} "
                  f"败证={p.get('败证号')} 胜证={p.get('胜证号')}")
            print(f"         固定文案：{p.get('文案')}")

    绿, 红, 异 = 分类(结果)
    检查("对撞无 HTTP/线程异常", not 异, json.dumps(异, ensure_ascii=False)[:300])
    检查("assert_同快照不得双克隆绿：恰一盏绿", len(绿) == 1,
          f"绿方={[k for k,_ in 绿]}")
    检查("双克隆对撞恰一笔红（一绿一红）", len(红) == 1,
          f"红方={[k for k,_ in 红]}")
    if len(绿) == 1 and len(红) == 1:
        胜键, 胜包 = 绿[0]
        败键, 败包 = 红[0]
        print(f"  对撞结论：{胜键}路绿（胜），{败键}路红（败，空手）")
        检查("胜方克斥证号前缀「克斥」", str(胜包.get("证号", "")).startswith("克斥-"),
              胜包.get("证号", ""))
        检查("败方错码=克隆互斥", 败包.get("错码") == "克隆互斥", str(败包.get("错码")))
        检查("败方回包带固定互斥落败文案（缺文案整笔红）",
             败包.get("文案") == 固定落败文案
             and 固定落败文案 in str(败包.get("互斥落败文案", "")),
             str(败包.get("文案")))
        检查("败票指名胜方克斥证", 败包.get("胜证号") == 胜包.get("证号"),
              f"败={败包.get('败证号')} 胜={胜包.get('证号')}")

        # 3) 败方空手 + 核证
        st, 册 = JSON请求(base, "GET", "/克隆册")
        本册 = [r for r in 册 if r.get("来源快照") == 快照号]
        检查("败方空手：同快照克隆册仅胜方一行", len(本册) == 1
             and 本册[0]["克隆号"] == 胜包.get("克隆号"),
             f"同快照克隆册行数={len(本册)}")
        st, 卷 = JSON请求(base, "GET", "/卷册")
        有胜卷 = any(v.get("卷号") == 胜包.get("卷号") for v in 卷)
        检查("胜方克隆卷入册", 有胜卷)

        st, 核 = JSON请求(base, "GET", f"/克隆互斥核证?快照号={urllib.parse.quote(快照号)}")
        print("-" * 72)
        print("核证（克隆互斥核证）：")
        print(f"  快照号={核.get('快照号')}  克隆数={核.get('克隆数')}  "
              f"总览克隆数={核.get('总览克隆数')}  互斥有无={核.get('互斥有无')}  "
              f"核对位={核.get('核对位')}")
        for p in 核.get("核对点", []):
            print(f"    [{'过' if p.get('过') else '不过'}] {p.get('点')}")
        检查("核证克隆数与总览同源且=1",
             核.get("克隆数") == 核.get("总览克隆数") == 1)
        检查("核证吐互斥有无=有", 核.get("互斥有无") == "有")
        检查("核证全部核对点通过", 核.get("核对位") == "通过"
             and all(p["过"] for p in 核.get("核对点", [])),
             json.dumps(核.get("双绿问题", []), ensure_ascii=False))

        # 4) 揭证：流水 + 样张下载 + 对拍
        st, 账 = JSON请求(base, "GET",
                          f"/克隆互斥账?快照号={urllib.parse.quote(快照号)}")
        成 = [r for r in 账 if r.get("态") == "已成"]
        败票 = [r for r in 账 if r.get("态") == "落败"]
        print("-" * 72)
        print(f"揭证 · 克隆互斥账（专账流水）{len(账)} 行：")
        for r in 账:
            print(f"  {r.get('证号')} | 快照={r.get('快照号')} | 入口={r.get('入口')} "
                  f"| 态={r.get('态')} | 克隆={r.get('克隆号') or '—'}")
        检查("流水翻得到胜方「已成」克斥证",
              len(成) == 1 and 成[0]["证号"] == 胜包.get("证号"))
        检查("流水翻得到败方「落败」克斥行",
              len(败票) >= 1 and 败票[0]["证号"] == 败包.get("败证号"))

        st, hdr, csv文本 = 请求(
            base, "GET",
            f"/克隆互斥样张?快照号={urllib.parse.quote(快照号)}&格式=csv")
        检查("互斥行样张按快照号过滤可下载(CSV)",
             st == 200 and "text/csv" in hdr.get("content-type", "")
             and "attachment" in hdr.get("content-disposition", "")
             and 胜包.get("证号") in csv文本,
             f"HTTP {st} / {hdr.get('content-type')} / {hdr.get('content-disposition')}")
        if 样张目录 is not None:
            样张目录.mkdir(parents=True, exist_ok=True)
            样件 = 样张目录 / f"克隆互斥行样张_{快照号}.csv"
            # 响应体已带单个 BOM（样张CSV 写入 ﻿），这里用 utf-8 落盘，
            # 不能再用 utf-8-sig，否则文件头会出现双 BOM。
            样件.write_text(csv文本, encoding="utf-8")
            print(f"  样张已保存：{样件}")

        st, 拍 = JSON请求(base, "GET",
                          f"/克隆互斥对拍?快照号={urllib.parse.quote(快照号)}")
        print("-" * 72)
        print(f"克隆互斥对拍（引用数 ↔ 克隆册行数，同源=克隆册）："
              f"引用和={拍.get('引用和')} 克隆册总数={拍.get('克隆册总数')} "
              f"克斥成证总数={拍.get('克斥成证总数')} 全一致={拍.get('全一致')}")
        检查("克隆互斥对拍一致（页上引用数禁本地加减）",
             拍.get("名") == "克隆互斥对拍" and 拍.get("全一致") is True
             and 拍.get("引用和") == 拍.get("克隆册总数") == 1)

        # 5) 揭证后再双克隆：须红
        print("-" * 72)
        print("第二回合：揭证后再双克隆对撞（成证不撤，闸不开第二笔）…")
        结果2 = 双线程对撞(base, 快照号)
        绿2, 红2, 异2 = 分类(结果2)
        检查("再撞无异常", not 异2, json.dumps(异2, ensure_ascii=False)[:200])
        检查("揭证后再双克隆须红：无第二盏绿", len(绿2) == 0,
              f"再撞绿方={[k for k,_ in 绿2]}")
        检查("揭证后再双克隆两笔皆克隆互斥红",
              len(红2) == 2 and all(p.get("错码") == "克隆互斥"
                                    and p.get("文案") == 固定落败文案
                                    for _, p in 红2),
              json.dumps([p for _, p in 红2], ensure_ascii=False)[:300])
        st, 册2 = JSON请求(base, "GET", "/克隆册")
        行数2 = len([r for r in 册2 if r.get("来源快照") == 快照号])
        检查("再撞后克隆数仍为 1（核证与总览同源）", 行数2 == 1, f"行数={行数2}")
        st, 核2 = JSON请求(base, "GET",
                           f"/克隆互斥核证?快照号={urllib.parse.quote(快照号)}")
        检查("再撞后核证仍通过", 核2.get("核对位") == "通过"
             and 核2.get("克隆数") == 1)

    print("=" * 72)
    print(f"收口：清台→打快照→双克隆对撞→核证一绿一红→揭证再撞红→对拍同源。"
          f" 断言通过 {通过数}，失败 {失败数}。")
    print("=" * 72)
    return 1 if 失败数 else 0


def main():
    ap = argparse.ArgumentParser(description="甲乙对克隆对撞（克隆互斥闸真双线程）")
    ap.add_argument("--base-url", default=os.environ.get("COWBAY_BASE",
                                                        "http://127.0.0.1:12600"))
    ap.add_argument("--载入夹具", default=None,
                    help="先载入夹具，如 clone_mutex_one（默认走 清台→演示快照）")
    ap.add_argument("--保存样张", default=None,
                    help="把按快照号过滤的互斥行 CSV 样张保存到该目录")
    ap.add_argument("--自启", action="store_true",
                    help="服务不可达时用 backend/.venv 拉起 uvicorn")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    proc = None
    if not 等健康(base, 秒=2):
        if args.自启:
            proc = 自启服务(base)
            if not 等健康(base, 秒=40):
                print("[自启] 服务等待超时，见 backend/data-run/uvicorn-对撞.log")
                return 1
        else:
            print(f"[提示] {base} 不可达。请先启动后端（docker compose up -d --build，"
                  f"或 cd backend && .venv/bin/uvicorn app.main:app --port 12600），"
                  f"或加 --自启。")
            return 1
    样张目录 = Path(args.保存样张) if args.保存样张 else None
    try:
        return 主流程(base, args.载入夹具, 样张目录)
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
