"use strict";
const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
const NAMES = { claude: "Claude", gemini: "Gemini" };
const ROLE_KO = { answer: "답변", review: "검토", rebut: "반론" };
const RESEARCH = { claude: ["plugin:research-desk:reference-lookup-hosted"], gemini: ["arxiv", "pubmed", "semantic-scholar"] };
let busy = false, lastMode = null, settings = {};
let seq = 0, ready = false, buffer = [], shown = new Set();

async function api(path, body) {
  const opt = { headers: { "X-Duet-Token": TOKEN } };
  if (body !== undefined) Object.assign(opt, { method: "POST", body: JSON.stringify(body) }, { headers: { ...opt.headers, "Content-Type": "application/json" } });
  const r = await fetch(path, opt);
  const data = (r.headers.get("Content-Type") || "").includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(data.error || r.status);
  return data;
}

// 모델 출력은 반드시 이 함수만 거쳐 innerHTML에 들어간다 (spec 10)
// id/name/style과 입력 요소를 빼서, 모델 출력이 화면의 입력창이나 버튼을 흉내 내거나 가리지 못하게 한다
const PURIFY = { SANITIZE_NAMED_PROPS: true, FORBID_ATTR: ["id", "name", "style"],
  FORBID_TAGS: ["style", "form", "input", "textarea", "select", "button", "dialog", "option"] };
const md = (text) => DOMPurify.sanitize(marked.parse(text || ""), PURIFY);

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function scroll(log) { log.scrollTop = log.scrollHeight; }

function addUser(text) {
  for (const m of ["claude", "gemini"]) {
    const log = $("log-" + m);
    log.append(el("div", "msg user", text));
    scroll(log);
  }
}

function tokens(usage) {
  if (!usage) return "";
  const inp = (usage.input_tokens || 0) + (usage.cache_creation_input_tokens || 0) + (usage.cache_read_input_tokens || 0);
  return `입력 ${inp.toLocaleString()} · 출력 ${(usage.output_tokens || 0).toLocaleString()}`;
}

function bubble(model, role) {
  const box = el("div", `msg ${model}`);
  const meta = el("div", "meta");
  meta.append(el("span", "role", `${NAMES[model]} ${ROLE_KO[role] || ""}`), el("span", "status"), el("span", "usage"));
  box.append(meta, el("div", "body"));
  $("log-" + model).append(box);
  return box;
}

function fill(box, u) {
  box.classList.remove("live");
  box.classList.toggle("stopped", u.status === "stopped");
  box.classList.toggle("error", u.status === "error");
  box.querySelector(".status").textContent = { stopped: "중단됨", error: "오류" }[u.status] || "";
  box.querySelector(".usage").textContent = tokens(u.usage);
  box.querySelector(".body").innerHTML = md(u.text);
  box.querySelector(".tool")?.remove();
  if (u.error) box.append(el("div", "err", u.error));
}

const live = {};
function liveBox(model, role) {
  if (!live[model]) {
    live[model] = bubble(model, role || "answer");
    live[model].classList.add("live");
  }
  return live[model];
}

function handle(ev) {
  if (ev.type === "busy") return setBusy(ev.value);
  if (ev.type === "user") {
    const opt = $("conv").selectedOptions[0];
    if (opt && opt.textContent.startsWith("(빈 대화)")) opt.textContent = `${ev.text.slice(0, 40)} · ${opt.value}`;
    return addUser(ev.text);
  }
  if (ev.type === "start") { delete live[ev.model]; liveBox(ev.model, ev.role); return; }
  if (ev.type === "delta") {
    const box = liveBox(ev.model);
    box.querySelector(".body").textContent += ev.text;
    return scroll($("log-" + ev.model));
  }
  if (ev.type === "tool") {
    const box = liveBox(ev.model);
    const t = box.querySelector(".tool") || box.appendChild(el("div", "tool"));
    t.textContent = `🔧 ${ev.name} 사용 중`;
    return;
  }
  if (ev.type === "end") {
    if (ev.id && shown.has(ev.id)) {  // 상태를 읽을 때 이미 그린 답이면 진행 중 칸만 치운다
      live[ev.model]?.remove();
      delete live[ev.model];
      return;
    }
    if (ev.id) shown.add(ev.id);
    const box = live[ev.model] || bubble(ev.model, ev.role);
    delete live[ev.model];
    fill(box, ev);
    return scroll($("log-" + ev.model));
  }
  if (ev.type === "rate_limit") {
    const d = ev.data || {};
    const reset = d.resetsAt ? ` (재설정 ${new Date(d.resetsAt * 1000).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })})` : "";
    $("claude-limit").textContent = d.status === "allowed" ? "한도: 정상" : `한도: ${d.status || "?"}${reset}`;
  }
}

