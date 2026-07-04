/* 时空区块链存证与信用管理基础设施平台 —— 前端逻辑 */
"use strict";

const $ = (q) => document.querySelector(q);
const state = { charts: {}, cache: {}, autoDone: {} };

const RATING_COLORS = {
  AAA: "#2fd68f", AA: "#35d08e", A: "#3fa9ff", BBB: "#ffd166",
  BB: "#ffb02e", B: "#ff8a4c", CCC: "#ff5b6a",
};
const LEVEL_COLORS = { "红色": "#ff5b6a", "橙色": "#ffb02e", "黄色": "#ffd166" };
const DIM_ORDER = ["performance", "quality", "schedule", "finance", "compliance", "collaboration"];
const DIM_NAMES = { performance: "履约表现", quality: "质量安全", schedule: "进度效率",
  finance: "资金资信", compliance: "合规资质", collaboration: "协作信誉" };

const fmtHash = (h, n = 12) => (h ? `<span class="mono hash">${h.slice(0, n)}…</span>` : "");
const fmtTime = (iso) => (iso || "").replace("T", " ").slice(0, 16);
const gradePill = (g) => `<span class="pill" style="color:${RATING_COLORS[g]};border-color:${RATING_COLORS[g]}66;background:${RATING_COLORS[g]}1a">${g}</span>`;
const deltaTxt = (d) => d > 0 ? `<span class="up">▲ ${d.toFixed(1)}</span>`
  : d < 0 ? `<span class="down">▼ ${Math.abs(d).toFixed(1)}</span>` : `<span style="color:var(--dim)">—</span>`;

async function api(path, body) {
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) } : undefined;
  const res = await fetch(path, opts);
  return res.json();
}
function chart(id) {
  if (!state.charts[id]) state.charts[id] = echarts.init(document.getElementById(id));
  return state.charts[id];
}
const AXIS = { axisLine: { lineStyle: { color: "#2a3f70" } },
  axisLabel: { color: "#7e91b8", fontSize: 10.5 },
  splitLine: { lineStyle: { color: "rgba(27,45,85,.5)" } } };

function sparkSVG(arr, w = 92, h = 24) {
  if (!arr || arr.length < 2) return "";
  const min = Math.min(...arr), max = Math.max(...arr), span = (max - min) || 1;
  const pts = arr.map((v, i) =>
    `${(i / (arr.length - 1) * (w - 4) + 2).toFixed(1)},${(h - 3 - (v - min) / span * (h - 6)).toFixed(1)}`).join(" ");
  const color = arr[arr.length - 1] >= arr[0] ? "#35d08e" : "#ff5b6a";
  return `<svg width="${w}" height="${h}"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.6"/></svg>`;
}
function kpiCard(label, value, unit, sub, color) {
  return `<div class="kpi" style="--kpi-color:${color || "var(--cyan)"}">
    <div class="k-label">${label}</div>
    <div class="k-value">${value}<span class="unit">${unit || ""}</span></div>
    <div class="k-sub">${sub || "&nbsp;"}</div></div>`;
}

