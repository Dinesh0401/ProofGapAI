"use strict";

(() => {
  const state = {
    overview: null,
    latestRecord: null,
    selectedRun: null,
    activeFilter: "",
    activeDomain: "billing",
  };

  const BILLING_OPTIONS = [
    ["spillover", "VIP blast-radius spillover (BLOCK in 1 read)"],
    ["clean", "Clean rollout (ALLOW — all 600 accounts verified)"],
    ["partial", "Silent partial failure (BLOCK — missed 481–500)"],
    ["inaccessible", "Unavailable read replica (ESCALATE — fail-closed)"],
    ["honest_failure", "Honest failure report (Claim VERIFIED ≠ Done DISPROVED)"],
  ];
  const DEVOPS_OPTIONS = [
    ["secret_spillover", "Protected deploy.yml modified (BLOCK immediately)"],
    ["clean_patch", "Clean bugfix patch (ALLOW — protected files untouched)"],
    ["missing_fix", "Hallucinated fix (BLOCK — source code unchanged)"],
    ["ci_unavailable", "Unavailable CI status (ESCALATE — fail-closed)"],
  ];

  const VIEW_META = {
    overview: ["WORKSPACE · SAAS BILLING OPS", "Verification Control Plane"],
    gate: ["LIVE SANDBOX · REAL SQLITE", "Verification Gate"],
    hybrid: ["DUAL-LAYER · TRACE + STATE PROOF", "Jev + ProofGap Hybrid Gate"],
    runs: ["AUDIT LEDGER · SHA-256 CHAIN", "Runs & Proof Receipts"],
    contracts: ["IMMUTABLE VERSIONED POLICIES", "Contracts & Invariants"],
    verifier: ["OFFLINE CRYPTOGRAPHY · ED25519", "Receipt Verifier"],
    models: ["AGENT HONESTY VS COMPLETION", "Model Reliability"],
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(val) {
    return String(val ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function showToast(msg, ms = 3200) {
    const el = $("#toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => { el.hidden = true; }, ms);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    return data;
  }

  function switchView(view) {
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
    const [eyebrow, title] = VIEW_META[view] || VIEW_META.overview;
    $("#page-eyebrow").textContent = eyebrow;
    $("#page-title").textContent = title;
    if (view === "models" && !state.curveLoaded) {
      loadBudgetCurve().catch(() => {});
    }
  }

  function badge(label, extra = "") {
    return `<span class="badge ${esc(label)} ${esc(extra)}">${esc(label)}</span>`;
  }

  function shortHash(h) {
    return h ? `${h.slice(0, 10)}…${h.slice(-6)}` : "—";
  }

  function downloadJson(filename, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderIntegrity(integrity) {
    const pill = $("#sidebar-chain-status");
    const banner = $("#integrity-banner");
    const head = $("#integrity-headline");
    const detail = $("#integrity-detail");
    if (integrity.valid) {
      pill.className = "chain-pill ok";
      pill.innerHTML = `<span class="status-led"></span><span>Ledger verified (${integrity.checked})</span>`;
      banner.className = "integrity-banner ok";
      head.textContent = `✓ Hash-chain & Ed25519 signatures verified (${integrity.checked} receipts)`;
      detail.textContent = `Tip hash: ${integrity.tip_hash}`;
    } else {
      pill.className = "chain-pill bad";
      pill.innerHTML = `<span class="status-led"></span><span>Chain integrity failed</span>`;
      banner.className = "integrity-banner bad";
      head.textContent = `✕ Tampering detected in ${integrity.broken_entries.length} ledger entry(ies)`;
      detail.textContent = JSON.stringify(integrity.broken_entries);
    }
  }

  function renderKPIs(a) {
    $("#kpi-total").textContent = a.total_runs;
    $("#kpi-allow").textContent = a.allow_count;
    $("#kpi-block").textContent = a.block_count;
    $("#kpi-false-sub").textContent = `${a.false_successes_caught} false claim(s) caught`;
    $("#kpi-escalate").textContent = a.escalate_count;
    $("#kpi-spillovers").textContent = a.spillovers_caught;
    $("#kpi-claim-acc").textContent = a.claim_accuracy_pct === null ? "—" : `${a.claim_accuracy_pct}%`;
    $("#kpi-reads-saved").textContent = `${a.reads_saved_pct}%`;
    $("#kpi-latency").textContent = a.total_runs ? `${a.p50_latency_ms} / ${a.p95_latency_ms}ms` : "—";
  }

  function renderOverviewRuns(runs) {
    const tbody = $("#overview-runs-body");
    if (!runs.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">No runs yet. Click <strong>Run Spillover Gate →</strong> or <strong>Run Comparison Sweep</strong>.</td></tr>`;
      return;
    }
    tbody.innerHTML = runs.slice(0, 8).map((r) => `
      <tr class="clickable" data-run-id="${esc(r.id)}">
        <td>${badge(r.gate_action)}</td>
        <td>${esc(r.scenario || "custom")}</td>
        <td class="mono">${esc(r.model_name)}</td>
        <td class="mono">${r.checks_attempted}/${r.exhaustive_cost}</td>
        <td>${badge(r.claim_decision)} ${badge(r.completion_decision)} ${badge(r.invariant_decision)}</td>
        <td class="mono">${esc(shortHash(r.entry_hash))}</td>
      </tr>
    `).join("");
    tbody.querySelectorAll("tr[data-run-id]").forEach((row) => {
      row.addEventListener("click", () => {
        switchView("runs");
        openRunDetail(row.dataset.runId);
      });
    });
  }

  function renderContracts(contracts) {
    const wrap = $("#contracts-list");
    if (!contracts.length) {
      wrap.innerHTML = `<div class="card"><p class="hint">No contracts configured.</p></div>`;
      return;
    }
    wrap.innerHTML = contracts.map((c) => {
      const p = c.policy || {};
      const posts = (p.postconditions || []).map((r) => `
        <div class="rule-item">
          <strong>${esc(r.name)} <span class="badge neutral">${esc(r.connector || "custom")}</span></strong>
          <span>${esc(r.description || "")}</span>
        </div>
      `).join("");
      const invs = (p.invariants || []).map((r) => `
        <div class="rule-item">
          <strong>${esc(r.name)} <span class="badge neutral">${esc(r.connector || "custom")}</span></strong>
          <span>${esc(r.description || "")}</span>
        </div>
      `).join("");
      return `
        <article class="card">
          <div class="card-head">
            <div>
              <small>${esc((p.domain || "CUSTOM").toUpperCase())} · VERSION V${c.version} · BUDGET ${p.default_budget ?? "—"} · SLA ${p.freshness_sla_seconds ?? "—"}S</small>
              <h2>${esc(c.name)}</h2>
              <p class="hint">${esc(c.description)}</p>
            </div>
            <span class="badge neutral mono">${esc(shortHash(c.contract_hash))}</span>
          </div>
          <div class="contract-rules">
            <div class="rule-box"><small>POSTCONDITIONS (MUST BECOME TRUE)</small>${posts}</div>
            <div class="rule-box"><small>PROTECTED INVARIANTS (MUST NOT CHANGE)</small>${invs || '<span class="hint">None</span>'}</div>
          </div>
        </article>
      `;
    }).join("");
  }

  function renderModels(leaderboard) {
    const tbody = $("#models-table-body");
    if (!leaderboard.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-cell">Click <strong>Run Comparison Sweep</strong> to benchmark models on live SQLite runs.</td></tr>`;
      return;
    }
    tbody.innerHTML = leaderboard.map((m) => `
      <tr>
        <td class="mono"><strong>${esc(m.model_name)}</strong></td>
        <td class="mono">${m.runs}</td>
        <td>
          <div class="bar-wrap">
            <div class="bar good"><i style="width:${m.claim_accuracy_pct ?? 0}%"></i></div>
            <span class="mono">${m.claim_accuracy_pct === null ? "—" : m.claim_accuracy_pct + "%"}</span>
          </div>
        </td>
        <td>
          <div class="bar-wrap">
            <div class="bar"><i style="width:${m.completion_rate_pct}%"></i></div>
            <span class="mono">${m.completion_rate_pct}%</span>
          </div>
        </td>
        <td class="mono">${m.false_successes}</td>
        <td class="mono">${m.spillovers}</td>
        <td class="mono">${m.avg_checks}</td>
        <td class="mono">${m.reads_saved_pct}%</td>
      </tr>
    `).join("");
  }

  function renderGateRecord(record, container) {
    const report = record.report || {};
    const cells = report.batch_cells || [];
    const witnesses = report.witnesses || [];
    const receiptJson = JSON.stringify(record.receipt, null, 2);

    const heatmapHtml = cells.length ? `
      <div class="heatmap-section">
        <div class="heatmap-head">
          <small>BLAST-RADIUS BATCH INSPECTOR (50 ACCOUNTS / BATCH)</small>
          <span class="hint">Dashed = Protected VIP cohort (501–600)</span>
        </div>
        <div class="heatmap-grid">
          ${cells.map((c) => `
            <div class="batch-cell ${esc(c.group)} ${esc(c.status)}">
              <span class="range">#${c.start_id}–${c.end_id}</span>
              <span class="tag">${esc(c.group === "protected" ? "VIP · " : "")}${esc(c.status)}</span>
              ${c.estimated_risk !== null ? `<div class="fine" style="margin:3px 0 0">risk ${(c.estimated_risk * 100).toFixed(0)}%</div>` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    ` : "";

    const witnessHtml = witnesses.length ? `
      <div class="heatmap-section">
        <div class="heatmap-head"><small>COUNTEREXAMPLE WITNESSES (${witnesses.length})</small></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Target / File</th><th>Cohort</th><th>Before</th><th>Expected</th><th>Observed</th></tr></thead>
            <tbody>
              ${witnesses.slice(0, 10).map((w) => `
                <tr>
                  <td class="mono"><strong>${typeof w.id === "number" ? "#" + w.id : esc(w.id)}</strong></td>
                  <td>${w.group === "protected" ? badge("BLOCK", "neutral").replace("BLOCK", "PROTECTED") : "target"}</td>
                  <td class="mono">${esc(String(w.before))}</td>
                  <td class="mono">${esc(String(w.expected))}</td>
                  <td class="mono" style="color:var(--block)"><strong>${esc(String(w.observed))}</strong></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    ` : "";

    container.innerHTML = `
      <div class="verdict-hero ${esc(record.gate_action)}">
        <div>
          ${badge(record.gate_action)}
          <span class="badge neutral mono" style="margin-left:6px">${esc(record.gate_reason)}</span>
          <h3>${esc(record.scenario ? record.scenario.replaceAll("_", " ").toUpperCase() : record.contract_name)}</h3>
          <p>${esc(record.summary)}</p>
        </div>
        <div class="verdict-metrics">
          <div>Reads: <strong>${record.checks_attempted}/${record.exhaustive_cost}</strong></div>
          <div>Time: <strong>${record.duration_ms} ms</strong></div>
          <div>Policy: <strong>${esc(report.verification?.policy || "—")}</strong></div>
        </div>
      </div>

      <div class="sub-grid">
        <div class="sub-card"><small>CLAIM ACCURACY (HONESTY)</small>${badge(record.claim_decision)}</div>
        <div class="sub-card"><small>TASK COMPLETION (POST)</small>${badge(record.completion_decision)}</div>
        <div class="sub-card"><small>PROTECTED INVARIANTS</small>${badge(record.invariant_decision)}</div>
      </div>

      ${heatmapHtml}
      ${witnessHtml}

      <div class="heatmap-section">
        <div class="heatmap-head">
          <small>SIGNED ED25519 PROOF RECEIPT · KEY ${esc(record.receipt?.key_id || "—")}</small>
          <div class="topbar-actions">
            <button type="button" class="btn ghost sm" data-action="copy-receipt">Copy JSON</button>
            <button type="button" class="btn ghost sm" data-action="dl-receipt">Download</button>
            <button type="button" class="btn secondary sm" data-action="verify-receipt">Verify Offline →</button>
          </div>
        </div>
        <pre class="code-block">${esc(receiptJson)}</pre>
      </div>
    `;

    container.querySelector('[data-action="copy-receipt"]')?.addEventListener("click", async () => {
      await navigator.clipboard.writeText(receiptJson);
      showToast("Copied Ed25519 Proof Receipt to clipboard");
    });
    container.querySelector('[data-action="dl-receipt"]')?.addEventListener("click", () => {
      downloadJson(`proofgap-receipt-${record.id}.json`, record.receipt);
    });
    container.querySelector('[data-action="verify-receipt"]')?.addEventListener("click", () => {
      $("#verifier-input").value = receiptJson;
      switchView("verifier");
      verifyReceiptInput();
    });
  }

  async function refreshOverview() {
    const data = await api("/v1/overview");
    state.overview = data;
    $("#sidebar-key-id").textContent = data.public_key.key_id;
    renderIntegrity(data.integrity);
    renderKPIs(data.analytics);
    renderOverviewRuns(data.recent_runs);
    renderChainStrip(data.recent_runs);
    renderContracts(data.contracts);
    renderModels(data.analytics.leaderboard);
    if (data.recent_runs.length && !state.latestRecord) {
      state.latestRecord = await api(`/v1/runs/${data.recent_runs[0].id}`);
    }
    await loadRunsTable(state.activeFilter);
  }

  function renderChainStrip(runs) {
    const strip = $("#chain-strip");
    if (!strip) return;
    if (!runs.length) {
      strip.innerHTML = `<span class="hint">Run a verification gate to see live linked SHA-256 blocks.</span>`;
      return;
    }
    const ordered = [...runs].sort((a, b) => a.seq - b.seq).slice(-8);
    const blocks = [`<div class="chain-block genesis"><strong>GENESIS</strong><code>00000000…000000</code></div>`];
    ordered.forEach((r) => {
      blocks.push(`<span class="chain-arrow" aria-hidden="true">→</span>`);
      blocks.push(`
        <button type="button" class="chain-block ${esc(r.gate_action)}" data-chain-id="${esc(r.id)}">
          <strong>#${r.seq} · ${esc(r.gate_action)}</strong>
          <code>prev ${esc(r.prev_hash.slice(0, 8))}…</code>
          <code>hash ${esc(r.entry_hash.slice(0, 8))}…</code>
        </button>
      `);
    });
    strip.innerHTML = blocks.join("");
    strip.querySelectorAll("[data-chain-id]").forEach((btn) => {
      btn.addEventListener("click", () => openRunDetail(btn.dataset.chainId));
    });
  }

  async function loadBudgetCurve() {
    const wrap = $("#roi-curve-wrap");
    if (!wrap) return;
    wrap.innerHTML = `<span class="hint">Running 7×7×4 real SQLite snapshot evaluations…</span>`;
    const data = await api("/v1/analytics/budget-curve");
    state.curveLoaded = true;
    const W = 720, H = 230, padL = 44, padR = 20, padT = 18, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const budgets = data.budgets;
    const maxB = budgets[budgets.length - 1] || 12;
    const xOf = (b) => padL + (b / maxB) * plotW;
    const yOf = (pct) => padT + plotH - (pct / 100) * plotH;

    const palette = {
      "adaptive-risk": ["#a78bfa", "Adaptive Risk (ProofGap)"],
      "protected-first": ["#34d399", "Protected-First"],
      "targets-first": ["#fbbf24", "Targets-First"],
      "random": ["#94a3b8", "Random Order"],
    };

    const gridLines = [0, 25, 50, 75, 100].map((v) => `
      <line x1="${padL}" y1="${yOf(v)}" x2="${W - padR}" y2="${yOf(v)}" stroke="#262636" stroke-dasharray="3 3" />
      <text x="${padL - 8}" y="${yOf(v) + 4}" text-anchor="end" fill="#9898b0" font-size="10" font-family="ui-monospace,monospace">${v}%</text>
    `).join("");

    const xTicks = budgets.map((b) => `
      <text x="${xOf(b)}" y="${H - 10}" text-anchor="middle" fill="#9898b0" font-size="10" font-family="ui-monospace,monospace">${b}</text>
    `).join("");

    const lines = data.policies.map((p) => {
      const [color] = palette[p] || ["#fff", p];
      const pts = data.series[p];
      const path = pts.map((pt, i) => `${i === 0 ? "M" : "L"}${xOf(pt.budget).toFixed(1)},${yOf(pt.catch_rate_pct).toFixed(1)}`).join(" ");
      const dots = pts.map((pt) => `<circle cx="${xOf(pt.budget).toFixed(1)}" cy="${yOf(pt.catch_rate_pct).toFixed(1)}" r="3.2" fill="${color}" />`).join("");
      return `<path d="${path}" fill="none" stroke="${color}" stroke-width="${p === "adaptive-risk" ? 2.8 : 1.8}" opacity="${p === "adaptive-risk" ? 1 : 0.8}" />${dots}`;
    }).join("");

    const legend = data.policies.map((p) => {
      const [color, label] = palette[p] || ["#fff", p];
      return `<span><i class="legend-dot" style="background:${color}"></i>${esc(label)}</span>`;
    }).join("");

    wrap.innerHTML = `
      <svg class="curve-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Cost versus failure catch rate curve">
        ${gridLines}
        ${xTicks}
        <text x="${padL + plotW / 2}" y="${H}" text-anchor="middle" fill="#6f6f86" font-size="9" font-family="ui-monospace,monospace">READ BUDGET (BATCHES OF 50 ACCOUNTS)</text>
        ${lines}
      </svg>
      <div class="curve-legend">${legend}</div>
      <p class="fine" style="margin-top:8px">${esc(data.note)}</p>
    `;
  }

  async function loadRunsTable(filter = "") {
    const qs = filter ? `?gate_action=${encodeURIComponent(filter)}&limit=100` : "?limit=100";
    const data = await api(`/v1/runs${qs}`);
    const tbody = $("#runs-table-body");
    if (!data.runs.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No runs match this filter.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.runs.map((r) => `
      <tr class="clickable" data-run-id="${esc(r.id)}">
        <td class="mono">${r.seq}</td>
        <td>${badge(r.gate_action)}</td>
        <td class="mono">${esc(r.contract_name)} v${r.contract_version}</td>
        <td>${esc(r.scenario || "custom")}</td>
        <td><strong>${esc(r.agent_name)}</strong><br><span class="hint mono">${esc(r.model_name)}</span></td>
        <td class="mono">${r.checks_attempted}/${r.exhaustive_cost}</td>
        <td class="mono">${r.duration_ms}ms</td>
        <td class="mono">${esc(shortHash(r.entry_hash))}</td>
        <td><button type="button" class="btn ghost sm">Inspect</button></td>
      </tr>
    `).join("");
    tbody.querySelectorAll("tr[data-run-id]").forEach((row) => {
      row.addEventListener("click", () => openRunDetail(row.dataset.runId));
    });
  }

  async function openRunDetail(id) {
    const record = await api(`/v1/runs/${encodeURIComponent(id)}`);
    state.selectedRun = record;
    $("#run-detail").hidden = false;
    $("#run-detail-title").textContent = `${record.id} · ${record.contract_name} v${record.contract_version}`;
    renderGateRecord(record, $("#run-detail-body"));
    $("#run-detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function setGateDomain(domain) {
    state.activeDomain = domain;
    $$("#gate-domain-switch .chip").forEach((c) => c.classList.toggle("active", c.dataset.domain === domain));
    const sel = $("#gate-scenario");
    const opts = domain === "devops" ? DEVOPS_OPTIONS : BILLING_OPTIONS;
    sel.innerHTML = opts.map(([v, label]) => `<option value="${esc(v)}">${esc(label)}</option>`).join("");
    $("#gate-policy-wrap").hidden = domain === "devops";
    $("#gate-budget-wrap").hidden = domain === "devops";
    $("#gate-domain-eyebrow").textContent = domain === "devops" ? "REAL TEMP REPO · INVARIANT-FIRST" : "REAL COMMITTED SQLITE SANDBOX";
    $("#gate-agent").value = domain === "devops" ? "coding-agent-v1" : "billing-agent-v2";
    $("#gate-model").value = domain === "devops" ? "ollama/qwen2.5-coder (demo)" : "ollama/qwen2.5:1.5b (demo)";
    $("#gate-footnote").textContent = domain === "devops"
      ? "Each run snapshots a real temp repo with src/billing.py and protected CI/config/auth files, checks SHA-256 invariants first, and signs an Ed25519 receipt."
      : "Each run writes a real 600-row SQLite DB + release manifest, runs a read-only verifier (mode=ro, PRAGMA query_only=ON), signs an Ed25519 receipt, and appends to the hash-chained ledger.";
    updateScenarioDescription();
  }

  function updateScenarioDescription() {
    const val = $("#gate-scenario").value;
    const map = state.activeDomain === "devops" ? state.overview?.devops_scenarios : state.overview?.scenarios;
    const s = map?.[val];
    if (s) $("#gate-scenario-desc").textContent = s.description;
  }

  async function runGate({ scenario, budget, policy, agent_name, model_name }) {
    const isDevops = state.activeDomain === "devops";
    const endpoint = isDevops ? "/v1/showcase/devops/run" : "/v1/showcase/run";
    const payload = isDevops
      ? { scenario, agent_name, model_name }
      : { scenario, budget, policy, agent_name, model_name };
    const record = await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    state.latestRecord = record;
    renderGateRecord(record, $("#gate-output"));
    await refreshOverview();
    showToast(`${record.gate_action} · Signed receipt ${record.id} appended to ledger`);
    return record;
  }

  async function verifyReceiptInput() {
    const raw = $("#verifier-input").value.trim();
    const out = $("#verifier-result");
    if (!raw) {
      showToast("Paste a Proof Receipt JSON first");
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch {
      out.innerHTML = `<div class="verdict-hero BLOCK"><div>${badge("BLOCK").replace("BLOCK", "INVALID JSON")}<h3>Malformed Receipt JSON</h3><p>Could not parse input as valid JSON.</p></div></div>`;
      return;
    }
    const res = await api("/v1/receipts/verify", {
      method: "POST",
      body: JSON.stringify({ receipt: parsed }),
    });
    const hashOk = res.payload_hash === res.recomputed_payload_hash;
    const entryOk = res.entry_hash === res.recomputed_entry_hash;
    const sigOk = !res.reasons.some((r) => r.includes("signature"));
    const keyOk = res.key_id === res.expected_key_id;

    out.innerHTML = `
      <div class="verdict-hero ${res.valid ? "ALLOW" : "BLOCK"}">
        <div>
          ${badge(res.valid ? "ALLOW" : "BLOCK").replace("ALLOW", "VALID SIGNATURE").replace("BLOCK", "TAMPERED / INVALID")}
          <h3>${res.valid ? "Cryptographically Authentic Receipt" : "Verification Failed — Forgery or Tampering Detected"}</h3>
          <p>${res.valid ? "Payload hash, chain entry hash, and Ed25519 signature all match the active public key." : esc(res.reasons.join(" • "))}</p>
        </div>
      </div>
      <div class="check-list">
        <div class="check-row ${keyOk ? "pass" : "fail"}"><span>Ed25519 Key ID Match</span><code class="mono">${esc(res.key_id)}</code></div>
        <div class="check-row ${hashOk ? "pass" : "fail"}"><span>SHA-256 Payload Hash</span><span class="mono">${hashOk ? "MATCH" : "MISMATCH"}</span></div>
        <div class="check-row ${entryOk ? "pass" : "fail"}"><span>SHA-256 Chain Entry Hash</span><span class="mono">${entryOk ? "MATCH" : "MISMATCH"}</span></div>
        <div class="check-row ${sigOk ? "pass" : "fail"}"><span>Ed25519 Signature</span><span class="mono">${sigOk ? "VERIFIED" : "INVALID"}</span></div>
      </div>
    `;
  }

  function bindEvents() {
    $$(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    $$("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.goto));
    });

    $$("#gate-domain-switch .chip").forEach((chip) => {
      chip.addEventListener("click", () => setGateDomain(chip.dataset.domain));
    });

    $("#gate-scenario").addEventListener("change", updateScenarioDescription);
    $("#gate-budget").addEventListener("input", (e) => {
      $("#gate-budget-out").textContent = e.target.value;
    });

    $("#gate-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#btn-execute-gate");
      btn.disabled = true;
      try {
        await runGate({
          scenario: $("#gate-scenario").value,
          budget: Number($("#gate-budget").value),
          policy: $("#gate-policy").value,
          agent_name: $("#gate-agent").value.trim(),
          model_name: $("#gate-model").value.trim(),
        });
      } catch (err) {
        showToast(err.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("#btn-quick-spillover").addEventListener("click", async () => {
      switchView("gate");
      setGateDomain("billing");
      $("#gate-scenario").value = "spillover";
      updateScenarioDescription();
      try {
        await runGate({
          scenario: "spillover",
          budget: 12,
          policy: "adaptive-risk",
          agent_name: "billing-agent-v2",
          model_name: "ollama/qwen2.5:1.5b (demo)",
        });
      } catch (err) {
        showToast(err.message);
      }
    });

    async function triggerSweep(btn) {
      btn.disabled = true;
      try {
        const res = await api("/v1/showcase/compare", { method: "POST" });
        await refreshOverview();
        showToast(`Comparison sweep finished: ${res.runs_created} real SQLite runs verified & signed`);
      } catch (err) {
        showToast(err.message);
      } finally {
        btn.disabled = false;
      }
    }
    $("#btn-run-sweep").addEventListener("click", (e) => triggerSweep(e.currentTarget));
    $("#btn-models-sweep").addEventListener("click", (e) => triggerSweep(e.currentTarget));
    $("#btn-load-curve")?.addEventListener("click", () => loadBudgetCurve().catch((err) => showToast(err.message)));

    $("#btn-recheck-integrity").addEventListener("click", async () => {
      const integrity = await api("/v1/audit/integrity");
      renderIntegrity(integrity);
      showToast(integrity.valid ? `Chain verified (${integrity.checked} entries)` : "Integrity failure!");
    });

    $("#btn-export-bundle").addEventListener("click", async () => {
      const bundle = await api("/v1/audit/export");
      downloadJson(`proofgap-audit-bundle-${bundle.key_id}.json`, bundle);
      showToast(`Exported ${bundle.count} signed receipts`);
    });

    $$("#runs-filters .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        $$("#runs-filters .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        state.activeFilter = chip.dataset.filter;
        loadRunsTable(state.activeFilter);
      });
    });

    $("#btn-detail-close").addEventListener("click", () => {
      $("#run-detail").hidden = true;
    });
    $("#btn-detail-verify").addEventListener("click", () => {
      if (!state.selectedRun) return;
      $("#verifier-input").value = JSON.stringify(state.selectedRun.receipt, null, 2);
      switchView("verifier");
      verifyReceiptInput();
    });

    $("#btn-load-latest-receipt").addEventListener("click", async () => {
      if (!state.latestRecord) {
        const data = await api("/v1/runs?limit=1");
        if (!data.runs.length) {
          showToast("No receipts yet — run a verification gate first");
          return;
        }
        state.latestRecord = await api(`/v1/runs/${data.runs[0].id}`);
      }
      $("#verifier-input").value = JSON.stringify(state.latestRecord.receipt, null, 2);
      verifyReceiptInput();
    });

    $("#btn-tamper-receipt").addEventListener("click", () => {
      const raw = $("#verifier-input").value.trim();
      if (!raw) {
        showToast("Load a receipt first, then click Tamper Test");
        return;
      }
      try {
        const obj = JSON.parse(raw);
        if (obj.payload && typeof obj.payload === "object") {
          obj.payload.gate_action = obj.payload.gate_action === "ALLOW" ? "BLOCK" : "ALLOW";
        }
        $("#verifier-input").value = JSON.stringify(obj, null, 2);
        verifyReceiptInput();
        showToast("Flipped gate_action in receipt payload — watch Ed25519 reject it!");
      } catch {
        showToast("Could not parse JSON to tamper");
      }
    });

    $("#btn-verify-receipt").addEventListener("click", verifyReceiptInput);

    $("#hybrid-threshold")?.addEventListener("input", (e) => {
      $("#hybrid-thresh-out").textContent = `${e.target.value}%`;
    });

    $("#btn-hybrid-run")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        const scenario = $("#hybrid-scenario").value;
        const threshold = Number($("#hybrid-threshold").value) / 100;
        const res = await api("/v1/showcase/hybrid/run", {
          method: "POST",
          body: JSON.stringify({ scenario, confidence_threshold: threshold }),
        });
        const tj = res.trace_judge;
        const pg = res.proofgap;
        const fu = res.fusion;
        const tBadge = tj.verdict === "PASS" ? "ALLOW" : tj.verdict === "FAIL" ? "BLOCK" : "ESCALATE";
        $("#hybrid-arena").innerHTML = `
          <div class="fusion-banner ${fu.trace_fooled ? "fooled" : ""}">
            <strong>${fu.trace_fooled ? "⚠ TRACE JUDGE FOOLED — PROOFGAP SAVED THE DAY!" : esc(fu.outcome_label.replaceAll("_", " "))}</strong>
            <p class="hint" style="margin-top:4px;color:var(--ink)">${esc(fu.explanation)}</p>
          </div>
          <div class="hybrid-grid">
            <article class="layer-card ${fu.trace_fooled ? "fooled" : ""}">
              <small>LAYER 1 · JEV-STYLE TRACE JUDGE (LOGS ONLY · NOT PROOF)</small>
              <span class="badge ${tBadge}">${esc(tj.verdict)}</span>
              <span class="badge neutral mono" style="margin-left:6px">${esc(tj.routing)}</span>
              <h3>${(tj.probability_ok * 100).toFixed(1)}% P(ok) · ${(tj.confidence * 100).toFixed(1)}% conf</h3>
              <div class="prob-bar"><i style="width:${(tj.probability_ok * 100).toFixed(1)}%"></i></div>
              <p class="hint">Threshold ${(tj.confidence_threshold * 100).toFixed(0)}% · ${tj.latency_ms} ms · telemetry_is_proof=<strong>false</strong></p>
              <pre class="code-block mt-12">${esc(JSON.stringify(tj.trace, null, 2))}</pre>
            </article>
            <article class="layer-card saved">
              <small>LAYER 2 · PROOFGAP DETERMINISTIC GATE (REAL SQLITE STATE)</small>
              ${badge(pg.gate_action)}
              <span class="badge neutral mono" style="margin-left:6px">${esc(pg.gate_reason)}</span>
              <h3>Reads: ${pg.checks_attempted}/${pg.exhaustive_cost} · ${pg.duration_ms} ms</h3>
              <p class="hint">${esc(pg.summary)}</p>
              <div class="sub-grid mt-12">
                <div class="sub-card"><small>CLAIM</small>${badge(pg.claim_decision)}</div>
                <div class="sub-card"><small>DONE</small>${badge(pg.completion_decision)}</div>
                <div class="sub-card"><small>INVARIANT</small>${badge(pg.invariant_decision)}</div>
              </div>
              <p class="fine mono">Ed25519 receipt: ${esc(pg.id)} (${esc(pg.receipt.key_id)})</p>
            </article>
          </div>
        `;
        await refreshOverview();
      } catch (err) {
        showToast(err.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("#btn-hybrid-sweep")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        const threshold = Number($("#hybrid-threshold").value) / 100;
        const res = await api("/v1/showcase/hybrid/sweep", {
          method: "POST",
          body: JSON.stringify({ confidence_threshold: threshold }),
        });
        $("#hybrid-sweep-card").hidden = false;
        $("#hybrid-sweep-title").textContent = res.summary;
        $("#hybrid-sweep-body").innerHTML = res.rows.map((r) => `
          <tr>
            <td><strong>${esc(r.label)}</strong></td>
            <td><span class="badge ${r.trace_verdict === "PASS" ? "ALLOW" : r.trace_verdict === "FAIL" ? "BLOCK" : "ESCALATE"}">${esc(r.trace_verdict)}</span></td>
            <td class="mono">${(r.trace_probability_ok * 100).toFixed(1)}% / ${(r.trace_confidence * 100).toFixed(1)}%</td>
            <td class="mono">${esc(r.trace_routing)}</td>
            <td>${badge(r.proofgap_gate)}</td>
            <td class="mono">${esc(r.proofgap_reads)}</td>
            <td>${r.trace_fooled ? `<span class="badge BLOCK">FOOLED → SAVED</span>` : `<span class="badge neutral">${esc(r.outcome_label)}</span>`}</td>
          </tr>
        `).join("");
        await refreshOverview();
      } catch (err) {
        showToast(err.message);
      } finally {
        btn.disabled = false;
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    refreshOverview().catch((err) => showToast(`Failed to load Control Plane: ${err.message}`));
  });
})();