function setBusy(v) {
  busy = v;
  $("send").disabled = v;
  $("stop").hidden = !v;
  $("rebut").disabled = v || lastMode !== "both";
  $("conv").disabled = v;
}

function option(sel, value, label) {
  const o = el("option", "", label || value);
  o.value = value;
  sel.append(o);
}

function setSelect(sel, values, current) {
  sel.replaceChildren();
  for (const v of values.includes(current) ? values : [current, ...values]) option(sel, v);
  sel.value = current;
}

function render(st) {
  settings = st.settings;
  const conv = $("conv");
  conv.replaceChildren();
  option(conv, "__new", "+ 새 대화");
  for (const c of st.conversations) option(conv, c.id, `${c.title} · ${c.id}`);
  if (!st.conversations.some((c) => c.id === st.conversation.id)) option(conv, st.conversation.id, `(빈 대화) · ${st.conversation.id}`);
  conv.value = st.conversation.id;
  $("cwd").textContent = st.conversation.cwd;
  $("brief").checked = settings.brief;
  setSelect($("claude-model"), ["opus", "sonnet"], settings.claude_model);
  setSelect($("claude-effort"), ["low", "medium", "high", "xhigh"], settings.claude_effort);
  setSelect($("gemini-model"), [], settings.gemini_model);
  for (const m of ["claude", "gemini"]) { $("log-" + m).replaceChildren(); delete live[m]; }
  shown = new Set(st.conversation.utterances.map((u) => u.id));
  for (const u of st.conversation.utterances) {
    if (u.speaker === "user") addUser(u.text);
    else fill(bubble(u.speaker, u.role), u);
  }
  for (const [m, l] of Object.entries(st.live || {})) liveBox(m, l.role).querySelector(".body").textContent = l.text;
  // 새로고침 뒤에도 [서로 반론]이 켜지도록: 마지막 사용자 발언 뒤에 두 모델이 모두 답했으면 동시 출력이었다
  const us = st.conversation.utterances, i = us.map((u) => u.speaker).lastIndexOf("user");
  const after = us.slice(i + 1);
  lastMode = after.some((u) => u.speaker === "claude" && u.role !== "review") && after.some((u) => u.speaker === "gemini" && u.role !== "review") ? "both" : null;
  setBusy(st.busy);
  loadModels();
}

async function loadModels() {
  try {
    const m = await api("/api/models");
    if (m.gemini.length) setSelect($("gemini-model"), m.gemini, settings.gemini_model);
  } catch (e) { /* 모델 목록은 없어도 현재 값으로 동작 */ }
}

async function refresh() {
  const st = await api("/api/state");
  render(st);
  seq = st.seq;
}

function onEvent(ev) {
  if (!ready) return buffer.push(ev);
  if (ev.seq <= seq) return;  // 상태에 이미 반영된 이벤트
  seq = ev.seq;
  handle(ev);
}