/* ═════════ 总览驾驶舱 ═════════ */
async function loadOverview() {
  const d = state.cache.overview || (state.cache.overview = await api("/api/overview"));
  $("#clock").textContent = `链上数据截至 ${d.now}`;
  const badge = $("#chain-badge");
  badge.textContent = d.kpis.chain_ok ? "● 链完整性 校验通过" : "● 链完整性 异常";
  badge.className = d.kpis.chain_ok ? "badge" : "badge err";

  $("#ov-kpis").innerHTML = [
    kpiCard("区块高度", d.kpis.height, "", "创世于 2025-03-03"),
    kpiCard("链上存证", d.kpis.evidences, "条", "含每周信用快照锚定"),
    kpiCard("信用主体", d.kpis.subjects, "家", "工程供应链参与方", "#8f7dff"),
    kpiCard("网络节点", d.kpis.nodes, "个", "单纯形分形拓扑", "#8f7dff"),
    kpiCard("DID 身份", d.kpis.identities, "个", "Ed25519 公钥体系", "#3fa9ff"),
    kpiCard("全网均分", d.kpis.avg_score, "分", "动态信用综合分", "#35d08e"),
    kpiCard("活跃预警", d.kpis.active_alerts, "条", "待处置 + 处置中", "#ffb02e"),
    kpiCard("平均出块", d.kpis.avg_interval_h, "h", "按日聚合封块", "#3fa9ff"),
  ].join("");

  renderTopology(d.topology);

  chart("chart-rating").setOption({
    animation: false, color: Object.values(RATING_COLORS),
    series: [{ type: "pie", radius: ["52%", "78%"], center: ["50%", "52%"],
      label: { color: "#c9d7f2", fontSize: 11, formatter: "{b} {c}家" },
      labelLine: { lineStyle: { color: "#44598c" } },
      itemStyle: { borderColor: "#0c1730", borderWidth: 2 },
      data: d.rating_dist.map(r => ({ ...r, itemStyle: { color: RATING_COLORS[r.name] } })) }],
  });

  chart("chart-gauge").setOption({
    animation: false,
    series: [{ type: "gauge", min: 0, max: 100, startAngle: 205, endAngle: -25,
      center: ["50%", "62%"], radius: "95%",
      axisLine: { lineStyle: { width: 12, color: [[0.45, "#ff5b6a"], [0.65, "#ffb02e"], [1, "#35d08e"]] } },
      pointer: { width: 4, itemStyle: { color: "#d9e5fa" } },
      axisTick: { show: false }, splitLine: { length: 8, lineStyle: { color: "#0c1730" } },
      axisLabel: { color: "#55688f", fontSize: 9, distance: 16 },
      detail: { fontSize: 26, color: "#d9e5fa", offsetCenter: [0, "38%"], formatter: "{value}" },
      data: [{ value: d.kpis.avg_score }] }],
  });

  $("#ov-top").innerHTML = `<thead><tr><th>#</th><th>主体</th><th>综合分</th><th>等级</th><th>趋势</th></tr></thead><tbody>` +
    d.top_subjects.map(s => `<tr><td>${s.rank}</td><td>${s.name}</td>
      <td><b>${s.score}</b></td><td>${gradePill(s.rating)}</td><td>${sparkSVG(s.spark, 72, 20)}</td></tr>`).join("") + "</tbody>";

  chart("chart-activity").setOption({
    animation: false, grid: { left: 34, right: 30, top: 26, bottom: 22 },
    legend: { data: ["存证量", "出块数"], textStyle: { color: "#7e91b8", fontSize: 11 }, top: 0, right: 4 },
    xAxis: { type: "category", data: d.activity.days, ...AXIS,
      axisLabel: { ...AXIS.axisLabel, interval: 4 } },
    yAxis: [{ type: "value", ...AXIS }, { type: "value", show: false }],
    series: [
      { name: "存证量", type: "bar", data: d.activity.evidences, barWidth: 7,
        itemStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [{ offset: 0, color: "#3fd0ff" }, { offset: 1, color: "#1f5fbf" }] }, borderRadius: 2 } },
      { name: "出块数", type: "line", yAxisIndex: 1, data: d.activity.blocks, smooth: true,
        symbol: "none", lineStyle: { color: "#ffb02e", width: 1.6 } },
    ],
  });

  $("#ov-alert-hint").textContent = `${d.kpis.active_alerts} 条`;
  $("#ov-alerts").innerHTML = d.alerts.map(a => `
    <div class="alert-card" style="--lv:${LEVEL_COLORS[a.level]}">
      <div class="a-head"><span class="lv">${a.level}</span><b>${a.subject_name}</b>
        <span class="chip ${a.status === "处置中" ? "doing" : ""}">${a.status}</span>
        <span class="time">${a.triggered_at}</span></div>
      <div class="a-detail">［${a.rule_name}］${a.detail}</div>
    </div>`).join("");

  $("#ov-blocks").innerHTML = `<thead><tr><th>高度</th><th>时间</th><th>空间域</th><th>存证</th><th>区块哈希</th></tr></thead><tbody>` +
    d.latest_blocks.map(b => `<tr><td>#${b.height}</td><td>${fmtTime(b.timestamp)}</td>
      <td>${b.spatial_domain.region}<span style="color:var(--faint)"> ${b.spatial_domain.simplex_addr}</span></td>
      <td>${b.tx_count}</td><td>${fmtHash(b.hash)}</td></tr>`).join("") + "</tbody>";
}

