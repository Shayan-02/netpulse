"""Exercise the standalone synthetic demo in Chromium as a file and on a Pages-like path."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as runtime:
    browser = runtime.chromium.launch()
    local_file = Path("docs/demo/index.html").resolve().as_uri()
    served = "http://127.0.0.1:8082/demo/"
    for url in (local_file, served):
        context = browser.new_context(viewport={"width": 1400, "height": 950})
        page = context.new_page()
        errors = []
        unexpected = []
        page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))

        def record_request(request, unexpected=unexpected):
            if request.url not in (local_file, served):
                unexpected.append(request.url)

        page.on("request", record_request)
        page.goto(url)
        expect(page.get_by_text("Synthetic data only.")).to_be_visible()
        expect(page.locator("#total")).to_have_text("8")
        expect(page.locator("#down")).to_have_text("2")
        expect(page.locator("#selected")).to_have_text("App gateway")
        expect(page.locator("#availability")).to_have_text("79.2%")
        expect(page.locator("#chart .bar")).to_have_count(24)
        expect(page.locator("#chart .failed")).to_have_count(5)
        expect(page.locator("#dependency")).to_contain_text("Core router is down")
        expect(page.locator("#incident")).to_contain_text("Simulated service interruption")
        page.get_by_label("Status", exact=True).select_option("down")
        expect(page.locator("#monitors button")).to_have_count(2)
        page.get_by_label("Group", exact=True).select_option("Network")
        expect(page.locator("#monitors button")).to_have_count(1)
        expect(page.locator("#selected")).to_have_text("Core router")
        expect(page.locator("#dependency")).to_contain_text("App gateway depends")
        page.get_by_label("Search monitors").fill("not present")
        expect(page.locator("#detail")).to_be_hidden()
        page.get_by_label("Search monitors").fill("")
        page.get_by_label("Status", exact=True).select_option("unknown")
        expect(page.locator("#history")).to_have_text("No samples yet.")
        expect(page.locator("#availability")).to_have_text("—")
        page.get_by_label("Status", exact=True).select_option("")
        page.get_by_label("Group", exact=True).select_option("")
        page.get_by_role("button", name="Public website").click()
        expect(page.locator("#availability")).to_have_text("100.0%")
        expect(page.locator("#incident")).to_contain_text("No active incident")
        Path("artifacts").mkdir(exist_ok=True)
        if url == served:
            page.get_by_role("button", name="App gateway").click()
            page.screenshot(path="artifacts/netpulse-offline-preview.png", full_page=True)
        page.set_viewport_size({"width": 375, "height": 812})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        assert not unexpected, unexpected
        context.close()
    browser.close()
