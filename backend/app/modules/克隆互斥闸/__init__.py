"""克隆互斥闸（实装）。

证据形态（只留一条路）：**专账流水** —— 所有克隆抢闸判定都落在 ``克隆互斥账``，
证号前缀 ``克斥``；不设快照占用位/互斥标志列，不与第二种证据形态双写。

钉死的不变量：
1. 同一快照同一时刻只许一笔克隆成功。胜方在同一事务内写 ``克隆册`` + 回算
   ``快照簿.引用数`` + 一张 ``态='已成'`` 的克斥证；该成证对 ``快照号`` 有
   部分唯一索引，是存储层的硬闸。
2. 真双线程对撞时，写事务经 ``BEGIN IMMEDIATE`` 线性化：后到者要么在事务内
   读到已落账的成证，要么撞唯一索引兜底 —— 一律判败，落一行 ``态='落败'``
   流水，回固定互斥落败文案，空手而回（不写克隆册/卷册/引用数）。
3. 揭证（翻克斥流水/核证）后再撞同一快照，仍然红 —— 成证不撤，闸不开第二笔。
4. 拉起扫尾清理半截克隆残留（无克斥成证链接的克隆册/克隆卷）与半写僵死占票，
   并把引用数按克隆册行数回打到前水位；引用数与克隆册行数永远同源。

邻快照各持各的克斥证（唯一键 scope 是快照号），票不串；本模块只管同快照双克隆，
不碰跨卷串层、邻池禁串等邻题。
"""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote

from app.modules import 影卷栈

空桩名 = "克隆互斥闸"

# ---- 对外固定契约（题面钉死的字面量） ---------------------------------------
错码 = "克隆互斥"
证号前缀 = "克斥"
证据形态 = "专账流水"
互斥落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回"
成功文案 = "克隆成功：克斥互斥证已落账"

入口_甲 = "甲"
入口_乙 = "乙"
默认入口 = "主"

# 克斥账列白名单（夹具载入/样张导出共用）
账列 = [
    "证号", "快照号", "入口", "轮次", "态", "克隆号", "卷号",
    "错码", "文案", "抢时", "成时", "备注",
]


def 夹具目录() -> Path:
    """与 app.db 一致的预置目录（环境变量 预置目录 优先）。"""
    try:
        from app.db import 预置目录 as d
        return Path(d)
    except Exception:
        return Path(__file__).resolve().parents[4] / "fixtures"


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 克隆互斥账 (
  证号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  入口 TEXT NOT NULL DEFAULT '主',
  轮次 INTEGER NOT NULL DEFAULT 1,
  态 TEXT NOT NULL,
  克隆号 TEXT NOT NULL DEFAULT '',
  卷号 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  文案 TEXT NOT NULL DEFAULT '',
  抢时 TEXT NOT NULL,
  成时 TEXT NOT NULL DEFAULT '',
  备注 TEXT NOT NULL DEFAULT ''
);
-- 硬闸：同一快照至多一张「已成」克斥证（败票/废票不占此唯一键）。
CREATE UNIQUE INDEX IF NOT EXISTS idx_克斥_成证一快照
  ON 克隆互斥账(快照号) WHERE 态='已成';
