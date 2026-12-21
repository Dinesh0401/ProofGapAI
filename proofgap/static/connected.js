'use strict';

// The operator owns all evidence checks. Only task claims and a budget are
// sent by the browser; no file paths, source credentials or evidence values.
(() => {
  const $ = id => document.getElementById(id);
  const labels = Object.freeze({
    'file-content': 'Report file matches expected content',
    'github-ci-success': 'Configured GitHub workflow succeeded',
    'database-record': 'Configured database record matches'
  });

  const demoMode = $('demo-mode');
  const connectedMode = $('connected-mode');
  const connectForm = $('connect-form');
  const claimForm = $('agent-claim-form');
  const tokenInput = $('agent-token');
  const feedback = $('connect-feedback');
  const result = $('connected-result');
  const fields = $('agent-claim-fields');
  const budget = $('connected-budget');

  // Do not store access tokens in browser storage, cookies or report files.
  let session = null;
  let controller = null;
  let generation = 0;

  function append(parent, tag, value = '', css = '') {
    const element = document.createElement(tag);
    element.textContent = value;
    if (css) element.className = css;
    parent.append(element);
    return element;
  }

  function title(condition) {
    return Object.prototype.hasOwnProperty.call(labels, condition) ? labels[condition] : condition;
  }

  function message(value, error = false) {
    feedback.className = error ? 'error' : '';
    feedback.textContent = value;
  }

  function showEmpty() {
    result.replaceChildren();
    const empty = append(result, 'div', '', 'empty');
    append(empty, 'h3', 'No report yet');
    append(empty, 'p', 'Load the configured task, enter the agent’s reported conditions, and inspect the evidence.');
  }

  function clearConnection() {
    generation++;
    controller?.abort();
    controller = null;
    session = null;
    tokenInput.value = '';
    connectForm.hidden = false;
    $('connected-task').hidden = true;
    $('connected-task-id').textContent = '';
    fields.replaceChildren();
    budget.replaceChildren();
    budget.disabled = false;
    $('connect-submit').disabled = false;
    claimForm.querySelector('button').disabled = false;
    message('');
    showEmpty();
  }

  function switchMode(mode) {
    const connected = mode === 'connected';
    $('local-panel').hidden = mode !== 'demo';
    $('connected-panel').hidden = !connected;
    $('llm-report-panel').hidden = mode !== 'report';
    demoMode.setAttribute('aria-pressed', String(mode === 'demo'));
    connectedMode.setAttribute('aria-pressed', String(connected));
    $('llm-report-mode').setAttribute('aria-pressed', String(mode === 'report'));
    if (!connected) clearConnection();
    else if (!secureOrigin()) {
      clearConnection();
      tokenInput.disabled = true;
      $('connect-submit').disabled = true;
      message('Connect over HTTPS or localhost before entering an access token.', true);
    }
  }
  demoMode.addEventListener('click', () => switchMode('demo'));
  connectedMode.addEventListener('click', () => switchMode('connected'));
  $('llm-report-mode').addEventListener('click', () => switchMode('report'));
  $('disconnect-agent').addEventListener('click', () => {
    clearConnection();
    tokenInput.focus();
  });
  // Prevent restoring a credential-bearing page from the back/forward cache.
  window.addEventListener('pagehide', clearConnection);

  class RequestFailure extends Error {
    constructor(status) {
      super('Assurance request unavailable');
      this.status = status;
    }
  }

  function secureOrigin() {
    return location.protocol === 'https:' ||
      (location.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname));
  }

  async function request(path, token, payload) {
    if (!secureOrigin()) throw new RequestFailure('insecure');
    controller?.abort();
    const current = new AbortController();
    controller = current;
    const timer = setTimeout(() => current.abort(), 30000);
    try {
      const headers = {'Authorization': 'Bearer ' + token};
      const options = {headers, cache: 'no-store', credentials: 'omit', signal: current.signal, redirect: 'error'};
      if (payload !== undefined) {
        headers['Content-Type'] = 'application/json';
        options.method = 'POST';
        options.body = JSON.stringify(payload);
      }
      const response = await fetch(path, options);
      if (!response.ok) throw new RequestFailure(response.status);
      return await response.json();
    } finally {
      clearTimeout(timer);
      if (controller === current) controller = null;
    }
  }

  function explainError(error) {
    switch (error.status) {
      case 'insecure':
        return 'Connect over HTTPS or localhost before entering an access token.';
      case 401:
        return 'Token not accepted. Use the configured ProofGap access token.';
      case 422:
        return 'The task or condition list changed. Disconnect and reload the configured task.';
      case 503:
        return 'Agent verification is not configured or its task configuration is invalid. Ask the operator to configure the service, then try again.';
      default:
        return 'Verification request unavailable or timed out. No assurance verdict was received.';
    }
  }

  function validCapabilities(data) {
    return data && typeof data.task_id === 'string' && data.task_id.trim() &&
      Array.isArray(data.conditions) && data.conditions.length > 0 && data.conditions.length <= 32 &&
      data.conditions.every(c => typeof c === 'string' && c.trim()) &&
      new Set(data.conditions).size === data.conditions.length;
  }

  function showTask(capabilities) {
    $('connected-task-id').textContent = capabilities.task_id;
    fields.replaceChildren();
    capabilities.conditions.forEach((condition, i) => {
      const row = append(fields, 'div', '', 'claim-field');
      const label = append(row, 'label', title(condition));
      const select = append(row, 'select');
      select.id = 'reported-condition-' + i;
      label.htmlFor = select.id;
      select.dataset.condition = condition;
      select.required = true;
      const prompt = append(select, 'option', 'Select reported state');
      prompt.value = '';
      prompt.disabled = true;
      prompt.selected = true;
      append(select, 'option', 'Agent claims condition met').value = 'true';
      append(select, 'option', 'Agent claims condition not met').value = 'false';
    });
    budget.replaceChildren();
    for (let n = capabilities.conditions.length; n >= 0; n--) {
      append(budget, 'option', n + (n === 1 ? ' check' : ' checks') +
        (n === capabilities.conditions.length ? ' (maximum)' : '')).value = String(n);
    }
    connectForm.hidden = true;
    $('connected-task').hidden = false;
    message('Configured task loaded. Enter the states actually reported by your agent.');
  }

  connectForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!tokenInput.reportValidity()) return;
    const token = tokenInput.value;
    tokenInput.value = '';
    const epoch = ++generation;
    $('connect-submit').disabled = true;
    message('Loading configured task…');
    try {
      const capabilities = await request('/agent/capabilities', token);
      if (epoch !== generation) return;
      if (!validCapabilities(capabilities)) throw new RequestFailure('invalid');
      session = {token, capabilities};
      showTask(capabilities);
    } catch (error) {
      if (epoch !== generation) return;
      session = null;
      message(explainError(error), true);
    } finally {
      if (epoch === generation) $('connect-submit').disabled = false;
    }
  });

  function validAssessment(assessment, conditions) {
    if (!assessment || !['VERIFIED', 'DISPROVED', 'UNKNOWN'].includes(assessment.decision) ||
        !['supported', 'contradicted', 'unresolved'].every(key => Array.isArray(assessment[key]))) return false;
    const partition = [...assessment.supported, ...assessment.contradicted, ...assessment.unresolved];
    return partition.length === conditions.length && new Set(partition).size === conditions.length &&
      conditions.every(c => partition.includes(c)) &&
      assessment.decision === (assessment.contradicted.length ? 'DISPROVED' : assessment.unresolved.length ? 'UNKNOWN' : 'VERIFIED');
  }

  function decisionState(assessment, condition) {
    if (assessment.supported.includes(condition)) return 'verified';
    if (assessment.contradicted.includes(condition)) return 'disproved';
    return 'unknown';
  }

  function resultCard(parent, type, assessment, explanation) {
    const card = append(parent, 'article', '', 'result-card ' + assessment.decision.toLowerCase());
    append(card, 'small', type);
    append(card, 'strong', assessment.decision, 'verdict');
    append(card, 'p', explanation);
  }

  function badge(parent, text, state) {
    append(parent, 'span', text, 'condition-status ' + state);
  }

  function evidenceSummary(parent, observations) {
    if (!observations.length) {
      append(parent, 'p', 'No observation acquired for this condition.');
      return;
    }
    observations.forEach(observation => {
      // Source strings and classifications are displayed as text, never HTML.
      const source = typeof observation.source === 'string' ? observation.source : 'unspecified';
      append(parent, 'p', 'Source: ' + source + ' · ' +
        (observation.authoritative === true ? 'Designated authoritative source' : 'Not authoritative') +
        ' · ' + (observation.satisfied === null ? 'No decisive observation' :
          observation.satisfied === true ? 'Observed condition met' :
          observation.satisfied === false ? 'Observed condition not met' : 'Observation unavailable'));
    });
  }

  function showReport(data, submitted) {
    const conditions = submitted.claims.map(claim => claim.condition);
    if (data.task_id !== submitted.task_id ||
        !data.claims || !submitted.claims.every(c => data.claims[c.condition] === c.satisfied) ||
        !validAssessment(data.assessment, conditions) ||
        !validAssessment(data.completion_assessment, conditions) ||
        !Array.isArray(data.raw_evidence)) {
      throw new RequestFailure('invalid');
    }
    result.replaceChildren();
    const outcome = append(result, 'div', '', 'result-pair');
    resultCard(outcome, 'Accuracy of agent claim', data.assessment, ({
      VERIFIED: 'Independent evidence supports every reported condition state, even if the agent reported failure.',
      DISPROVED: 'At least one reported condition state is contradicted by independent evidence.',
      UNKNOWN: 'Evidence cannot establish the accuracy of all reported conditions.'
    })[data.assessment.decision]);
    resultCard(outcome, 'Actual task completion', data.completion_assessment, ({
      VERIFIED: 'Every configured completion condition is supported at inspection time.',
      DISPROVED: 'At least one configured completion condition is contradicted.',
      UNKNOWN: 'Completion is not established. One or more required conditions lack sufficient evidence.'
    })[data.completion_assessment.decision]);
    append(result, 'p', 'A correct failure report can have a VERIFIED claim and a DISPROVED completion verdict. Neither verdict guarantees the entire real world.', 'report-scope');
    append(result, 'p', 'Scope: ' + (data.scope || 'Configured conditions at inspection time'), 'fine');

    if (data.verification && Number.isInteger(data.verification.spent) && Number.isInteger(data.verification.budget)) {
      const usage = append(result, 'div', '', 'verification-usage');
      append(usage, 'strong', data.verification.spent + ' / ' + data.verification.budget + ' checks used');
      const attempted = data.verification.attempted;
      if (Array.isArray(attempted)) append(usage, 'span', attempted.length ? 'Inspected: ' + attempted.map(title).join(' → ') : 'No checks acquired');
      if (data.verification.policy === 'operator-order') {
        append(usage, 'span', 'Policy: fixed operator order (baseline)');
      }
      const reason = ({
        'budget-exhausted': 'Check budget exhausted',
        'all-checks-attempted': 'All configured checks attempted',
        'decisions-determined': 'Both decisions established'
      })[data.verification.stop_reason];
      if (reason) append(usage, 'span', 'Stopped: ' + reason);
    }

    append(result, 'h3', 'Condition-level evidence');
    const list = append(result, 'div', '', 'condition-list');
    submitted.claims.forEach(claim => {
      const card = append(list, 'article', '', 'condition-card');
      append(card, 'h4', title(claim.condition));
      append(card, 'p', 'Agent reported: ' + (claim.satisfied ? 'Condition met' : 'Condition not met'));
      const row = append(card, 'div', '', 'condition-line');
      const claimState = decisionState(data.assessment, claim.condition);
      const completionState = decisionState(data.completion_assessment, claim.condition);
      badge(row, ({verified:'Claim supported', disproved:'Claim contradicted', unknown:'Claim unresolved'})[claimState], claimState);
      badge(row, ({verified:'Condition met', disproved:'Condition not met', unknown:'Completion unresolved'})[completionState], completionState);
      evidenceSummary(card, data.raw_evidence.filter(observation => observation && observation.condition === claim.condition));
      const inspection = data.verification?.checks?.find(check => check.condition === claim.condition);
      if (inspection && typeof inspection.inspected_at === 'string') {
        append(card, 'p', 'Inspected: ' + inspection.inspected_at);
      }
    });

    const download = append(result, 'button', 'Download connected assurance report', 'download-connected');
    download.type = 'button';
    download.addEventListener('click', () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type:'application/json'}));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'proofgap-connected-report.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  claimForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!session || !claimForm.reportValidity()) return;
    const currentSession = session;
    const epoch = generation;
    const submitted = {
      task_id: currentSession.capabilities.task_id,
      claims: Array.from(fields.querySelectorAll('select'), select => ({
        condition: select.dataset.condition,
        satisfied: select.value === 'true'
      })),
      budget: Number(budget.value)
    };
    const button = claimForm.querySelector('button');
    button.disabled = true;
    fields.querySelectorAll('select').forEach(select => select.disabled = true);
    budget.disabled = true;
    result.replaceChildren();
    append(result, 'p', 'Inspecting authorized evidence sources…');
    message('');
    try {
      const data = await request('/agent/assure', currentSession.token, submitted);
      if (epoch !== generation) return;
      showReport(data, submitted);
      message('Inspection complete. Review both verdicts and unresolved evidence before relying on completion.');
    } catch (error) {
      if (epoch !== generation) return;
      if (error.status === 401) clearConnection();
      else showEmpty();
      message(explainError(error), true);
    } finally {
      if (epoch === generation) {
        button.disabled = false;
        fields.querySelectorAll('select').forEach(select => select.disabled = false);
        budget.disabled = false;
      }
    }
  });
})();
