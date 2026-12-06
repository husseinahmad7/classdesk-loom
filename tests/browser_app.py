"""Optional real-browser test against the disposable app only (Playwright)."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

base, state_path = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
state = json.loads(Path(state_path).read_text())
subject = "Browser حجز شاشة"

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(viewport={"width": 360, "height": 800})

    def login(credentials):
        page.get_by_label("Email or username").fill(credentials["email"])
        page.get_by_label("Password").fill(credentials["password"])
        page.get_by_role("button", name="Sign in").click()

    page.goto(base)
    expect(page.get_by_role("heading", name="Equipment Booking Request Desk")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    login(state["clerk"])
    page.get_by_label("Subject").fill(subject)
    page.get_by_label("Purpose").fill("Synthetic request / حجز تجريبي")
    page.get_by_role("button", name="Create draft").click()
    draft = page.get_by_role("listitem").filter(has_text=subject)
    expect(draft.get_by_text("Draft", exact=True)).to_be_visible()
    expect(draft.get_by_role("button", name="Approve")).to_have_count(0)
    page.get_by_role("button", name="Sign out").click()
    login(state["reviewer"])
    expect(page.get_by_role("button", name="Create draft")).to_be_hidden()
    draft.get_by_role("button", name="Approve").click()
    expect(draft.get_by_text("Approved", exact=True)).to_be_visible()
    draft.get_by_role("button", name="Cancel", exact=True).click()
    expect(draft.get_by_text("Cancelled", exact=True)).to_be_visible()
    page.reload()
    expect(draft.get_by_text("Cancelled", exact=True)).to_be_visible()
    browser.close()
    print("PASS browser at 360px: sign in, create draft, reviewer approve/cancel, reload")
