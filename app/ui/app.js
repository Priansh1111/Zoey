import { createCore } from "./core.js";

const $ = (id) => document.getElementById(id);
const token = location.hash.slice(1);
const core = createCore($("core"));

let hotkey = "";
let state = "starting";
let notice = 0;

function send(action, data = {}) {
  return fetch(`/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Zoey-Token": token },
    body: JSON.stringify(data),
  }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
}

// --- What the status line says ---

function showStatus() {
  const hold = hotkey ? `Hold ${hotkey} in any app, or hold the core` : "Hold the core to talk";
  $("status").textContent = {
    starting: "Waking up. This can take a minute after a restart.",
    idle: hold,
    listening: "Listening. Let go when you’re done.",
    thinking: "Thinking…",
    working: "Working on it…",
    waiting: hotkey ? `Hold ${hotkey} to answer, or type it` : "Hold the core to answer, or type it",
    speaking: "",
    offline: "Zoey isn’t running. Start her again from Zoey.bat.",
  }[state];
  $("status").classList.toggle("problem", state === "offline");
}

function setState(value) {
  state = value;
  document.body.dataset.state = value;
  core.setState(value);
  $("stop").hidden = !["thinking", "working", "speaking", "waiting"].includes(value);
  // Leave a notice up long enough to read.
  if (Date.now() > notice) showStatus();
}

function showNotice(text) {
  notice = Date.now() + 4000;
  $("status").textContent = text;
  setTimeout(() => Date.now() >= notice && showStatus(), 4100);
}

// --- Events from Zoey ---

const handlers = {
  state: (m) => setState(m.value),
  level: (m) => core.setLevel(m.value),
  hotkey: (m) => { hotkey = m.name; showStatus(); },
  wake: (m) => $("wake").setAttribute("aria-pressed", String(m.on)),
  heard: (m) => { $("heard").textContent = m.text; $("said").textContent = ""; $("step").textContent = ""; },
  said: (m) => { $("said").textContent = m.text; $("said").classList.toggle("long", m.text.length > 130); },
  step: (m) => { $("step").textContent = m.total > 1 ? `Step ${m.index} of ${m.total}: ${m.text}` : ""; },
  reminder: (m) => { $("heard").textContent = ""; $("said").textContent = m.text; },
  notice: (m) => showNotice(m.text),
  done: () => { $("step").textContent = ""; if (!$("library").hidden) loadLibrary(); },
  closed: () => { events.close(); setState("offline"); },
};

const events = new EventSource(`/events?token=${encodeURIComponent(token)}`);
events.onmessage = (e) => {
  const message = JSON.parse(e.data);
  handlers[message.event]?.(message);
};
events.onerror = () => setState("offline");

// --- Hold to talk: the core itself, or Space when you aren't typing ---

let holding = false;
function hold(down) {
  if (down === holding || (down && state === "starting")) return;
  holding = down;
  send("hold", { down }).catch(() => setState("offline"));
}
$("core").addEventListener("pointerdown", (e) => { $("core").setPointerCapture(e.pointerId); hold(true); });
for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) $("core").addEventListener(name, () => hold(false));
addEventListener("blur", () => hold(false));
const spaceTalks = (e) => e.code === "Space" && !e.ctrlKey && !e.target.closest("input, button");
addEventListener("keydown", (e) => { if (spaceTalks(e)) { e.preventDefault(); if (!e.repeat) hold(true); } });
addEventListener("keyup", (e) => { if (e.code === "Space") hold(false); });

// --- Typing and buttons ---

$("type").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("text").value.trim();
  if (!text) return;
  $("text").value = "";
  send("command", { text }).catch(() => setState("offline"));
});
$("stop").addEventListener("click", () => send("stop"));
$("wake").addEventListener("click", () => send("wake", { on: $("wake").getAttribute("aria-pressed") !== "true" }));

// --- The side panel ---

let library = null;
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function drawLibrary() {
  const wanted = $("filter").value.trim().toLowerCase();
  const content = $("library-content");
  content.replaceChildren();
  const section = (title, items) => {
    if (!items.length) return;
    const list = element("ul");
    list.append(...items);
    content.append(element("h2", title), list);
  };
  const matches = (...texts) => texts.join(" ").toLowerCase().includes(wanted);

  section("Routines you taught me", library.routines.filter((r) => matches(r.command)).map((r) => {
    const item = element("li", "", "routine"), words = element("div", r.command);
    const score = r.worked || r.failed ? ` Worked ${r.worked} of ${r.worked + r.failed} times.` : "";
    words.append(element("small", `${r.steps.join(", then ")}.${score}`));
    const forget = element("button", "Forget");
    forget.addEventListener("click", async () => {
      if (!confirm(`Forget “${r.command}”?`)) return;
      library = await send("forget", { command: r.command });
      drawLibrary();
    });
    item.append(words, forget);
    return item;
  }));
  section("Coming up", library.schedule.filter((e) => matches(e.text)).map((e) => {
    const item = element("li", e.text);
    const when = new Date(e.at).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
    item.append(element("small", e.repeat ? `${when}, repeats ${e.repeat === "weekday" ? "on weekdays" : e.repeat}` : when));
    return item;
  }));
  section("To do", library.todos.filter((t) => matches(t)).map((t) => element("li", t)));
  for (const [group, skills] of Object.entries(library.skills)) {
    section(group, skills.filter((s) => matches(s.name, s.description, group)).map((s) => {
      const item = element("li", `${s.name} `);
      if (s.asks) item.append(element("span", "asks first", "asks"));
      item.append(element("small", s.description));
      return item;
    }));
  }
  if (!content.children.length) content.append(element("h2", "Nothing matches that."));
}

async function loadLibrary() {
  library = await send("library");
  drawLibrary();
}
function toggleLibrary(open) {
  $("library").hidden = !open;
  $("open-library").setAttribute("aria-expanded", String(open));
  if (open) loadLibrary().then(() => $("filter").focus());
  else $("open-library").focus();
}
$("open-library").addEventListener("click", () => toggleLibrary($("library").hidden));
$("close-library").addEventListener("click", () => toggleLibrary(false));
$("filter").addEventListener("input", drawLibrary);
addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("library").hidden) toggleLibrary(false); });