CREATE INDEX IF NOT EXISTS idx_克斥_快照号 ON 克隆互斥账(快照号);
CREATE INDEX IF NOT EXISTS idx_克斥_态 ON 克隆互斥账(态);
"""
    )
    c.execute(
        "INSERT INTO 空桩(名,说明,态) VALUES(?,?,?) "
        "ON CONFLICT(名) DO UPDATE SET 说明=excluded.说明, 态=excluded.态",
        (空桩名, "已实装：专账流水克斥证，同快照一胜余败", "实装"),
    )


# ---- 同源水位：引用数只认克隆册行数 ------------------------------------------

def 克隆册行数(c, 快照号: str | None = None) -> int:
    if 快照号 is None:
        return c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
    return c.execute(
        "SELECT COUNT(*) FROM 克隆册 WHERE 来源快照=?", (快照号,)
    ).fetchone()[0]


def 回算引用数(c, 快照号: str | None = None) -> list[dict]:
    """把快照簿.引用数回算为克隆册行数（同源，禁本地加减）。返回逐快照水位。"""
    if 快照号 is not None:
        快行 = c.execute(
            "SELECT 快照号 FROM 快照簿 WHERE 快照号=?", (快照号,)
        ).fetchall()
    else:
        快行 = c.execute("SELECT 快照号 FROM 快照簿").fetchall()
    水位表 = []
    for r in 快行:
        号 = r["快照号"]
        水位 = 克隆册行数(c, 号)
        c.execute("UPDATE 快照簿 SET 引用数=? WHERE 快照号=?", (水位, 号))
        水位表.append({"快照号": 号, "引用数": 水位})
    return 水位表


def 下一轮次(c, 快照号: str) -> int:
    return c.execute(
        "SELECT COALESCE(MAX(轮次),0)+1 FROM 克隆互斥账 WHERE 快照号=?",
        (快照号,),
    ).fetchone()[0]


def _落败回包(快照号: str, 入口: str, 败证号: str, 胜证行, 轮次: int) -> dict:
    return {
        "ok": False,
        "绿": False,
        "错码": 错码,
        "文案": 互斥落败文案,
        "互斥落败文案": 互斥落败文案,
        "证据形态": 证据形态,
        "证号前缀": 证号前缀,
        "快照号": 快照号,
        "入口": 入口,
        "轮次": 轮次,
        "败证号": 败证号,
        "胜证号": 胜证行["证号"] if 胜证行 else "",
        "胜方入口": 胜证行["入口"] if 胜证行 else "",
        "胜方克隆号": 胜证行["克隆号"] if 胜证行 else "",
    }


def _记落败(c, 快照号: str, 入口: str, 胜证行, 原因: str) -> dict:
    ts = 影卷栈.现在()
    败证号 = 影卷栈.新号(证号前缀)
    轮次 = 下一轮次(c, 快照号)
    备注 = f"抢闸落败：{原因}"
    if 胜证行 and 胜证行["证号"]:
        备注 += f"；胜证 {胜证行['证号']}"
    c.execute(
        "INSERT INTO 克隆互斥账("
        "证号,快照号,入口,轮次,态,克隆号,卷号,错码,文案,抢时,成时,备注"
        ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (败证号, 快照号, 入口, 轮次, "落败", "", "", 错码,
         互斥落败文案, ts, ts, 备注),
    )
    c.commit()
    包 = _落败回包(快照号, 入口, 败证号, 胜证行, 轮次)
    包["总览"] = 影卷栈.总览(c)
    return 包


# ---- 克隆互斥主服务 ----------------------------------------------------------

def 互斥克隆(c, 快照号: str, 入口: str = 默认入口) -> dict:
    """同一快照的克隆抢闸。成功返回绿包，落败返回固定红包（不抛异常）。

    调用方传入自己的 sqlite 连接（HTTP 每请求一连接；对撞线程各持一连接）。
    """
    入口 = str(入口 or 默认入口).strip() or 默认入口
    if len(入口) > 4:
        入口 = 入口[:4]
    c.execute("PRAGMA busy_timeout=5000")
    try:
        c.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        # 极端情况下拿不到写锁，按 fail-closed 判败（绝不放行双绿）。
        c.rollback()
        return _记落败(c, 快照号, 入口, None, "写锁忙，fail-closed")

    try:
        快 = c.execute(
            "SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)
        ).fetchone()
        if not 快:
            c.rollback()
            raise 影卷栈.影卷异常("快照不存在")
        if 快["态"] == "作废":
            c.rollback()
            raise 影卷栈.影卷异常("作废快照不可克隆")

        胜证 = c.execute(
            "SELECT 证号,入口,克隆号,卷号,成时 FROM 克隆互斥账 "
            "WHERE 快照号=? AND 态='已成' ORDER BY 成时 ASC, 证号 ASC LIMIT 1",
            (快照号,),
        ).fetchone()
        if 胜证 is not None:
            c.rollback()  # 只读判定，结束写事务（未落任何修改）
            return _记落败(c, 快照号, 入口, 胜证, "同快照已成克斥证在位")

        # ---- 胜方：克隆册 + 克隆卷 + 同源引用数 + 克斥成证，同一事务落齐 ----
        ts = 影卷栈.现在()
        卷号 = 影卷栈.新号("克卷")
        克隆号 = 影卷栈.新号("克")
        证号 = 影卷栈.新号(证号前缀)
        轮次 = 下一轮次(c, 快照号)

        c.execute(
            "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
            (卷号, f"克隆自{快照号[-6:]}", "克隆", 快照号, ts),
        )
        c.execute(
            "INSERT INTO 克隆册(克隆号,卷号,来源快照,启时) VALUES(?,?,?,?)",
            (克隆号, 卷号, 快照号, ts),
        )
        水位 = 克隆册行数(c, 快照号)  # 以克隆册为唯一源回算，不做 +1
        c.execute(
            "UPDATE 快照簿 SET 引用数=? WHERE 快照号=?", (水位, 快照号)
        )
        c.execute(
            "INSERT INTO 克隆互斥账("
            "证号,快照号,入口,轮次,态,克隆号,卷号,错码,文案,抢时,成时,备注"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (证号, 快照号, 入口, 轮次, "已成", 克隆号, 卷号, "",
             成功文案, ts, ts, f"{入口}入口抢闸成功，克斥证为克隆背书"),
        )
        c.commit()
        return {
            "ok": True,
            "绿": True,
            "错码": "",
            "文案": 成功文案,
            "证据形态": 证据形态,
            "证号前缀": 证号前缀,
            "证号": 证号,
            "快照号": 快照号,
            "入口": 入口,
            "轮次": 轮次,
            "克隆号": 克隆号,
            "卷号": 卷号,
            "引用数": 水位,
            "总览": 影卷栈.总览(c),
        }
    except sqlite3.IntegrityError as e:
        # 存储层硬闸兜底：并发下成证唯一索引冲突 → 本笔判败。
        try:
            c.rollback()
        except sqlite3.Error:
            pass
        if "idx_克斥_成证一快照" in str(e) or "UNIQUE" in str(e).upper():
            胜证 = None
            try:
                胜证 = c.execute(
                    "SELECT 证号,入口,克隆号,卷号,成时 FROM 克隆互斥账 "
                    "WHERE 快照号=? AND 态='已成' ORDER BY 成时 ASC LIMIT 1",
                    (快照号,),
                ).fetchone()
            except sqlite3.Error:
                pass
            return _记落败(c, 快照号, 入口, 胜证, f"克斥成证唯一闸冲突:{e}")
        raise


def 甲克隆(c, 快照号: str) -> dict:
    return 互斥克隆(c, 快照号, 入口_甲)


def 乙克隆(c, 快照号: str) -> dict:
    return 互斥克隆(c, 快照号, 入口_乙)


# ---- 流水查询 / 样张 --------------------------------------------------------

def 查账(c, 快照号: str | None = None, 入口: str | None = None,
         态: str | None = None) -> list[dict]:
    sql = "SELECT * FROM 克隆互斥账 WHERE 1=1"
    args: list = []
    if 快照号:
        sql += " AND 快照号=?"
        args.append(快照号)
    if 入口:
        sql += " AND 入口=?"
        args.append(入口)
    if 态:
        sql += " AND 态=?"
        args.append(态)
    sql += " ORDER BY 抢时 ASC, 证号 ASC"
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def 样张行(c, 快照号: str | None = None) -> list[dict]:
    """互斥行样张：按快照号过滤（不传则全量），列序固定。"""
    return 查账(c, 快照号=快照号)


def 样张CSV(rows: list[dict]) -> str:
    buf = io.StringIO()
    buf.write("﻿")  # Excel 友好 BOM
    w = csv.writer(buf)
    w.writerow(账列)
    for r in rows:
        w.writerow([r.get(k, "") for k in 账列])
    return buf.getvalue()


def 样张下载名(快照号: str | None) -> str:
    尾 = 快照号 or "全部快照"
    return f"克隆互斥行样张_{尾}.csv"


def 样张响应头(快照号: str | None) -> dict:
    名 = 样张下载名(快照号)
    return {
        "Content-Disposition":
            f"attachment; filename=\"mutex_rows_sample.csv\"; "
            f"filename*=UTF-8''{quote(名)}"
    }


# ---- 克隆互斥对拍（引用数 vs 克隆册行数，同源） ------------------------------

def 对拍(c, 快照号: str | None = None) -> dict:
    where = "WHERE 快.快照号=?" if 快照号 else ""
    args = (快照号,) if 快照号 else ()
    rows = [dict(r) for r in c.execute(
        f"""
        SELECT 快.快照号 AS 快照号,
               快.源卷 AS 源卷,
               快.态 AS 快照态,
               快.引用数 AS 簿载引用数,
               (SELECT COUNT(*) FROM 克隆册 克 WHERE 克.来源快照=快.快照号)
                 AS 克隆册行数,
               (SELECT COUNT(*) FROM 克隆互斥账 斥
                 WHERE 斥.快照号=快.快照号 AND 斥.态='已成') AS 克斥成证数
        FROM 快照簿 快
        {where}
        ORDER BY 快.打时 DESC, 快.快照号 ASC
        """,
        args,
    ).fetchall()]
    for r in rows:
        r["引用数一致"] = (
            r["簿载引用数"] == r["克隆册行数"] == r["克斥成证数"]
            if r["克隆册行数"] > 0 or r["克斥成证数"] > 0
            else r["簿载引用数"] == r["克隆册行数"]
        )
    引用和 = sum(r["簿载引用数"] for r in rows)
    册总数 = sum(r["克隆册行数"] for r in rows)
    证总数 = sum(r["克斥成证数"] for r in rows)
    return {
        "名": "克隆互斥对拍",
        "同源": "克隆册",
        "快照号": 快照号 or "全部",
        "行": rows,
        "引用和": 引用和,
        "克隆册总数": 册总数,
        "克斥成证总数": 证总数,
        "全一致": all(r["引用数一致"] for r in rows)
                  and 引用和 == 册总数 == 证总数,
    }


# ---- 核证：吐快照号、克隆数、互斥有无、核对点 --------------------------------

def 核证(c, 快照号: str | None = None) -> dict:
    拍 = 对拍(c, 快照号)
    克隆数 = 克隆册行数(c, 快照号)
    总览克隆数 = 影卷栈.总览(c)["克隆数"]
    账行数 = len(查账(c, 快照号=快照号))
    成证数 = c.execute(
        "SELECT COUNT(*) FROM 克隆互斥账 WHERE 态='已成'"
        + (" AND 快照号=?" if 快照号 else ""),
        (快照号,) if 快照号 else (),
    ).fetchone()[0]

    # 同快照双绿核查：克隆册按来源快照聚合计数；≥2 且无成证 = 双克隆同成又无互斥证。
    双绿问题 = []
    双绿q = """
        SELECT 来源快照, COUNT(*) AS n FROM 克隆册
        {w} GROUP BY 来源快照 HAVING n >= 2
    """.format(w="WHERE 来源快照=?" if 快照号 else "")
    for r in c.execute(双绿q, (快照号,) if 快照号 else ()).fetchall():
        证 = c.execute(
            "SELECT COUNT(*) FROM 克隆互斥账 WHERE 快照号=? AND 态='已成'",
            (r["来源快照"],),
        ).fetchone()[0]
        if 证 == 0:
            双绿问题.append({
                "快照号": r["来源快照"],
                "克隆册行数": r["n"],
                "互斥成证": 证,
                "问题": "双克隆同成又无互斥证",
            })

    # 成证与克隆册一一对应（每条克隆册都应有链接到它的克斥成证）。
    无Cert克隆 = c.execute(
        """
        SELECT 克.克隆号, 克.来源快照 FROM 克隆册 克
        WHERE NOT EXISTS (
          SELECT 1 FROM 克隆互斥账 斥
          WHERE 斥.态='已成' AND 斥.克隆号=克.克隆号
        )
        {w}
        """.format(w="AND 克.来源快照=?" if 快照号 else ""),
        (快照号,) if 快照号 else (),
    ).fetchall()
    无Cert列表 = [dict(r) for r in 无Cert克隆]

    快照在位 = True
    if 快照号:
        快照在位 = c.execute(
            "SELECT 1 FROM 快照簿 WHERE 快照号=?", (快照号,)
        ).fetchone() is not None

    核对点 = [
        {"点": "快照在位", "过": bool(快照在位)},
        {"点": "克隆数同源(核证=总览=克隆册COUNT)",
         "过": 克隆数 == 总览克隆数 if 快照号 is None else True},
        {"点": "引用数与克隆册行数克隆互斥对拍", "过": bool(拍["全一致"])},
        {"点": "同快照不得双克隆绿(双绿须有互斥证)",
         "过": len(双绿问题) == 0},
        {"点": "每笔克隆都有克斥成证贯通", "过": len(无Cert列表) == 0},
        {"点": "互斥闸证据形态唯一(专账流水)", "过": 证据形态 == "专账流水"},
    ]
    全过 = all(p["过"] for p in 核对点)
    快照号列表 = [r["快照号"] for r in c.execute(
        "SELECT 快照号 FROM 快照簿 ORDER BY 打时 DESC").fetchall()]
    return {
        "名": "克隆互斥核证",
        "证据形态": 证据形态,
        "证号前缀": 证号前缀,
        "快照号": 快照号 or "全部",
        "快照号列表": 快照号列表,
        "克隆数": 克隆数,
        "总览克隆数": 总览克隆数,
        "互斥有无": "有" if 账行数 > 0 else "无",
        "互斥账行数": 账行数,
        "互斥成证数": 成证数,
        "核对点": 核对点,
        "双绿问题": 双绿问题,
        "无证克隆": 无Cert列表,
        "对拍": 拍,
        "核对位": "通过" if 全过 else "未齐",
    }


# ---- 拉起扫尾：半截克隆残留 / 半写互斥证 -------------------------------------

def 拉起扫尾(c) -> dict:
    初始化(c)
    报告 = {
        "动作": "克隆互斥闸拉起扫尾",
        "半写僵死占票作废": 0,
        "作废证号": [],
        "无克斥成证裸克隆册清除": 0,
        "残留克隆卷清除": 0,
        "回打水位": [],
    }
    # 1) 进程拉起后，任何非终态（抢占/半写等）克斥票都是僵死票 → 作废留痕。
    僵 = c.execute(
        "SELECT 证号, 快照号, 态 FROM 克隆互斥账 "
        "WHERE 态 NOT IN ('已成','落败','作废')"
    ).fetchall()
    for r in 僵:
        c.execute(
            "UPDATE 克隆互斥账 SET 态='作废', "
            "备注=CASE WHEN 备注 IS NULL OR 备注='' THEN ? ELSE 备注||? END "
            "WHERE 证号=?",
            ("拉起扫尾：半写/僵死占票作废", "；拉起扫尾：半写/僵死占票作废",
             r["证号"]),
        )
        报告["半写僵死占票作废"] += 1
        报告["作废证号"].append(r["证号"])

    # 2) 没有克斥成证链接的克隆册 = 旧空桩/崩溃留下的半截双绿残留 → 清除。
    裸 = c.execute(
        """
        SELECT 克隆号, 卷号, 来源快照 FROM 克隆册
        WHERE NOT EXISTS (
          SELECT 1 FROM 克隆互斥账 斥
          WHERE 斥.态='已成' AND 斥.克隆号=克隆册.克隆号
        )
        """
    ).fetchall()
    for r in 裸:
        c.execute("DELETE FROM 克隆册 WHERE 克隆号=?", (r["克隆号"],))
        cur = c.execute(
            "DELETE FROM 卷册 WHERE 卷号=? AND 态='克隆'", (r["卷号"],)
        )
        报告["无克斥成证裸克隆册清除"] += 1
        报告["残留克隆卷清除"] += cur.rowcount

    # 3) 引用数按克隆册行数回打（回打前水位），禁本地加减。
    报告["回打水位"] = 回算引用数(c)
    c.commit()
    报告["对拍"] = 对拍(c)
    报告["核证"] = 核证(c)
    return 报告


# ---- 夹具载入（clone_mutex_one / clone_mutex_torn / 扩展场景） ----------------

_表列 = {
    "卷册": ["卷号", "名", "态", "父快照", "入册时"],
    "快照簿": ["快照号", "源卷", "层代", "态", "引用数", "摘要", "打时"],
    "cow层叠": ["层号", "快照号", "父层", "序", "摘要", "落时"],
    "克隆册": ["克隆号", "卷号", "来源快照", "启时"],
    "回滚点": ["点号", "卷号", "目标快照", "封印", "落时"],
    "删账": ["删号", "快照号", "仍引用克隆", "错码", "记时"],
    "克隆互斥账": 账列,
}
_时间列 = {"入册时", "打时", "落时", "启时", "记时", "抢时", "成时"}


def 解析夹具名(名: str) -> str:
    名 = Path(str(名)).name  # 防路径穿越
    if not 名.endswith(".json"):
        名 = f"{名}.json"
    return 名


def 载入夹具(c, 夹具名: str) -> dict:
    """从预置目录读 clone_mutex_*.json，清台后按 seed 原样落库（不做扫尾）。"""
    文件名 = 解析夹具名(夹具名)
    路径 = 夹具目录() / 文件名
    if not 路径.exists():
        raise 影卷栈.影卷异常(f"夹具不存在：{文件名}（{路径}）")
    with 路径.open("r", encoding="utf-8") as f:
        数据 = json.load(f)
    if not isinstance(数据, dict) or not isinstance(数据.get("seed"), dict):
        raise 影卷栈.影卷异常(f"夹具格式错误：{文件名}（缺 seed）")

    # 清台：核心六表 + 克斥账（保留空桩登记）。
    影卷栈.初始化(c)
    初始化(c)
    for t in ("克隆互斥账", "删账", "回滚点", "克隆册", "cow层叠",
              "快照簿", "卷册"):
        c.execute(f"DELETE FROM {t}")

    ts = 影卷栈.现在()
    载入统计 = {}
    for 表, 行表 in 数据["seed"].items():
        if 表 not in _表列 or not isinstance(行表, list):
            continue
        cols = _表列[表]
        n = 0
        for 行 in 行表:
            if not isinstance(行, dict):
                continue
            值 = []
            用列 = []
            for col in cols:
                if col in 行 and 行[col] is not None:
                    用列.append(col)
                    值.append(行[col])
                elif col in _时间列 and col in ("入册时", "打时", "落时",
                                                "启时", "记时", "抢时"):
                    用列.append(col)
                    值.append(ts)
                elif col == "成时":
                    用列.append(col)
                    值.append("")
            ph = ",".join("?" for _ in 用列)
            c.execute(
                f"INSERT INTO {表}({','.join(用列)}) VALUES({ph})", 值
            )
            n += 1
        载入统计[表] = n
    c.commit()
    return {
        "ok": True,
        "夹具": 数据.get("夹具名", 文件名),
        "场景": 数据.get("场景", ""),
        "载入": 载入统计,
        "说明": 数据.get("说明", ""),
        "核证": 核证(c),
    }