function renderTopology(topo) {
  const KIND_STYLE = {
    core: { size: 46, color: "#3fd0ff", symbol: "diamond" },
    relay: { size: 20, color: "#5d7099", symbol: "rect" },
  };
  const nodes = topo.nodes.map(n => {
    const st = KIND_STYLE[n.kind];
    const color = st ? st.color : RATING_COLORS[n.rating];
    return {
      name: n.name, x: n.x, y: n.y, symbol: st ? st.symbol : "circle",
      symbolSize: st ? st.size : 30,
      itemStyle: { color, borderColor: "#dff1ff55", borderWidth: 1.2,
        shadowColor: color, shadowBlur: 12 },
      label: { show: true, position: n.kind === "core" ? "bottom" : "bottom",
        color: "#c9d7f2", fontSize: 10.5, distance: 4,
        formatter: n.kind === "subject" ? `${n.name}\n{a|${n.simplex_addr} · ${n.rating}}` : n.name,
        rich: { a: { color: "#55688f", fontSize: 9 } } },
    };
  });
  chart("chart-topo").setOption({
    animation: false,
    series: [{ type: "graph", layout: "none", data: nodes,
      links: topo.links.map(l => ({ ...l,
        lineStyle: { color: "rgba(88,150,255,.30)", width: 1.3 } })),
      top: 12, bottom: 34, left: 40, right: 40 }],
  });
}

/* ═════════ 时空区块链 ═════════ */
async function loadChain() {
  const d = state.cache.chain || (state.cache.chain = await api("/api/chain?limit=100"));
  const verify = state.cache.verify || (state.cache.verify = await api("/api/chain/verify"));
  $("#chain-kpis").innerHTML = [
    kpiCard("当前链高", d.meta.height, "", "创世块 #0 起"),
    kpiCard("累计存证", d.meta.evidences, "条", "Merkle 树聚合"),
    kpiCard("平均出块间隔", d.meta.avg_interval_h, "小时", "按日聚合封块", "#3fa9ff"),
    kpiCard("最新区块哈希", `<span class="mono" style="font-size:15px">${d.meta.latest_hash.slice(0, 18)}…</span>`, "", "SHA-256", "#8f7dff"),
    `<div class="kpi" style="--kpi-color:#35d08e"><div class="k-label">全链完整性校验</div>
      <div class="k-value" style="font-size:19px;color:var(--green)">${verify.ok ? "✓ 校验通过" : "✗ 异常"}</div>
      <div class="k-sub">${verify.blocks_checked} 区块 / ${verify.evidences_checked} 存证逐一复核</div></div>`,
  ].join("");

  $("#chain-table").innerHTML = `<thead><tr><th>高度</th><th>封块时间</th><th>空间域</th><th>单纯形地址</th><th>存证</th><th>Merkle 根</th><th>区块哈希</th></tr></thead><tbody>` +
    d.blocks.map(b => `<tr data-h="${b.height}"><td><b>#${b.height}</b></td><td>${fmtTime(b.timestamp)}</td>
      <td>${b.spatial_domain.region}</td><td><span class="mono" style="color:#8f7dff">${b.spatial_domain.simplex_addr}</span></td>
      <td>${b.tx_count}</td><td>${fmtHash(b.merkle_root, 10)}</td><td>${fmtHash(b.hash, 10)}</td></tr>`).join("") + "</tbody>";

  $("#chain-table").querySelectorAll("tbody tr").forEach(tr =>
    tr.addEventListener("click", () => selectBlock(+tr.dataset.h)));

  if (!state.autoDone.chain) {
    state.autoDone.chain = true;
    const rich = d.blocks.find(b => b.tx_count >= 4) || d.blocks[0];
    selectBlock(rich.height);
  }
}

