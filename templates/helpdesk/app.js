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
async function screen() {
  by("login").hidden = !!actor;
  by("desk").hidden = !actor;
  by("create").hidden = !has(config.requester);
  by("queue").hidden = !(has(config.requester) || has(config.agent));
  by("category").hidden = !config.category;
  by("records").replaceChildren();
  if (!actor) return;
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
  onForm("login", async (form, body) => {
    form.elements.password.value = "";
    actor = await api("/api/auth/login", "POST", body);
    await screen();
  });
  onForm("create", async (form, body) => {
    if (!config.category || !body.category) delete body.category;
    await api(typeUrl(), "POST", body);
    form.reset();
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
