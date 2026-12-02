# -*- coding: utf-8 -*-
"""交付件 2/3：test_双克隆红.py

真双线程对撞：在进程内拉起真实 uvicorn（随机端口 + 临时库），两个工作线程经
threading.Barrier(2) 同时打「甲入口克隆」「乙入口克隆」。钉死：
  * 同一快照对撞只许一绿一红，败方空手（克隆册/卷册/引用数无败方痕迹）；
  * 败方回包必须带错码「克隆互斥」与固定互斥落败文案，缺文案整笔红；
  * 揭证（克斥流水/核证/对拍/CSV 样张）后再双撞，仍须红，克隆数不增；
  * 邻快照各自对撞互不串票；顺序连点不得冒充真双线程（见单绿件同场景）。

运行：
    cd backend && python -m pytest tests/test_双克隆红.py -v
"""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(后端根))
os.environ.setdefault(
    "数据目录", str(Path(__file__).resolve().parent / "_testdata_双红")
)

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.main import app  # noqa: E402
import app.db as dbmod  # noqa: E402

落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回"
ONE = "快-clonemutex-one-0001"
NEIGHBOR_A = "快-clonemutex-neighbor-a-0001"
NEIGHBOR_B = "快-clonemutex-neighbor-b-0002"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path))
    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    seed.初始化库()
    return TestClient(app)


