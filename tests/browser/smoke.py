"""Run against the loopback CI instance; no external services are contacted."""

import os

import pyotp
from playwright.sync_api import expect, sync_playwright

base = "http://127.0.0.1:8080"
password = os.environ["NETPULSE_PASSWORD"]

with sync_playwright() as runtime:
    browser = runtime.chromium.launch()
    page = browser.new_page()
    page.goto(base)
    expect(page).to_have_url(base + "/login")
    page.get_by_label("Username").fill("admin")
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Monitored targets")).to_be_visible()
    page.get_by_label("Display name").fill("Smoke monitor")
    page.get_by_label("Target address").fill("127.0.0.1")
    page.get_by_role("button", name="Add monitor").click()
    expect(page.get_by_text("Smoke monitor", exact=True)).to_be_visible()
    page.get_by_label("Search monitors").fill("unmatched")
    expect(page.get_by_text("Smoke monitor", exact=True)).to_have_count(0)
    page.get_by_label("Search monitors").fill("")
    page.get_by_role("button", name="Account security").click()
    expect(page.get_by_role("button", name="Start setup")).to_be_enabled()
    page.get_by_label("Current password").fill(password)
    page.get_by_role("button", name="Start setup").click()
    expect(page.locator("#mfa-setup-key")).to_be_visible()
    secret = page.locator("#mfa-setup-key").text_content()
    page.get_by_label("Authenticator or recovery code").fill(pyotp.TOTP(secret).now())
    page.get_by_role("button", name="Confirm setup").click()
    expect(page.locator("#mfa-codes")).to_be_visible()
    recovery = page.locator("#mfa-codes").text_content().splitlines()[0]
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page).to_have_url(base + "/login")
    page.get_by_label("Username").fill("admin")
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_label("Authenticator or recovery code").fill(recovery)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_text("Smoke monitor", exact=True)).to_be_visible()
    browser.close()
