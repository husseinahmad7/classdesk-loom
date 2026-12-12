"""Browser path on the actual generated app and its native Loom API."""
import csv
import io
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote
from playwright.sync_api import expect, sync_playwright

base, path, title = sys.argv[1:]
state = json.loads(Path(path).read_text())
RESOURCE = "/api/resource/" + quote(title + " Application")
heading, labels = {
    "Course Enrolment": ("التسجيل في الدورات", ["اسم الطالب", "عنوان الدورة", "سبب التسجيل"]),
    "Library Card": ("بطاقة المكتبة", ["اسم القارئ", "فرع المكتبة", "احتياجات القراءة"]),
}[title]
STATEMENT = '=1+1, "اختبار"\nسطر ثانٍ'


def login(page, role):
    page.goto(base)
    page.get_by_label("Email", exact=True).fill(state[role]["email"])
    page.get_by_label("Password", exact=True).fill(state[role]["password"])
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    a, r = [browser.new_page(viewport={"width": 390, "height": 800}) for _ in range(2)]
    downloads = []
    a.on("download", lambda item: downloads.append(item))
    r.on("download", lambda item: downloads.append(item))
    a.goto(base)
    expect(a.get_by_role("button", name="Sign in")).to_be_visible()
    expect(a.get_by_text("Sign up", exact=True)).to_have_count(0)
    assert a.request.post(base + "/api/auth/signup", data={}).status == 404
    expect(a.locator("#export")).to_be_hidden()
    a.locator("#export").evaluate("button => button.click()")
    assert a.request.get(base + RESOURCE).status in (401, 403)
    login(a, "applicant")
    a.locator("#language").select_option("ar")
    expect(a.get_by_role("heading", name=heading)).to_be_visible()
    assert a.locator("html").get_attribute("dir") == "rtl"
    assert a.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(a.get_by_role("heading", name="مراجعة الطلبات")).to_be_hidden()
    expect(a.locator("#export")).to_be_hidden()
    a.locator("#export").evaluate("button => button.click()")
    assert a.request.get(base + RESOURCE).status == 403
    a.get_by_label(labels[0]).fill("نور تجربة")
    a.get_by_label(labels[1]).fill("اختبار العرض")
    a.get_by_label(labels[2]).fill(STATEMENT)
    a.get_by_role("button", name="إرسال الطلب").click()
    expect(a.get_by_role("status")).to_have_text("تم استلام الطلب.")
    login(r, "reviewer")
    expect(r.get_by_role("button", name="Submit application")).to_be_hidden()
    r.get_by_label("Filter results on this page").fill("اختبار العرض")
    row = r.get_by_role("listitem").filter(has_text="نور تجربة")
    expect(row).to_contain_text("Pending")
    row.get_by_role("button", name="Approve").click()
    expect(row).to_contain_text("Approved")
    expect(row.get_by_role("button", name="Approve")).to_be_hidden()
    r.locator("#language").select_option("ar")
    with r.expect_download() as download_info:
        r.get_by_role("button", name="تنزيل النتائج المصفّاة (CSV)").click()
    download = download_info.value
    assert download.suggested_filename == "applications.csv"
    wire = download.path().read_bytes()
    assert wire.startswith(b"\xef\xbb\xbf") and wire.endswith(b"\r\n")
    assert list(csv.reader(io.StringIO(wire.decode("utf-8-sig"), newline=""))) == [
        [*labels, "الحالة"],
        ["نور تجربة", "اختبار العرض", "'" + STATEMENT, "مقبول"],
    ]
    r.get_by_label("تصفية النتائج في هذه الصفحة").fill("لا تطابق هذه العبارة أي نتيجة")
    r.get_by_role("button", name="تنزيل النتائج المصفّاة (CSV)").click()
    expect(r.get_by_role("status")).to_have_text("لا توجد نتائج مطابقة لتنزيلها.")
    assert len(downloads) == 1
    r.get_by_label("تصفية النتائج في هذه الصفحة").fill("اختبار العرض")
    # An expired session must not be able to export a cached queue.
    assert r.request.post(base + "/api/auth/logout").ok
    r.get_by_role("button", name="تنزيل النتائج المصفّاة (CSV)").click()
    expect(r.get_by_role("status")).to_have_text("تعذّر تنفيذ الطلب.")
    expect(r.get_by_text("نور تجربة", exact=True)).to_have_count(0)
    assert len(downloads) == 1
    login(r, "reviewer")
    r.get_by_role("button", name="Sign out").click()
    expect(r.get_by_role("button", name="Sign in")).to_be_visible()
    expect(r.get_by_role("heading", name="Review applications")).to_be_hidden()
    expect(r.locator("#export")).to_be_hidden()
    r.locator("#export").evaluate("button => button.click()")
    assert len(downloads) == 1
    browser.close()
    print("PASS Chromium 390px: generated Arabic form, reviewer filtering/approval, filtered Arabic CSV, signed-out denial, and separate roles")