async function selectBlock(height) {
  $("#chain-table").querySelectorAll("tbody tr").forEach(tr =>
    tr.classList.toggle("sel", +tr.dataset.h === height));
  const b = await api(`/api/block/${height}`);
  const kv = (k, v) => `<div style="display:flex;gap:8px;padding:4px 0;border-bottom:1px dashed rgba(27,45,85,.6)">
    <span style="width:92px;flex:none;color:var(--dim);font-size:11.5px">${k}</span>
    <span class="mono" style="font-size:11.5px;word-break:break-all">${v}</span></div>`;
  $("#block-detail").innerHTML =
    `<div style="font-size:15px;font-weight:600;margin-bottom:6px">区块 #${b.height}
       <span class="pill" style="color:var(--cyan);border-color:rgba(63,208,255,.4);margin-left:6px">${b.spatial_domain.region} · ${b.spatial_domain.simplex_addr}</span></div>` +
    kv("封块时间", fmtTime(b.timestamp)) +
    kv("区块哈希", b.hash) +
    kv("前块哈希", b.prev_hash) +
    kv("Merkle 根", b.merkle_root) +
    kv("封块节点", b.sealer) +
    `<div style="margin:10px 0 4px;color:var(--dim);font-size:12px">区块内存证（${b.tx_count} 条）</div>
     <div class="scroll-y" style="max-height:300px"><table class="tbl">` +
    b.evidences.map(e => `<tr><td class="mono" style="color:#6fa8dc">${e.evidence_id}</td>
      <td>${e.type_name}</td><td>${e.subject_name}</td>
      <td class="ellip" style="max-width:150px;color:var(--dim)">${e.content}</td></tr>`).join("") +
    "</table></div>";
}

/* ═════════ 身份与鉴权 ═════════ */
async function loadIdentity() {
  const d = state.cache.ids || (state.cache.ids = await api("/api/identities"));
  $("#did-table").innerHTML = `<thead><tr><th>名称</th><th>角色</th><th>区域</th><th>DID 标识</th><th>公钥（Ed25519）</th><th>注册时间</th><th>状态</th></tr></thead><tbody>` +
    d.records.map(r => `<tr><td><b>${r.name}</b></td><td>${r.role}</td><td>${r.region}</td>
      <td>${fmtHash(r.did.replace("did:stbc:", "did:stbc:"), 22)}</td>
      <td>${fmtHash(r.public_key, 14)}</td><td>${fmtTime(r.created_at)}</td>
      <td><span class="pill" style="color:var(--green);border-color:rgba(53,208,142,.45)">${r.status}</span></td></tr>`).join("") + "</tbody>";

  const credit = state.cache.credit || (state.cache.credit = await api("/api/credit"));
  $("#auth-subject").innerHTML = credit.subjects
    .slice().sort((a, b) => a.id < b.id ? -1 : 1)
    .map(s => `<option value="${s.id}">${s.id} · ${s.name}（${s.role}）</option>`).join("");
  $("#auth-run").onclick = runAuth;
  if (!state.autoDone.auth) { state.autoDone.auth = true; runAuth(); }
}

async function runAuth() {
  const sid = $("#auth-subject").value || "S01";
  const r = await api("/api/auth/demo", { subject_id: sid });
  $("#auth-steps").innerHTML = r.steps.map(s => `
    <div class="step-item" data-step="${s.step}">
      <div class="s-head"><span class="actor">${s.actor}</span><span class="dir">${s.direction}</span>
        <span style="float:right;color:${s.ok ? "var(--green)" : "var(--red)"}">${s.ok ? "✓" : "✗"}</span></div>
      <div class="s-head" style="color:#c9d7f2">${s.action}</div>
      <div class="s-pay mono">${s.payload}</div>
    </div>`).join("") +
    `<div class="result-banner ${r.ok ? "" : "err"}">
       ${r.ok ? "✓ 双向鉴权通过" : "✗ 鉴权失败"} —— 主体 ${r.subject.name}（${r.subject.did.slice(0, 26)}…）与平台核心节点建立可信会话，
       会话密钥指纹 <span class="mono">${r.session_key_fp}</span>，可信数据流动通道已开启。</div>`;
}

