# -*- coding: utf-8 -*-
"""交付件 1/3：test_单克隆绿.py

单克隆基线：清台 → 活快照一行 → 甲/乙拆开的克隆入口各跑一笔，必须绿；
克斥证号前缀「克斥」、互斥账落「已成」、快照簿引用数与克隆册行数同源；
互斥行样张可按快照号过滤下载；邻快照票不串；克隆与强删交错时删账旁听。

运行：
    cd backend && python -m pytest tests/test_单克隆绿.py -v
"""
import os
import sys
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(后端根))
os.environ.setdefault(
    "数据目录", str(Path(__file__).resolve().parent / "_testdata_单绿")
)

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.main import app  # noqa: E402
import app.db as dbmod  # noqa: E402

落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回"
ONE = "快-clonemutex-one-0001"
NEIGHBOR_A = "快-clonemutex-neighbor-a-0001"
NEIGHBOR_B = "快-clonemutex-neighbor-b-0002"
INTER = "快-clonemutex-interleave-0001"
DOUBLE = "快-clonemutex-doubleclick-0001"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path))
    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    seed.初始化库()
    return TestClient(app)


def 打活快照(client, 卷号="卷甲"):
    r = client.post("/演示快照", json={"卷号": 卷号})
    assert r.status_code == 200, r.text
    return r.json()["快照号"]


def test_互斥形态契约_专账流水与克斥前缀(client):
    r = client.get("/克隆互斥形态")
    assert r.status_code == 200
    d = r.json()
    assert d["证据形态"] == "专账流水"
    assert d["证号前缀"] == "克斥"
    assert d["错码"] == "克隆互斥"
    assert "克隆互斥落败" in d["互斥落败文案"]
    # 只留一条证据路：形态声明里不得出现占用位双写
    assert "占用位" in d["单一证据"] or "专账流水" in d["单一证据"]


def test_甲入口单克隆绿_克斥成证_引用同源(client):
    client.post("/演示清台")
    快 = 打活快照(client)

    r = client.post("/甲入口克隆", json={"快照号": 快})
    assert r.status_code == 200, r.text
    包 = r.json()
    assert 包["ok"] is True and 包["绿"] is True
    assert 包["入口"] == "甲"
    assert 包["证号"].startswith("克斥-")
    assert 包["克隆号"].startswith("克-")
    assert 包["卷号"].startswith("克卷-")
    assert 包["引用数"] == 1  # 同源回算水位，不是本地 +1

    册 = client.get("/克隆册").json()
    本册 = [x for x in 册 if x["来源快照"] == 快]
    assert len(本册) == 1
    assert 本册[0]["克隆号"] == 包["克隆号"]

    簿 = [x for x in client.get("/快照簿").json() if x["快照号"] == 快][0]
    assert 簿["引用数"] == 1  # 页上引用数与克隆册行数同源

    账 = client.get(f"/克隆互斥账?快照号={快}").json()
    assert len(账) == 1
    证 = 账[0]
    assert 证["证号"] == 包["证号"] and 证["态"] == "已成"
    assert 证["入口"] == "甲" and 证["克隆号"] == 包["克隆号"]

    拍 = client.get(f"/克隆互斥对拍?快照号={快}").json()
    assert 拍["名"] == "克隆互斥对拍"
    assert 拍["同源"] == "克隆册"
    assert 拍["全一致"] is True
    assert (拍["引用和"], 拍["克隆册总数"], 拍["克斥成证总数"]) == (1, 1, 1)
    assert 拍["行"][0]["簿载引用数"] == 拍["行"][0]["克隆册行数"] == 1

    核 = client.get(f"/克隆互斥核证?快照号={快}").json()
    assert 核["快照号"] == 快
    assert 核["克隆数"] == 1
    assert 核["总览克隆数"] == client.get("/总览").json()["克隆数"] == 1
    assert 核["互斥有无"] == "有"
    assert 核["核对位"] == "通过"
    assert all(p["过"] for p in 核["核对点"]), 核["核对点"]

    主核 = client.get("/影卷核").json()
    assert 主核["核对位"] == "通过"
    assert 主核["克隆数"] == 1  # 总览/影卷核/互斥核同一源
    assert 主核["互斥核对位"] == "通过"
    assert 主核["克隆互斥对拍一致"] == "是"


def test_乙入口单克隆绿_与甲拆开(client):
    client.post("/演示清台")
    快 = 打活快照(client)
    r = client.post("/乙入口克隆", json={"快照号": 快})
    assert r.status_code == 200, r.text
    包 = r.json()
    assert 包["ok"] is True and 包["入口"] == "乙"
    assert 包["证号"].startswith("克斥-")
    账 = client.get(f"/克隆互斥账?快照号={快}&态=已成").json()
    assert len(账) == 1 and 账[0]["入口"] == "乙"


def test_旧自快照克隆入口仍绿_且同样过闸(client):
    client.post("/演示清台")
    快 = 打活快照(client)
    r = client.post("/自快照克隆", json={"快照号": 快})
    assert r.status_code == 200, r.text
    包 = r.json()
    assert 包["卷号"] and 包["克隆号"]
    assert 包["ok"] is True and 包["证号"].startswith("克斥-")
    账 = client.get(f"/克隆互斥账?快照号={快}").json()
    assert 账[0]["入口"] == "主" and 账[0]["态"] == "已成"


