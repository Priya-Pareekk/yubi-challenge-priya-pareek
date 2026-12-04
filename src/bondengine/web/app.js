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
  for (const share of [0.1, 0.5, 1]) {
    line(svg, L, B - h(max * share), R, B - h(max * share), "grid");
    label(svg, L - 8, B - h(max * share) + 4, fmt(max * share, max < 100 ? 2 : 0), "end");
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
  for (let i = 0; i <= 5; i++) {
    const t = t0 + ((t1 - t0) * i) / 5;
    label(svg, x(t), B + 22, new Date(t).toISOString().slice(0, 7), i === 5 ? "end" : "middle");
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
  for (let i = 0; i <= 4; i++) {
    const v = min + ((max - min) * i) / 4, u = x0 + ((x1 - x0) * i) / 4;
    line(svg, L, y(v), R, y(v), "grid");
    label(svg, L - 8, y(v) + 4, fmt(v, 2), "end");
    label(svg, x(u), B + 22, `${fmt(u * 100, 2)}%`, i === 4 ? "end" : "middle");
  }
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
$("#batch-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = $("#batch-status"), wrap = $("#batch-wrap"), link = $("#download");
  const { bonds, quotes } = event.target.elements;
  wrap.hidden = link.hidden = true;
  if (!bonds.files.length || !quotes.files.length) {
    status.className = "error"; status.textContent = "Choose both a term-sheet CSV and a quotes CSV.";
    return;
  }
  const body = new FormData(event.target);
  if (!body.get("settlement")) body.delete("settlement");
  status.className = ""; status.textContent = "Pricing.";
  try {
    const data = await call("/batch", { method: "POST", body });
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
});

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
        el("td", {}, c.value.toExponential(3)), el("td", {}, c.tolerance.toExponential(0)), el("td", {}, c.detail));
      return row;
    }));
  } catch (error) {
    summary.className = "error"; summary.textContent = error.message;
  }
}
$("#rerun").addEventListener("click", checks);
refresh();
checks();
