from playwright.sync_api import sync_playwright, expect

with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(accept_downloads=True)
    page.goto('http://127.0.0.1:8000/')
    page.locator('#workspace button').click()
    expect(page.locator('#workspace-result .verdict')).to_have_text('VERIFIED')
    expect(page.locator('#machine')).to_have_attribute('data-state','verified')
    page.locator('#scenario').select_option('wrong-record')
    page.locator('#workspace button').click()
    expect(page.locator('#workspace-result .verdict')).to_have_text('DISPROVED')
    page.locator('.simulation-wrap > summary').click()
    page.locator('[name=file]').select_option('true')
    page.locator('[name=record]').select_option('true')
    page.get_by_role('button',name='Assess simulated claim').click()
    expect(page.locator('#result')).to_contain_text('VERIFIED')
    expect(page.locator('#evidence-graph')).to_contain_text('supports')
    with page.expect_download() as download:
        page.locator('#download-report').click()
    assert download.value.suggested_filename=='proofgap-simulation.json'
    page.locator('[name=record]').select_option('false')
    page.get_by_role('button',name='Assess simulated claim').click()
    expect(page.locator('#result')).to_contain_text('DISPROVED')
    browser.close()
