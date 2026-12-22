"use strict";
const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
const MODELS = ["claude", "gemini"];
const NAMES = { claude: "Claude", gemini: "Antigravity" };
const ROLE_KO = { answer: "답변", review: "검토", rebut: "반론" };
const MODEL_KO = { opus: "Opus", sonnet: "Sonnet" };
const EFFORT_KO = { low: "낮음", medium: "보통", high: "높음", xhigh: "매우 높음" };
const TOOL_KO = [[/search|scholar|arxiv|pubmed|lookup/i, "자료를 찾는 중"], [/fetch|url|browser/i, "웹 문서를 읽는 중"], [/read|grep|glob|list|view|file/i, "파일을 읽는 중"]];
const RESEARCH = { claude: ["plugin:research-desk:reference-lookup-hosted"], gemini: ["arxiv", "pubmed", "semantic-scholar"] };
let busy = false, lastMode = null, settings = {}, state = null, queued = null;
let seq = 0, ready = false, buffer = [], shown = new Set();
const live = {};  // 모델 → 지금 오고 있는 답 { box, text, since, done: 다 그린 글자 수, nodes: 다 그린 요소 수 }

/* ── 언어: 한국어 문구가 원본이고, 영어일 때만 en.js에서 찾아 바꾼다 ── */
let lang = document.documentElement.lang;  // 서버가 설정값을 넣어 준다
const tr = (ko, ...args) => (lang === "en" && EN[ko] || ko).replace(/\{(\d)\}/g, (_, i) => args[i]);
const trError = (msg) => lang === "en" ? Object.entries(EN_ERRORS).reduce((s, [ko, en]) => s.replace(ko, en), msg) : msg;
const fixed = [];  // index.html에 적힌 문구: [원문, 바꿔 넣는 함수]
for (const e of document.body.querySelectorAll("*")) {
  for (const n of e.childNodes) if (n.nodeType === Node.TEXT_NODE && n.data.trim()) { const ko = n.data; fixed.push(() => { n.data = ko.replace(ko.trim(), tr(ko.trim())); }); }
  for (const a of ["aria-label", "title", "placeholder"]) if (e.hasAttribute(a)) { const ko = e.getAttribute(a); fixed.push(() => e.setAttribute(a, tr(ko))); }
}
function setLang(v) {
  document.documentElement.lang = lang = v;
  for (const f of fixed) f();
}
setLang(lang);

async function api(path, body) {
  const headers = { "X-Tiebreak-Token": TOKEN };
  const r = await fetch(path, body === undefined ? { headers }
    : { method: "POST", body: JSON.stringify(body), headers: { ...headers, "Content-Type": "application/json" } });
  const data = (r.headers.get("Content-Type") || "").includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(trError(data.error || String(r.status)));
  return data;
}

// 물결표 하나는 취소선이 아니라 범위(50~200 µm)다
marked.use({ tokenizer: { del(src) { return src.startsWith("~~") ? false : undefined; } } });

// 모델 출력은 반드시 clean()만 거쳐 innerHTML에 들어간다 (spec 10)
// id/name/style과 입력 요소를 빼서, 모델 출력이 화면의 입력창이나 버튼을 흉내 내거나 가리지 못하게 한다
const PURIFY = { SANITIZE_NAMED_PROPS: true, FORBID_ATTR: ["id", "name", "style", "class"],
  FORBID_TAGS: ["style", "form", "input", "textarea", "select", "button", "dialog", "option"] };
DOMPurify.addHook("afterSanitizeAttributes", (n) => {  // 링크는 앱 창이 아니라 기본 브라우저에서 연다
  if (n.tagName === "A") { n.setAttribute("target", "_blank"); n.setAttribute("rel", "noopener noreferrer"); }
});
const clean = (html) => DOMPurify.sanitize(html, PURIFY);

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function notify(text) {
  $("notice").hidden = !text;
  $("notice").querySelector("span").textContent = text || "";
}

/* ── 스크롤: 맨 아래를 보고 있을 때만 새 글을 따라간다 ── */
let follow = true;
const log = $("log");
log.addEventListener("scroll", () => {
  follow = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
  $("jump").hidden = follow;
}, { passive: true });
function toBottom(force) {
  if (force) follow = true;
  if (follow) log.scrollTop = log.scrollHeight;
}
$("jump").onclick = () => toBottom(true);

