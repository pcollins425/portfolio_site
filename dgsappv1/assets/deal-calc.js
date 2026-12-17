(function () {
  "use strict";

  const API_BASE =
    (window.DGS ? DGS.apiBase() : "").replace(/\/$/, "") ||
    new URLSearchParams(window.location.search).get("api")?.replace(/\/$/, "") ||
    "https://api.collinsmediallc.com";

  const DPM = 365 / 12;
  const els = {};
  let RATES = null;
  let meta = { management: false };
  let versionId = null;
  let deal = null;

  function $(id) {
    return document.getElementById(id);
  }

  function showError(msg) {
    if (!els.errorBox) return;
    els.errorBox.hidden = !msg;
    els.errorBox.textContent = msg || "";
  }

  async function api(path, opts) {
    const headers = Object.assign(
      { "Content-Type": "application/json" },
      window.DGSAuth ? DGSAuth.authHeaders() : {}
    );
    const res = await fetch(`${API_BASE}${path}`, Object.assign({ headers }, opts || {}));
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = body.detail || body.message || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return body;
  }

  function num(v) {
    const n = parseFloat(v);
    return Number.isFinite(n) ? n : 0;
  }

  function money(n) {
    return Number(n || 0).toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: 0,
    });
  }

  function moneyc(n) {
    const x = Number(n || 0);
    return x.toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: x % 1 ? 2 : 0,
      maximumFractionDigits: 2,
    });
  }

  function pct(n) {
    return (n * 100).toFixed(0) + "%";
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
    );
  }

  function normalize(R) {
    if (!R.c2 || typeof R.c2 !== "object") R.c2 = {};
    if (!Array.isArray(R.catalog)) R.catalog = [];
    R.catalog.forEach((c) => {
      if (c.price == null) c.price = c.new != null ? c.new : c.used != null ? c.used : 0;
      if (c.tier == null) c.tier = "";
    });
    if (!Array.isArray(R.markets)) R.markets = [];
    if (!R.shipping || typeof R.shipping !== "object") R.shipping = {};
    if (R.shipping.per_hour == null) R.shipping.per_hour = 25;
    if (R.shipping.per_mile == null) R.shipping.per_mile = 3.25;
    if (R.shipping.diesel_usd_per_gal == null) R.shipping.diesel_usd_per_gal = 5.286;
    if (R.shipping.mpg == null) R.shipping.mpg = 10;
    if (R.shipping.flat_default == null) R.shipping.flat_default = 4500;
    if (!R.shipping.default_mode) R.shipping.default_mode = "flat";
    if (R.software_per_machine == null) R.software_per_machine = 5000;
    if (!Array.isArray(R.casinos)) R.casinos = [];
    if (R.install == null) R.install = 400;
    return R;
  }

  function flatDefault() {
    return num((RATES.shipping || {}).flat_default) || 4500;
  }

  function cabById(id) {
    for (let i = 0; i < RATES.catalog.length; i++) {
      if (RATES.catalog[i].id === id) return RATES.catalog[i];
    }
    return null;
  }

  function mf(c) {
    return String(c && c.mfr != null ? c.mfr : "").trim();
  }

  function mfrs() {
    const o = [];
    RATES.catalog.forEach((c) => {
      const m = mf(c);
      if (m && o.indexOf(m) < 0) o.push(m);
    });
    return o;
  }

  function isSign(c) {
    return !!c && String(c.tier || "").trim().toLowerCase() === "sign package";
  }

  function price(c) {
    return c ? num(c.price) : 0;
  }

  function leaseUnitCost(c) {
    if (!c) return 0;
    if (isSign(c)) return num(c.price);
    if (c.remaining != null && c.remaining !== "" && Number.isFinite(parseFloat(c.remaining)))
      return num(c.remaining);
    return num(c.price);
  }

  function softwareUnitCost(c) {
    if (c && c.software_cost != null && c.software_cost !== "" && Number.isFinite(parseFloat(c.software_cost)))
      return num(c.software_cost);
    return num(RATES.software_per_machine);
  }

  function idxOf(c) {
    return c && c.idx != null && c.idx !== "" && Number.isFinite(parseFloat(c.idx))
      ? parseFloat(c.idx)
      : 1;
  }

  function c2Of(c) {
    const f = c ? RATES.c2[mf(c)] : null;
    return f ? { a: num(f.a), b: num(f.b) } : { a: 0, b: 0 };
  }

  function market(id) {
    for (let i = 0; i < RATES.markets.length; i++) {
      if (RATES.markets[i].id === id) return RATES.markets[i];
    }
    return RATES.markets[0] || { id: "", name: "", flat: 0 };
  }

  function marketByName(n) {
    n = String(n || "")
      .trim()
      .toLowerCase();
    for (let i = 0; i < RATES.markets.length; i++) {
      if (
        String(RATES.markets[i].name || "")
          .trim()
          .toLowerCase() === n
      )
        return RATES.markets[i];
    }
    return null;
  }

  function ratesCasino(n) {
    n = String(n || "")
      .trim()
      .toLowerCase();
    if (!n) return null;
    for (let i = 0; i < (RATES.casinos || []).length; i++) {
      if (
        String(RATES.casinos[i].name || "")
          .toLowerCase() === n
      )
        return RATES.casinos[i];
    }
    return null;
  }

  function firstCab() {
    return RATES.catalog[0] ? RATES.catalog[0].id : "";
  }

  function newLine(qty) {
    return {
      cab: firstCab(),
      qty: qty == null ? 1 : qty,
      software: true,
      model: "",
      share: 20,
      cap: null,
      fee: null,
      c2: false,
    };
  }

  function lm(l) {
    return l && (l.model === "share" || l.model === "fee") ? l.model : deal.model;
  }

  function flatAmt() {
    const m = market(deal.market);
    return m && m.flat != null ? num(m.flat) : flatDefault();
  }

  function shipCost(miles, hours) {
    const s = RATES.shipping || {};
    const mode = deal.shipMode || s.default_mode || "flat";
    if (mode === "flat") return flatAmt();
    if (mode === "per_mile") return num(miles) * num(s.per_mile);
    if (mode === "per_hour") return num(hours) * num(s.per_hour);
    if (mode === "gas") {
      const mpg = num(s.mpg) || 10;
      return mpg > 0 ? (num(miles) / mpg) * num(s.diesel_usd_per_gal) : 0;
    }
    return 0;
  }

  function calc() {
    const r = {
      units: 0,
      signs: 0,
      machines: 0,
      machinesOrig: 0,
      software: 0,
      dailyWin: 0,
      dailyRev: 0,
      dailyRev2: 0,
      dailyGross: 0,
      dailyC2: 0,
      dailyC2b: 0,
      c2Units: 0,
      cappedUnits: 0,
      lines: [],
    };
    deal.lines.forEach((l) => {
      const q = Math.max(0, num(l.qty));
      const c = cabById(l.cab);
      const pOrig = price(c);
      const p = leaseUnitCost(c);
      const win = num(deal.houseAvg) * idxOf(c);
      if (isSign(c)) {
        r.lines.push({ cost: q * p, costOrig: q * pOrig, rev: null });
        r.signs += q;
        r.machines += q * p;
        r.machinesOrig += q * pOrig;
        return;
      }
      let gross;
      let capped = false;
      if (lm(l) === "share") {
        const sharePct = l.share != null && l.share !== "" ? num(l.share) : 20;
        const cap = l.cap != null && l.cap !== "" ? num(l.cap) : 0;
        gross = (win * sharePct) / 100;
        if (cap > 0 && gross > cap) {
          gross = cap;
          capped = true;
        }
      } else {
        gross = l.fee != null && l.fee !== "" ? num(l.fee) : num(deal.fee);
      }
      const f = l.c2 ? c2Of(c) : { a: 0, b: 0 };
      const rev = gross - f.a;
      const rev2 = gross - f.b;
      r.lines.push({ cost: q * p, costOrig: q * pOrig, rev, rev2, capped });
      if (capped) r.cappedUnits += q;
      r.units += q;
      r.machines += q * p;
      r.machinesOrig += q * pOrig;
      r.dailyWin += win * q;
      r.dailyRev += rev * q;
      r.dailyRev2 += rev2 * q;
      r.dailyGross += gross * q;
      r.dailyC2 += f.a * q;
      r.dailyC2b += f.b * q;
      if (l.c2) r.c2Units += q;
      if (l.software) r.software += q * softwareUnitCost(c);
    });
    r.transport = r.units + r.signs > 0 ? shipCost(deal.miles, deal.hours) : 0;
    r.install = num(RATES.install) * r.units;
    r.total = r.machines + r.transport + r.install + r.software;
    r.monthly = r.dailyRev * DPM;
    r.monthly2 = r.dailyRev2 * DPM;
    r.steps = Math.abs(r.monthly2 - r.monthly) > 0.005;
    const freem = Math.max(0, num(deal.freem));
    r.freem = freem;
    r.cum = function (m) {
      const days = m * DPM;
      if (days <= freem) return 0;
      const earnMonths = (days - freem) / DPM;
      if (!r.steps || earnMonths <= 12) return r.monthly * earnMonths;
      return r.monthly * 12 + r.monthly2 * (earnMonths - 12);
    };
    if (r.total <= 0) r.payback = 0;
    else if (r.monthly <= 0) r.payback = Infinity;
    else {
      const fm = freem / DPM;
      if (r.total <= r.monthly * 12) r.payback = fm + r.total / r.monthly;
      else if (r.monthly2 > 0) r.payback = fm + 12 + (r.total - r.monthly * 12) / r.monthly2;
      else r.payback = Infinity;
    }
    r.term = Math.max(1, num(deal.term));
    r.termRev = r.cum(r.term);
    r.roi = r.total > 0 ? (r.termRev - r.total) / r.total : 0;
    return r;
  }

  function payStatus(m) {
    if (!Number.isFinite(m))
      return {
        k: "bad",
        c: "Red",
        light: "red",
        t: "No lease revenue yet",
        n: "Add machines and lease terms to see where this deal lands.",
      };
    if (m <= 18)
      return {
        k: "good",
        c: "Green",
        light: "green",
        t: "Good to go",
        n: "Pays back in 18 months or less. No approval needed.",
      };
    if (m <= 24)
      return {
        k: "warn",
        c: "Yellow",
        light: "yellow",
        t: "Requires Management Approval",
        n: "Pays back in more than 18 months. Get management approval before this deal goes out.",
      };
    return {
      k: "bad",
      c: "Red",
      light: "red",
      t: "Bad Deal, Please Change Deal Terms",
      n: "Pays back in more than 24 months. Improve the terms until payback is within 24 months.",
    };
  }

  function chart(r) {
    const W = 640,
      H = 220,
      L = 48,
      R = 14,
      T0 = 14,
      B = 28;
    const pw = W - L - R,
      ph = H - T0 - B;
    const M = Math.max(
      r.term,
      Number.isFinite(r.payback) ? Math.min(Math.ceil(r.payback * 1.15), 120) : r.term
    );
    const ymax = Math.max(r.total, r.cum(M), 1) * 1.08;
    function x(m) {
      return L + (pw * m) / M;
    }
    function y(v) {
      return T0 + ph * (1 - v / ymax);
    }
    let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Cumulative lease revenue vs investment">`;
    for (let i = 0; i <= 4; i++) {
      const v = ((ymax / 1.08) * i) / 4;
      s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(148,163,184,.25)" stroke-width="1"/>`;
      s += `<text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" fill="#94a3b8" font-size="11">$${
        v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : Math.round(v / 1000) + "k"
      }</text>`;
    }
    const step = M <= 24 ? 6 : M <= 60 ? 12 : 24;
    for (let m = 0; m <= M; m += step) {
      s += `<text x="${x(m)}" y="${H - 8}" text-anchor="${m === 0 ? "start" : m === M ? "end" : "middle"}" fill="#94a3b8" font-size="11">${m} mo</text>`;
    }
    const mid = M > 12 ? ` L${x(12)} ${y(r.cum(12))}` : "";
    s += `<path d="M${x(0)} ${y(0)}${mid} L${x(M)} ${y(r.cum(M))} L${x(M)} ${y(0)} Z" fill="#6eb5ff" opacity=".12"/>`;
    s += `<path d="M${x(0)} ${y(0)}${mid} L${x(M)} ${y(r.cum(M))}" fill="none" stroke="#6eb5ff" stroke-width="2.5"/>`;
    s += `<line x1="${L}" x2="${W - R}" y1="${y(r.total)}" y2="${y(r.total)}" stroke="#fbbf24" stroke-width="2" stroke-dasharray="6 4"/>`;
    if (Number.isFinite(r.payback) && r.payback <= M) {
      s += `<circle cx="${x(r.payback)}" cy="${y(r.total)}" r="5" fill="#6eb5ff" stroke="#0f172a" stroke-width="2"/>`;
    }
    return s + "</svg>";
  }

  function defaultDeal() {
    return {
      casino: "",
      market: RATES.markets[0] ? RATES.markets[0].id : "",
      houseAvg: 220,
      model: "share",
      fee: 40,
      term: 36,
      freem: 0,
      shipMode: (RATES.shipping && RATES.shipping.default_mode) || "flat",
      miles: 0,
      hours: 0,
      shipFlat: flatDefault(),
      lines: [newLine(4)],
    };
  }

  function applyCasino() {
    const rc = ratesCasino(deal.casino);
    if (!rc) return;
    deal.casino = rc.name || deal.casino;
    if (rc.state) {
      const m = marketByName(rc.state);
      if (m) deal.market = m.id;
    }
    if (rc.house_avg > 0) deal.houseAvg = rc.house_avg;
    if (rc.miles != null) deal.miles = Math.round(rc.miles);
    if (rc.hours != null) deal.hours = +Number(rc.hours).toFixed(1);
  }

  function readForm() {
    deal.title = ($("f-title") || {}).value || "";
    deal.casino = ($("f-casino") || {}).value || "";
    deal.market = ($("f-market") || {}).value || deal.market;
    deal.houseAvg = num(($("f-house") || {}).value);
    deal.model = ($("f-model") || {}).value || "share";
    deal.fee = num(($("f-fee") || {}).value);
    deal.term = num(($("f-term") || {}).value) || 36;
    deal.freem = num(($("f-freem") || {}).value);
    deal.shipMode = ($("f-ship") || {}).value || "flat";
    deal.miles = num(($("f-miles") || {}).value);
    deal.hours = num(($("f-hours") || {}).value);
  }

  function writeForm() {
    if ($("f-title")) $("f-title").value = deal.title || "";
    if ($("f-casino")) $("f-casino").value = deal.casino || "";
    if ($("f-market")) $("f-market").value = deal.market || "";
    if ($("f-house")) $("f-house").value = deal.houseAvg;
    if ($("f-model")) $("f-model").value = deal.model || "share";
    if ($("f-fee")) $("f-fee").value = deal.fee;
    if ($("f-term")) $("f-term").value = deal.term;
    if ($("f-freem")) $("f-freem").value = deal.freem || 0;
    if ($("f-ship")) $("f-ship").value = deal.shipMode || "flat";
    if ($("f-miles")) $("f-miles").value = deal.miles || 0;
    if ($("f-hours")) $("f-hours").value = deal.hours || 0;
    const feeWrap = $("f-fee-wrap");
    if (feeWrap) feeWrap.hidden = deal.model !== "fee" && !deal.lines.some((l) => lm(l) === "fee");
  }

  function renderLines() {
    const body = $("lines-body");
    if (!body) return;
    const mfrList = mfrs();
    body.innerHTML = deal.lines
      .map((l, i) => {
        const c = cabById(l.cab) || RATES.catalog[0];
        const m = c ? mf(c) : mfrList[0] || "";
        const cabs = RATES.catalog.filter((x) => mf(x) === m);
        const sg = isSign(c);
        return `<tr data-i="${i}">
          <td><select data-k="mfr" aria-label="Manufacturer">${mfrList
            .map((x) => `<option${x === m ? " selected" : ""}>${esc(x)}</option>`)
            .join("")}</select></td>
          <td><select data-k="cab" aria-label="Cabinet">${cabs
            .map(
              (x) =>
                `<option value="${esc(x.id)}"${c && x.id === c.id ? " selected" : ""}>${esc(x.cab)}${
                  x.tier ? " (" + esc(String(x.tier).trim()) + ")" : ""
                }</option>`
            )
            .join("")}</select></td>
          <td><input data-k="qty" type="number" min="0" step="1" value="${esc(l.qty)}" ${sg ? "" : ""}/></td>
          <td><select data-k="model" ${sg ? "disabled" : ""}>
            <option value=""${!l.model ? " selected" : ""}>Deal default</option>
            <option value="share"${l.model === "share" ? " selected" : ""}>Share</option>
            <option value="fee"${l.model === "fee" ? " selected" : ""}>Fee</option>
          </select></td>
          <td><input data-k="share" type="number" min="0" step="1" value="${esc(l.share != null ? l.share : 20)}" ${sg ? "disabled" : ""}/></td>
          <td><input data-k="cap" type="number" min="0" step="1" value="${esc(l.cap != null ? l.cap : "")}" placeholder="—" ${sg ? "disabled" : ""}/></td>
          <td><input data-k="fee" type="number" min="0" step="1" value="${esc(l.fee != null ? l.fee : "")}" placeholder="—" ${sg ? "disabled" : ""}/></td>
          <td class="c"><input data-k="software" type="checkbox"${l.software ? " checked" : ""} ${sg ? "disabled" : ""}/></td>
          <td class="c"><input data-k="c2" type="checkbox"${l.c2 ? " checked" : ""} ${sg ? "disabled" : ""}/></td>
          <td><button type="button" class="dgs-v2-btn dgs-dc-rm" data-rm="${i}" ${deal.lines.length <= 1 ? "disabled" : ""}>✕</button></td>
        </tr>`;
      })
      .join("");
  }

  function resultSnapshot(r, ps) {
    return {
      light: ps.light,
      payback_months: Number.isFinite(r.payback) ? +r.payback.toFixed(2) : null,
      total: +r.total.toFixed(2),
      machines: +r.machines.toFixed(2),
      machines_orig: +r.machinesOrig.toFixed(2),
      software: +r.software.toFixed(2),
      transport: +r.transport.toFixed(2),
      install: +r.install.toFixed(2),
      monthly: +r.monthly.toFixed(2),
      monthly2: +r.monthly2.toFixed(2),
      term_rev: +r.termRev.toFixed(2),
      roi: +r.roi.toFixed(4),
      units: r.units,
      signs: r.signs,
    };
  }

  function update() {
    readForm();
    const r = calc();
    const ps = payStatus(r.payback);
    const light = $("pay-light");
    if (light) {
      light.hidden = false;
      light.className = "dgs-dc-light " + ps.k;
      light.innerHTML = `<strong>${esc(ps.c)} light: ${esc(ps.t)}</strong><span>${esc(ps.n)}</span>`;
    }
    const kpi = $("kpi-row");
    if (kpi) {
      kpi.innerHTML = [
        ["Investment", money(r.total)],
        ["Payback", Number.isFinite(r.payback) ? r.payback.toFixed(1) + " mo" : "—"],
        ["Monthly", money(r.monthly)],
        ["ROI (" + r.term + " mo)", pct(r.roi)],
      ]
        .map(
          ([lab, val]) =>
            `<div class="dgs-v2-metric"><span class="dgs-v2-metric-label">${esc(lab)}</span><span class="dgs-v2-metric-value">${esc(val)}</span></div>`
        )
        .join("");
    }
    const costs = $("cost-breakdown");
    if (costs) {
      const machLab =
        r.machinesOrig > r.machines + 0.005
          ? `Cabinets (remaining book; orig ${money(r.machinesOrig)})`
          : "Cabinets and signs";
      costs.innerHTML = [
        [machLab, money(r.machines)],
        ["Software", money(r.software)],
        ["Shipping (" + (deal.shipMode || "flat") + ")", money(r.transport)],
        ["Install", money(r.install)],
        ["Total", money(r.total)],
        ["Our net / day", money(r.dailyRev) + "/d"],
      ]
        .map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`)
        .join("");
    }
    const ch = $("chart");
    if (ch) ch.innerHTML = chart(r);
    const feeWrap = $("f-fee-wrap");
    if (feeWrap) feeWrap.hidden = deal.model !== "fee" && !deal.lines.some((l) => lm(l) === "fee");
    const sub = $("btn-submit");
    if (sub) {
      if (ps.light === "red") {
        sub.textContent = "Fix terms first";
        sub.disabled = true;
      } else if (ps.light === "green") {
        sub.textContent = "Save (auto-approve)";
        sub.disabled = false;
      } else {
        sub.textContent = "Submit for approval";
        sub.disabled = false;
      }
    }
    return { r, ps };
  }

  function bindLines() {
    const body = $("lines-body");
    if (!body) return;
    body.onchange = (ev) => {
      const tr = ev.target.closest("tr");
      if (!tr) return;
      const i = +tr.getAttribute("data-i");
      const l = deal.lines[i];
      if (!l) return;
      const k = ev.target.getAttribute("data-k");
      if (!k) return;
      if (k === "mfr") {
        const m = ev.target.value;
        const hit = RATES.catalog.find((x) => mf(x) === m);
        if (hit) l.cab = hit.id;
        renderLines();
        bindLines();
      } else if (k === "cab") l.cab = ev.target.value;
      else if (k === "qty") l.qty = num(ev.target.value);
      else if (k === "model") l.model = ev.target.value;
      else if (k === "share") l.share = ev.target.value === "" ? 20 : num(ev.target.value);
      else if (k === "cap") l.cap = ev.target.value === "" ? null : num(ev.target.value);
      else if (k === "fee") l.fee = ev.target.value === "" ? null : num(ev.target.value);
      else if (k === "software") l.software = !!ev.target.checked;
      else if (k === "c2") l.c2 = !!ev.target.checked;
      update();
    };
    body.onclick = (ev) => {
      const btn = ev.target.closest("[data-rm]");
      if (!btn) return;
      const i = +btn.getAttribute("data-rm");
      if (deal.lines.length <= 1) return;
      deal.lines.splice(i, 1);
      renderLines();
      bindLines();
      update();
    };
  }

  async function save(submit) {
    showError("");
    const { r, ps } = update();
    if (submit && ps.light === "red") {
      showError("Red light — improve terms before submitting.");
      return;
    }
    try {
      const body = {
        id: versionId || undefined,
        title: deal.title || null,
        casino_name: deal.casino || null,
        deal: {
          casino: deal.casino,
          market: deal.market,
          houseAvg: deal.houseAvg,
          model: deal.model,
          fee: deal.fee,
          term: deal.term,
          freem: deal.freem,
          shipMode: deal.shipMode,
          miles: deal.miles,
          hours: deal.hours,
          lines: deal.lines,
        },
        result: resultSnapshot(r, ps),
        payback_months: Number.isFinite(r.payback) ? +r.payback.toFixed(2) : null,
        light: ps.light,
        submit: !!submit,
      };
      const out = await api("/api/sales/deal-calc/versions", {
        method: "POST",
        body: JSON.stringify(body),
      });
      versionId = out.id;
      const metaEl = $("dc-meta");
      if (metaEl) {
        metaEl.textContent = `${out.id} · ${out.status}${
          out.payback_months != null ? " · payback " + out.payback_months + " mo" : ""
        }`;
      }
      await loadVersions();
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  async function loadVersion(id) {
    showError("");
    try {
      const v = await api(`/api/sales/deal-calc/versions/${encodeURIComponent(id)}`);
      versionId = v.id;
      const d = v.deal || {};
      deal = Object.assign(defaultDeal(), d, {
        title: v.title || "",
        lines: Array.isArray(d.lines) && d.lines.length ? d.lines : [newLine(4)],
      });
      writeForm();
      renderLines();
      bindLines();
      update();
      const metaEl = $("dc-meta");
      if (metaEl) {
        metaEl.textContent = `${v.id} · ${v.status}${
          v.approved_by_name ? " · by " + v.approved_by_name : ""
        }`;
      }
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  async function decide(id, decision) {
    showError("");
    try {
      await api(`/api/sales/deal-calc/versions/${encodeURIComponent(id)}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      await loadVersions();
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  async function loadVersions() {
    const box = $("versions-list");
    if (!box) return;
    try {
      const data = await api("/api/sales/deal-calc/versions?limit=30");
      meta.management = !!data.management;
      const rows = data.versions || [];
      if (!rows.length) {
        box.innerHTML = '<p class="dgs-dc-note">No saved versions yet.</p>';
        return;
      }
      box.innerHTML = rows
        .map((v) => {
          const canDecide = meta.management && v.status === "pending_approval";
          return `<div class="dgs-dc-ver" data-id="${esc(v.id)}">
            <button type="button" class="dgs-dc-ver-main" data-load="${esc(v.id)}">
              <strong>${esc(v.id)}</strong>
              <span>${esc(v.casino_name || "—")} · ${esc(v.status)}${
            v.light ? " · " + esc(v.light) : ""
          }</span>
              <span class="dim">${esc(v.created_by_name || "")}${
            v.payback_months != null ? " · " + v.payback_months + " mo" : ""
          }</span>
            </button>
            ${
              canDecide
                ? `<div class="dgs-dc-ver-actions">
              <button type="button" class="dgs-v2-btn dgs-v2-btn--primary" data-approve="${esc(v.id)}">Approve</button>
              <button type="button" class="dgs-v2-btn" data-reject="${esc(v.id)}">Reject</button>
            </div>`
                : ""
            }
          </div>`;
        })
        .join("");
      box.onclick = (ev) => {
        const load = ev.target.closest("[data-load]");
        if (load) {
          loadVersion(load.getAttribute("data-load"));
          return;
        }
        const ap = ev.target.closest("[data-approve]");
        if (ap) {
          decide(ap.getAttribute("data-approve"), "approved");
          return;
        }
        const rj = ev.target.closest("[data-reject]");
        if (rj) decide(rj.getAttribute("data-reject"), "rejected");
      };
    } catch (e) {
      box.innerHTML = `<p class="dgs-dc-note">${esc(e.message || String(e))}</p>`;
    }
  }

  function fillMarkets() {
    const sel = $("f-market");
    if (!sel) return;
    sel.innerHTML = RATES.markets
      .map((m) => `<option value="${esc(m.id)}">${esc(m.name || m.id)}</option>`)
      .join("");
  }

  function fillCasinos() {
    const dl = $("casino-list");
    if (!dl) return;
    dl.innerHTML = (RATES.casinos || [])
      .map((c) => `<option value="${esc(c.name)}"></option>`)
      .join("");
  }

  function wire() {
    ["f-title", "f-house", "f-model", "f-fee", "f-term", "f-freem", "f-ship", "f-miles", "f-hours", "f-market"].forEach(
      (id) => {
        const el = $(id);
        if (el) el.addEventListener("input", () => update());
        if (el) el.addEventListener("change", () => update());
      }
    );
    const casino = $("f-casino");
    if (casino) {
      casino.addEventListener("change", () => {
        readForm();
        applyCasino();
        writeForm();
        update();
      });
      casino.addEventListener("input", () => update());
    }
    $("btn-add-line")?.addEventListener("click", () => {
      deal.lines.push(newLine(1));
      renderLines();
      bindLines();
      update();
    });
    $("btn-new")?.addEventListener("click", () => {
      versionId = null;
      deal = defaultDeal();
      writeForm();
      renderLines();
      bindLines();
      update();
      const metaEl = $("dc-meta");
      if (metaEl) metaEl.textContent = `${RATES.catalog.length} Ready WH cabinets · new draft`;
    });
    $("btn-save")?.addEventListener("click", () => save(false));
    $("btn-submit")?.addEventListener("click", () => save(true));
    $("btn-refresh-versions")?.addEventListener("click", () => loadVersions());
  }

  async function init() {
    els.errorBox = $("error-box");
    showError("");
    try {
      const [ratesBody, metaBody] = await Promise.all([
        api("/api/sales/deal-calc/rates"),
        api("/api/sales/deal-calc/meta"),
      ]);
      RATES = normalize(ratesBody.rates || {});
      meta = metaBody || {};
      deal = defaultDeal();
      fillMarkets();
      fillCasinos();
      writeForm();
      renderLines();
      bindLines();
      wire();
      update();
      const metaEl = $("dc-meta");
      if (metaEl) {
        metaEl.textContent = `${RATES.catalog.length} Ready WH cabinets · ${
          meta.management ? "management approve on" : "sales view"
        } · role ${meta.role || "—"}`;
      }
      await loadVersions();
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  window.DealCalc = { init };
})();
