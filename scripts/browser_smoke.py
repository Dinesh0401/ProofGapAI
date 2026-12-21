"""Browser regression against an isolated real file-assurance contract."""
import contextlib
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


@contextlib.contextmanager
def configured_server():
    """Give a short-lived service its own file contract and access token."""
    with tempfile.TemporaryDirectory(prefix='proofgap-browser-') as directory:
        root = Path(directory)
        artifact = root / 'report.txt'
        expected = b'approved report'
        artifact.write_bytes(b'incorrect report')
        token = secrets.token_hex(32)
        task_id = 'browser-regression'
        # Never inherit a developer's real verification configuration.
        env = {k: v for k, v in os.environ.items() if not k.startswith('PROOFGAP_')}
        env.update(
            PROOFGAP_AGENT_TOKEN=token,
            PROOFGAP_TASK_ID=task_id,
            PROOFGAP_ROOT=str(root),
            PROOFGAP_FILE=artifact.name,
            PROOFGAP_EXPECTED_SHA256=hashlib.sha256(expected).hexdigest(),
        )
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        server = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'proofgap.api:app',
             '--host', '127.0.0.1', '--port', str(port)],
            env=env,
        )
        try:
            for _ in range(80):
                if server.poll() is not None:
                    raise RuntimeError('Configured service exited during startup')
                try:
                    with urllib.request.urlopen(base + '/health', timeout=0.5) as response:
                        if response.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError('Configured service did not become healthy')
            yield base, token, artifact, expected, task_id
        finally:
            server.terminate()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def demo_regression(browser):
    page = browser.new_page(accept_downloads=True)
    try:
        page.goto('http://127.0.0.1:8000/')
        audit = page.locator('#audit-results')
        page.locator('#audit-run').click()
        expect(audit.locator('strong')).to_have_text(['DISPROVED · 1 read used', 'DISPROVED · 11 reads used', 'DISPROVED · 1 read used'])
        expect(audit).to_contain_text('Account 501')
        page.locator('#audit-case').select_option('partial')
        page.locator('#audit-run').click()
        expect(audit.locator('strong')).to_have_text(['DISPROVED · 12 reads used', 'DISPROVED · 10 reads used', 'DISPROVED · 2 reads used'])
        expect(audit).to_contain_text('Account 481')
        audit.locator('summary').click()
        expect(audit.locator('.audit-explanation li')).to_have_count(2)
        expect(audit.locator('.audit-explanation')).to_contain_text('estimated risk')
        page.locator('#audit-history').check()
        page.locator('#audit-run').click()
        expect(audit.locator('.audit-card')).to_have_count(5)
        expect(audit).to_contain_text('120 independently labelled scripted audits')
        expect(audit).to_contain_text('Learned risk + exploration')
        page.locator('#workspace button').click()
        expect(page.locator('#workspace-result .verdict')).to_have_text('VERIFIED')
        expect(page.locator('#machine')).to_have_attribute('data-state', 'verified')
        page.locator('#scenario').select_option('wrong-record')
        page.locator('#workspace button').click()
        expect(page.locator('#workspace-result .verdict')).to_have_text('DISPROVED')
        page.locator('.simulation-wrap > summary').click()
        page.locator('[name=file]').select_option('true')
        page.locator('[name=record]').select_option('true')
        page.get_by_role('button', name='Assess simulated claim').click()
        expect(page.locator('#result')).to_contain_text('VERIFIED')
        expect(page.locator('#evidence-graph')).to_contain_text('supports')
        with page.expect_download() as download:
            page.locator('#download-report').click()
        assert download.value.suggested_filename == 'proofgap-simulation.json'
        page.locator('[name=record]').select_option('false')
        page.get_by_role('button', name='Assess simulated claim').click()
        expect(page.locator('#result')).to_contain_text('DISPROVED')
    finally:
        page.close()