/* ═════════ 可信存证 ═════════ */
async function loadEvidence() {
  const d = state.cache.ev || (state.cache.ev = await api("/api/evidence?limit=90"));
  $("#ev-total").textContent = `累计 ${d.total} 条`;
  $("#ev-table").innerHTML = `<thead><tr><th>存证编号</th><th>类型</th><th>主体</th><th>内容</th><th>发生时间</th><th>区块</th><th>内容哈希</th></tr></thead><tbody>` +
    d.rows.map(e => `<tr><td class="mono" style="color:#6fa8dc">${e.evidence_id}</td>
      <td>${e.type_name}</td><td>${e.subject_name}</td>
      <td class="ellip" style="color:var(--dim)">${e.content}</td>
      <td>${fmtTime(e.occurred_at)}</td><td>#${e.block_height}</td><td>${fmtHash(e.content_hash, 10)}</td></tr>`).join("") + "</tbody>";

  const credit = state.cache.credit || (state.cache.credit = await api("/api/credit"));
  $("#sub-subject").innerHTML = credit.subjects
    .slice().sort((a, b) => a.id < b.id ? -1 : 1)
    .map(s => `<option value="${s.id}">${s.id} · ${s.name}</option>`).join("");
  $("#sub-type").innerHTML = d.types.map(t => `<option value="${t.key}">${t.name}</option>`).join("");

  $("#sub-run").onclick = async () => {
    const r = await api("/api/evidence/submit", {
      subject_id: $("#sub-subject").value, type: $("#sub-type").value,
      content: $("#sub-content").value });
    $("#sub-result").innerHTML = r.ok
      ? `<div class="result-banner">✓ 存证 <span class="mono">${r.evidence.evidence_id}</span> 已签名上链，
          封入区块 <b>#${r.block.height}</b>，Merkle 根 <span class="mono">${r.block.merkle_root.slice(0, 18)}…</span></div>`
      : `<div class="result-banner err">✗ ${r.error}</div>`;
    delete state.cache.ev; delete state.cache.chain; delete state.cache.verify;
  };

  $("#vf-run").onclick = () => verifyEvidence($("#vf-id").value);
  if (!state.autoDone.ev) {
    state.autoDone.ev = true;
    const target = d.rows.find(e => e.type === "contract_breach") ||
      d.rows.find(e => e.type === "delivery_ontime") || d.rows[5];
    $("#vf-id").value = target.evidence_id;
    verifyEvidence(target.evidence_id);
  }
}

async function verifyEvidence(id) {
  const r = await api("/api/evidence/verify", { evidence_id: id });
  if (!r.ok && r.reason) {
    $("#vf-result").innerHTML = `<div class="result-banner err">✗ ${r.reason}</div>`;
    return;
  }
  $("#vf-result").innerHTML =
    `<ul class="check-list">` + r.checks.map(c => `
      <li><span class="ok-mark ${c.ok ? "" : "bad"}">${c.ok ? "✓" : "✗"}</span>
        <span><b>${c.item}</b><br><span style="color:var(--dim);font-size:11px" class="mono">${c.detail}</span></span></li>`).join("") +
    `</ul>
    <div class="result-banner ${r.ok ? "" : "err"}" style="margin-top:8px">
      ${r.ok ? "✓ 验真通过" : "✗ 验真失败"} —— ${r.evidence.subject_name}「${r.evidence.content}」
      于 ${fmtTime(r.evidence.occurred_at)} 存证，封入区块 #${r.block.height}（${r.block.spatial_domain.region}），
      Merkle 路径深度 ${r.merkle_proof.length}，不可篡改性成立。</div>`;
}

