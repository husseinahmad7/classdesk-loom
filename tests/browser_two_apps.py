"""Both generated desks against one real loopback server and disposable test identities."""
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

base, temp, phase = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
assert phase in {"v1", "v2", "restart"}
temp = Path(temp)
help_desk = base + "/desks/classdesk_helpdesk/index.html"
booking = base + "/desks/equipment_booking/index.html"


def login(page, url, account):
    page.goto(url)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_label("Email or username").fill(account + "@example.test")
    page.get_by_label("Password").fill((temp / account).read_text())
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()


def row(page, subject):
    return page.get_by_role("listitem").filter(has_text=subject)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    requester, second, clerk, reviewer = [browser.new_page(viewport={"width": 360, "height": 800}) for _ in range(4)]
    login(requester, help_desk, "a")
    login(second, help_desk, "b")
    login(clerk, booking, "clerk")
    expect(clerk.get_by_role("heading", name="Equipment Booking Request Desk")).to_be_visible()
    login(reviewer, booking, "reviewer")
    expect(reviewer.get_by_role("button", name="Create draft")).to_be_hidden()
    ticket = f"Browser ticket · طلب {phase}"
    request = f"Browser booking · حجز {phase}"
    if phase == "restart":
        expect(row(requester, "Browser ticket · طلب v2")).to_contain_text("Billing")
        expect(row(reviewer, "Browser booking · حجز v2")).to_contain_text("Approved")
    else:
        if phase == "v1":
            expect(requester.get_by_label("Category (optional)")).to_be_hidden()
        else:
            expect(row(requester, "Browser ticket · طلب v1")).to_contain_text("No category")
            expect(row(reviewer, "Browser booking · حجز v1")).to_contain_text("Approved")
        requester.get_by_label("Subject").fill(ticket)
        requester.get_by_label("Details").fill("Synthetic browser ticket · تفاصيل تجريبية")
        if phase == "v2":
            requester.get_by_label("Category (optional)").select_option("Billing")
        requester.get_by_role("button", name="Open ticket").click()
        expect(row(requester, ticket)).to_contain_text("Open")
        second.reload()
        expect(row(second, "دعم الطابعة")).to_be_visible()
        expect(row(second, ticket)).to_have_count(0)
        clerk.get_by_label("Subject").fill(request)
        clerk.get_by_label("Purpose").fill("Synthetic asset booking · طلب جهاز")
        clerk.get_by_role("button", name="Create draft").click()
        expect(row(clerk, request)).to_contain_text("Draft")
        expect(row(clerk, request).get_by_role("button", name="Approve")).to_have_count(0)
        reviewer.reload()
        row(reviewer, request).get_by_role("button", name="Approve").click()
        expect(row(reviewer, request)).to_contain_text("Approved")

    # The browser paths share login but not permissions. The independent HTTP
    # test also verifies denial at the API boundary for all nonmatching roles.
    requester.goto(booking)
    expect(requester.get_by_role("heading", name="Equipment Booking Request Desk")).to_be_visible()
    expect(requester.get_by_role("button", name="Create draft")).to_be_hidden()
    expect(row(requester, "Browser booking")).to_have_count(0)
    browser.close()
    print(f"PASS Chromium 360px: both desks, distinct role journeys, app isolation ({phase})")
