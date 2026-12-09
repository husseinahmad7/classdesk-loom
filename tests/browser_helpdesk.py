"""Loopback Chromium proof against real v2 databases, not mocked APIs."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

base, state_path, scenario = sys.argv[1:]
assert scenario in {"upgraded", "fresh"}
assert urlsplit(base).hostname == "127.0.0.1"
state = json.loads(Path(state_path).read_text())
subject = "Browser حجز شاشة"

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(viewport={"width":360, "height":800})

    def login(role):
        credentials = state["credentials"][role]
        page.get_by_label("Email or username").fill(credentials["email"])
        page.get_by_label("Password").fill(credentials["password"])
        page.get_by_role("button", name="Sign in").click()

    def row(title):
        return page.get_by_role("listitem").filter(has_text=title)

    def sign_out():
        page.get_by_role("button",name="Sign out").click()

    page.goto(base)
    expect(page.get_by_role("heading",name="Help Desk",exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    a, b = state["tickets"]
    login("a")
    expect(row(a["subject"])).to_contain_text("Archived" if scenario == "upgraded" else "Open")
    expect(row(a["subject"])).to_contain_text("No category" if scenario == "upgraded" else "Billing")
    expect(row(b["subject"])).to_have_count(0)
    page.get_by_label("Subject", exact=True).fill(subject)
    page.get_by_label("Details", exact=True).fill("Synthetic browser ticket / طلب تجريبي")
    page.get_by_label("Category (optional)").select_option("Billing")
    page.get_by_role("button",name="Open ticket").click()
    expect(row(subject)).to_contain_text("Billing")
    sign_out()
    login("b")
    expect(row(b["subject"])).to_contain_text("Open")
    expect(row(a["subject"])).to_have_count(0)
    expect(row(subject)).to_have_count(0)
    sign_out()
    login("agent")
    expect(page.get_by_role("button",name="Open ticket")).to_be_hidden()
    expect(row(a["subject"])).to_be_visible()
    expect(row(b["subject"])).to_be_visible()
    row(subject).get_by_role("button",name="Resolve").click()
    expect(row(subject)).to_contain_text("Resolved")
    page.reload()
    expect(row(subject)).to_contain_text("Resolved")
    sign_out()
    login("a")
    expect(row(subject)).to_contain_text("Resolved")
    expect(row(b["subject"])).to_have_count(0)
    browser.close()
    print(f"PASS Chromium at 360px ({scenario}): ticket history, category, separate queues and agent resolution")