/* ═════════ 动态信用评级 ═════════ */
async function loadCredit() {
  const d = state.cache.credit || (state.cache.credit = await api("/api/credit"));
  $("#credit-table").innerHTML = `<thead><tr><th>排名</th><th>信用主体</th><th>角色</th><th>综合分</th><th>等级</th><th>30日变化</th><th>90日趋势</th></tr></thead><tbody>` +
    d.subjects.map(s => `<tr data-sid="${s.id}">
      <td>${s.rank}</td><td><b>${s.name}</b><br><span style="color:var(--faint);font-size:10.5px" class="mono">${s.did.slice(0, 24)}…</span></td>
      <td>${s.role}</td>
      <td><span style="font-size:17px;font-weight:700;color:${RATING_COLORS[s.rating]}">${s.score}</span></td>
      <td>${gradePill(s.rating)}</td><td>${deltaTxt(s.delta_30d)}</td>
      <td>${sparkSVG(s.spark)}</td></tr>`).join("") + "</tbody>";

  $("#credit-table").querySelectorAll("tbody tr").forEach(tr =>
    tr.addEventListener("click", () => selectSubject(tr.dataset.sid)));

  if (!state.autoDone.credit) { state.autoDone.credit = true; selectSubject("S04"); }
}

async function selectSubject(sid) {
  $("#credit-table").querySelectorAll("tbody tr").forEach(tr =>
    tr.classList.toggle("sel", tr.dataset.sid === sid));
  const d = await api(`/api/credit/${sid}`);
  const rc = RATING_COLORS[d.rating];
  $("#credit-detail").innerHTML = `
    <div class="credit-head">
      <div class="big-score" style="color:${rc}">${d.score}</div>
      <div class="grade-badge" style="color:${rc};border-color:${rc}">${d.rating}</div>
      <div class="who"><div class="nm">${d.subject.name}</div>
        <div class="rl">${d.subject.role} · ${d.subject.region}</div>
        <div class="rl mono" style="font-size:10px">${d.subject.did}</div></div>
      <div style="margin-left:auto;text-align:right">
        <div class="kv">30 日变化 ${deltaTxt(d.delta_30d)}</div>
        <div class="kv" style="margin-top:2px">评级快照每周锚定上链</div>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px">
      <div id="chart-radar" style="height:212px"></div>
      <div id="chart-trend" style="height:212px"></div>
    </div>
    <div style="color:var(--dim);font-size:12px;margin:6px 0 4px">近期行为存证</div>
    <div class="scroll-y" style="max-height:236px"><table class="tbl">` +
    d.events.map(e => `<tr>
      <td style="width:14px" class="${e.polarity > 0 ? "ev-dot-pos" : e.polarity < 0 ? "ev-dot-neg" : "ev-dot-neu"}">●</td>
      <td>${e.type_name}</td><td class="ellip" style="max-width:210px;color:var(--dim)">${e.content}</td>
      <td style="color:var(--faint)">${fmtTime(e.occurred_at)}</td></tr>`).join("") +
    "</table></div>";

  delete state.charts["chart-radar"]; delete state.charts["chart-trend"];
  chart("chart-radar").setOption({
    animation: false,
    radar: {
      indicator: DIM_ORDER.map(k => ({ name: DIM_NAMES[k], max: 100 })),
      radius: "62%", center: ["50%", "54%"],
      axisName: { color: "#7e91b8", fontSize: 10.5 },
      splitArea: { areaStyle: { color: ["rgba(27,45,85,.18)", "rgba(27,45,85,.34)"] } },
      splitLine: { lineStyle: { color: "#22376a" } }, axisLine: { lineStyle: { color: "#22376a" } },
    },
    series: [{ type: "radar", symbolSize: 3,
      data: [{ value: DIM_ORDER.map(k => d.dims[k]), name: "维度得分",
        lineStyle: { color: rc, width: 2 }, itemStyle: { color: rc },
        areaStyle: { color: rc + "33" } }] }],
  });
  chart("chart-trend").setOption({
    animation: false, grid: { left: 34, right: 12, top: 22, bottom: 22 },
    xAxis: { type: "category", data: d.series.map(p => p.date), ...AXIS,
      axisLabel: { ...AXIS.axisLabel, interval: 6 } },
    yAxis: { type: "value", min: 0, max: 100, ...AXIS },
    series: [{ type: "line", data: d.series.map(p => p.score), symbol: "none",
      lineStyle: { color: rc, width: 2 },
      areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{ offset: 0, color: rc + "55" }, { offset: 1, color: rc + "05" }] } },
      markLine: { silent: true, symbol: "none",
        label: { color: "#ff5b6a", fontSize: 9, formatter: "红线 55" },
        lineStyle: { color: "#ff5b6a", type: "dashed", width: 1 },
        data: [{ yAxis: 55 }] } }],
  });
}