/* ── 턴: 질문 하나 아래에 두 모델의 답이 같은 높이로 시작한다 ── */
function addTurn(text) {
  log.querySelector(".empty")?.remove();
  const turn = el("section", "turn"), cols = el("div", "cols");
  if (text) turn.append(el("p", "ask" + (text.length > 160 || text.includes("\n") ? " long" : ""), text));
  for (const m of MODELS) cols.append(el("article", `cell ${m}`));
  turn.append(cols);
  log.append(turn);
}

const cell = (model) => {
  if (!log.querySelector(".turn")) addTurn("");
  return log.querySelector(`.turn:last-child .cell.${model}`);
};

function addAnswer(model, role) {
  const box = el("div", "ans"), head = el("div", "state");
  box.dataset.role = role;
  head.append(el("span", "name", NAMES[model]), el("span", "label", tr(ROLE_KO[role] || "")), el("span", "use"));
  box.append(head, el("div", "prose"));
  const c = cell(model);
  c.querySelector(".wait")?.remove();
  c.append(box);
  return box;
}

function usageText(u) {
  if (!u) return "";
  const inp = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0);
  return tr("입력 {0} / 출력 {1}", inp.toLocaleString(), (u.output_tokens || 0).toLocaleString());
}

function finish(box, u) {
  const role = ROLE_KO[u.role] || "";
  box.classList.remove("live");
  box.classList.toggle("error", u.status === "error");
  box.querySelector(".light")?.remove();
  box.querySelector(".tool")?.remove();
  if (u.status === "error") box.querySelector(".label").before(el("i", "light red"));
  box.querySelector(".label").textContent = tr({ stopped: `${role} 중단됨`, error: `${role} 실패` }[u.status] || role);
  box.querySelector(".use").textContent = usageText(u.usage);
  box.querySelector(".prose").innerHTML = clean(marked.parse(u.text || ""));
  if (u.status === "error") box.append(el("div", "err", u.error ? trError(u.error) : tr("답을 받지 못했습니다. 다시 보내 보세요.")));
}

/* ── 오는 중인 답: 화면 갱신마다 한 번만, 마지막 문단만 다시 그린다 ── */
function startLive(model, role, text) {
  const box = addAnswer(model, role || "answer");
  box.classList.add("live");
  box.querySelector(".label").before(el("i", "light"));
  live[model] = { box, text: text || "", since: Date.now(), done: 0, nodes: 0 };
  tick();
  if (text) schedule();
  return live[model];
}

let scheduled = 0;
const dirty = new Set();
function schedule(model) {
  for (const m of model ? [model] : Object.keys(live)) dirty.add(m);
  scheduled ||= requestAnimationFrame(paint);
}

function paint() {
  scheduled = 0;
  for (const m of dirty) if (live[m]) paintLive(live[m]);
  dirty.clear();
  toBottom();
}

function paintLive(l) {
  const body = l.box.querySelector(".prose");
  const tokens = marked.lexer(l.text.slice(l.done)), html = (t) => clean(marked.parser(Object.assign([t], { links: tokens.links })));
  while (body.childNodes.length > l.nodes) body.lastChild.remove();  // 지난번에 그린 마지막 문단을 지운다
  for (const t of tokens.slice(0, -1)) {
    body.insertAdjacentHTML("beforeend", html(t));
    l.done += t.raw.length;
  }
  l.nodes = body.childNodes.length;
  if (tokens.length) body.insertAdjacentHTML("beforeend", html(tokens[tokens.length - 1]));
}

function tick() {
  for (const l of Object.values(live)) {
    const s = Math.round((Date.now() - l.since) / 1000);
    l.box.querySelector(".label").textContent = tr(`${ROLE_KO[l.box.dataset.role]} 중, {0}초`, s);
  }
}
setInterval(tick, 1000);

function showTool(l, name) {
  const t = l.box.querySelector(".tool") || el("div", "tool");
  t.textContent = tr((TOOL_KO.find(([re]) => re.test(name)) || [0, "도구를 쓰는 중"])[1]);
  l.box.querySelector(".prose").before(t);
}

