from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from app.db import 连接
from app.modules import 影卷栈, 克隆互斥闸 as 互斥闸

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影卷"}


@api.get("/总览")
def 总览():
    c = 连接()
    try:
        return 影卷栈.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/卷册")
def 列卷():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 卷册 ORDER BY 入册时, 卷号").fetchall()]
    c.close()
    return rows


@api.get("/快照簿")
def 列快照():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 快照簿 ORDER BY 打时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/cow层叠")
def 列层():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM cow层叠 ORDER BY 序").fetchall()]
    c.close()
    return rows


@api.get("/克隆册")
def 列克隆():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 克隆册 ORDER BY 启时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/回滚点")
def 列回滚():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 回滚点 ORDER BY 落时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/删账")
def 列删账():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 删账 ORDER BY 记时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/影卷核")
def 核():
    c = 连接()
    try:
        return 影卷栈.影卷核(c)
    finally:
        c.close()


@api.post("/演示清台")
def 清台():
    c = 连接()
    try:
        return 影卷栈.演示清台(c)
    finally:
        c.close()


class 快照体(BaseModel):
    卷号: str = "卷甲"


@api.post("/演示快照")
def 打快照(body: 快照体):
    c = 连接()
    try:
        return 影卷栈.演示快照(c, body.卷号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 克隆体(BaseModel):
    快照号: str


@api.post("/自快照克隆")
def 克隆(body: 克隆体):
    c = 连接()
    try:
        # 旧入口保留，同样过克隆互斥闸（入口记「主」），败方回固定互斥落败文案。
        return 影卷栈.自快照克隆(c, body.快照号, "主")
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 互斥克隆体(BaseModel):
    快照号: str
    入口: str = "主"


@api.post("/甲入口克隆")
def 甲入口克隆(body: 克隆体):
    """甲克隆入口（与乙入口拆开、前端分色），同一快照抢同一把克斥闸。"""
    c = 连接()
    try:
        return 互斥闸.甲克隆(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.post("/乙入口克隆")
def 乙入口克隆(body: 克隆体):
    """乙克隆入口（与甲入口拆开、前端分色），同一快照抢同一把克斥闸。"""
    c = 连接()
    try:
        return 互斥闸.乙克隆(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.post("/克隆互斥克隆")
def 互斥克隆端点(body: 互斥克隆体):
    c = 连接()
    try:
        return 互斥闸.互斥克隆(c, body.快照号, body.入口)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.get("/克隆互斥形态")
def 克隆互斥形态():
    return {
        "模块": 互斥闸.空桩名,
        "证据形态": 互斥闸.证据形态,
        "证号前缀": 互斥闸.证号前缀,
        "错码": 互斥闸.错码,
        "互斥落败文案": 互斥闸.互斥落败文案,
        "单一证据": "专账流水(克隆互斥账)，无快照占用位双写",
    }


@api.get("/克隆互斥账")
def 克隆互斥账列表(
    快照号: str | None = Query(None),
    入口: str | None = Query(None),
    态: str | None = Query(None),
):
    c = 连接()
    try:
        return 互斥闸.查账(c, 快照号=快照号, 入口=入口, 态=态)
    finally:
        c.close()


@api.get("/克隆互斥样张")
def 克隆互斥样张(
    快照号: str | None = Query(None, description="按快照号过滤互斥行"),
    格式: str = Query("json", pattern="^(json|csv)$"),
):
    """互斥行样张：按快照号过滤，csv 可直接下载（带 BOM，Excel 可开）。"""
    c = 连接()
    try:
        rows = 互斥闸.样张行(c, 快照号=快照号)
    finally:
        c.close()
    if 格式 == "csv":
        return Response(
            content=互斥闸.样张CSV(rows),
            media_type="text/csv; charset=utf-8",
            headers=互斥闸.样张响应头(快照号),
        )
    return {"名": "克隆互斥行样张", "快照号": 快照号 or "全部", "行数": len(rows), "行": rows}


@api.get("/克隆互斥对拍")
def 克隆互斥对拍端点(快照号: str | None = Query(None)):
    """引用数与克隆册行数对拍：克隆册是唯一源，快照簿.引用数为同源回算水位。"""
    c = 连接()
    try:
        return 互斥闸.对拍(c, 快照号=快照号)
    finally:
        c.close()


@api.get("/克隆互斥核证")
def 克隆互斥核证端点(快照号: str | None = Query(None)):
    """核证吐快照号、克隆数、互斥有无、核对点。"""
    c = 连接()
    try:
        return 互斥闸.核证(c, 快照号=快照号)
    finally:
        c.close()


@api.post("/克隆互斥扫尾")
def 克隆互斥扫尾():
    """拉起扫尾：清半截克隆残留/半写互斥证，引用数回打克隆册水位。"""
    c = 连接()
    try:
        return 互斥闸.拉起扫尾(c)
    finally:
        c.close()


class 夹具体(BaseModel):
    夹具名: str | None = None
    文件: str | None = None


@api.post("/克隆互斥载入")
def 克隆互斥载入(body: 夹具体):
    名 = body.夹具名 or body.文件 or "clone_mutex_one"
    c = 连接()
    try:
        return 互斥闸.载入夹具(c, 名)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 删体(BaseModel):
    快照号: str


@api.post("/强删快照")
def 强删(body: 删体):
    c = 连接()
    try:
        return 影卷栈.强删快照(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 回滚体(BaseModel):
    卷号: str
    目标快照: str


@api.post("/封印回滚点")
def 封印(body: 回滚体):
    c = 连接()
    try:
        return 影卷栈.封印回滚点(c, body.卷号, body.目标快照)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()
