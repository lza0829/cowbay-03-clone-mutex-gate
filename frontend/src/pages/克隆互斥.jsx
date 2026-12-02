import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";
import Table from "../Table.jsx";

const 落败文案 = "克隆互斥落败：同一快照同一时刻只许一笔克隆成功，本笔空手而回";

async function 打一路(入口, 快照号) {
  const r = await fetch(`/api/${入口}入口克隆`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ 快照号 }),
  });
  let body = null;
  try {
    body = await r.json();
  } catch {
    body = { _原文: await r.text() };
  }
  return { status: r.status, body };
}

function 灯牌({ 包 }) {
  if (!包) return <span className="灯 空"><span className="灯点" />未点</span>;
  const 绿 = 包.ok === true || 包.绿 === true;
  return (
    <span className={`灯 ${绿 ? "绿" : "红"}`}>
      <span className="灯点" />
      {绿 ? "克隆绿" : "克隆红"}
    </span>
  );
}

function 结果卡({ 代号, 色, 包, 状态, 说明 }) {
  return (
    <div className={`入口卡 ${色}`}>
      <div className="入口头">
        <b>{代号}入口</b>
        <灯牌 包={包} />
      </div>
      <p className="入口说">{说明}</p>
      {包 && (
        <div className="回包">
          <div>HTTP {状态 ?? "—"} · 错码：{包.错码 || "（无）"}</div>
          {包.证号 && <div>克斥证：{包.证号}</div>}
          {包.败证号 && <div>败证：{包.败证号} ｜ 胜证：{包.胜证号}</div>}
          {包.克隆号 && <div>克隆号：{包.克隆号} ｜ 卷号：{包.卷号}</div>}
          {包.文案 && <div className={包.ok ? "文案绿" : "文案红"}>{包.文案}</div>}
        </div>
      )}
    </div>
  );
}