/* ── 서버 이벤트 ── */
function handle(ev) {
  if (ev.type === "busy") return setBusy(ev.value);
  if (ev.type === "user") {
    addTurn(ev.text);
    const cur = $("convs").querySelector("[aria-current] span");
    if (cur?.textContent === tr("새 대화")) cur.textContent = ev.text.slice(0, 40);
    return toBottom(true);
  }
  if (ev.type === "start") {
    startLive(ev.model, ev.role);
    const other = MODELS.find((m) => m !== ev.model);
    if (ev.role === "answer" && lastMode === "single" && !cell(other).childNodes.length)
      cell(other).append(el("p", "wait", tr("{0}의 답이 끝나면 검토합니다.", NAMES[ev.model])));
    return toBottom();
  }
  if (ev.type === "delta") {
    const l = live[ev.model] || startLive(ev.model);
    l.text += ev.text.replaceAll("\r", "");  // marked가 줄바꿈을 바꾸면 done 위치가 어긋난다
    return schedule(ev.model);
  }
  if (ev.type === "tool") {
    const l = live[ev.model] || startLive(ev.model);
    if (l.text && !l.text.endsWith("\n\n")) l.text += "\n\n";  // 서버가 저장하는 글과 같게 도구 앞뒤를 나눈다
    showTool(l, ev.name);
    return toBottom();
  }
  if (ev.type === "end") {
    const l = live[ev.model];
    delete live[ev.model];
    if (ev.id && shown.has(ev.id)) return l?.box.remove();  // 상태를 읽을 때 이미 그린 답
    if (ev.id) shown.add(ev.id);
    finish(l ? l.box : addAnswer(ev.model, ev.role), ev);
    $("announce").textContent = `${NAMES[ev.model]} ${tr(ev.status === "ok" ? `${ROLE_KO[ev.role]} 완료` : `${ROLE_KO[ev.role]} 중단`)}`;
    return toBottom();
  }
  if (ev.type === "rate_limit") {
    const d = ev.data || {};
    if (!d.status || d.status === "allowed") return;
    const at = d.resetsAt ? tr(" {0}에 풀립니다.", new Date(d.resetsAt * 1000).toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit" })) : "";
    notify(tr(d.status === "rejected" ? "Claude 사용 한도에 도달했습니다." : "Claude 사용 한도가 얼마 남지 않았습니다.") + at);
  }
}

function setBusy(v) {
  busy = v;
  $("stop").hidden = !v;
  $("rebut").disabled = v || lastMode !== "both";
  $("new").disabled = v;
  for (const b of $("convs").querySelectorAll("button")) {
    b.disabled = v;
    b.querySelector(".light")?.remove();
    if (v && b.hasAttribute("aria-current")) b.append(el("i", "light"));
  }
  if (!v) {
    for (const w of log.querySelectorAll(".wait")) w.remove();  // 답이 실패하거나 멈춰 검토가 시작되지 않은 경우
    if (queued) { const q = queued; setQueue(null); post(q); }
  }
}

/* ── 상태 그리기 ── */
function setSelect(sel, values, current, labels = {}) {
  sel.replaceChildren(...(values.includes(current) ? values : [current, ...values]).map((v) => new Option(tr(labels[v] || v), v)));
  sel.value = current;
}

function dayLabel(updated) {
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(updated * 1000).setHours(0, 0, 0, 0)) / 864e5);
  return tr(days <= 0 ? "오늘" : days === 1 ? "어제" : days < 8 ? "지난 7일" : "이전");
}

function renderConvs() {
  const cur = state.conversation.id, list = $("convs");
  const rows = state.conversations.filter((c) => c.id === cur || c.title !== "(빈 대화)");
  let day = "";
  list.replaceChildren();
  for (const c of rows) {
    const d = dayLabel(c.updated);
    if (d !== day) list.append(el("h3", "", day = d));
    const b = el("button", "item");
    b.type = "button";
    b.append(el("span", "", c.title === "(빈 대화)" ? tr("새 대화") : c.title));
    b.title = c.title === "(빈 대화)" ? tr("(빈 대화)") : c.title;
    if (c.id === cur) b.setAttribute("aria-current", "page");
    else b.onclick = () => openConv("/api/open", { id: c.id });
    list.append(b);
  }
}