def 起真服务(tmp_path):
    """在守护线程里起真实 uvicorn，返回 (server, 线程, base_url)。"""
    import socket

    import httpx
    import uvicorn

    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    seed.初始化库()

    # 预占空闲端口（uvloop 的 server 对象不保证暴露 getsockname）。
    探针 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    探针.bind(("127.0.0.1", 0))
    端口 = 探针.getsockname()[1]
    探针.close()

    config = uvicorn.Config(
        app, host="127.0.0.1", port=端口, log_level="error",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    线程 = threading.Thread(target=server.run, name="cowbay-uvicorn-对撞", daemon=True)
    线程.start()

    base = f"http://127.0.0.1:{端口}"
    with httpx.Client(base_url=base, timeout=5) as h:
        就绪 = False
        for _ in range(150):
            try:
                if h.get("/健康").status_code == 200:
                    就绪 = True
                    break
            except Exception:
                time.sleep(0.05)
        if not 就绪:
            server.should_exit = True
            线程.join(timeout=5)
            raise AssertionError("对撞服务健康检查失败")
    return server, 线程, base


def 停真服务(server, 线程):
    server.should_exit = True
    线程.join(timeout=10)


def 双线程对撞(base: str, 快照号: str):
    """Barrier 同步的真双线程：甲/乙各走独立 HTTP 连接同时发克隆。"""
    import httpx

    结果: dict = {}
    屏障 = threading.Barrier(2)

    def 跑(入口: str, 键: str):
        try:
            with httpx.Client(base_url=base, timeout=20) as h:
                屏障.wait(timeout=10)  # 两路同时放行，制造真对撞
                r = h.post(f"/{入口}入口克隆", json={"快照号": 快照号})
                try:
                    包 = r.json()
                except Exception:
                    包 = {"_非JSON": r.text, "_状态": r.status_code}
                结果[键] = (r.status_code, 包)
        except Exception as e:  # 线程内异常也要带回主线程断言
            结果[键] = (-1, {"_异常": repr(e)})

    t甲 = threading.Thread(target=跑, args=("甲", "甲"), name="对撞-甲")
    t乙 = threading.Thread(target=跑, args=("乙", "乙"), name="对撞-乙")
    t甲.start()
    t乙.start()
    t甲.join(timeout=25)
    t乙.join(timeout=25)
    assert not t甲.is_alive() and not t乙.is_alive(), "对撞线程超时未归"
    assert set(结果) == {"甲", "乙"}, f"对撞结果缺失: {结果}"
    return 结果


def 取绿红包(结果):
    绿 = [(k, p) for k, (st, p) in 结果.items()
          if st == 200 and (p.get("ok") is True or p.get("绿") is True)]
    红 = [(k, p) for k, (st, p) in 结果.items()
          if st == 200 and p.get("ok") is False]
    异常 = [(k, st, p) for k, (st, p) in 结果.items() if st != 200 or "_异常" in p]
    return 绿, 红, 异常


def test_真双线程对撞_一绿一红_败方空手(tmp_path):
    import httpx

    server, 线程, base = 起真服务(tmp_path)
    try:
        with httpx.Client(base_url=base, timeout=10) as h:
            assert h.post("/演示清台").status_code == 200
            快 = h.post("/演示快照", json={"卷号": "卷甲"}).json()["快照号"]
            assert 快

        # ---- 第一回合：真双线程对撞 ----
        结果 = 双线程对撞(base, 快)
        绿, 红, 异常 = 取绿红包(结果)
        assert not 异常, f"对撞出现非预期 HTTP/线程异常: {异常}"
        assert len(绿) == 1, f"必须恰好一盏克隆绿，实际: {结果}"
        assert len(红) == 1, f"必须恰好一笔克隆红，实际: {结果}"

        胜键, 胜包 = 绿[0]
        败键, 败包 = 红[0]
        assert 胜键 in ("甲", "乙") and 败键 in ("甲", "乙") and 胜键 != 败键
        assert 胜包["证号"].startswith("克斥-")
        assert 胜包["快照号"] == 快

        # 败方回包契约：错码 + 固定文案，缺一整笔红
        assert 败包["错码"] == "克隆互斥", 败包
        assert 败包.get("文案") == 落败文案, f"败方文案不是固定互斥落败文案: {败包.get('文案')!r}"
        assert 落败文案 in 败包.get("互斥落败文案", ""), 败包
        assert 败包["快照号"] == 快
        assert 败包["败证号"].startswith("克斥-")
        assert 败包["胜证号"] == 胜包["证号"]  # 败票指名胜证，证据可核

        with httpx.Client(base_url=base, timeout=10) as h:
            # 败方空手：同一快照克隆册只有胜方一行，卷册无败方卷
            册 = h.get("/克隆册").json()
            本快照册 = [r for r in 册 if r["来源快照"] == 快]
            assert len(本快照册) == 1, 册
            assert 本快照册[0]["克隆号"] == 胜包["克隆号"]
            卷 = h.get("/卷册").json()
            assert any(v["卷号"] == 胜包["卷号"] and v["态"] == "克隆" for v in 卷)
            assert not any(v["卷号"] == 败包.get("胜方克隆号") for v in 卷)  # 败方无卷

            簿 = [r for r in h.get("/快照簿").json() if r["快照号"] == 快][0]
            assert 簿["引用数"] == 1  # 同源水位，败方未加减

            # ---- 核证：吐快照号、克隆数、互斥有无、核对点 ----
            核 = h.get(f"/克隆互斥核证?快照号={快}").json()
            assert 核["快照号"] == 快
            assert 核["克隆数"] == 1
            assert 核["总览克隆数"] == h.get("/总览").json()["克隆数"] == 1
            assert 核["互斥有无"] == "有"
            assert 核["核对位"] == "通过", 核["核对点"]
            assert all(p["过"] for p in 核["核对点"])

            # ---- 揭证：专账流水里胜证已成、败证落败，都翻得到行 ----
            账 = h.get(f"/克隆互斥账?快照号={快}").json()
            成 = [r for r in 账 if r["态"] == "已成"]
            败 = [r for r in 账 if r["态"] == "落败"]
            assert len(成) == 1 and 成[0]["证号"] == 胜包["证号"]
            assert len(败) == 1 and 败[0]["证号"] == 败包["败证号"]
            样 = h.get(f"/克隆互斥样张?快照号={快}&格式=csv")
            assert 样.status_code == 200 and 胜包["证号"] in 样.text
            拍 = h.get(f"/克隆互斥对拍?快照号={快}").json()
            assert 拍["名"] == "克隆互斥对拍" and 拍["全一致"] is True

        # ---- 揭证后再双克隆：仍须红，且不得长出第二绿 ----
        结果2 = 双线程对撞(base, 快)
        绿2, 红2, 异常2 = 取绿红包(结果2)
        assert not 异常2, 异常2
        assert 绿2 == [], f"揭证后再撞不得再有绿: {结果2}"
        assert len(红2) == 2, f"再撞两笔都应吃互斥红: {结果2}"
        for _, p in 红2:
            assert p["错码"] == "克隆互斥"
            assert p["文案"] == 落败文案
        with httpx.Client(base_url=base, timeout=10) as h:
            册2 = [r for r in h.get("/克隆册").json() if r["来源快照"] == 快]
            assert len(册2) == 1  # 克隆数不增
            核2 = h.get(f"/克隆互斥核证?快照号={快}").json()
            assert 核2["核对位"] == "通过" and 核2["克隆数"] == 1
    finally:
        停真服务(server, 线程)


def test_邻快照真双线程对撞_票不串_各一胜一红(tmp_path):
    import httpx

    server, 线程, base = 起真服务(tmp_path)
    try:
        with httpx.Client(base_url=base, timeout=10) as h:
            h.post("/演示清台")
            快A = h.post("/演示快照", json={"卷号": "卷甲"}).json()["快照号"]
            快B = h.post("/演示快照", json={"卷号": "卷甲"}).json()["快照号"]

        rA = 双线程对撞(base, 快A)
        绿A, 红A, 异A = 取绿红包(rA)
        assert not 异A and len(绿A) == 1 and len(红A) == 1, rA

        rB = 双线程对撞(base, 快B)  # 邻快照 B：A 的克斥票不得串过来
        绿B, 红B, 异B = 取绿红包(rB)
        assert not 异B and len(绿B) == 1 and len(红B) == 1, rB

        with httpx.Client(base_url=base, timeout=10) as h:
            册 = h.get("/克隆册").json()
            assert len([r for r in 册 if r["来源快照"] == 快A]) == 1
            assert len([r for r in 册 if r["来源快照"] == 快B]) == 1
            账 = h.get("/克隆互斥账").json()
            成证 = [r for r in 账 if r["态"] == "已成"]
            assert {r["快照号"] for r in 成证} == {快A, 快B}
            核 = h.get("/克隆互斥核证").json()
            assert 核["核对位"] == "通过" and 核["克隆数"] == 2
            拍 = h.get("/克隆互斥对拍").json()
            assert 拍["全一致"] is True and 拍["克隆册总数"] == 2
    finally:
        停真服务(server, 线程)


def test_载入one夹具后真双撞_固定快照一绿一红(tmp_path):
    import httpx

    server, 线程, base = 起真服务(tmp_path)
    try:
        with httpx.Client(base_url=base, timeout=10) as h:
            r = h.post("/克隆互斥载入", json={"夹具名": "clone_mutex_one"})
            assert r.status_code == 200, r.text
            assert r.json()["载入"]["快照簿"] == 1
        结果 = 双线程对撞(base, ONE)
        绿, 红, 异常 = 取绿红包(结果)
        assert not 异常
        assert len(绿) == 1 and len(红) == 1, 结果
        assert 红[0][1]["错码"] == "克隆互斥"
        assert 红[0][1]["文案"] == 落败文案
        with httpx.Client(base_url=base, timeout=10) as h:
            核 = h.get(f"/克隆互斥核证?快照号={ONE}").json()
            assert 核["核对位"] == "通过" and 核["克隆数"] == 1
    finally:
        停真服务(server, 线程)


def test_顺序连点_不得冒充双线程(client):
    """同线程顺序两次 POST（连点）：行为也是一绿一红，但本测试不起线程对撞。"""
    client.post("/克隆互斥载入", json={"夹具名": "clone_mutex_doubleclick"})
    快 = "快-clonemutex-doubleclick-0001"
    第一 = client.post("/乙入口克隆", json={"快照号": 快}).json()
    第二 = client.post("/乙入口克隆", json={"快照号": 快}).json()
    assert 第一["ok"] is True
    assert 第二["ok"] is False and 第二["错码"] == "克隆互斥"
    assert 第二["文案"] == 落败文案
    assert len([r for r in client.get("/克隆册").json() if r["来源快照"] == 快]) == 1
    # 明确：本用例全程没有 Barrier/双线程；真对撞由上面三个用例与 scripts 脚本承担
    assert threading.active_count() >= 1
