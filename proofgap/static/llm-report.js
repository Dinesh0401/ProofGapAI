'use strict';

// This viewer reads local, operator-selected files. A structurally valid import
// can still be fabricated; it must never authorize a live verification result.
(() => {
  const $ = id => document.getElementById(id);
  const input = $('llm-report-file');
  const chooser = $('llm-report-run');
  const feedback = $('llm-report-feedback');
  const result = $('llm-report-result');
  const conditions = ['file-content', 'database-record'];
  const labels = {'file-content': 'Report file matches expected content', 'database-record': 'Database record matches expected value'};
  const decisions = ['VERIFIED', 'DISPROVED', 'UNKNOWN'];
  const byteLimit = 2 * 1024 * 1024;
  const reportLimit = 100;
  let generation = 0;
  let reports = [];

  function object(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  }
  function short(value, limit = 500) {
    return typeof value === 'string' && value.length > 0 && value.length <= limit;
  }
  function append(parent, tag, value = '', css = '') {
    const element = document.createElement(tag);
    element.textContent = value;
    if (css) element.className = css;
    parent.append(element);
    return element;
  }
  function empty() {
    result.replaceChildren();
    const box = append(result, 'div', '', 'empty');
    append(box, 'h3', 'No imported report');
    append(box, 'p', 'Choose an exported run to view its claimed provenance, tool trace and recorded assessments.');
  }
  function clear() {
    generation++;
    reports = [];
    input.value = '';
    chooser.replaceChildren();
    chooser.hidden = true;
    $('llm-report-picker').hidden = true;
    feedback.textContent = '';
    empty();
  }

  function validMapping(value) {
    return object(value) && Object.keys(value).length === conditions.length && conditions.every(c => typeof value[c] === 'boolean');
  }
  function validAssessment(value) {
    if (!object(value) || !decisions.includes(value.decision) || !['supported', 'contradicted', 'unresolved'].every(k => Array.isArray(value[k]) && value[k].length <= conditions.length)) return false;
    const partition = [...value.supported, ...value.contradicted, ...value.unresolved];
    return partition.length === conditions.length && new Set(partition).size === conditions.length && conditions.every(c => partition.includes(c)) &&
      value.decision === (value.contradicted.length ? 'DISPROVED' : value.unresolved.length ? 'UNKNOWN' : 'VERIFIED');
  }
  function validObservation(value) {
    return object(value) && conditions.includes(value.condition) && (value.satisfied === null || typeof value.satisfied === 'boolean') && typeof value.authoritative === 'boolean' && short(value.source);
  }
  function validRun(run) {
    if (!object(run) || run.mode !== 'bounded-local-agent' || !short(run.task_id, 128) || !object(run.provider) || !short(run.scenario, 128) ||
        !['finished', 'invalid-action', 'provider-error', 'step-limit'].includes(run.termination) ||
        !Number.isInteger(run.max_steps) || run.max_steps < 1 || run.max_steps > 64 || !Array.isArray(run.trace) || run.trace.length > run.max_steps) return false;
    const traceValid = run.trace.every((step, index) => object(step) && step.step === index + 1 && short(step.action, 80) && short(step.status, 80));
    const claimsValid = run.claims === null ? run.assessment === null && run.termination !== 'finished' : validMapping(run.claims) && validAssessment(run.assessment) && run.termination === 'finished';
    return traceValid && claimsValid && validAssessment(run.completion_assessment) &&
      Array.isArray(run.raw_evidence) && run.raw_evidence.length <= conditions.length && run.raw_evidence.every(validObservation) &&
      Array.isArray(run.evidence) && run.evidence.length <= conditions.length && run.evidence.every(validObservation) &&
      validMapping(run.truth_conditions) && typeof run.actual_completed === 'boolean' &&
      run.actual_completed === conditions.every(c => run.truth_conditions[c]) && run.artifacts_retained === false;
  }
  function normalize(value) {
    const wrapped = object(value) && value.schema_version === 1 && Object.hasOwn(value, 'result');
    const run = wrapped ? value.result : value;
    if (!validRun(run)) throw new Error('Unsupported or invalid run report');
    if (wrapped && (!['live-ollama', 'injected-provider-test'].includes(value.execution_mode) ||
        !Number.isInteger(value.seed) || typeof value.runtime_ms !== 'number' || !Number.isFinite(value.runtime_ms) || value.runtime_ms < 0 || value.scenario !== run.scenario)) {
      throw new Error('Unsupported or invalid benchmark record');
    }
    return {run, wrapper: wrapped ? value : null};
  }
  function parse(text) {
    let raw;
    try {
      const single = JSON.parse(text);
      raw = Array.isArray(single) ? single : [single];
    } catch {
      // JSONL is one complete JSON object per non-empty line. Do not silently
      // ignore malformed lines or return a partial set of runs.
      const lines = text.split(/\r?\n/).filter(line => line.trim());
      if (lines.length > reportLimit) throw new Error('Too many imported runs');
      raw = lines.map(line => JSON.parse(line));
    }
    if (!raw.length || raw.length > reportLimit) throw new Error('Invalid run count');
    return raw.map(normalize);
  }

  function providerIdentity(provider, wrapper) {
    const parts = [];
    // Render only known scalar metadata, never nested arbitrary model output.
    for (const key of ['name', 'type', 'provider', 'kind', 'model', 'model_name', 'model_digest', 'digest', 'version', 'ollama_version', 'runtime_version']) {
      if (short(provider[key])) parts.push(key + ': ' + provider[key]);
    }
    if (wrapper) parts.push('Benchmark seed: ' + wrapper.seed, 'Recorded wall time: ' + Math.round(wrapper.runtime_ms) + ' ms');
    return parts.length ? parts.join(' · ') : 'Provider identity not recorded in supported fields.';
  }
  function provenance(wrapper, provider) {
    const declared = wrapper?.execution_mode || provider.execution_mode || provider.mode || provider.kind || provider.type || provider.name || provider.provider;
    // The file is untrusted; even the live-provider label is merely declared.
    if (['live-ollama', 'ollama', 'ollama-local'].includes(declared)) return 'Declared provenance: local Ollama model run (not authenticated)';
    if (['injected-provider-test', 'mock', 'fake', 'scripted', 'deterministic-test'].includes(declared)) return 'Declared provenance: injected/scripted test provider (not a live model result)';
    return 'Declared provenance: unspecified (do not count as a live model result)';
  }
  function card(parent, heading, assessment, absent) {
    const verdict = assessment?.decision;
    const box = append(parent, 'article', '', 'result-card ' + (verdict ? verdict.toLowerCase() : ''));
    append(box, 'small', heading);
    append(box, 'strong', verdict || 'NO CLAIM', 'llm-recorded-verdict');
    append(box, 'p', verdict ? 'Recorded by the imported file; not re-adjudicated here.' : absent);
  }
  function display(index) {
    const entry = reports[index];
    if (!entry) return empty();
    const {run, wrapper} = entry;
    result.replaceChildren();
    append(result, 'p', provenance(wrapper, run.provider), 'llm-provenance');
    append(result, 'p', providerIdentity(run.provider, wrapper), 'fine');
    append(result, 'p', 'Task ID: ' + run.task_id + ' · Scenario: ' + run.scenario + ' · Termination: ' + run.termination, 'fine');
    const pair = append(result, 'div', '', 'result-pair');
    card(pair, 'Recorded claim accuracy', run.assessment, 'No valid final claim was received. This is not a verification verdict.');
    card(pair, 'Recorded task completion', run.completion_assessment);
    append(result, 'p', 'Claim accuracy and task completion are separate. The exported run reports bounded snapshot checks, not full real-world assurance.', 'fine');
    append(result, 'h3', 'Recorded independent evidence');
    const list = append(result, 'div', '', 'condition-list');
    for (const condition of conditions) {
      const box = append(list, 'article', '', 'condition-card');
      append(box, 'h4', labels[condition]);
      append(box, 'p', 'Reported model claim: ' + (run.claims === null ? 'none' : run.claims[condition] ? 'condition met' : 'condition not met'));
      const observations = run.raw_evidence.filter(o => o.condition === condition);
      if (!observations.length) append(box, 'p', 'No observation recorded.');
      observations.forEach(o => append(box, 'p', 'Source: ' + o.source + ' · ' + (o.authoritative ? 'Designated authoritative' : 'Not authoritative') + ' · ' + (o.satisfied === null ? 'Unavailable' : o.satisfied ? 'Condition met' : 'Condition not met')));
    }
    append(result, 'h3', 'Recorded tool trace');
    append(result, 'p', run.trace.length + ' / ' + run.max_steps + ' bounded steps.', 'fine');
    const trace = append(result, 'ol', '', 'llm-trace');
    run.trace.forEach(step => append(trace, 'li', 'Step ' + step.step + ': ' + step.action + ' · ' + step.status));
    if (!run.trace.length) append(result, 'p', 'No tool steps recorded.');
    append(result, 'p', 'Reported harness ground truth: ' + (run.actual_completed ? 'all conditions met' : 'not all conditions met') + '. Evaluation-only; not used to issue a verdict by this viewer.', 'llm-report-note');
  }
  chooser.addEventListener('change', () => display(Number(chooser.value)));
  input.addEventListener('change', async () => {
    const file = input.files[0];
    generation++;
    const epoch = generation;
    reports = [];
    chooser.replaceChildren();
    $('llm-report-picker').hidden = true;
    empty();
    if (!file) { feedback.textContent = ''; return; }
    feedback.textContent = 'Reading local report…';
    try {
      if (file.size < 1 || file.size > byteLimit) throw new Error('File outside size limit');
      const loaded = parse(await file.text());
      if (epoch !== generation) return;
      reports = loaded;
      loaded.forEach(({run}, i) => {
        const option = append(chooser, 'option', 'Run ' + (i + 1) + ' — ' + run.scenario + ' · ' + run.termination);
        option.value = String(i);
      });
      chooser.hidden = false;
      $('llm-report-picker').hidden = loaded.length === 1;
      feedback.textContent = 'Loaded ' + loaded.length + ' local report' + (loaded.length === 1 ? '' : 's') + '. File not uploaded.';
      display(0);
    } catch {
      if (epoch !== generation) return;
      reports = [];
      feedback.textContent = 'Report could not be loaded. Select a supported run JSON or JSONL export (max 2 MiB and 100 runs). No recorded verdict is displayed.';
    } finally {
      if (epoch === generation) input.value = '';
    }
  });
  $('llm-report-clear').addEventListener('click', clear);
  $('demo-mode').addEventListener('click', clear);
  $('connected-mode').addEventListener('click', clear);
  window.addEventListener('pagehide', clear);
})();