function render(st) {
  state = st;
  settings = st.settings;
  const cwd = st.conversation.cwd, us = st.conversation.utterances;
  $("folder").querySelector("span").textContent = cwd.split(/[\\/]/).filter(Boolean).pop() || cwd;
  $("folder").title = tr("두 모델이 읽는 폴더: {0}", cwd);
  setSelect($("claude-model"), ["opus", "sonnet"], settings.claude_model, MODEL_KO);
  setSelect($("claude-effort"), ["low", "medium", "high", "xhigh"], settings.claude_effort, EFFORT_KO);
  setSelect($("gemini-model"), [], settings.gemini_model);
  for (const m of MODELS) delete live[m];
  log.replaceChildren();
  shown = new Set(us.map((u) => u.id));
  for (const u of us) {
    if (u.speaker === "user") addTurn(u.text);
    else finish(addAnswer(u.speaker, u.role), u);
  }
  if (!us.length) {
    const e = el("div", "empty");
    e.append(el("h1", "", tr("무엇을 함께 검토할까요?")), el("p", "", tr("한 번 물으면 한 모델이 답하고, 다른 모델이 검토합니다.")));
    log.append(e);
  }
  for (const [m, l] of Object.entries(st.live || {})) startLive(m, l.role, l.text);
  // 새로고침 뒤에도 [서로 반론]이 켜지도록: 마지막 질문에 두 모델이 모두 답했으면 함께 답변이었다
  const after = us.slice(us.map((u) => u.speaker).lastIndexOf("user") + 1);
  lastMode = MODELS.every((m) => after.some((u) => u.speaker === m && u.role !== "review")) ? "both" : null;
  renderConvs();
  setBusy(st.busy);
  toBottom(true);
  requestAnimationFrame(() => toBottom(true));  // 건너뛴 턴의 실제 높이가 잡힌 뒤 한 번 더
  loadModels();
}

let geminiModels = [];
async function loadModels() {
  try { if (!geminiModels.length) geminiModels = (await api("/api/models")).gemini; } catch { /* 목록이 없어도 현재 값으로 동작 */ }
  if (geminiModels.length) setSelect($("gemini-model"), geminiModels, settings.gemini_model);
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
    } catch { es.close(); setTimeout(connect, 3000); }
  };
  es.onmessage = (m) => onEvent(JSON.parse(m.data));
  es.onerror = () => { es.close(); setTimeout(connect, 3000); };
}

/* ── 보내기 ── */
const picked = (id) => $(id).querySelector("[aria-pressed=true]").value;
for (const id of ["mode", "answerer"]) $(id).onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  for (const x of $(id).children) x.setAttribute("aria-pressed", x === b);
  $("answerer").hidden = picked("mode") !== "single";
};

function setQueue(msg) {
  queued = msg;
  $("queue").hidden = !msg;
  $("queue-text").textContent = msg ? msg.text : "";
}

function restore(text) { $("input").value = [text, $("input").value].filter(Boolean).join("\n"); }

async function post(msg) {
  const prev = lastMode;
  lastMode = msg.mode;  // busy 해제 이벤트가 응답보다 먼저 올 수 있어 미리 기록
  try { await api("/api/send", msg); notify(""); }
  catch (e) { lastMode = prev; restore(msg.text); notify(tr("보내지 못했습니다: {0}", e.message)); }
}

function send() {
  const text = $("input").value;
  if (!text.trim()) return;
  const msg = { text, mode: picked("mode"), answerer: picked("mode") === "single" ? picked("answerer") : null };
  if (busy && queued) return notify(tr("이미 대기 중인 메시지가 있습니다. 취소하고 다시 보내세요."));
  $("input").value = "";
  if (busy) setQueue(msg); else post(msg);
}

$("send").onclick = send;
$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
$("input").addEventListener("focus", () => api("/api/warm", {}).catch(() => {}));
$("queue-cancel").onclick = () => { restore(queued.text); setQueue(null); $("input").focus(); };
$("notice-close").onclick = () => notify("");
$("stop").onclick = () => {
  if (queued) { restore(queued.text); setQueue(null); }  // 중지했는데 다음 메시지가 저절로 나가지 않게
  api("/api/stop", {}).catch((e) => notify(e.message));
};
$("rebut").onclick = () => api("/api/rebut", {}).catch((e) => notify(e.message));