export default function 克隆互斥() {
  const [快照, set快照] = useState([]);
  const [选中, set选中] = useState("");
  const [核, set核] = useState(null);
  const [拍, set拍] = useState(null);
  const [账, set账] = useState([]);
  const [过滤号, set过滤号] = useState("");
  const [应用过滤, set应用过滤] = useState("");
  const [结果, set结果] = useState({ 甲: null, 乙: null });
  const [状态码, set状态码] = useState({});
  const [扫尾报, set扫尾报] = useState(null);
  const [错, set错] = useState("");
  const [忙, set忙] = useState(false);

  const 刷新 = async (号 = 选中, 账号 = 应用过滤) => {
    const q = (k) => (k ? `?快照号=${encodeURIComponent(k)}` : "");
    const [核d, 拍d, 账d, 簿] = await Promise.all([
      get("/克隆互斥核证" + q(号)),
      get("/克隆互斥对拍" + q(号)),
      get("/克隆互斥账" + q(账号)),
      get("/快照簿"),
    ]);
    set核(核d);
    set拍(拍d);
    set账(账d);
    set快照(簿);
    set选中((旧) => 旧 || (簿[0] && 簿[0].快照号) || "");
  };

  useEffect(() => {
    刷新().catch((e) => set错(String(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const 跑 = async (fn) => {
    set忙(true);
    set错("");
    try {
      await fn();
    } catch (e) {
      set错(String(e && e.message ? e.message : e));
    } finally {
      set忙(false);
    }
  };

  const 清台 = () =>
    跑(async () => {
      await post("/演示清台", {});
      set结果({ 甲: null, 乙: null });
      set状态码({});
      set扫尾报(null);
      set选中("");
      await 刷新("", "");
      set应用过滤("");
      set过滤号("");
    });

  const 打快照 = () =>
    跑(async () => {
      const d = await post("/演示快照", { 卷号: "卷甲" });
      await 刷新(d.快照号);
      set选中(d.快照号);
    });

  const 载入 = (名) =>
    跑(async () => {
      const d = await post("/克隆互斥载入", { 夹具名: 名 });
      set扫尾报(null);
      await 刷新("", "");
      const 簿 = await get("/快照簿");
      if (簿[0]) set选中(簿[0].快照号);
      set错(d && d.场景 ? `已载入夹具：${d.夹具} —— ${d.场景}` : "夹具已载入");
    });

  const 扫尾 = () =>
    跑(async () => {
      const d = await post("/克隆互斥扫尾", {});
      set扫尾报(d);
      await 刷新();
    });

  const 单路 = async (入口) => {
    if (!选中) {
      set错("请先清台/打快照或选择快照");
      return;
    }
    set忙(true);
    set错("");
    try {
      const { status, body } = await 打一路(入口, 选中);
      set结果((r) => ({ ...r, [入口]: body }));
      set状态码((s) => ({ ...s, [入口]: status }));
      await 刷新();
    } catch (e) {
      set错(String(e));
    } finally {
      set忙(false);
    }
  };

  const 对撞 = async () => {
    if (!选中) {
      set错("请先清台/打快照或选择快照");
      return;
    }
    set忙(true);
    set错("");
    try {
      const [甲r, 乙r] = await Promise.all([打一路("甲", 选中), 打一路("乙", 选中)]);
      set结果({ 甲: 甲r.body, 乙: 乙r.body });
      set状态码({ 甲: 甲r.status, 乙: 乙r.status });
      await 刷新();
    } catch (e) {
      set错(String(e));
    } finally {
      set忙(false);
    }
  };

  const 下载号 = 应用过滤 || 选中 || "";
  const 下载href = `/api/克隆互斥样张?快照号=${encodeURIComponent(下载号)}&格式=csv`;

  return (
    <div className="卡">
      <h2>克隆互斥闸</h2>
      <p>
        同一快照同一时刻只许一笔克隆成功。证据形态只走
        <b> 专账流水（克隆互斥账，证号前缀「克斥」）</b>
        一条路；甲乙入口拆开、分色并发对撞，败方回固定文案「{落败文案}」。
      </p>
      <div className="钮行">
        <button className="主" disabled={忙} onClick={清台}>演示清台</button>
        <button disabled={忙} onClick={打快照}>打快照（卷甲）</button>
        <button disabled={忙} onClick={() => 载入("clone_mutex_one")}>载入 one 夹具</button>
        <button disabled={忙} onClick={() => 载入("clone_mutex_torn")}>载入 torn 半截夹具</button>
        <button disabled={忙} onClick={扫尾}>拉起扫尾清半截</button>
        <button disabled={忙} onClick={() => 刷新().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      {错 && <p className="错">{错}</p>}

      <div className="现场选">
        <label>现场快照：</label>
        <select value={选中} onChange={(e) => set选中(e.target.value)}>
          {快照.length === 0 && <option value="">（无快照，请先清台/打快照）</option>}
          {快照.map((s) => (
            <option key={s.快照号} value={s.快照号}>
              {s.快照号} ｜ {s.源卷} ｜ {s.态} ｜ 引用数 {s.引用数}
            </option>
          ))}
        </select>
        <span className="闸徽">克斥 · 专账流水 · 一胜余败</span>
      </div>

      <div className="对撞格">
        <结果卡
          代号="甲"
          色="甲卡"
          包={结果.甲}
          状态={状态码.甲}
          说明="甲克隆入口（蓝色分色，独立端点 /甲入口克隆）"
        />
        <结果卡
          代号="乙"
          色="乙卡"
          包={结果.乙}
          状态={状态码.乙}
          说明="乙克隆入口（锈橙分色，独立端点 /乙入口克隆）"
        />
      </div>
      <div className="钮行">
        <button className="甲钮" disabled={忙 || !选中} onClick={() => 单路("甲")}>
          甲入口 · 克隆
        </button>
        <button className="乙钮" disabled={忙 || !选中} onClick={() => 单路("乙")}>
          乙入口 · 克隆
        </button>
        <button className="对撞钮" disabled={忙 || !选中} onClick={对撞}>
          {忙 ? "对撞中…" : "甲乙同时对撞（两路并发）"}
        </button>
      </div>
      <p className="提示">
        演示链：清台 → 打快照 → 点「甲乙同时对撞」应见一绿一红；再点一次（揭证后再撞）两笔皆红、克隆册不增。
        真双线程裁判以 <code>scripts/甲乙对克隆对撞.py</code> 的 Barrier 双线程为准，连点两次不算双线程。
      </p>

      {核 && (
        <>
          <h2 style={{ marginTop: 20 }}>克隆互斥核证</h2>
          <div className="格">
            <div className="项">快照号<b className="小字">{核.快照号}</b></div>
            <div className="项">克隆数（同源）<b>{核.克隆数}</b></div>
            <div className="项">总览克隆数<b>{核.总览克隆数}</b></div>
            <div className="项">互斥有无<b>{核.互斥有无}</b></div>
            <div className="项">互斥账行数<b>{核.互斥账行数}</b></div>
            <div className="项">核对位<b className={核.核对位 === "通过" ? "字绿" : "字红"}>{核.核对位}</b></div>
          </div>
          <div className="核对点盒">
            {核.核对点.map((p) => (
              <div key={p.点} className={`核对点行 ${p.过 ? "过" : "不过"}`}>
                <span>{p.过 ? "✓" : "✗"}</span>
                <span>{p.点}</span>
              </div>
            ))}
          </div>
          {核.双绿问题?.length > 0 && (
            <p className="错">双绿异常：{JSON.stringify(核.双绿问题, null, 2)}</p>
          )}
        </>
      )}

      {拍 && (
        <>
          <h2 style={{ marginTop: 20 }}>克隆互斥对拍（引用数 ↔ 克隆册行数）</h2>
          <p>克隆册是唯一计数源；快照簿引用数由克隆册行数回算，页面仪表不做本地加减。</p>
          <div className="格">
            <div className="项">引用和<b>{拍.引用和}</b></div>
            <div className="项">克隆册总数<b>{拍.克隆册总数}</b></div>
            <div className="项">克斥成证总数<b>{拍.克斥成证总数}</b></div>
            <div className="项">对拍结论<b className={拍.全一致 ? "字绿" : "字红"}>{拍.全一致 ? "一致" : "不一致"}</b></div>
          </div>
          <Table rows={拍.行} />
        </>
      )}

      {扫尾报 && (
        <>
          <h2 style={{ marginTop: 20 }}>拉起扫尾报告</h2>
          <div className="扫尾报">
{`半写僵死占票作废：${扫尾报.半写僵死占票作废}（${(扫尾报.作废证号 || []).join(", ") || "无"}）
无克斥成证裸克隆册清除：${扫尾报.无克斥成证裸克隆册清除}
残留克隆卷清除：${扫尾报.残留克隆卷清除}
回打水位：${(扫尾报.回打水位 || []).map((x) => `${x.快照号}=${x.引用数}`).join("；")}
扫尾后核证：${扫尾报.核证?.核对位}`}
          </div>
        </>
      )}

      <h2 style={{ marginTop: 20 }}>克隆互斥流水（克斥行样张）</h2>
      <div className="过滤行">
        <input
          type="text"
          placeholder="按快照号过滤，如 快-clonemutex-one-0001"
          value={过滤号}
          onChange={(e) => set过滤号(e.target.value)}
          style={{ minWidth: 320 }}
        />
        <button onClick={() => 跑(async () => { set应用过滤(过滤号.trim()); await 刷新(选中, 过滤号.trim()); })}>
          按快照号过滤
        </button>
        <button onClick={() => 跑(async () => { set过滤号(""); set应用过滤(""); await 刷新(选中, ""); })}>
          全部
        </button>
        <a className="下载钮" href={下载href} download>下载互斥行样张 CSV（按快照号）</a>
      </div>
      <Table rows={账} />
    </div>
  );
}
