(function () {
  "use strict";

  const API_BASE =
    (window.DGS ? DGS.apiBase() : "").replace(/\/$/, "") ||
    new URLSearchParams(window.location.search).get("api")?.replace(/\/$/, "") ||
    "https://api.collinsmediallc.com";

  const els = {
    errorBox: document.getElementById("error-box"),
    meta: document.getElementById("goals-meta"),
    kpiRow: document.getElementById("kpi-row"),
    body: document.getElementById("goals-body"),
  };

  function showError(msg) {
    if (!els.errorBox) return;
    els.errorBox.hidden = !msg;
    els.errorBox.textContent = msg || "";
  }

  async function api(path) {
    const headers = { Accept: "application/json" };
    if (window.DGS && typeof DGS.authHeaders === "function") {
      Object.assign(headers, DGS.authHeaders());
    }
    const res = await fetch(`${API_BASE}${path}`, { credentials: "include", headers });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const j = await res.json();
        detail = j.detail || detail;
      } catch (_) {}
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return res.json();
  }

  function fmtNum(n) {
    const x = Number(n);
    if (!Number.isFinite(x)) return "—";
    return Math.round(x).toLocaleString();
  }

  function prettyMonth(ym) {
    const m = String(ym || "");
    if (!/^\d{4}-\d{2}$/.test(m)) return m;
    const d = new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1);
    return d.toLocaleString(undefined, { month: "short", year: "numeric" });
  }

  function statusClass(s) {
    if (s === "Goal met" || s === "On pace") return "dgs-goals-good";
    if (s === "Behind pace") return "dgs-goals-mid";
    if (s === "Well behind") return "dgs-goals-bad";
    return "";
  }

  function barHtml(u, unit) {
    if (!u.t) return "";
    const w = Math.min(100, (u.p / u.t) * 100);
    const mark = Math.min(100, u.elapsed * 100);
    const col =
      u.p >= u.t
        ? "#34d399"
        : u.p >= u.exp * 0.95
          ? "#34d399"
          : u.p >= u.exp * 0.75
            ? "#FBBF24"
            : "#f87171";
    return `<div class="dgs-goals-bar" title="${fmtNum(u.p)} of ${fmtNum(u.t)} ${unit}; pace line at ${fmtNum(Math.round(u.exp))}"><i style="width:${w.toFixed(1)}%;background:${col}"></i><b style="left:${mark.toFixed(1)}%"></b></div>`;
  }

  function enrichUsers(goal, year) {
    const now = new Date();
    const y0 = new Date(year, 0, 1);
    const y1 = new Date(year + 1, 0, 1);
    const elapsed = Math.max(0, Math.min(1, (now - y0) / (y1 - y0)));
    const daysLeft = Math.max(0, Math.ceil((y1 - now) / 864e5));
    const users = (goal.users || []).map((u) => {
      const t = u.target || 0;
      const p = u.progress || 0;
      const exp = t * elapsed;
      return {
        ...u,
        t,
        p,
        pct: t ? p / t : null,
        exp,
        gapPace: p - exp,
        proj: elapsed > 0.05 ? p / elapsed : null,
        left: Math.max(0, t - p),
        elapsed,
        status: !t
          ? p
            ? "No goal set"
            : "—"
          : p >= t
            ? "Goal met"
            : p >= exp * 0.95
              ? "On pace"
              : p >= exp * 0.75
                ? "Behind pace"
                : "Well behind",
      };
    });
    return { users, elapsed, daysLeft };
  }

  function render(payload) {
    const goals = payload.goals || [];
    const goal = goals[0];
    if (!goal || !(goal.users || []).length) {
      els.meta.textContent = "No HubSpot goals for the current year yet.";
      els.kpiRow.innerHTML = "";
      els.body.innerHTML =
        '<p class="dgs-goals-note">Goals sync from HubSpot into <code>clients.hubspot_goal_target</code>. Once targets exist for active employees, they show here.</p>';
      return;
    }

    const year = Number(payload.year) || new Date().getFullYear();
    const unit = goal.unit || "units";
    const { users, elapsed, daysLeft } = enrichUsers(goal, year);
    const T = users.reduce((a, u) => a + u.t, 0);
    const P = users.reduce((a, u) => a + u.p, 0);
    const expT = T * elapsed;
    const withGoal = users.filter((u) => u.t > 0);
    const met = withGoal.filter((u) => u.p >= u.t).length;
    const onPace = withGoal.filter((u) => u.status === "On pace" || u.status === "Goal met").length;

    const asOf = payload.as_of ? new Date(payload.as_of).toLocaleString() : "—";
    els.meta.textContent = `HubSpot goals as of ${asOf} · source ${payload.source || "sql"} · ${goal.name}`;

    els.kpiRow.innerHTML = [
      metric(`Team goal, ${year}`, `${fmtNum(T)} ${unit}`, goal.name),
      metric(
        "Progress to date",
        `${fmtNum(P)} ${unit}`,
        `${T ? Math.round((P / T) * 100) : 0}% of the goal`,
        P >= expT * 0.95 ? "" : "dgs-v2-metric--warn"
      ),
      metric(
        "Where pace says we should be",
        `${fmtNum(Math.round(expT))} ${unit}`,
        `${Math.round(elapsed * 100)}% of the year gone · ${
          P - expT >= 0
            ? `${fmtNum(Math.round(P - expT))} ahead`
            : `${fmtNum(Math.round(expT - P))} behind`
        }`
      ),
      metric("Left to reach the goal", `${fmtNum(Math.max(0, T - P))} ${unit}`, `${daysLeft} day${daysLeft === 1 ? "" : "s"} left in ${year}`),
      metric("Reps on pace or done", `${onPace} of ${withGoal.length}`, `${met} already met their goal`),
    ].join("");

    const sorted = users.slice().sort((a, b) => (b.t > 0) - (a.t > 0) || (b.pct || 0) - (a.pct || 0) || b.p - a.p);

    const teams = {};
    for (const u of users) {
      const k = u.team || "No team";
      const t = (teams[k] = teams[k] || { t: 0, p: 0, n: 0 });
      t.t += u.t;
      t.p += u.p;
      t.n++;
    }

    const months = {};
    let hasMonths = false;
    for (const u of goal.users || []) {
      for (const [m, v] of Object.entries(u.months || {})) {
        hasMonths = true;
        const x = (months[m] = months[m] || { t: 0, p: 0 });
        x.t += v.target || 0;
        x.p += v.progress || 0;
      }
    }

    const excluded = payload.excluded_inactive || [];

    let html = `<section class="dgs-goals-section"><h2>By rep</h2>
      <div class="dgs-v2-table-wrap"><table class="dgs-goals-table"><thead><tr>
        <th>Rep</th><th>Team</th><th class="num">Goal</th><th class="num">Progress</th><th class="num">% of goal</th>
        <th>Progress against goal <span style="font-weight:400;text-transform:none">(line = today's pace)</span></th>
        <th class="num">vs pace</th><th class="num">Left to goal</th><th class="num">Year-end at this rate</th><th>Status</th>
      </tr></thead><tbody>`;
    for (const u of sorted) {
      html += `<tr>
        <td><strong>${esc(u.name)}</strong></td>
        <td>${esc(u.team || "—")}</td>
        <td class="num">${u.t ? fmtNum(u.t) : "—"}</td>
        <td class="num">${fmtNum(u.p)}</td>
        <td class="num"><strong>${u.pct == null ? "—" : Math.round(u.pct * 100) + "%"}</strong></td>
        <td>${barHtml(u, unit)}</td>
        <td class="num ${!u.t ? "" : u.gapPace >= 0 ? "dgs-goals-good" : "dgs-goals-bad"}">${
          !u.t ? "—" : (u.gapPace >= 0 ? "+" : "−") + fmtNum(Math.abs(Math.round(u.gapPace)))
        }</td>
        <td class="num">${u.t ? fmtNum(u.left) : "—"}</td>
        <td class="num">${
          u.proj == null || !u.t
            ? "—"
            : `${fmtNum(Math.round(u.proj))} <span style="color:var(--dgs-v2-muted,#8b93a7)">(${Math.round((u.proj / u.t) * 100)}%)</span>`
        }</td>
        <td class="${statusClass(u.status)}">${esc(u.status)}</td>
      </tr>`;
    }
    html += `<tr style="font-weight:700"><td>Team</td><td></td><td class="num">${fmtNum(T)}</td><td class="num">${fmtNum(P)}</td>
      <td class="num">${T ? Math.round((P / T) * 100) : 0}%</td><td>${barHtml({ t: T, p: P, exp: expT, elapsed }, unit)}</td>
      <td class="num ${P - expT >= 0 ? "dgs-goals-good" : "dgs-goals-bad"}">${
        (P - expT >= 0 ? "+" : "−") + fmtNum(Math.abs(Math.round(P - expT)))
      }</td><td class="num">${fmtNum(Math.max(0, T - P))}</td>
      <td class="num">${elapsed > 0.05 ? fmtNum(Math.round(P / elapsed)) : "—"}</td><td></td></tr>`;
    html += `</tbody></table></div></section>`;

    html += `<div class="dgs-goals-grid2 dgs-goals-section">
      <section><h2>By team</h2>
        <div class="dgs-v2-table-wrap"><table class="dgs-goals-table"><thead><tr>
          <th>Team</th><th class="num">Reps</th><th class="num">Goal</th><th class="num">Progress</th><th class="num">% of goal</th><th class="num">vs pace</th>
        </tr></thead><tbody>`;
    for (const [k, t] of Object.entries(teams).sort((a, b) => b[1].t - a[1].t)) {
      const gap = t.p - t.t * elapsed;
      html += `<tr><td><strong>${esc(k)}</strong></td><td class="num">${t.n}</td><td class="num">${fmtNum(t.t)}</td>
        <td class="num">${fmtNum(t.p)}</td><td class="num">${t.t ? Math.round((t.p / t.t) * 100) + "%" : "—"}</td>
        <td class="num ${!t.t ? "" : gap >= 0 ? "dgs-goals-good" : "dgs-goals-bad"}">${
          !t.t ? "—" : (gap >= 0 ? "+" : "−") + fmtNum(Math.abs(Math.round(gap)))
        }</td></tr>`;
    }
    html += `</tbody></table></div></section><section><h2>Month by month</h2>`;
    if (hasMonths) {
      html += `<div class="dgs-v2-table-wrap" style="max-height:280px"><table class="dgs-goals-table"><thead><tr>
        <th>Month</th><th class="num">Goal</th><th class="num">Progress</th><th class="num">% of goal</th>
      </tr></thead><tbody>`;
      for (const m of Object.keys(months).sort()) {
        const row = months[m];
        html += `<tr><td>${esc(prettyMonth(m))}</td><td class="num">${fmtNum(row.t)}</td><td class="num">${fmtNum(row.p)}</td>
          <td class="num ${!row.t ? "" : row.p >= row.t ? "dgs-goals-good" : "dgs-goals-bad"}">${
            row.t ? Math.round((row.p / row.t) * 100) + "%" : "—"
          }</td></tr>`;
      }
      html += `</tbody></table></div>`;
    } else {
      html += `<p class="dgs-goals-note">No monthly targets in the SQL goals feed for this year.</p>`;
    }
    html += `</section></div>`;

    if (excluded.length) {
      html += `<section class="dgs-goals-section"><h2>Excluded (inactive employees)</h2>
        <div class="dgs-v2-table-wrap"><table class="dgs-goals-table"><thead><tr>
          <th>Rep</th><th>Team</th><th class="num">Goal</th><th class="num">Progress</th>
        </tr></thead><tbody>`;
      for (const u of excluded) {
        html += `<tr><td>${esc(u.name)}</td><td>${esc(u.team || "—")}</td>
          <td class="num">${fmtNum(u.target)}</td><td class="num">${fmtNum(u.progress)}</td></tr>`;
      }
      html += `</tbody></table></div>
        <p class="dgs-goals-note">These HubSpot goal rows stay in SQL but do not count in team totals (employee not active).</p></section>`;
    }

    html += `<p class="dgs-goals-note"><strong>How to read it.</strong> Goal and progress are HubSpot's own numbers for "${esc(goal.name)}", in ${esc(unit)}. Pace is the goal multiplied by the share of the year gone (${Math.round(elapsed * 100)}% today): at or above 95% of that is "on pace", 75% to 95% is "behind pace", lower is "well behind". "Year-end at this rate" stretches progress so far over the full year.</p>`;

    els.body.innerHTML = html;
  }

  function metric(label, value, sub, cls) {
    return `<div class="dgs-v2-metric ${cls || ""}">
      <div class="dgs-v2-metric-label">${esc(label)}</div>
      <div class="dgs-v2-metric-value">${value}</div>
      <div class="dgs-v2-metric-sub">${esc(sub || "")}</div>
    </div>`;
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function init() {
    showError("");
    try {
      const data = await api("/api/sales/goals");
      render(data);
    } catch (err) {
      els.meta.textContent = "";
      els.kpiRow.innerHTML = "";
      els.body.innerHTML = "";
      showError(err.message || String(err));
    }
  }

  window.SalesGoals = { init };
})();
