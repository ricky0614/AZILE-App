"use strict";

// ---------------------------------------------------------------- Python との窓口
// アプリ版は pywebview（window.pywebview.api）、開発用のブラウザ版は POST /api/<操作名>。
let bridge = null;

function waitForBridge() {
  return new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api) return resolve("pywebview");
    let done = false;
    window.addEventListener("pywebviewready", () => { if (!done) { done = true; resolve("pywebview"); } });
    setTimeout(() => { if (!done) { done = true; resolve(window.pywebview ? "pywebview" : "http"); } }, 600);
  });
}

async function api(method, ...args) {
  if (bridge === "pywebview") return window.pywebview.api[method](...args);
  const res = await fetch(`/api/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || "エラーが発生しました");
  return body.result;
}

// ブラウザ版では、画面が開いていることを定期的に知らせる。
// アプリがウィンドウを開けずブラウザで代わりに起動したとき、タブを閉じたらアプリが終わるようにするため。
function startHeartbeat() {
  const beat = () => fetch("/heartbeat", { method: "POST" }).catch(() => {});
  beat();
  setInterval(beat, 15000);
}

// ---------------------------------------------------------------- 共通
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c != null) node.append(c);
  return node;
}

function show(screenId) {
  for (const id of ["home", "dialogue", "result"]) $(id).hidden = id !== screenId;
  window.scrollTo(0, 0);
}

let errorTimer = null;
function showError(err) {
  const box = $("error");
  box.textContent = (err && err.message) || String(err);
  box.hidden = false;
  clearTimeout(errorTimer);
  errorTimer = setTimeout(() => { box.hidden = true; }, 5000);
}

function signed(n) { return n > 0 ? `+${n}` : `${n}`; }

const state = { scenarios: [], selected: null, mode: "learning", status: null, sending: false };

// ---------------------------------------------------------------- ホーム
function renderHome() {
  const list = $("scenario-list");
  list.replaceChildren();
  for (const s of state.scenarios) {
    const card = el("button", {
      class: "scenario-card", type: "button", role: "radio",
      "aria-checked": String(s.id === state.selected), "data-id": s.id,
    },
      el("h3", { text: s.title }),
      el("p", { text: s.description }),
      el("p", {}, el("strong", { text: `${s.consultant_name}　` }), s.consultant_profile),
    );
    card.addEventListener("click", () => { state.selected = s.id; renderHome(); });
    list.append(card);
  }
  show("home");
  refreshLlm();
}

async function startPractice(scenarioId, mode) {
  try {
    state.status = await api("start", scenarioId, mode);
    renderDialogue();
    show("dialogue");
    $("chat-input").focus();
  } catch (e) { showError(e); }
}

// ---------------------------------------------------------------- AI（Ollama）の設定
let llmTimer = null;

function renderLlm(st) {
  $("llm-enabled").checked = st.enabled;
  if (document.activeElement !== $("llm-model")) $("llm-model").value = st.model;
  const status = $("llm-status");
  const pull = st.pull;
  let text, cls;
  if (pull.running) {
    text = `${pull.model}：${pull.status}… ${pull.percent != null ? pull.percent + "%" : ""}`;
    cls = "";
  } else if (st.starting) {
    text = "AI を起動しています…";
    cls = "";
  } else if (!st.running && st.bundled) {
    text = st.failed
      ? "AI を起動できませんでした。アプリを再起動してもう一度お試しください。"
      : "チェックを入れると、アプリに入っている AI を準備します。";
    cls = st.failed ? "warn" : "";
  } else if (!st.running) {
    text = "AI（Ollama）が見つかりません。";
    cls = "warn";
  } else if (!st.has_model) {
    text = pull.error || `AI のモデル（${st.model}）を最初に一度だけダウンロードしてください（約 3 GB、インターネット接続が必要）。`;
    cls = "warn";
  } else {
    text = st.enabled ? `準備OK：${st.model} であなたの発言を理解します。` : `使えます（${st.model}）。チェックを入れると有効になります（今は辞書で判定）。`;
    cls = "ok";
  }
  status.textContent = text;
  status.className = `llm-status ${cls}`;
  $("llm-pull").disabled = !(st.running || st.bundled) || pull.running || st.starting;
  $("llm-pull").hidden = st.running && st.has_model;
  $("llm-proxy").hidden = !(st.proxy_auth_needed && !pull.running && !st.has_model);
  $("llm-proxy-host").textContent = st.proxy;
  if (st.proxy_auth_needed && !pull.running) {
    status.textContent = "モデルをダウンロードするには、プロキシへのログインが必要です。";
  }
  $("llm-import").disabled = $("llm-pull").disabled;
  $("llm-import").hidden = $("llm-pull").hidden;
  clearTimeout(llmTimer);
  if ((pull.running || st.starting) && !$("home").hidden) llmTimer = setTimeout(refreshLlm, 1000);
}

async function refreshLlm() {
  try { renderLlm(await api("llm_status")); } catch (e) { showError(e); }
}

async function setLlm() {
  try {
    renderLlm(await api("llm_set", $("llm-enabled").checked, $("llm-model").value));
  } catch (e) { showError(e); refreshLlm(); }
}

// ---------------------------------------------------------------- 対話
function message(who, text, cls, cues) {
  return el("div", { class: `msg ${cls}` }, el("span", { class: "who", text: who }), text, cues);
}

function consultantMessage(name, turn) {
  return message(name, turn.reply, `consultant${turn.resistant ? " resistant" : ""}`);
}

// 発言をどう理解したか（文ごとのラベル・尋ねた事情）と、相談者の状態の変化
function turnCues(turn) {
  const cues = el("div", { class: "cues" });
  // 文ごとのラベル（複数の文があるときは「1文目：」と書く）と、尋ねていると判断した事情
  const many = turn.segments.length > 1;
  turn.segments.forEach((seg, i) => {
    const row = el("div", { class: "seg" });
    if (many) row.append(el("span", { class: "seg-no", text: `${i + 1}文目` }));
    for (const name of seg.labels) {
      const warn = name === "助言" || name === "否定・批判";
      row.append(el("span", { class: `chip${warn ? " warn" : ""}`, text: name }));
    }
    for (const name of seg.topics) row.append(el("span", { class: "chip topic", text: `話題：${name}` }));
    cues.append(row);
  });
  if (turn.source !== "llm") cues.append(el("span", { class: "chip muted-chip", text: "辞書で判定" }));
  cues.append(el("br"));
  const dt = turn.after.trust - turn.before.trust;
  const de = turn.after.emotion - turn.before.emotion;
  const delta = (label, d) => el("span", { class: `delta ${d > 0 ? "up" : d < 0 ? "down" : ""}`, text: `${label} ${signed(d)}` });
  cues.append(delta("信頼度", dt), "　", delta("感情", de));
  if (turn.before.stage !== turn.after.stage) {
    cues.append(`　段階 ${turn.before.stage_name} → ${turn.after.stage_name}`);
  }
  if (turn.reason) cues.append(el("div", { class: "reason", text: `判定の理由：${turn.reason}` }));
  return cues;
}

function renderDialogue() {
  const st = state.status;
  const learning = st.mode === "learning";
  $("dlg-scenario").textContent = st.scenario.title;
  $("dlg-name").textContent = st.scenario.consultant_name;
  $("dlg-profile").textContent = st.scenario.consultant_profile;
  $("dlg-turns").textContent = `${st.state.turn} / ${st.max_turns}`;
  $("dlg-turns-bar").style.width = `${(st.state.turn / st.max_turns) * 100}%`;

  $("state-panel").hidden = !learning;
  $("practice-note").hidden = learning;
  $("st-trust").textContent = `${st.state.trust} / 100`;
  $("st-trust-bar").style.width = `${st.state.trust}%`;
  $("st-emotion").textContent = signed(st.state.emotion);
  $("st-emotion-mark").style.left = `${(st.state.emotion + 100) / 2}%`;
  $("st-stage").textContent = st.state.stage_name;

  const log = $("chat-log");
  log.replaceChildren(message(st.scenario.consultant_name, st.opening, "consultant"));
  for (const t of st.turns) {
    log.append(message("あなた", t.user_text, "user", learning ? turnCues(t) : null));
    log.append(consultantMessage(st.scenario.consultant_name, t));
  }
  if (st.understanding_error) {
    log.append(el("p", { class: "notice", text: "AI が応答しなかったため、直前の発言は辞書（AZILE と同じ分類）で判定しました。ホーム画面の「AI による発言の理解」を確認してください。" }));
  }
  if (st.finished) {
    log.append(el("p", { class: "notice", text: "やりとりの上限に達しました。「終了して評価を見る」から振り返りましょう。" }));
  }
  $("chat-input").disabled = st.finished;
  $("send-button").disabled = st.finished || state.sending;
  $("end-button").disabled = st.turns.length === 0;
  log.scrollTop = log.scrollHeight;
}

async function send() {
  const input = $("chat-input");
  const text = input.value.trim();
  if (!text || state.sending || state.status.finished) return;
  state.sending = true;
  $("send-button").disabled = true;
  const log = $("chat-log");
  const pending = [
    message("あなた", text, "user"),
    message(state.status.scenario.consultant_name, "考えています…", "consultant typing"),
  ];
  log.append(...pending);
  log.scrollTop = log.scrollHeight;
  try {
    const res = await api("send", text);
    input.value = "";
    state.status = res.status;
    renderDialogue();
  } catch (e) {
    for (const node of pending) node.remove();
    showError(e);
  } finally {
    state.sending = false;
    $("send-button").disabled = state.status.finished;
    input.focus();
  }
}

// ---------------------------------------------------------------- 評価
function chartSvg(history) {
  // 信頼度（0〜100）と感情（-100〜100 を 0〜100 に換算）を同じグラフに描く
  const W = 640, H = 220, L = 36, R = 12, T = 12, B = 28;
  const n = Math.max(history.length - 1, 1);
  const x = (i) => L + ((W - L - R) * i) / n;
  const y = (v) => T + (H - T - B) * (1 - v / 100);
  const path = (vals) => vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const trust = history.map((s) => s.trust);
  const emotion = history.map((s) => (s.emotion + 100) / 2);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `信頼度は ${trust[0]} から ${trust.at(-1)}、感情は ${history[0].emotion} から ${history.at(-1).emotion} に変化`);
  const add = (tag, attrs, text) => {
    const node = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text != null) node.textContent = text;
    svg.append(node);
  };
  for (const v of [0, 50, 100]) {
    add("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "var(--line)" });
    add("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", "font-size": 11, fill: "var(--muted)" }, String(v));
  }
  history.forEach((_, i) => add("text", { x: x(i), y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)" }, String(i)));
  add("path", { d: path(emotion), fill: "none", stroke: "var(--emotion)", "stroke-width": 2.5, "stroke-dasharray": "6 4" });
  add("path", { d: path(trust), fill: "none", stroke: "var(--trust)", "stroke-width": 3 });
  return svg;
}

function renderResult(data) {
  const ev = data.evaluation;
  $("res-scenario").textContent = state.status.scenario.title;
  $("res-total").textContent = ev.total;
  $("res-max").textContent = ` / ${ev.max_total} 点`;

  const cats = $("res-categories");
  cats.replaceChildren();
  for (const c of ev.categories) {
    const fill = el("div", { class: "meter-fill" });
    fill.style.width = `${(c.score / c.max) * 100}%`;
    cats.append(el("div", { class: "cat" },
      el("div", { class: "meter-label" }, el("span", { text: c.name }), el("span", { text: `${c.score} / ${c.max}` })),
      el("div", { class: "meter" }, fill)));
  }

  const chart = $("res-chart");
  chart.replaceChildren(
    el("div", { class: "legend" },
      el("span", {}, el("i", { style: "background: var(--trust)" }), "信頼度（0〜100）"),
      el("span", {}, el("i", { style: "background: var(--emotion)" }), "感情（不快 0 〜 50 〜 100 安心）")),
    chartSvg(data.history),
    el("p", { class: "muted", text: "横軸はやりとりの回数（0 は話し始める前）です。" }));

  const overall = ev.feedback.filter((f) => f.turn_index == null);
  const turnImproves = ev.feedback.filter((f) => f.turn_index != null && f.kind === "improve").length;
  for (const [id, kind] of [["res-good", "good"], ["res-improve", "improve"]]) {
    const ul = $(id);
    ul.replaceChildren();
    const items = overall.filter((f) => f.kind === kind);
    for (const f of items) ul.append(el("li", { text: f.message }));
    if (kind === "improve" && turnImproves) {
      const lead = items.length ? "ほかに、" : "";
      ul.append(el("li", { text: `${lead}発言ごとの指摘が ${turnImproves} 件あります（下の「発言ごとの振り返り」で ⚠ の付いた発言）。` }));
    }
    if (!ul.children.length) ul.append(el("li", { class: "empty", text: "該当なし" }));
  }

  const review = $("res-turns");
  review.replaceChildren();
  const name = state.status.scenario.consultant_name;
  for (const t of data.turns) {
    const notes = ev.feedback.filter((f) => f.turn_index === t.index);
    const mark = notes.some((f) => f.kind === "improve") ? "　⚠" : "";
    const details = el("details", {},
      el("summary", { text: `${t.index + 1}回目：${t.user_text}${mark}` }),
      el("div", { class: "pair" },
        message("あなた", t.user_text, "user", turnCues(t)),
        consultantMessage(name, t)),
      ...notes.map((f) => el("div", { class: `turn-feedback ${f.kind}`, text: f.message })));
    if (mark) details.open = true;
    review.append(details);
  }
  show("result");
}

async function finish() {
  try {
    renderResult(await api("evaluate"));
  } catch (e) { showError(e); }
}

// ---------------------------------------------------------------- 起動
function bindEvents() {
  $("start-button").addEventListener("click", () => {
    state.mode = document.querySelector('input[name="mode"]:checked').value;
    startPractice(state.selected, state.mode);
  });
  $("chat-form").addEventListener("submit", (e) => { e.preventDefault(); send(); });
  $("chat-input").addEventListener("keydown", (e) => {
    // 日本語入力の変換確定の Enter では送信しない
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      send();
    }
  });
  $("end-button").addEventListener("click", () => {
    if (state.status.finished || confirm("対話を終了して、ここまでの発言を評価しますか？")) finish();
  });
  $("quit-button").addEventListener("click", () => {
    if (!state.status.turns.length || confirm("ここまでの対話を破棄して、シナリオ選択に戻りますか？")) renderHome();
  });
  $("retry-button").addEventListener("click", () => startPractice(state.status.scenario.id, state.status.mode));
  $("home-button").addEventListener("click", renderHome);
  $("llm-enabled").addEventListener("change", setLlm);
  $("llm-model").addEventListener("change", setLlm);
  $("llm-proxy").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("llm-proxy-login").disabled = true;
    $("llm-status").textContent = "AI を準備しています…";
    try {
      const st = await api("llm_proxy_login", $("llm-proxy-user").value, $("llm-proxy-pass").value);
      $("llm-proxy-pass").value = "";
      renderLlm(st);
    } catch (err) { showError(err); refreshLlm(); }
    finally { $("llm-proxy-login").disabled = false; }
  });
  $("llm-import").addEventListener("click", async () => {
    try { renderLlm(await api("llm_import")); } catch (e) { showError(e); refreshLlm(); }
  });
  $("llm-pull").addEventListener("click", async () => {
    $("llm-pull").disabled = true;
    $("llm-status").textContent = "AI を準備しています…";
    try { renderLlm(await api("llm_pull")); } catch (e) { showError(e); refreshLlm(); }
  });
}

(async function init() {
  bindEvents();
  bridge = await waitForBridge();
  if (bridge === "http") startHeartbeat();
  try {
    state.scenarios = await api("list_scenarios");
    state.selected = state.scenarios[0] && state.scenarios[0].id;
    renderHome();
  } catch (e) { showError(e); }
})();