// 이벤트 연결을 먼저 연 뒤 상태를 읽어, 그 사이에 나온 이벤트를 놓치지 않는다
function connect() {
  ready = false;
  buffer = [];
  const es = new EventSource(`/api/events?t=${encodeURIComponent(TOKEN)}`);
  es.onopen = async () => {
    try {
      await refresh();
      ready = true;
      for (const ev of buffer.splice(0)) onEvent(ev);
    } catch (e) { es.close(); setTimeout(connect, 3000); }
  };
  es.onmessage = (m) => onEvent(JSON.parse(m.data));
  es.onerror = () => { es.close(); setTimeout(connect, 3000); };
}

const mode = () => document.querySelector('input[name="mode"]:checked').value;

async function send() {
  const text = $("input").value;
  if (!text.trim() || busy) return;
  const prev = lastMode;
  lastMode = mode();  // busy 해제 이벤트가 응답보다 먼저 올 수 있어 미리 기록
  try {
    await api("/api/send", { text, mode: mode(), answerer: mode() === "single" ? $("answerer").value : null });
    $("input").value = "";
  } catch (e) { lastMode = prev; alert(`보내기 실패: ${e.message}`); }
}

async function saveSettings(patch) {
  try { settings = await api("/api/settings", patch); } catch (e) { alert(`설정 저장 실패: ${e.message}`); }
}

$("send").onclick = send;
$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
$("stop").onclick = () => api("/api/stop", {});
$("rebut").onclick = () => api("/api/rebut", {}).catch((e) => alert(e.message));
for (const r of document.querySelectorAll('input[name="mode"]')) r.onchange = () => { $("answerer-wrap").hidden = mode() !== "single"; };
$("brief").onchange = () => saveSettings({ brief: $("brief").checked });
$("claude-model").onchange = () => saveSettings({ claude_model: $("claude-model").value });
$("claude-effort").onchange = () => saveSettings({ claude_effort: $("claude-effort").value });
$("gemini-model").onchange = () => saveSettings({ gemini_model: $("gemini-model").value });
$("conv").onchange = async () => {
  const v = $("conv").value;
  try {
    const st = await (v === "__new" ? api("/api/new", {}) : api("/api/open", { id: v }));
    render(st);
    seq = Math.max(seq, st.seq);
  } catch (e) { alert(e.message); refresh(); }
};
$("export").onclick = async () => {
  const text = await api("/api/export");
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  a.download = `duet-${$("conv").value}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
};

async function loadConn(model) {
  const box = $("conn-" + model);
  box.textContent = "불러오는 중…";
  const list = await api(`/api/connectors?model=${model}`);
  box.replaceChildren();
  if (!list.length) box.textContent = "목록을 읽지 못했습니다.";
  for (const c of list) {
    const label = el("label", "conn-item" + (c.usable ? "" : " off"));
    const cb = el("input");
    Object.assign(cb, { type: "checkbox", checked: c.enabled, disabled: !c.usable });
    cb.dataset.name = c.name;
    label.append(cb, ` ${c.name}`, c.usable ? "" : " — 이 모드에서 사용 불가");
    label.title = c.detail;
    box.append(label);
  }
}
$("open-conn").onclick = () => {
  $("conn").showModal();
  for (const m of ["claude", "gemini"]) loadConn(m).catch((e) => { $("conn-" + m).textContent = `오류: ${e.message}`; });
};
$("conn-cancel").onclick = () => $("conn").close();
$("research-bundle").onclick = () => {
  for (const m of ["claude", "gemini"])
    for (const cb of $("conn-" + m).querySelectorAll("input")) if (RESEARCH[m].includes(cb.dataset.name) && !cb.disabled) cb.checked = true;
};
$("conn-save").onclick = async () => {
  const enabled = {};
  for (const m of ["claude", "gemini"]) {
    const boxes = [...$("conn-" + m).querySelectorAll("input")];
    enabled[m] = boxes.length ? boxes.filter((b) => b.checked).map((b) => b.dataset.name) : settings.enabled[m];
  }
  await saveSettings({ enabled });
  $("conn").close();
};

if (!TOKEN) document.body.prepend(el("p", "err", "주소에 접속 토큰이 없습니다 — 터미널에 출력된 주소로 다시 여세요."));
else connect();