def test_互斥行样张按快照号过滤且可下载_csv(client):
    client.post("/演示清台")
    快 = 打活快照(client)
    证号 = client.post("/甲入口克隆", json={"快照号": 快}).json()["证号"]

    r = client.get(f"/克隆互斥样张?快照号={快}&格式=csv")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    cd = r.headers["content-disposition"]
    assert "attachment" in cd and "filename*=UTF-8''" in cd
    assert 证号 in r.text and "克斥" in r.text and 快 in r.text
    # 表头是固定账列
    assert "证号,快照号,入口,轮次,态" in r.text

    rj = client.get(f"/克隆互斥样张?快照号={快}")
    assert rj.status_code == 200 and rj.json()["行数"] == 1

    # 按别的快照号过滤 → 只有表头、没有本票
    ro = client.get("/克隆互斥样张?快照号=快-不存在-xyz&格式=csv")
    assert ro.status_code == 200
    assert 证号 not in ro.text
    assert "证号" in ro.text  # 表头仍在


def test_邻快照票不串_各自单绿(client):
    client.post("/演示清台")
    快A = 打活快照(client)
    快B = 打活快照(client)  # 同卷第二个活快照
    assert 快A != 快B

    a = client.post("/甲入口克隆", json={"快照号": 快A}).json()
    assert a["ok"] is True
    b = client.post("/乙入口克隆", json={"快照号": 快B}).json()
    assert b["ok"] is True  # A 的克斥票不得挡 B

    账 = client.get("/克隆互斥账").json()
    成证 = [x for x in 账 if x["态"] == "已成"]
    assert {x["快照号"] for x in 成证} == {快A, 快B}
    拍 = client.get("/克隆互斥对拍").json()
    assert 拍["全一致"] is True and 拍["克隆册总数"] == 2

    # A 已揭证，再克隆 A 必须红；B 不受影响仍只有一笔
    again = client.post("/甲入口克隆", json={"快照号": 快A}).json()
    assert again["ok"] is False and again["错码"] == "克隆互斥"
    assert "克隆互斥落败" in again["文案"]
    assert len([x for x in client.get("/克隆册").json() if x["来源快照"] == 快B]) == 1


def test_载入one夹具_标准种子一行活快照(client):
    r = client.post("/克隆互斥载入", json={"夹具名": "clone_mutex_one"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["夹具"] == "clone_mutex_one"
    assert d["载入"]["快照簿"] == 1 and d["载入"]["卷册"] == 1
    快 = [x for x in client.get("/快照簿").json() if x["快照号"] == ONE]
    assert len(快) == 1 and 快[0]["态"] == "活" and 快[0]["引用数"] == 0
    核 = client.get(f"/克隆互斥核证?快照号={ONE}").json()
    assert 核["核对位"] == "通过" and 核["互斥有无"] == "无"


def test_克隆与强删交错_删账旁听且互斥仍红(client):
    r = client.post("/克隆互斥载入", json={"夹具名": "clone_mutex_interleave"})
    assert r.status_code == 200, r.text
    assert r.json()["核证"]["核对位"] == "通过"

    删前 = len(client.get("/删账").json())
    bad = client.post("/强删快照", json={"快照号": INTER}).json()
    assert bad["ok"] is False
    assert bad["错码"] == "忙点仍引用"
    删账 = client.get("/删账").json()
    assert len(删账) == 删前 + 1
    assert any(x["快照号"] == INTER and x["错码"] == "忙点仍引用" for x in 删账)

    # 交错的克隆请求吃克隆互斥红（该快照已有克斥成证）
    cl = client.post("/乙入口克隆", json={"快照号": INTER}).json()
    assert cl["ok"] is False and cl["错码"] == "克隆互斥"
    assert 落败文案 in cl["文案"]

    拍 = client.get(f"/克隆互斥对拍?快照号={INTER}").json()
    assert 拍["全一致"] is True
    assert (拍["引用和"], 拍["克隆册总数"], 拍["克斥成证总数"]) == (1, 1, 1)


def test_连点两次是顺序单线程_第一次绿第二次红_不冒充双线程(client):
    client.post("/克隆互斥载入", json={"夹具名": "clone_mutex_doubleclick"})
    # 同一测试线程内顺序发两笔（模拟用户连点），不使用任何线程/屏障
    first = client.post("/甲入口克隆", json={"快照号": DOUBLE}).json()
    second = client.post("/甲入口克隆", json={"快照号": DOUBLE}).json()
    assert first["ok"] is True and first["证号"].startswith("克斥-")
    assert second["ok"] is False and second["错码"] == "克隆互斥"
    assert 落败文案 in second["文案"]
    册 = [x for x in client.get("/克隆册").json() if x["来源快照"] == DOUBLE]
    assert len(册) == 1  # 连点没有造出第二绿
    账 = client.get(f"/克隆互斥账?快照号={DOUBLE}").json()
    assert sum(1 for x in 账 if x["态"] == "已成") == 1
    assert sum(1 for x in 账 if x["态"] == "落败") == 1
