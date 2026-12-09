"use strict";
const by = (id) => document.getElementById(id);
const say = (text) => { by("feedback").textContent = text; };
let config, actor;
async function api(path, method = "GET", body) {
  const props = {method, credentials: "same-origin"};
  if (body !== undefined) Object.assign(props, {
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  const response = await fetch(path, props);
  if (!response.ok) throw new Error("Request failed (" + response.status + ").");
  return response.json();
}
const typeUrl = () => "/api/resource/" + encodeURIComponent(config.request);
const has = (role) => actor?.roles?.includes(role);
function append(parent, tag, value) {
  const el = document.createElement(tag);
  el.dir = "auto";
  el.textContent = value;
  parent.appendChild(el);
  return el;
}
async function records() {
  let tickets;
  if (has(config.agent)) {
    tickets = (await api(typeUrl() + "?limit=100")).data;
  } else {
    const {message} = await api("/api/method/classdesk_helpdesk.my_tickets", "POST", {});
    if (!message.allowed) throw new Error("Your account cannot open this queue.");
    tickets = message.tickets;
  }
  const list = by("records");
  list.replaceChildren();
  if (!tickets.length) append(list, "li", "No tickets yet.");
  for (const ticket of tickets) {
    const item = append(list, "li", "");
    append(item, "strong", ticket.subject);
    append(item, "p", "#" + ticket.id + " · " + ticket.workflow_state +
      (config.category ? " · " + (ticket.category || "No category") : ""));
    append(item, "p", ticket.details).className = "purpose";
    if (!has(config.agent)) continue;
    append(item, "p", "Requester: " + ticket.owner);
    const action = ticket.docstatus === 0 ? ["submit", "Resolve"] :
      ticket.docstatus === 1 ? ["cancel", "Archive"] : null;
    if (action) {
      const button = append(item, "button", action[1]);
      button.addEventListener("click", () => run(button, async () => {
        await api(typeUrl() + "/" + encodeURIComponent(ticket.id) + "/" + action[0], "POST");
        await records();
      }));
    }
  }
}
// A provider is an explicit opt-in to a fixed same-origin adapter, never a user URL.
const HANDOFF_PATH = "/api/classdesk/handoff/v1";
const PROVIDER_OUTPUT_LIMIT = 4000, PROVIDER_BYTES_LIMIT = 32768;
let handoffGeneration = 0, handoffRequest;
function clearSuggestion() {
  by("handoff-suggestion").value = "";
  by("handoff-review").hidden = true;
}
function restartHandoffRequest() {
  handoffGeneration += 1;
  handoffRequest?.abort();
  handoffRequest = undefined;
  clearSuggestion();
  by("handoff-provider").disabled = false;
  by("handoff-status").textContent = "";
}
function clearHandoff() {
  restartHandoffRequest();
  by("handoff-text").value = "";
  by("handoff-text").removeAttribute("lang");
  by("handoff-result").hidden = by("handoff-copy").hidden = true;
}
function showHandoffDraft(draft, language) {
  by("handoff-text").value = draft;
  if (language) by("handoff-text").lang = language;
  else by("handoff-text").removeAttribute("lang");
  by("handoff-result").hidden = by("handoff-copy").hidden = false;
}
// Text limits are UTF-16 units. Move a cutoff back one unit if it
// lands between the high and low surrogates of a single code point.
function boundedPrefix(raw, limit) {
  const value = raw.trim();
  if (value.length <= limit) return value;
  const before = value.charCodeAt(limit - 1), after = value.charCodeAt(limit);
  const splitsPair = before >= 0xD800 && before <= 0xDBFF && after >= 0xDC00 && after <= 0xDFFF;
  return value.slice(0, splitsPair ? limit - 1 : limit);
}
function handoffFields() {
  const values = {};
  const elements = by("create").elements;
  if (by("handoff-subject").checked && elements.subject.value.trim())
    values.subject = boundedPrefix(elements.subject.value, 140);
  if (by("handoff-details").checked && elements.details.value.trim())
    values.details = boundedPrefix(elements.details.value, 2000);
  return values;
}
function localDraft(fields, language) {
  if (language === "ar") return [
    "ملخص للدعم",
    fields.subject ? "المشكلة: " + fields.subject : "",
    fields.details ? "ما لوحظ أو أُبلغ عنه:\n" + fields.details : "",
    "قبل الإرسال: أضف النتيجة المتوقعة، وخطوات إعادة ظهور المشكلة، ومن سيتابعها إن كان معروفًا.",
  ].filter(Boolean).join("\n\n");
  return [
    "Support handoff",
    fields.subject ? "Issue: " + fields.subject : "",
    fields.details ? "Observed / reported:\n" + fields.details : "",
    "Before sending: add expected behavior, reproduction steps, and the next owner if known.",
  ].filter(Boolean).join("\n\n");
}
async function providerDraft(fields, signal) {
  const response = await fetch(HANDOFF_PATH, {
    method: "POST", credentials: "same-origin", redirect: "error", cache: "no-store",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({version: 1, fields}), signal,
  });
  if (!response.ok || !response.headers.get("content-type")?.toLowerCase().startsWith("application/json") || !response.body)
    throw new Error("Unavailable provider.");
  // Bound streamed bytes before JSON parsing, even without Content-Length.
  const reader = response.body.getReader(), decoder = new TextDecoder("utf-8", {fatal: true});
  let bytes = 0, body = "";
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > PROVIDER_BYTES_LIMIT) throw new Error("Provider response is too large.");
      body += decoder.decode(value, {stream: true});
    }
    body += decoder.decode();
  } finally { await reader.cancel(); }
  const value = JSON.parse(body);
  if (value?.version !== 1 || typeof value.draft !== "string" ||
      !value.draft.trim() || value.draft.length > PROVIDER_OUTPUT_LIMIT)
    throw new Error("Invalid provider response.");
  return value.draft;
}
async function draftHandoff(useProvider) {
  if (!has(config.requester) || (useProvider && config.handoffProvider !== "same-origin-v1")) return;
  if (useProvider) restartHandoffRequest();
  else clearHandoff();
  const generation = handoffGeneration, fields = handoffFields();
  if (!Object.keys(fields).length) {
    by("handoff-status").textContent = "Select at least one field with text.";
    return;
  }
  const localLanguage = by("handoff-language").value === "ar" ? "ar" : "en";
  let timeout, draft;
  try {
    if (useProvider) {
      const request = new AbortController();
      handoffRequest = request;
      by("handoff-provider").disabled = true;
      by("handoff-status").textContent = "Waiting for the configured provider…";
      timeout = setTimeout(() => request.abort(), 12000);
      draft = await providerDraft(fields, request.signal);
    } else draft = localDraft(fields, localLanguage);
    if (generation !== handoffGeneration) return;
    if (useProvider) {
      by("handoff-suggestion").value = draft;
      by("handoff-apply").textContent = by("handoff-result").hidden ? "Use suggestion" : "Replace draft with suggestion";
      by("handoff-review").hidden = false;
      by("handoff-status").textContent = "AI suggestion ready. Review it before using it.";
    } else {
      showHandoffDraft(draft, localLanguage);
      by("handoff-status").textContent = "Local draft ready. No network request was made.";
    }
  } catch {
    if (generation === handoffGeneration) by("handoff-status").textContent = by("handoff-result").hidden
      ? "AI draft unavailable. Try Draft locally."
      : "AI draft unavailable. Your draft is unchanged.";
  } finally {
    clearTimeout(timeout);
    if (generation === handoffGeneration) {
      handoffRequest = undefined;
      by("handoff-provider").disabled = false;
    }
  }
}
function setupHandoff() {
  const enabled = config.handoffProvider === "same-origin-v1";
  by("handoff-provider").hidden = by("handoff-disclosure").hidden = !enabled;
  by("create").addEventListener("input", (event) => {
    if (event.target !== by("handoff-text") && event.target !== by("handoff-suggestion")) clearHandoff();
  });
  by("handoff-language").addEventListener("change", clearHandoff);
  by("handoff-local").addEventListener("click", () => void draftHandoff(false));
  by("handoff-provider").addEventListener("click", () => void draftHandoff(true));
  by("handoff-apply").addEventListener("click", () => {
    if (by("handoff-review").hidden) return;
    showHandoffDraft(by("handoff-suggestion").value);
    clearSuggestion();
    by("handoff-text").focus();
    by("handoff-status").textContent = "Suggestion applied to the draft.";
  });
  by("handoff-discard").addEventListener("click", () => {
    clearSuggestion();
    by("handoff-provider").focus();
    by("handoff-status").textContent = "Suggestion discarded.";
  });
  by("handoff-copy").addEventListener("click", async () => {
    const generation = handoffGeneration;
    try {
      await navigator.clipboard.writeText(by("handoff-text").value);
      if (generation === handoffGeneration) by("handoff-status").textContent = "Draft copied.";
    } catch {
      if (generation === handoffGeneration) by("handoff-status").textContent = "Select the draft text to copy it manually.";
    }
  });
}
async function screen() {
  by("login").hidden = !!actor;
  by("desk").hidden = !actor;
  by("create").hidden = !has(config.requester);
  by("queue").hidden = !(has(config.requester) || has(config.agent));
  by("category").hidden = !config.category;
  by("records").replaceChildren();
  if (!actor) {
    clearHandoff();
    by("create").reset();
    by("handoff").open = false;
    return;
  }
  by("identity").textContent = actor.user + " · " + actor.roles.join(", ");
  by("queue-title").textContent = has(config.agent) ? "Support queue" : "My tickets";
  if (!by("queue").hidden) await records();
  else say("Your account has no help-desk role.");
}
async function run(button, task) {
  if (button) button.disabled = true;
  try { say(""); await task(); } catch (error) { say(error.message); }
  finally { if (button) button.disabled = false; }
}
function onForm(id, action) {
  const form = by(id);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(event.submitter, () => action(form, Object.fromEntries(new FormData(form))));
  });
}
(async () => {
  config = await api(new URL("./config.json", document.baseURI));
  setupHandoff();
  onForm("login", async (form, body) => {
    form.elements.password.value = "";
    actor = await api("/api/auth/login", "POST", body);
    await screen();
  });
  onForm("create", async (form, body) => {
    if (!config.category || !body.category) delete body.category;
    await api(typeUrl(), "POST", body);
    form.reset();
    clearHandoff();
    await records();
    say("Ticket opened.");
  });
  by("logout").addEventListener("click", (event) => run(event.currentTarget, async () => {
    await api("/api/auth/logout", "POST");
    actor = null;
    await screen();
  }));
  by("refresh").addEventListener("click", (event) => run(event.currentTarget, records));
  try {
    const session = await api("/api/session");
    if (session.user && session.user !== "Guest") actor = session;
  } catch { /* A guest can use sign-in. */ }
  await screen();
})().catch(() => say("Could not load the help desk."));
