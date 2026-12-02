# -*- coding: utf-8 -*-
"""交付件 3/3：test_半截克隆禁双真.py

半截克隆残留场景（fixtures/clone_mutex_torn.json）：
  * 旧空桩/崩溃留下同一快照两条「克隆绿」残留 + 虚高引用数 + 半写克斥占票；
  * 核证必须先报「双克隆同成又无互斥证」（未齐），不得装作通过；
  * 拉起扫尾清残留、废半票，引用数按克隆册行数回打到打克隆前水位（0）；
  * 扫尾后该快照只许一笔新克隆绿，再撞即红 —— 禁假双真；
  * 进程重启（重新初始化库）同样自动扫尾；半写单夹具同构验证；CSV 样张可过滤。

运行：
    cd backend && python -m pytest tests/test_半截克隆禁双真.py -v
"""
import os
import sys
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(后端根))
os.environ.setdefault(
    "数据目录", str(Path(__file__).resolve().parent / "_testdata_半截")
)

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.main import app  # noqa: E402
import app.db as dbmod  # noqa: E402

落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回"
TORN = "快-clonemutex-torn-0001"
HALF = "快-clonemutex-half-0001"
TORN_HALF证 = "克斥-torn-half-0001"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path))
    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    seed.初始化库()
    return TestClient(app)


def 载入torn(client, 名="clone_mutex_torn"):
    r = client.post("/克隆互斥载入", json={"夹具名": 名})
    assert r.status_code == 200, r.text
    return r.json()


def test_torn现场_核证先揭双绿无证_不得假通过(client):
    d = 载入torn(client)
    assert d["场景"].startswith("半截克隆残留")

    核 = d["核证"]
    assert 核["核对位"] == "未齐"  # 双绿又无互斥证，核证必须判错
    问题 = [x for x in 核["双绿问题"] if x["快照号"] == TORN]
    assert len(问题) == 1
    assert 问题[0]["克隆册行数"] == 2
    assert 问题[0]["互斥成证"] == 0
    assert "双克隆同成又无互斥证" in 问题[0]["问题"]

    # 现场物证：两条克隆绿残留、引用数虚高为 2、半写抢占票
    册 = [r for r in client.get("/克隆册").json() if r["来源快照"] == TORN]
    assert {r["克隆号"] for r in 册} == {"克-torn-a-0001", "克-torn-b-0002"}
    卷 = {r["卷号"] for r in client.get("/卷册").json()}
    assert {"克卷-torn-a-0001", "克卷-torn-b-0002"} <= 卷
    快 = [r for r in client.get("/快照簿").json() if r["快照号"] == TORN][0]
    assert 快["引用数"] == 2
    账 = client.get(f"/克隆互斥账?快照号={TORN}").json()
    半票 = [r for r in 账 if r["证号"] == TORN_HALF证]
    assert len(半票) == 1 and 半票[0]["态"] == "抢占"


def test_拉起扫尾_清残废票_引用数回打前水位(client):
    载入torn(client)
    rep = client.post("/克隆互斥扫尾").json()

    assert rep["半写僵死占票作废"] == 1
    assert TORN_HALF证 in rep["作废证号"]
    assert rep["无克斥成证裸克隆册清除"] == 2
    assert rep["残留克隆卷清除"] == 2
    水位 = {x["快照号"]: x["引用数"] for x in rep["回打水位"]}
    assert 水位[TORN] == 0  # 打克隆前水位

    # 落库复核：残留双绿与残留卷均已清
    assert [r for r in client.get("/克隆册").json() if r["来源快照"] == TORN] == []
    卷号集 = {r["卷号"] for r in client.get("/卷册").json()}
    assert "克卷-torn-a-0001" not in 卷号集
    assert "克卷-torn-b-0002" not in 卷号集
    assert "卷甲" in 卷号集  # 源卷保留

    快 = [r for r in client.get("/快照簿").json() if r["快照号"] == TORN][0]
    assert 快["引用数"] == 0  # 页上仪表同源回打，禁本地加减残留

    半票 = [r for r in client.get(f"/克隆互斥账?快照号={TORN}").json()
            if r["证号"] == TORN_HALF证][0]
    assert 半票["态"] == "作废"  # 半写证留痕但不再占闸

    拍 = client.get(f"/克隆互斥对拍?快照号={TORN}").json()
    assert 拍["名"] == "克隆互斥对拍"
    assert 拍["全一致"] is True
    assert (拍["引用和"], 拍["克隆册总数"], 拍["克斥成证总数"]) == (0, 0, 0)

    核 = client.get(f"/克隆互斥核证?快照号={TORN}").json()
    assert 核["核对位"] == "通过" and 核["双绿问题"] == []


