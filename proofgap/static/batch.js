'use strict';
(() => {
  const get = id => document.getElementById(id);
  const button = get('audit-run'), scenario = get('audit-case');
  const budget = get('audit-budget'), output = get('audit-results');
  function add(parent, tag, text, css = '') {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = css;
    parent.append(el);
    return el;
  }
  function render(data) {
    output.replaceChildren();
    const runs = add(output, 'div', '', 'audit-results-grid');
    for (const run of data.runs) {
      const card = add(runs, 'article', '', 'audit-card');
      const adaptive = run.policy === 'adaptive-risk';
      add(card, 'h3', adaptive ? 'Adaptive risk planner' : run.policy === 'protected-first' ? 'Protected accounts first' : 'Target accounts first');
      if (adaptive) card.classList.add('adaptive-card');
      const verdict = run.assessment.decision;
      add(card, 'strong', verdict + ' · ' + run.spent + (run.spent === 1 ? ' read used' : ' reads used'), verdict);
      const strip = add(card, 'div', '', 'audit-strip');
      for (let i = 0; i < run.total_batches; i++) {
        const read = run.trace[i];
        const state = !read ? 'unchecked' : read.violations ? 'violation' : read.missing ? 'unavailable' : 'match';
        const label = !read ? 'Unchecked' : read.ids[0] + '–' + read.ids.at(-1) + ' · ' + state;
        const cell = add(strip, 'span', !read ? '–' : read.violations ? '×' : read.missing ? '?' : '✓', state);
        cell.title = label;
        cell.setAttribute('aria-label', label);
      }
      if (adaptive) {
        const details = add(card, 'details', '', 'audit-explanation');
        add(details, 'summary', 'Why were these batches checked?');
        add(details, 'p', 'A hypothetical risk model prioritizes checks; only database observations determine the verdict.');
        const list = add(details, 'ol', '');
        for (const read of run.trace) {
          const risk = read.estimated_risk === null ? 'prior mismatch: coverage fallback' :
            'estimated risk ' + (100 * read.estimated_risk).toFixed(1) + '%';
          add(list, 'li', read.ids[0] + '–' + read.ids.at(-1) + ' · ' + risk);
        }
      }
      const a = run.assessment;
      add(card, 'p', a.supported.length + ' matched · ' + a.contradicted.length + ' contradicted · ' + a.unresolved.length + ' unresolved');
      const w = run.witnesses[0];
      if (w) {
        const flag = value => value ? 'active' : 'inactive';
        add(card, 'p', 'Account ' + w.id + ' (' + w.group + ') was ' + flag(w.before) +
          '. Expected ' + flag(w.expected) + ', found ' + flag(w.observed) + '.');
        add(card, 'p', 'Stopped at the first failing batch. ' + run.witnesses.length + ' violations observed in that batch.');
      } else {
        add(card, 'p', run.stop === 'budget' ? 'Read limit reached. Increase the budget to investigate.' :
          verdict === 'UNKNOWN' ? 'A batch was inaccessible. Restore access and retry.' :
          'All 600 subscription states match the contract.');
      }
    }
    add(output, 'p', 'Blocks show inspection order. ✓ matches · × contradiction · ? unavailable · – unchecked. Each policy stops at its first counterexample.');
  }
  function reset() {
    get('audit-number').textContent = budget.value;
    output.textContent = 'Run the audit to compare these settings.';
  }
  budget.addEventListener('input', reset);
  scenario.addEventListener('change', reset);
  button.addEventListener('click', async () => {
    button.disabled = scenario.disabled = budget.disabled = true;
    output.textContent = 'Inspecting the committed snapshot…';
    try {
      const response = await fetch('/workspace/batch', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({scenario:scenario.value, budget:Number(budget.value)})});
      if (!response.ok) throw new Error();
      render(await response.json());
    } catch {
      output.textContent = 'Audit unavailable. Check the server and retry.';
    } finally {
      button.disabled = scenario.disabled = budget.disabled = false;
    }
  });
})();
