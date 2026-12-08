"use strict";
const by = (name) => document.getElementById(name);
let config, actor;
const say = (text) => { by("feedback").textContent = text; };
async function api(path, method = "GET", body) {
  const options = {method, credentials: "same-origin"};
  if (body) Object.assign(options, {headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const response = await fetch(path, options);
  if (!response.ok) throw new Error("Request failed (" + response.status + ").");
  return response.json();
}
const typeUrl = () => "/api/resource/" + encodeURIComponent(config.request);
const has = (role) => actor?.roles?.includes(role);
function append(parent, tag, value) {
  const child = document.createElement(tag);
  child.textContent = value;
  child.dir = "auto";
  parent.appendChild(child);
  return child;
}
async function records() {
  const {data} = await api(typeUrl());
  const list = by("records");
  list.replaceChildren();
  if (!data.length) append(list, "li", "No requests yet.");
  for (const row of data) {
    const item = append(list, "li", "");
    append(item, "strong", row.subject);
    append(item, "p", row.purpose).className = "purpose";
    append(item, "p", row.workflow_state);
    const action = row.docstatus === 0 ? ["submit", "Approve"] : row.docstatus === 1 ? ["cancel", "Cancel"] : null;
    if (action && has(config.reviewer)) {
      const button = append(item, "button", action[1]);
      button.addEventListener("click", () => run(button, async () => {
        await api(typeUrl() + "/" + encodeURIComponent(row.id) + "/" + action[0], "POST");
        await records();
      }));
    }
  }
}
async function screen() {
  by("login").hidden = !!actor;
  by("desk").hidden = !actor;
  by("create").hidden = !has(config.clerk);
  by("queue").hidden = !(has(config.clerk) || has(config.reviewer));
  by("records").replaceChildren();
  if (!actor) return;
  by("identity").textContent = actor.user + " · " + actor.roles.join(", ");
  if (!by("queue").hidden) await records();
  else say("Your account has no request desk role.");
}
async function run(button, task) {
  if (button) button.disabled = true;
  try { say(""); await task(); } catch (e) { say(e.message); }
  finally { if (button) button.disabled = false; }
}
function onForm(name, submit) {
  const form = by(name);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(event.submitter, () => submit(form, Object.fromEntries(new FormData(form))));
  });
}
(async () => {
  config = await api(new URL("./config.json", document.baseURI));
  by("title").textContent = config.title + " Request Desk";
  onForm("login", async (form, body) => {
    form.elements.password.value = "";
    actor = await api("/api/auth/login", "POST", body);
    await screen();
  });
  onForm("create", async (form, body) => {
    await api(typeUrl(), "POST", body);
    form.reset();
    await records();
    say("Draft created.");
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
  } catch { /* A guest can use the login form. */ }
  await screen();
})().catch(() => say("The request desk could not load."));
