"""Verify the read-only dashboard in Chromium and capture genuine UI screenshots."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as runtime:
    browser = runtime.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8081/")
    expect(page.get_by_text("READ-ONLY DEMO")).to_be_visible()
    expect(page.locator("#metric-total")).to_have_text("8")
    expect(page.locator("#targets-body").get_by_text("Core router", exact=True)).to_be_visible()
    expect(page.get_by_text("Add a target")).not_to_be_visible()
    Path("artifacts").mkdir(exist_ok=True)
    page.screenshot(path="artifacts/netpulse-dashboard.png", full_page=True, animations="disabled")
    page.get_by_label("Search monitors").fill("App gateway")
    expect(page.locator("#targets-body").get_by_text("Edge gateway", exact=True)).to_have_count(0)
    page.get_by_role("button", name="History").click()
    expect(page.get_by_role("heading", name="Recent checks: App gateway")).to_be_visible()
    expect(page.locator("#history-stats")).to_contain_text("24 retained samples")
    page.screenshot(path="artifacts/netpulse-history.png", full_page=True, animations="disabled")
    assert not errors, errors
    browser.close()