/* ── 대화 목록 ── */
function toggleSide(open) { $("side").classList.toggle("open", open); $("menu").setAttribute("aria-expanded", open); }
$("menu").onclick = (e) => { e.stopPropagation(); toggleSide(!$("side").classList.contains("open")); };
document.addEventListener("click", (e) => { if (!$("side").contains(e.target)) toggleSide(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleSide(false); });

async function openConv(path, body) {
  try {
    const st = await api(path, body);
    notify("");
    render(st);
    seq = Math.max(seq, st.seq);
    toggleSide(false);
    $("input").focus();
  } catch (e) { notify(e.message); }
}
$("new").onclick = async () => {
  if (!state.native) return openConv("/api/new", {});
  try {
    const { folder } = await api("/api/pick-folder", {});
    if (folder) openConv("/api/new", { cwd: folder });
  } catch (e) { notify(e.message); }
};

/* ── 설정과 연결 ── */
async function saveSettings(patch) {
  try { settings = await api("/api/settings", patch); return true; }
  catch (e) { notify(tr("설정을 저장하지 못했습니다: {0}", e.message)); return false; }
}
for (const [id, key] of [["claude-model", "claude_model"], ["claude-effort", "claude_effort"], ["gemini-model", "gemini_model"]])
  $(id).onchange = async () => { if (!await saveSettings({ [key]: $(id).value })) $(id).value = settings[key]; };

async function loadConn(model) {
  const box = $("conn-" + model);
  box.textContent = tr("불러오는 중");
  const list = await api(`/api/connectors?model=${model}`);
  box.replaceChildren();
  if (!list.length) box.textContent = tr("목록을 읽지 못했습니다. 터미널에서 CLI가 실행되는지 확인하세요.");
  for (const c of list) {
    const label = el("label", "conn" + (c.usable ? "" : " off")), cb = el("input");
    Object.assign(cb, { type: "checkbox", checked: c.enabled, disabled: !c.usable });
    cb.dataset.name = c.name;
    label.append(cb, el("span", "", c.name + (c.usable ? "" : tr(" (여기서는 쓸 수 없음)"))));
    label.title = c.detail;
    box.append(label);
  }
}
$("open-settings").onclick = () => {
  toggleSide(false);
  $("brief").checked = settings.brief;
  $("lang").value = settings.lang;
  $("settings").showModal();
  for (const m of MODELS) loadConn(m).catch((e) => { $("conn-" + m).textContent = tr("오류: {0}", e.message); });
};
$("settings-cancel").onclick = () => $("settings").close();
$("research-bundle").onclick = () => {
  for (const m of MODELS) for (const cb of $("conn-" + m).querySelectorAll("input"))
    if (RESEARCH[m].includes(cb.dataset.name) && !cb.disabled) cb.checked = true;
};
$("settings-save").onclick = async () => {
  const enabled = {};
  for (const m of MODELS) {
    const boxes = [...$("conn-" + m).querySelectorAll("input")];
    enabled[m] = boxes.length ? boxes.filter((b) => b.checked).map((b) => b.dataset.name) : settings.enabled[m];
  }
  const saved = await saveSettings({ brief: $("brief").checked, lang: $("lang").value, enabled });
  $("settings").close();
  if (saved && settings.lang !== lang) {
    setLang(settings.lang);
    refresh().catch((e) => notify(e.message));
  }
};
$("export").onclick = async () => {
  try {
    if (state.native) { await api("/api/export", {}); return; }
    const a = el("a");
    a.href = URL.createObjectURL(new Blob([await api("/api/export")], { type: "text/markdown" }));
    a.download = `tiebreak-${state.conversation.id}.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { $("settings").close(); notify(tr("내보내지 못했습니다: {0}", e.message)); }
};

if (!TOKEN) log.append(el("p", "err", tr("주소에 접속 토큰이 없습니다. Tiebreak을 다시 실행해 열린 창을 쓰세요.")));
else connect();
