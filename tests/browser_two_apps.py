"""Both generated desks against one real loopback server and disposable test identities."""
import os
import sys
from contextlib import contextmanager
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



def upgraded_local_handoff(page):
    """Prove default-off drafting after the real migration and again after restart."""
    initial_count = page.get_by_role("listitem").count()
    page.get_by_text("Draft a support handoff", exact=True).click()
    expect(page.get_by_role("button", name="Send selected fields to AI")).to_be_hidden()
    page.get_by_label("Subject", exact=True).fill("Synthetic after upgrade · طلب")
    page.get_by_label("Details", exact=True).fill("Unselected fictional details")
    page.get_by_label("Category (optional)").select_option("Billing")
    page.get_by_label("Local draft language").select_option("ar")
    with no_requests(page):
        page.get_by_role("button", name="Draft locally").click()
        draft = page.get_by_label("Handoff draft")
        expect(draft).to_have_attribute("lang", "ar")
        value = draft.input_value()
        assert value.split("\n\n")[:2] == ["ملخص للدعم", "المشكلة: Synthetic after upgrade · طلب"]
        assert "Unselected fictional details" not in value
        assert "Billing" not in value
        expect(page.get_by_role("status").filter(has_text="No network request")).to_be_visible()
    assert page.get_by_role("listitem").count() == initial_count


def handoff(page):
    """Use the actual desk and auth; intercept only the test provider adapter."""
    provider_url = "**/api/classdesk/handoff/v1"
    config_url = "**/desks/classdesk_helpdesk/config.json"
    initial_count = page.get_by_role("listitem").count()
    page.get_by_text("Draft a support handoff", exact=True).click()
    expect(page.get_by_role("button", name="Send selected fields to AI")).to_be_hidden()
    page.get_by_label("Subject", exact=True).fill("Synthetic · طلب")
    page.get_by_label("Details", exact=True).fill("Internal fixture detail")
    with no_requests(page):
        page.get_by_role("button", name="Draft locally").click()
        expect(page.get_by_role("status").filter(has_text="No network request")).to_be_visible()
        assert "Synthetic · طلب" in page.get_by_label("Handoff draft").input_value()
        assert "Internal fixture detail" not in page.get_by_label("Handoff draft").input_value()
        page.get_by_label("Include details", exact=False).check()
        expect(page.get_by_label("Handoff draft")).to_be_hidden()
        page.get_by_role("button", name="Draft locally").click()
        assert "Internal fixture detail" in page.get_by_label("Handoff draft").input_value()
        page.get_by_label("Handoff draft").fill("Edited handoff")
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        page.get_by_role("button", name="Copy draft").click()
        expect(page.get_by_role("status").filter(has_text="Draft copied")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == "Edited handoff"
        page.get_by_label("Local draft language").select_option("ar")
        expect(page.get_by_label("Handoff draft")).to_be_hidden()
        for letter_count, expected in ((1999, "س" * 1999), (1998, "س" * 1998 + "🙂")):
            full_details = "س" * letter_count + "🙂TAIL"
            page.get_by_label("Details", exact=True).fill(full_details)
            page.get_by_role("button", name="Draft locally").click()
            draft = page.get_by_label("Handoff draft")
            expect(draft).to_have_attribute("lang", "ar")
            assert draft.input_value().split("\n\n")[:3] == [
                "ملخص للدعم", "المشكلة: Synthetic · طلب", "ما لوحظ أو أُبلغ عنه:\n" + expected,
            ]
            expect(page.get_by_label("Details", exact=True)).to_have_value(full_details)
        page.get_by_label("Handoff draft").fill("ملخص قابل للتعديل · 🙂")
        page.get_by_role("button", name="Copy draft").click()
        expect(page.get_by_role("status").filter(has_text="Draft copied")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == "ملخص قابل للتعديل · 🙂"

    assert page.get_by_role("listitem").count() == initial_count

    def enable(route):
        response = route.fetch()
        data = response.json()
        assert data["handoffProvider"] is None
        route.fulfill(response=response, json={**data, "handoffProvider": "same-origin-v1"})

    calls = []
    def adapter(route):
        assert route.request.method == "POST"
        calls.append(route.request.post_data_json)
        if len(calls) == 1:
            route.fulfill(json={"version": 1, "draft": "<img src=x onerror=alert(1)> · مقترح"})
        elif len(calls) == 2:
            route.fulfill(json={"version": 1, "draft": "x" * 33000})
        elif len(calls) in (3, 4):
            route.fulfill(status=503, json={"error": "synthetic outage"})
        else:
            route.fulfill(json={"version": 1, "draft": "صياغة مقترحة"})

    page.route(config_url, enable)
    page.route(provider_url, adapter)
    page.reload()
    page.get_by_text("Draft a support handoff", exact=True).click()
    page.get_by_label("Subject", exact=True).fill("Only this subject")
    page.get_by_label("Details", exact=True).fill("Do not transmit")
    expect(page.get_by_text("AI drafting sends", exact=False)).to_be_visible()
    page.get_by_label("Local draft language").select_option("ar")
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_label("AI suggestion")).to_have_value("<img src=x onerror=alert(1)> · مقترح")
    expect(page.get_by_label("Handoff draft")).to_be_hidden()
    page.get_by_role("button", name="Use suggestion", exact=True).click()
    expect(page.get_by_label("Handoff draft")).to_have_value("<img src=x onerror=alert(1)> · مقترح")
    assert page.locator("#handoff img").count() == 0
    assert calls == [{"version": 1, "fields": {"subject": "Only this subject"}}]
    page.get_by_label("Include details", exact=False).check()
    page.get_by_label("Details", exact=True).fill("س" * 1999 + "🙂TAIL")
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_role("status").filter(has_text="AI draft unavailable")).to_be_visible()
    expect(page.get_by_label("Handoff draft")).to_be_hidden()
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_role("status").filter(has_text="AI draft unavailable")).to_be_visible()
    page.get_by_role("button", name="Draft locally").click()
    expect(page.get_by_label("Handoff draft")).to_be_visible()
    edited = "تنقيح المرسل قبل النسخ · 🙂"
    page.get_by_label("Handoff draft").fill(edited)
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_role("status").filter(has_text="Your draft is unchanged")).to_be_visible()
    expect(page.get_by_label("Handoff draft")).to_have_value(edited)
    page.get_by_role("button", name="Copy draft").click()
    expect(page.get_by_role("status").filter(has_text="Draft copied")).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()") == edited
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_label("AI suggestion")).to_have_value("صياغة مقترحة")
    expect(page.get_by_label("Handoff draft")).to_have_value(edited)
    page.get_by_role("button", name="Discard suggestion").click()
    expect(page.get_by_label("AI suggestion")).to_be_hidden()
    expect(page.get_by_label("Handoff draft")).to_have_value(edited)
    page.get_by_role("button", name="Send selected fields to AI").click()
    expect(page.get_by_label("AI suggestion")).to_have_value("صياغة مقترحة")
    page.get_by_role("button", name="Replace draft with suggestion").click()
    expect(page.get_by_label("Handoff draft")).to_have_value("صياغة مقترحة")
    assert len(calls) == 6 and page.get_by_role("listitem").count() == initial_count
    assert calls[3] == calls[4] == calls[5] == calls[1]  # No hand-edited output sent.
    print("PASS provider failure preserves the edited draft; AI replacement requires a choice", flush=True)
    assert calls[1] == {"version": 1, "fields": {"subject": "Only this subject", "details": "س" * 1999}}
    # Simulate an adapter whose completion arrives despite cancellation.
    page.evaluate("""() => {
        const original = window.fetch;
        window.fetch = (url, opts) => url === "/api/classdesk/handoff/v1"
            ? new Promise(resolve => {
                window.finishHandoff = () => resolve(new Response(JSON.stringify({version: 1, draft: "stale"}), {
                    headers: {"Content-Type": "application/json"}
                }));
            })
            : original(url, opts);
    }""")
    send = page.get_by_role("button", name="Send selected fields to AI")
    send.click()
    expect(send).to_be_disabled()
    page.get_by_label("Subject", exact=True).fill("Changed while waiting")
    page.evaluate("window.finishHandoff()")
    expect(send).to_be_enabled()
    expect(page.get_by_label("AI suggestion")).to_be_hidden()
    assert page.locator("#handoff-suggestion").input_value() == ""
    send.click()
    expect(send).to_be_disabled()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("button", name="Draft locally")).to_be_hidden()
    page.evaluate("window.finishHandoff()")
    assert page.locator("#handoff-text").input_value() == ""
    assert page.locator("#handoff-suggestion").input_value() == ""
    print("PASS Arabic handoff: edits, explicit review, clipboard, Unicode limits and stale responses", flush=True)
    page.unroute(config_url, enable)
    page.unroute(provider_url, adapter)