def test_扫尾后新克隆单绿_再撞红_禁假双真(client):
    载入torn(client)
    client.post("/克隆互斥扫尾")

    g = client.post("/甲入口克隆", json={"快照号": TORN}).json()
    assert g["ok"] is True and g["绿"] is True
    assert g["证号"].startswith("克斥-")
    assert g["引用数"] == 1  # 从 0 水位起，一笔一源

    # 乙路同时/随后抢同一快照 → 红，固定文案
    b = client.post("/乙入口克隆", json={"快照号": TORN}).json()
    assert b["ok"] is False and b["错码"] == "克隆互斥"
    assert b["文案"] == 落败文案
    assert b["胜证号"] == g["证号"]

    # 全局只有一笔真克隆（不是两条假绿）
    册 = [r for r in client.get("/克隆册").json() if r["来源快照"] == TORN]
    assert len(册) == 1 and 册[0]["克隆号"] == g["克隆号"]
    快 = [r for r in client.get("/快照簿").json() if r["快照号"] == TORN][0]
    assert 快["引用数"] == 1
    核 = client.get(f"/克隆互斥核证?快照号={TORN}").json()
    assert 核["核对位"] == "通过" and 核["克隆数"] == 1
    assert all(p["过"] for p in 核["核对点"])


def test_进程重启初始化_自动扫尾清半截(client):
    载入torn(client)
    # 模拟容器/进程拉起：startup 的 seed.初始化库 会执行拉起扫尾
    seed.初始化库()

    assert [r for r in client.get("/克隆册").json() if r["来源快照"] == TORN] == []
    快 = [r for r in client.get("/快照簿").json() if r["快照号"] == TORN][0]
    assert 快["引用数"] == 0
    核 = client.get(f"/克隆互斥核证?快照号={TORN}").json()
    assert 核["核对位"] == "通过"
    # 重启后现场仍可点完：清台→打快照→单克隆绿
    assert client.post("/演示清台").status_code == 200
    新快 = client.post("/演示快照", json={"卷号": "卷甲"}).json()["快照号"]
    g = client.post("/甲入口克隆", json={"快照号": 新快}).json()
    assert g["ok"] is True and g["证号"].startswith("克斥-")


def test_半写互斥证夹具_扫尾作废后甲克隆绿(client):
    d = 载入torn(client, "clone_mutex_halfwrite")
    assert d["核证"]["互斥账行数"] == 1
    rep = client.post("/克隆互斥扫尾").json()
    assert rep["半写僵死占票作废"] == 1
    assert rep["无克斥成证裸克隆册清除"] == 0  # 本夹具无克隆残留
    g = client.post("/甲入口克隆", json={"快照号": HALF}).json()
    assert g["ok"] is True and g["绿"] is True
    assert g["引用数"] == 1
    账 = client.get(f"/克隆互斥账?快照号={HALF}").json()
    态 = {r["态"] for r in 账}
    assert "作废" in 态 and "已成" in 态


def test_torn互斥行样张按快照号过滤可下载(client):
    载入torn(client)
    r = client.get(f"/克隆互斥样张?快照号={TORN}&格式=csv")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    assert "attachment" in r.headers["content-disposition"]
    assert TORN_HALF证 in r.text and TORN in r.text
    assert "克-torn-a-0001" not in r.text  # 样张是互斥行，不含克隆册行
    # 用别的快照号过滤：torn 的互斥行不得串出
    r2 = client.get("/克隆互斥样张?快照号=快-clonemutex-one-0001&格式=csv")
    assert TORN_HALF证 not in r2.text
    assert "证号" in r2.text


def test_扫尾幂等_重复扫尾不报错且水位稳定(client):
    载入torn(client)
    r1 = client.post("/克隆互斥扫尾").json()
    r2 = client.post("/克隆互斥扫尾").json()
    assert r1["无克斥成证裸克隆册清除"] == 2
    assert r2["无克斥成证裸克隆册清除"] == 0
    assert r2["半写僵死占票作废"] == 0
    拍 = client.get(f"/克隆互斥对拍?快照号={TORN}").json()
    assert 拍["全一致"] is True and 拍["引用和"] == 0