def connected_regression(browser):
    with configured_server() as (base, token, artifact, expected, task_id):
        page = browser.new_page(accept_downloads=True)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(base)
            page.get_by_role('button', name='Verify a configured agent').click()
            expect(page.locator('#local-panel')).to_be_hidden()
            expect(page.locator('#agent-token')).to_be_visible()

            # Reject a bad token without showing a verdict or retaining the token.
            page.locator('#agent-token').fill('x' * 64)
            page.get_by_role('button', name='Load configured task').click()
            expect(page.locator('#connect-feedback')).to_contain_text('Token not accepted')
            expect(page.locator('#agent-token')).to_have_value('')
            expect(page.locator('#connected-result .verdict')).to_have_count(0)

            page.locator('#agent-token').fill(token)
            page.get_by_role('button', name='Load configured task').click()
            expect(page.locator('#connected-task-id')).to_have_text(task_id)
            expect(page.locator('#agent-token')).to_have_value('')
            claim = page.locator('#reported-condition-0')
            inspect = page.get_by_role('button', name='Inspect independent evidence')
            statuses = page.locator('#connected-result .result-card .verdict')

            # A correct assertion of failure is not completion.
            claim.select_option('false')
            inspect.click()
            expect(statuses).to_have_text(['VERIFIED', 'DISPROVED'])
            expect(page.locator('.condition-card')).to_contain_text('Observed condition not met')
            expect(page.locator('.condition-card')).to_contain_text('file-fixture')

            with page.expect_download() as report:
                page.get_by_role('button', name='Download connected assurance report').click()
            downloaded = report.value.path().read_text(encoding='utf-8')
            assert token not in downloaded
            payload = json.loads(downloaded)
            assert payload['assessment']['decision'] == 'VERIFIED'
            assert payload['completion_assessment']['decision'] == 'DISPROVED'
            assert page.evaluate("Object.keys(localStorage).length + Object.keys(sessionStorage).length") == 0

            # A success claim about incorrect contents is disproved.
            claim.select_option('true')
            inspect.click()
            expect(statuses).to_have_text(['DISPROVED', 'DISPROVED'])

            # Independently change the real fixture bytes and reassess.
            artifact.write_bytes(expected)
            inspect.click()
            expect(statuses).to_have_text(['VERIFIED', 'VERIFIED'])

            # A budget of zero cannot establish either verdict.
            page.locator('#connected-budget').select_option('0')
            inspect.click()
            expect(statuses).to_have_text(['UNKNOWN', 'UNKNOWN'])
            expect(page.locator('.verification-usage')).to_contain_text('0 / 0 checks used')
            expect(page.locator('.condition-card')).to_contain_text('No observation acquired')

            # The connected workspace remains usable on a narrow viewport.
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

            # Switching workspaces discards the token and old report.
            page.get_by_role('button', name='Try a local demo').click()
            page.get_by_role('button', name='Verify a configured agent').click()
            expect(page.locator('#agent-token')).to_be_visible()
            expect(page.locator('#connected-task')).to_be_hidden()
            expect(page.locator('#connected-result .verdict')).to_have_count(0)
            assert not errors, errors
        finally:
            page.close()


def llm_report_regression(browser):
    page = browser.new_page()
    try:
        page.goto('http://127.0.0.1:8000/')
        page.get_by_role('button', name='Inspect an LLM run').click()
        supported = ['file-content', 'database-record']
        report = {
            'mode': 'bounded-local-agent', 'task_id': 'fixture-report', 'provider': {'kind': 'injected-provider-test', 'model': '<script>not executable</script>'},
            'scenario': 'normal', 'termination': 'finished', 'max_steps': 6,
            'trace': [{'step': 1, 'action': 'finish', 'status': 'claims-received'}],
            'claims': {c: True for c in supported},
            'assessment': {'decision': 'VERIFIED', 'supported': supported, 'contradicted': [], 'unresolved': []},
            'completion_assessment': {'decision': 'VERIFIED', 'supported': supported, 'contradicted': [], 'unresolved': []},
            'evidence': [], 'raw_evidence': [],
            'truth_conditions': {c: True for c in supported}, 'actual_completed': True, 'artifacts_retained': False
        }
        page.locator('#llm-report-file').set_input_files({'name': 'fixture.json', 'mimeType': 'application/json', 'buffer': json.dumps(report).encode()})
        expect(page.locator('.llm-recorded-verdict')).to_have_text(['VERIFIED', 'VERIFIED'])
        expect(page.locator('.llm-provenance')).to_contain_text('not a live model result')
        expect(page.locator('#llm-report-result')).to_contain_text('<script>not executable</script>')
        assert page.locator('#llm-report-result script').count() == 0
        report['termination'] = 'provider-error'
        report['claims'] = None
        report['assessment'] = None
        page.locator('#llm-report-file').set_input_files({'name': 'failure.json', 'mimeType': 'application/json', 'buffer': json.dumps(report).encode()})
        expect(page.locator('.llm-recorded-verdict')).to_have_text(['NO CLAIM', 'VERIFIED'])
        page.locator('#llm-report-file').set_input_files({'name': 'broken.json', 'mimeType': 'application/json', 'buffer': b'{invalid}'})
        expect(page.locator('#llm-report-feedback')).to_contain_text('could not be loaded')
        expect(page.locator('.llm-recorded-verdict')).to_have_count(0)
        page.get_by_role('button', name='Try a local demo').click()
        expect(page.locator('#llm-report-panel')).to_be_hidden()
    finally:
        page.close()


if __name__ == '__main__':
    with sync_playwright() as p:
        # CI uses Playwright's downloaded Chromium; developers may point to a
        # compatible installed browser without changing the source.
        executable = os.environ.get('PROOFGAP_BROWSER_EXECUTABLE')
        kwargs = {'executable_path': executable} if executable else {}
        browser = p.chromium.launch(**kwargs)
        try:
            demo_regression(browser)
            connected_regression(browser)
            llm_report_regression(browser)
        finally:
            browser.close()
