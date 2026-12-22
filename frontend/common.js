// 五个页面共用的工具函数（无任何第三方依赖）
const PAGES = [
  ["dashboard", "股票首页"], ["stock", "股票详情"], ["screener", "智能选股"],
  ["analysis", "AI分析"], ["reports", "投资报告"],
];

function renderShell(active) {
  const nav = PAGES.map(([p, t]) => `<a href="/${p}/" class="${p === active ? "active" : ""}">${t}</a>`).join("");
  document.body.insertAdjacentHTML("afterbegin",
    `<header><h1>AI 股票分析系统 · A股（学习用）</h1></header><nav>${nav}</nav>`);
  document.body.insertAdjacentHTML("beforeend",
    `<footer>免责声明：数据来自东方财富等公开接口，可能有延迟或错误；价格为最近交易日的日线，不是实时行情。` +
    `本系统仅供学习，不构成投资建议。打分是规则检查，预测只是基线，预测能力有限。</footer>`);
}

async function api(path, options) {
  let resp;
  try {
    resp = await fetch(path, options);
  } catch (e) {
    throw new Error("无法连接后端服务，请确认服务已启动");
  }
  let body = null;
  try { body = await resp.json(); } catch (e) { /* 非 JSON */ }
  if (!resp.ok) {
    let msg = body && body.detail;
    if (Array.isArray(msg)) msg = msg.map(m => m.msg).join("；");
    throw new Error(msg || `请求失败（HTTP ${resp.status}）`);
  }
  return body;
}

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isNum = (v) => v !== null && v !== undefined && !Number.isNaN(Number(v));
const fmt = (v, d = 2) => isNum(v) ? Number(v).toLocaleString("zh-CN", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—";
const pct = (v, d = 2) => isNum(v) ? `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(d)}%` : "—";
const yi = (v) => isNum(v) ? `${fmt(v / 1e8)} 亿` : "—";
const cls = (v) => !isNum(v) || Number(v) === 0 ? "" : (Number(v) > 0 ? "up" : "down");  // A股习惯：红涨绿跌
const timeText = (ts) => ts ? new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false }) : "—";
const qs = (k) => new URLSearchParams(location.search).get(k);
const showError = (el, e) => { el.innerHTML = `<div class="error">${esc(e.message || e)}</div>`; };
const loading = (el, text = "正在获取数据…") => { el.innerHTML = `<p class="muted">${esc(text)}</p>`; };
const warn = (d) => d && d.warning ? `<div class="notice">${esc(d.warning)}</div>` : "";

// 搜索框：输入名称或代码，下拉选择后回调 onPick(code)
function bindSearch(inputId, boxId, onPick) {
  const input = $(inputId), box = $(boxId);
  let timer = null, seq = 0;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (!q) { box.innerHTML = ""; return; }
    timer = setTimeout(async () => {
      const my = ++seq;
      try {
        const r = await api(`/api/market/search?q=${encodeURIComponent(q)}`);
        if (my !== seq) return;
        box.innerHTML = r.results.length
          ? `<div class="suggest">${r.results.map(x => `<div data-code="${esc(x.code)}">${esc(x.name)} <span class="muted">${esc(x.code)} · ${esc(x.market)}</span></div>`).join("")}</div>`
          : `<p class="muted small">名单里没有找到“${esc(q)}”。可以直接输入 6 位代码后回车。</p>`;
      } catch (e) {
        if (my !== seq) return;
        box.innerHTML = `<p class="muted small">搜索不可用（${esc(e.message)}）。可以直接输入 6 位代码后回车。</p>`;
      }
    }, 300);
  });
  box.addEventListener("click", (ev) => {
    const el = ev.target.closest("[data-code]");
    if (el) { box.innerHTML = ""; input.value = el.dataset.code; onPick(el.dataset.code); }
  });
  input.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    const m = input.value.match(/\d{6}/);
    if (m) { box.innerHTML = ""; onPick(m[0]); }
    else { const first = box.querySelector("[data-code]"); if (first) first.click(); }
  });
}

// 简单折线图：series = [{name, color, data:[number|null]}]
function lineChart(canvas, labels, series) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  const all = series.flatMap(s => s.data).filter(isNum);
  if (!all.length) { ctx.fillStyle = "#6b7483"; ctx.fillText("没有可画的数据", 10, 20); return; }
  let min = Math.min(...all), max = Math.max(...all);
  if (min === max) { min -= 1; max += 1; }
  const pad = { l: 52, r: 8, t: 8, b: 20 };
  const X = (i) => pad.l + (w - pad.l - pad.r) * (labels.length > 1 ? i / (labels.length - 1) : 0.5);
  const Y = (v) => pad.t + (h - pad.t - pad.b) * (1 - (v - min) / (max - min));
  ctx.font = "11px sans-serif"; ctx.fillStyle = "#6b7483"; ctx.strokeStyle = "#e3e6eb"; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = min + (max - min) * i / 4, y = Y(v);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.textAlign = "right"; ctx.fillText(v.toFixed(Math.abs(max) < 10 ? 2 : 1), pad.l - 4, y + 4);
  }
  ctx.textAlign = "left"; ctx.fillText(labels[0] || "", pad.l, h - 5);
  ctx.textAlign = "right"; ctx.fillText(labels[labels.length - 1] || "", w - pad.r, h - 5);
  if (min < 0 && max > 0) { ctx.strokeStyle = "#9aa3b0"; ctx.beginPath(); ctx.moveTo(pad.l, Y(0)); ctx.lineTo(w - pad.r, Y(0)); ctx.stroke(); }
  for (const s of series) {
    ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.4; ctx.beginPath();
    let started = false;
    s.data.forEach((v, i) => {
      if (!isNum(v)) { started = false; return; }
      if (!started) { ctx.moveTo(X(i), Y(v)); started = true; } else ctx.lineTo(X(i), Y(v));
    });
    ctx.stroke();
  }
}
const legend = (series) => `<div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>`;
