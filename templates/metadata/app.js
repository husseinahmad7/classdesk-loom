"use strict";
const by = id => document.getElementById(id);
const strings = {
  en: {email:"Email",password:"Password",login:"Sign in",logout:"Sign out",submit:"Submit application",review:"Review applications",state:"State",filter:"Filter results on this page",refresh:"Refresh",export:"Download filtered CSV",exported:"Downloaded the filtered results.",noExport:"No matching results to download.",approve:"Approve",pending:"Pending",approved:"Approved",empty:"No matching applications.",saved:"Application received.",denied:"This account has no application desk role.",failed:"The request failed."},
  ar: {email:"البريد الإلكتروني",password:"كلمة المرور",login:"تسجيل الدخول",logout:"تسجيل الخروج",submit:"إرسال الطلب",review:"مراجعة الطلبات",state:"الحالة",filter:"تصفية النتائج في هذه الصفحة",refresh:"تحديث",export:"تنزيل النتائج المصفّاة (CSV)",exported:"تم تنزيل النتائج المصفّاة.",noExport:"لا توجد نتائج مطابقة لتنزيلها.",approve:"موافقة",pending:"قيد المراجعة",approved:"مقبول",empty:"لا توجد طلبات مطابقة.",saved:"تم استلام الطلب.",denied:"لا يملك هذا الحساب صلاحية استخدام لوحة الطلبات.",failed:"تعذّر تنفيذ الطلب."}
};
let config, actor, rows = [], signingOut = false;
let locale = "en";
const t = key => strings[locale][key];
const has = role => actor?.roles?.includes(role) === true;
const say = text => { by("notice").textContent = text; };
const path = () => "/api/resource/" + encodeURIComponent(config.type);
async function api(url, method = "GET", body) {
  const request = {method, credentials:"same-origin", cache:"no-store"};
  if (body !== undefined) Object.assign(request, {headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const result = await fetch(url, request);
  if (!result.ok) throw new Error(String(result.status));
  return result.json();
}
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function matches(rows, search, language) {
  const query = search.trim().toLocaleLowerCase(language);
  return rows.filter(row => config.fields.some(f =>
    String(row[f.key] ?? "").toLocaleLowerCase(language).includes(query)
  ));
}
function csvCell(value) {
  const text = String(value ?? "");
  // Quoting protects the CSV structure, not spreadsheet formula interpretation.
  // Treat controls and invisible leading format marks conservatively.
  const risky = /^[\t\r\n]|^[\p{White_Space}\p{Cc}\p{Cf}]*[=+@＝＋－＠-]/u.test(text);
  return '"' + (risky ? "'" : "") + text.replaceAll('"', '""') + '"';
}
function makeCsv(records, language) {
  const table = [
    [...config.fields.map(f => language === "ar" ? f.label_ar : f.label), strings[language].state],
    ...records.map(row => [
      ...config.fields.map(f => row[f.key]),
      strings[language][row.docstatus === 1 ? "approved" : "pending"]
    ])
  ];
  return "\uFEFF" + table.map(row => row.map(csvCell).join(",")).join("\r\n") + "\r\n";
}
function renderRows() {
  const list = by("records");
  list.replaceChildren();
  if (!has(config.reviewer)) return;
  for (const row of matches(rows, by("filter").value, locale)) {
    const item = el("li");
    for (const f of config.fields) {
      const line = el("p");
      const value = el("bdi", row[f.key] || "");
      line.append(el("strong", f[locale === "ar" ? "label_ar" : "label"] + ": "), value);
      item.append(line);
    }
    item.append(el("p", row.docstatus === 1 ? t("approved") : t("pending")));
    if (row.docstatus === 0) {
      const button = el("button", t("approve"));
      button.type = "button";
      button.addEventListener("click", () => act(button, async () => {
        await api(path()+"/"+encodeURIComponent(row.id)+"/submit", "POST");
        await refresh();
      }));
      item.append(button);
    }
    list.append(item);
  }
  if (!list.children.length) list.append(el("li", t("empty")));
}
function renderLanguage() {
  document.documentElement.lang = locale;
  document.documentElement.dir = locale === "ar" ? "rtl" : "ltr";
  by("title").textContent = locale === "ar" ? config.title_ar : config.title;
  document.title = by("title").textContent;
  document.querySelectorAll("[data-label]").forEach(node => { node.textContent = t(node.dataset.label); });
  config.fields.forEach((f, ix) => { by("field-label-"+ix).textContent = locale === "ar" ? f.label_ar : f.label; });
  renderRows();
}
async function refresh() {
  if (has(config.reviewer) && !signingOut) {
    const requester = actor;
    const fresh = (await api(path())).data;
    if (actor !== requester || signingOut) return;
    rows = fresh;
    renderRows();
  }
}
async function exportCsv() {
  if (!has(config.reviewer) || signingOut) return;
  const requester = actor, search = by("filter").value, language = locale;
  // Do not reuse cached application data. Loom must authorize a fresh read.
  let records;
  try { records = (await api(path())).data; }
  catch (error) {
    if (actor === requester && !signingOut) { rows = []; renderRows(); }
    throw error;
  }
  if (actor !== requester || signingOut || by("filter").value !== search || locale !== language) return;
  rows = records;
  renderRows();
  const visible = matches(records, search, language);
  if (!visible.length) { say(t("noExport")); return; }
  const url = URL.createObjectURL(new Blob([makeCsv(visible, language)], {type:"text/csv;charset=utf-8"}));
  const link = el("a");
  link.href = url;
  link.download = "applications.csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  say(t("exported"));
}
function resetView() {
  rows = [];
  by("records").replaceChildren();
  by("filter").value = "";
  by("application").reset();
  by("login").reset();
  by("login").hidden = !!actor;
  by("logout").hidden = !actor;
  by("application").hidden = !has(config.applicant);
  by("review").hidden = !has(config.reviewer);
  if (actor && !has(config.applicant) && !has(config.reviewer)) say(t("denied"));
}
async function act(button, task) {
  button.disabled = true;
  say("");
  try { await task(); } catch { say(t("failed")); }
  finally { button.disabled = false; }
}
(async () => {
  config = await api(new URL("./config.json", document.baseURI));
  config.fields.forEach((f, ix) => {
    const label = el("label"), caption = el("span"), input = el(f.kind === "Text" ? "textarea" : "input");
    caption.id = "field-label-"+ix;
    input.name = f.key;
    input.dir = "auto";
    input.required = f.required !== false;
    input.maxLength = f.limit;
    label.append(caption, input);
    by("fields").append(label);
  });
  by("language").addEventListener("change", event => { locale = event.target.value; say(""); renderLanguage(); });
  by("login").addEventListener("submit", event => {
    event.preventDefault();
    act(event.submitter, async () => {
      const body = Object.fromEntries(new FormData(event.target));
      event.target.elements.password.value = "";
      actor = await api("/api/auth/login", "POST", body);
      resetView();
      await refresh();
    });
  });
  by("logout").addEventListener("click", event => act(event.currentTarget, async () => {
    signingOut = true;
    try {
      await api("/api/auth/logout", "POST");
      actor = null;
      resetView();
    } finally { signingOut = false; }
  }));
  by("application").addEventListener("submit", event => {
    event.preventDefault();
    act(event.submitter, async () => {
      await api(path(), "POST", Object.fromEntries(new FormData(event.target)));
      event.target.reset();
      say(t("saved"));
    });
  });
  by("export").addEventListener("click", event => act(event.currentTarget, exportCsv));
  by("refresh").addEventListener("click", event => act(event.currentTarget, refresh));
  by("filter").addEventListener("input", renderRows);
  renderLanguage();
  resetView();
})().catch(() => say(t("failed")));