@contextmanager
def no_requests(page):
    requests = []
    def capture(request):
        requests.append(request.url)
    page.on("request", capture)
    try:
        yield
        assert not requests, requests
    finally:
        page.remove_listener("request", capture)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    requester, second, clerk, reviewer = [browser.new_page(viewport={"width": 390, "height": 800}) for _ in range(4)]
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
        requester.get_by_label("Subject", exact=True).fill(ticket)
        requester.get_by_label("Details", exact=True).fill("Synthetic browser ticket · تفاصيل تجريبية")
        if phase == "v2":
            requester.get_by_label("Category (optional)").select_option("Billing")
        requester.get_by_role("button", name="Open ticket").click()
        expect(row(requester, ticket)).to_contain_text("Open")
        second.reload()
        expect(row(second, "دعم الطابعة")).to_be_visible()
        expect(row(second, ticket)).to_have_count(0)
        clerk.get_by_label("Subject", exact=True).fill(request)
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
    if phase == "v1":
        handoff(second)
        print("PASS Chromium: selected-field handoff, local no-network, mock adapter, fallback, no ticket mutation")
    else:
        upgraded_local_handoff(second)
        print(f"PASS Chromium: no-key Arabic handoff remained available ({phase})")
    browser.close()
    print(f"PASS Chromium 390px: both desks, distinct role journeys, app isolation ({phase})")
