"use strict";
const $ = (s) => document.querySelector(s);
const form = $("#terms");
const fmt = (v, d) => v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const SVG_TAGS = ["svg", "line", "rect", "path", "circle", "text", "title"];

function el(tag, attrs = {}, text) {
  const node = SVG_TAGS.includes(tag)
    ? document.createElementNS("http://www.w3.org/2000/svg", tag)
    : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

async function call(url, options) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error ? `${body.error}: ${body.detail}` : `Request failed (${response.status})`);
  return body;
}
const post = (url, data) => call(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function request() {
  const f = form.elements;
  let missing = null;
  for (const name of ["face", "coupon", "issue_date", "maturity_date", "settlement", "quote"]) {
    const bad = f[name].value === "";
    f[name].setAttribute("aria-invalid", bad);
    if (bad) missing = missing || f[name].closest("label").textContent.trim();
  }
  if (missing) throw new Error(`Enter a value for: ${missing}`);
  const basis = f.basis.value;
  return {
    term_sheet: {
      face: Number(f.face.value), coupon_rate: Number(f.coupon.value) / 100, frequency: Number(f.frequency.value),
      issue_date: f.issue_date.value, maturity_date: f.maturity_date.value, day_count: f.day_count.value,
      business_day_convention: f.business_day_convention.value, stub: f.stub.value, eom: f.eom.checked,
      holidays: f.holidays.value.split(",").map((s) => s.trim()).filter(Boolean),
    },
    settlement: f.settlement.value,
    [basis]: basis === "yield" ? Number(f.quote.value) / 100 : Number(f.quote.value),
  };
}

const stale = (on) => ["#result", "#timeline", "#flow-table", "#curve-chart"].forEach((s) => $(s).classList.toggle("stale", on));

let sequence = 0, last = null;
async function refresh() {
  const mine = ++sequence;
  try {
    const data = request();
    const [price, flows, curve] = await Promise.all([post("/price", data), post("/cashflows", data), post("/curve", data)]);
    if (mine !== sequence) return;
    last = price;
    $("#error").hidden = true;
    for (const cell of document.querySelectorAll("#result td")) {
      cell.textContent = fmt(price[cell.dataset.k] * Number(cell.dataset.x || 1), Number(cell.dataset.d));
    }
    drawTimeline(flows);
    fillFlows(flows.flows);
    drawCurve(curve);
    stale(false);
  } catch (error) {
    if (mine !== sequence) return;
    $("#error").textContent = error.message;
    $("#error").hidden = false;
    stale(true);
  }
}

// Round tick values inside [lo, hi], spaced by 1, 2 or 5 times a power of ten.
function ticks(lo, hi, count) {
  const raw = (hi - lo) / count || 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = power * [1, 2, 5, 10].find((m) => m * power >= raw * (1 - 1e-9));
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  const values = [];
  for (let i = Math.ceil(lo / step - 1e-9); i * step <= hi + step * 1e-9; i++) values.push(i * step);
  return { values, decimals };
}

// Month-start dates inside [t0, t1]: whole years in 1-2-5 steps, or months on short spans.
function dateTicks(t0, t1) {
  const month = (t) => new Date(t).getUTCFullYear() * 12 + new Date(t).getUTCMonth();
  const first = month(t0), span = month(t1) - first;
  const step = [1, 2, 3, 6, 12, 24, 60, 120, 240, 600, 1200].find((s) => span / s <= 8) || 2400;
  const values = [];
  for (let m = Math.ceil(first / step) * step; m <= month(t1); m += step) {
    const t = Date.UTC(Math.floor(m / 12), m % 12, 1);
    if (t >= t0) values.push({ t, text: new Date(t).toISOString().slice(0, step < 12 ? 7 : 4) });
  }
  return values;
}

function frame(host, label, height) {
  const svg = el("svg", { viewBox: `0 0 1040 ${height}`, role: "img", "aria-label": label });
  $(host).replaceChildren(svg);
  return svg;
}
const line = (svg, x1, y1, x2, y2, cls) => svg.append(el("line", { x1, y1, x2, y2, class: cls }));
const label = (svg, x, y, text, anchor = "middle") => svg.append(el("text", { x, y, "text-anchor": anchor }, text));

function drawTimeline(data) {
  const flows = data.flows, H = 260, L = 90, R = 1020, T = 20, B = 220;
  const svg = frame("#timeline", `${flows.length} cash flows from ${flows[0].payment_date} to ${flows.at(-1).payment_date}`, H);
  const time = (s) => Date.parse(s);
  const settle = time(data.settlement);
  const t0 = Math.min(settle, time(flows[0].accrual_end)), t1 = time(flows.at(-1).accrual_end);
  const x = (t) => L + 10 + ((t - t0) / Math.max(1, t1 - t0)) * (R - L - 20);
  // Coupon and redemption on one date are stacked; the square-root scale keeps coupons visible.
  const totals = {};
  for (const f of flows) totals[f.accrual_end] = (totals[f.accrual_end] || 0) + f.amount;
  const max = Math.max(...Object.values(totals));
  const h = (v) => Math.sqrt(v / max) * (B - T);
  // Round values placed on the square-root scale.
  const scale = ticks(0, max, 5);
  for (const v of scale.values) {
    line(svg, L, B - h(v), R, B - h(v), "grid");
    label(svg, L - 8, B - h(v) + 4, fmt(v, scale.decimals), "end");
  }
  const width = Math.max(1.5, Math.min(14, ((R - L) / Object.keys(totals).length) * 0.55));
  const stacked = {};
  for (const f of flows) {
    const below = stacked[f.accrual_end] || 0;
    stacked[f.accrual_end] = below + f.amount;
    const bar = el("rect", {
      x: x(time(f.accrual_end)) - width / 2, y: B - h(below + f.amount), width, height: h(below + f.amount) - h(below),
      class: `bar ${f.kind.toLowerCase()}${f.remaining ? "" : " past"}`,
    });
    bar.append(el("title", {}, `${f.kind} ${fmt(f.amount, 4)}, paid ${f.payment_date}`));
    svg.append(bar);
  }
  line(svg, L, B, R, B, "axis");
  line(svg, x(settle), T - 6, x(settle), B, "settle");
  label(svg, x(settle) + 5, T - 6, "settlement", "start");
  for (const tick of dateTicks(t0, t1)) label(svg, x(tick.t), B + 22, tick.text);
  const callout = (px, py, text, anchor) => svg.append(el("text", { x: px, y: py, "text-anchor": anchor, class: "callout" }, text));
  // The regular coupon is the most frequent amount; stub coupons differ from it.
  const coupons = flows.filter((f) => f.kind.toLowerCase() === "coupon");
  if (coupons.length) {
    const seen = {};
    for (const f of coupons) seen[f.amount.toFixed(6)] = (seen[f.amount.toFixed(6)] || 0) + 1;
    const usual = Object.keys(seen).reduce((a, b) => (seen[b] > seen[a] ? b : a));
    const regular = coupons.filter((f) => f.amount.toFixed(6) === usual);
    const pick = regular[Math.floor(regular.length / 2)];
    callout(x(time(pick.accrual_end)), B - h(pick.amount) - 7, `coupon ${fmt(pick.amount, 2)}`, "middle");
  }
  const redemption = flows.find((f) => f.kind.toLowerCase() === "redemption");
  if (redemption) {
    callout(x(time(redemption.accrual_end)) - width / 2 - 6, T + 12, `redemption ${fmt(redemption.amount, 2)}`, "end");
  }
}

function fillFlows(flows) {
  $("#flow-table tbody").replaceChildren(...flows.map((f, i) => {
    // The date's present value is shown once when coupon and redemption share it.
    const shared = i + 1 < flows.length && flows[i + 1].accrual_end === f.accrual_end;
    const row = el("tr");
    row.append(...[f.accrual_end, f.payment_date, f.kind, fmt(f.amount, 4),
      f.remaining ? fmt(f.time, 4) : "paid", f.remaining && !shared ? fmt(f.date_pv, 6) : "–"].map((v) => el("td", {}, v)));
    return row;
  }));
}

function drawCurve(data) {
  const pts = data.points, H = 380, L = 90, R = 1020, T = 16, B = 320;
  const svg = frame("#curve-chart", `Dirty price ${fmt(data.price, 4)} at yield ${fmt(data.yield * 100, 4)} percent, with duration tangent`, H);
  const x0 = pts[0].yield, x1 = pts.at(-1).yield;
  const prices = pts.map((p) => p.price);
  const min = Math.min(...prices), max = Math.max(...prices), pad = (max - min) * 0.06 || 1;
  const lo = min - pad, hi = max + pad;
  const x = (v) => L + ((v - x0) / (x1 - x0)) * (R - L);
  const y = (v) => B - ((v - lo) / (hi - lo)) * (B - T);
  const priceTicks = ticks(lo, hi, 5), yieldTicks = ticks(x0 * 100, x1 * 100, 7);
  for (const v of priceTicks.values) {
    line(svg, L, y(v), R, y(v), "grid");
    label(svg, L - 8, y(v) + 4, fmt(v, priceTicks.decimals), "end");
  }
  for (const u of yieldTicks.values) label(svg, x(u / 100), B + 22, `${fmt(u, yieldTicks.decimals)}%`);
  line(svg, L, B, R, B, "axis");
  label(svg, (L + R) / 2, B + 48, "Yield to maturity");
  const path = (rows, key, cls) => svg.append(el("path", { class: cls, d: rows.map((p, i) => `${i ? "L" : "M"}${x(p.yield)},${y(p[key])}`).join("") }));
  path(pts, "price", "line");
  // The tangent is clipped to the plotted price range.
  path(pts.filter((p) => p.tangent >= lo && p.tangent <= hi), "tangent", "tangent");
  svg.append(el("circle", { cx: x(data.yield), cy: y(data.price), r: 4.5, class: "dot" }));
  label(svg, x(data.yield) + 8, y(data.price) - 10, `${fmt(data.price, 4)} at ${fmt(data.yield * 100, 3)}%`, "start");
}

let timer;
form.addEventListener("input", (event) => {
  if (event.target.name === "basis") return;
  clearTimeout(timer);
  timer = setTimeout(refresh, 300);
});
form.elements.basis.addEventListener("change", () => {
  // Carry the current valuation across so switching basis keeps the same bond price.
  const byPrice = form.elements.basis.value === "clean_price";
  $("#quote-label").textContent = byPrice ? "Clean price" : "Yield, %";
  if (last) form.elements.quote.value = byPrice ? last.clean_price.toFixed(10) : (last.yield * 100).toFixed(10);
  refresh();
});
form.addEventListener("submit", (event) => { event.preventDefault(); clearTimeout(timer); refresh(); });

let download = null;
async function runBatch(sample) {
  const batchForm = $("#batch-form");
  const status = $("#batch-status"), wrap = $("#batch-wrap"), link = $("#download");
  const { bonds, quotes } = batchForm.elements;
  wrap.hidden = link.hidden = true;
  if (!sample && (!bonds.files.length || !quotes.files.length)) {
    status.className = "error"; status.textContent = "Choose both a term-sheet CSV and a quotes CSV.";
    return;
  }
  const body = new FormData(batchForm);
  if (sample) { body.delete("bonds"); body.delete("quotes"); }
  if (!body.get("settlement")) body.delete("settlement");
  status.className = ""; status.textContent = "Pricing.";
  try {
    const data = await call(sample ? "/batch/sample" : "/batch", { method: "POST", body });
    const { counts, settlement, rejects } = data.summary;
    status.textContent = `Priced ${counts.priced} of ${counts.loaded} bonds, ${counts.rejected} rejected, settlement ${settlement}.`
      + (rejects.length ? ` First rejection: ${rejects[0].bond_id}, ${rejects[0].reason}.` : "")
      + (data.rows.length > 500 ? " The table shows the first 500; the download has all." : "");
    if (download) URL.revokeObjectURL(download);
    download = URL.createObjectURL(new Blob([data.csv], { type: "text/csv" }));
    link.href = download; link.hidden = false;
    const columns = data.csv.split("\n", 1)[0].split(",");
    const head = el("tr");
    head.append(...columns.map((c) => el("th", { scope: "col" }, c.replaceAll("_", " "))));
    $("#batch-table thead").replaceChildren(head);
    $("#batch-table tbody").replaceChildren(...data.rows.slice(0, 500).map((r) => {
      const row = el("tr");
      row.append(...columns.map((c) => el("td", {}, c === "bond_id" || c === "settlement" ? r[c] : fmt(Number(r[c]), 6))));
      return row;
    }));
    wrap.hidden = false;
  } catch (error) {
    status.className = "error"; status.textContent = error.message;
  }
}
$("#batch-form").addEventListener("submit", (event) => { event.preventDefault(); runBatch(false); });
$("#sample").addEventListener("click", () => runBatch(true));

async function checks() {
  const summary = $("#check-summary");
  summary.textContent = "Running checks.";
  try {
    const data = await call("/invariants");
    const passed = data.checks.filter((c) => c.passed).length;
    summary.textContent = `${passed} of ${data.checks.length} checks pass. Sample: ${data.sample}.`;
    summary.className = data.passed ? "pass" : "fail";
    $("#check-table tbody").replaceChildren(...data.checks.map((c) => {
      const row = el("tr");
      row.append(el("td", {}, c.name), el("td", { class: c.passed ? "pass" : "fail" }, c.passed ? "Pass" : "FAIL"),
        el("td", {}, c.value === 0 ? "0" : c.value.toExponential(3)), el("td", {}, c.tolerance === 0 ? "0" : c.tolerance.toExponential()), el("td", {}, c.detail));
      return row;
    }));
  } catch (error) {
    summary.className = "error"; summary.textContent = error.message;
  }
}
$("#rerun").addEventListener("click", checks);
refresh();
checks();