/* ═════════ 风险预警 ═════════ */
async function loadRisk() {
  const d = state.cache.risk || (state.cache.risk = await api("/api/risk"));
  $("#risk-kpis").innerHTML = [
    kpiCard("预警总数", d.stats.total, "条", "执行期累计", "#8f7dff"),
    kpiCard("红色预警", d.stats.by_level["红色"], "条", "重大风险", "#ff5b6a"),
    kpiCard("橙色预警", d.stats.by_level["橙色"], "条", "趋势恶化 / 行为聚集", "#ffb02e"),
    kpiCard("黄色预警", d.stats.by_level["黄色"], "条", "维度短板", "#ffd166"),
    kpiCard("处置闭环率", d.stats.closure_rate, "%", `处置中 ${d.stats.handling} 条`, "#35d08e"),
  ].join("");

  $("#risk-alerts").innerHTML = d.alerts.map(a => `
    <div class="alert-card" style="--lv:${LEVEL_COLORS[a.level]}">
      <div class="a-head"><span class="lv">■ ${a.level}</span>
        <b>${a.subject_name}</b><span style="color:var(--faint)">${a.alert_id}</span>
        ${gradePill(a.rating)}
        <span class="chip ${a.status === "处置中" ? "doing" : a.status === "已闭环" ? "done" : ""}">${a.status}</span>
        <span class="time">${a.triggered_at}</span></div>
      <div class="a-detail">［${a.rule_id} ${a.rule_name}］${a.detail}（当前综合分 ${a.score}）</div>
      <div class="a-sugg"><b>处置建议</b>　${a.suggestion}</div>
    </div>`).join("");

  chart("chart-risk-pie").setOption({
    animation: false,
    series: [{ type: "pie", radius: ["48%", "74%"], center: ["50%", "52%"],
      label: { color: "#c9d7f2", fontSize: 11, formatter: "{b} {c}条" },
      labelLine: { lineStyle: { color: "#44598c" } },
      itemStyle: { borderColor: "#0c1730", borderWidth: 2 },
      data: Object.entries(d.stats.by_level).map(([k, v]) =>
        ({ name: k, value: v, itemStyle: { color: LEVEL_COLORS[k] } })) }],
  });

  $("#risk-rules").innerHTML = `<thead><tr><th>规则</th><th>名称</th><th>等级</th><th>触发条件</th></tr></thead><tbody>` +
    d.rules.map(r => `<tr><td class="mono">${r.id}</td><td>${r.name}</td>
      <td><span class="pill" style="color:${LEVEL_COLORS[r.level]};border-color:${LEVEL_COLORS[r.level]}66">${r.level}</span></td>
      <td style="color:var(--dim);white-space:normal">${r.desc}</td></tr>`).join("") + "</tbody>";
}

/* ═════════ 路由 ═════════ */
const LOADERS = { overview: loadOverview, chain: loadChain, identity: loadIdentity,
  evidence: loadEvidence, credit: loadCredit, risk: loadRisk };

async function route() {
  const view = (location.hash.replace(/^#\//, "") || "overview").split("?")[0];
  const name = LOADERS[view] ? view : "overview";
  document.querySelectorAll(".view").forEach(el => el.classList.remove("active"));
  $(`#view-${name}`).classList.add("active");
  document.querySelectorAll("#sidenav a").forEach(a =>
    a.classList.toggle("active", a.dataset.view === name));
  if (!state.cache.overview) {
    const d = await api("/api/overview");
    state.cache.overview = d;
    $("#clock").textContent = `链上数据截至 ${d.now}`;
    const badge = $("#chain-badge");
    badge.textContent = d.kpis.chain_ok ? "● 链完整性 校验通过" : "● 链完整性 异常";
    badge.className = d.kpis.chain_ok ? "badge" : "badge err";
  }
  await LOADERS[name]();
  setTimeout(() => Object.values(state.charts).forEach(c => c.resize()), 40);
  document.body.dataset.ready = name;
}

window.addEventListener("hashchange", route);
route();
