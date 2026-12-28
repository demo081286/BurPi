import { STRINGS, LANGUAGES } from "./i18n.js";

// ---------------------------------------------------------------- helpers
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const el = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null) e.append(c instanceof Node ? c : document.createTextNode(c));
  return e;
};

let lang = localStorage.getItem("burpi.lang") || "en";
if (!STRINGS[lang]) lang = "en";
const locale = () => (LANGUAGES.find((l) => l.code === lang) || LANGUAGES.find((l) => l.code === "en")).locale;
const t = (key, params = {}) => {
  let s = (STRINGS[lang] && STRINGS[lang][key]) ?? STRINGS.en[key] ?? key;
  for (const [k, v] of Object.entries(params)) s = s.replaceAll(`{${k}}`, v ?? "");
  return s;
};
const num = (v, dec = 1) =>
  v == null || Number.isNaN(v) ? "–" : new Intl.NumberFormat(locale(), { minimumFractionDigits: dec, maximumFractionDigits: dec }).format(v);
// BurPi works in °C; the brewer can choose to see °F (Settings). Only the display converts.
let unit = localStorage.getItem("burpi.unit") || "C";
const toU = (c) => (c == null ? c : unit === "F" ? c * 9 / 5 + 32 : c);
const fromU = (v) => (v === "" || v == null ? v : unit === "F" ? (v - 32) * 5 / 9 : v);
const uSym = () => `°${unit}`;
const deg = (v, dec = 1) => `${num(toU(v), dec)} ${uSym()}`;
// An input that shows a °C value in the chosen unit and stores °C. delta: a temperature difference.
const bindTemp = (obj, key, delta = false) => {
  const show = (c) => (c === "" || c == null ? "" : Math.round((delta ? (unit === "F" ? c * 9 / 5 : c) : toU(c)) * 10) / 10);
  const i = el("input", { value: show(obj[key]), inputmode: "decimal" });
  i.addEventListener("input", () => {
    const v = i.value === "" ? "" : Number(i.value.replace(",", "."));
    obj[key] = v === "" || Number.isNaN(v) ? v : delta ? (unit === "F" ? v * 5 / 9 : v) : fromU(v);
  });
  return i;
};
const clockTime = (s) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const p = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${p(m)}:${p(sec)}` : `${p(m)}:${p(sec)}`;
};
const duration = (s) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  if (h) return t("dur_hm", { h, m });
  if (s < 60) return t("dur_lt_min");
  return `${m} min`;
};

async function api(path, body, method) {
  const opts = { method: method || (body !== undefined ? "POST" : "GET"), headers: { "X-BurPi": "1" } };
  if (body !== undefined) {
    if (typeof body === "string") opts.body = body;
    else { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(`/api/${path}`, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { toast(data.error || `Error ${r.status}`, true); throw new Error(data.error); }
  if (data && data.kettles) render(data);
  return data;
}

function applyStrings() {
  document.documentElement.lang = lang;
  $$("[data-t]").forEach((n) => { n.textContent = t(n.dataset.t); });
}

// ---------------------------------------------------------------- feedback
function toast(text, error = false) {
  const n = el("div", { class: "toast" }, text);
  if (error) n.style.borderColor = "var(--danger)";
  $("#toasts").append(n);
  setTimeout(() => n.remove(), 4500);
}

let audioCtx;
function chime(times = 3) {
  try {
    audioCtx = audioCtx || new AudioContext();
    const now = audioCtx.currentTime;
    for (let i = 0; i < times; i++) {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = "sine";
      o.frequency.value = i % 2 ? 1046 : 784;
      g.gain.setValueAtTime(0.0001, now + i * 0.28);
      g.gain.exponentialRampToValueAtTime(0.4, now + i * 0.28 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.28 + 0.25);
      o.connect(g).connect(audioCtx.destination);
      o.start(now + i * 0.28);
      o.stop(now + i * 0.28 + 0.3);
    }
  } catch { /* no audio available */ }
}

// The BurPi Android app shows this page in a WebView and adds window.BurPiApp. It turns alerts
// into phone notifications and keeps the connection (and the screen) alive while BurPi works.
const nativeApp = window.BurPiApp || null;
function notifyApp(title, text) {
  try { if (nativeApp) nativeApp.alert(String(title || ""), String(text || "")); } catch { /* old app */ }
}
// The app's Google Play build may not link to payments outside Play, so the donation box and the
// "Get BurPi Pro" link are left out there. A license key you already have still works.
const playBuild = (() => {
  try { return !!(nativeApp && nativeApp.store && nativeApp.store() === "play"); } catch { return false; }
})();
let appBusy = null;
function tellAppBusy(busy) {
  if (!nativeApp || busy === appBusy) return;
  appBusy = busy;
  try { nativeApp.setBrewing(busy); } catch { /* old app */ }
}

const alertQueue = [];
function showAlert(eyebrow, title, text) {
  notifyApp(eyebrow && eyebrow !== "🍺" ? `${eyebrow}: ${title}` : title, text);
  alertQueue.push({ eyebrow, title, text });
  if (alertQueue.length === 1) nextAlert();
}
function nextAlert() {
  const a = alertQueue[0];
  if (!a) { $("#alert").hidden = true; return; }
  $("#alert-eyebrow").textContent = a.eyebrow;
  $("#alert-title").textContent = a.title;
  $("#alert-text").textContent = a.text || "";
  $("#alert").hidden = false;
  chime();
}
$("#alert-ok").addEventListener("click", () => { alertQueue.shift(); nextAlert(); });

function confirmDialog(title, text, okLabel) {
  return new Promise((resolve) => {
    $("#dialog-title").textContent = title;
    $("#dialog-text").textContent = text || "";
    $("#dialog-ok").textContent = okLabel || t("confirm");
    $("#dialog").hidden = false;
    const done = (v) => { $("#dialog").hidden = true; ok.onclick = cancel.onclick = null; resolve(v); };
    const ok = $("#dialog-ok"), cancel = $("#dialog-cancel");
    ok.onclick = () => done(true);
    cancel.onclick = () => done(false);
  });
}

// ---------------------------------------------------------------- gauge
const ARC = 270, R = 86, R2 = 72;
const circ = (r) => 2 * Math.PI * r;
// Temperature colour (°C): blue when cold, shifting gradually towards red as it nears 100 °C.
// The stops go through violet, so the arc never passes green or yellow on the way.
const TEMP_STOPS = [[20, [61, 155, 255]], [45, [124, 108, 255]], [75, [232, 69, 122]], [100, [255, 59, 48]]];
function tempColor(c) {
  if (c == null || c <= TEMP_STOPS[0][0]) return `rgb(${TEMP_STOPS[0][1]})`;
  for (let i = 1; i < TEMP_STOPS.length; i++) {
    const [c1, hi] = TEMP_STOPS[i], [c0, lo] = TEMP_STOPS[i - 1];
    if (c <= c1) {
      const f = (c - c0) / (c1 - c0);
      return `rgb(${lo.map((v, j) => Math.round(v + (hi[j] - v) * f))})`;
    }
  }
  return `rgb(${TEMP_STOPS[TEMP_STOPS.length - 1][1]})`;
}
function makeGauge(host) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 200 200");
  svg.innerHTML = `
    <g transform="rotate(135 100 100)">
      <circle cx="100" cy="100" r="${R}" fill="none" stroke="#252a34" stroke-width="12" stroke-linecap="round" stroke-dasharray="${circ(R) * ARC / 360} 999"/>
      <circle class="g-val" cx="100" cy="100" r="${R}" fill="none" stroke="${tempColor(null)}" stroke-width="12" stroke-linecap="round" stroke-dasharray="0 999" style="transition:stroke-dasharray .8s ease, stroke .8s ease"/>
      <circle cx="100" cy="100" r="${R2}" fill="none" stroke="#1d2129" stroke-width="5" stroke-linecap="round" stroke-dasharray="${circ(R2) * ARC / 360} 999"/>
      <circle class="g-pow" cx="100" cy="100" r="${R2}" fill="none" stroke="#ff7a3d" stroke-width="5" stroke-linecap="round" stroke-dasharray="0 999" style="transition:stroke-dasharray .8s ease"/>
    </g>
    <circle class="g-tgt" r="7" fill="#0e1014" stroke="#fff" stroke-width="3" cx="-50" cy="-50"/>`;
  const center = el("div", { class: "g-center" },
    el("div", { class: "g-temp" }), el("div", { class: "g-target" }),
    el("div", { class: "g-chip" }, el("span", { class: "dot" }), el("span", { class: "g-chip-text" })));
  const meta = el("div", { class: "g-meta" }, el("span", { class: "g-power" }), el("span", { class: "g-pumps" }));
  const wrap = el("div", { class: "gauge" }, svg, center);
  host.append(wrap, meta);
  if (!CSS.supports("width", "1cqw")) {
    new ResizeObserver(([e]) => wrap.style.setProperty("--gu", `${e.contentRect.width / 100}px`)).observe(wrap);
  }
  const val = $(".g-val", svg), pow = $(".g-pow", svg), tgt = $(".g-tgt", svg);
  return (k, chip) => {
    const frac = (v) => Math.max(0, Math.min(1, (v ?? 0) / 100));
    val.setAttribute("stroke-dasharray", `${circ(R) * ARC / 360 * frac(k.temp)} 999`);
    val.style.opacity = k.temp == null ? 0 : 1;
    val.setAttribute("stroke", tempColor(k.temp));
    pow.setAttribute("stroke-dasharray", `${circ(R2) * ARC / 360 * (k.output / 100)} 999`);
    pow.style.opacity = k.output > 0.5 ? 1 : 0;
    if ((k.mode === "auto" || k.mode === "autotune") && k.target != null) {
      const a = (135 + ARC * frac(k.target)) * Math.PI / 180;
      tgt.setAttribute("cx", 100 + R * Math.cos(a));
      tgt.setAttribute("cy", 100 + R * Math.sin(a));
    } else { tgt.setAttribute("cx", -50); }
    $(".g-temp", center).classList.toggle("wide", toU(k.temp ?? 0) >= 99.95);
    $(".g-temp", center).innerHTML = k.temp == null ? "––" : `${num(toU(k.temp), 1)}<small>${uSym()}</small>`;
    $(".g-target", center).textContent =
      (k.mode === "auto" || k.mode === "autotune") && k.target != null ? `${t("target")} ${deg(k.target)}` : k.mode === "power" ? `${t("power")} ${num(k.manual_power, 0)} %` : "";
    const chipEl = $(".g-chip", center);
    chipEl.className = `g-chip ${chip.cls || ""}`;
    $(".g-chip-text", center).textContent = chip.text;
    $(".g-power", meta).textContent = `🔥 ${num(k.output, 0)} % · ${num(k.watts, 0)} W`;
    const pumpsOn = k.pumps.filter((p) => p.on).length;
    const pm = $(".g-pumps", meta);
    pm.className = `g-pumps ${pumpsOn ? "pumps-on" : ""}`;
    pm.textContent = k.pumps.length ? `${t("pumps")} ${pumpsOn}/${k.pumps.length}${k.pumps_hot ? ` (${t("pump_hot", { t: deg(k.pump_max_c, 0) })})` : k.pump_rest ? ` (${t("pump_paused")})` : ""}` : "";
  };
}

// ---------------------------------------------------------------- chart
const history = [];
function drawChart(speed) {
  const c = $("#chart");
  if (!c.offsetParent) return;
  const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (c.width !== w * dpr) { c.width = w * dpr; c.height = h * dpr; }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  if (history.length < 2) return;
  const now = history[history.length - 1][0], span = 3600;
  const pts = history.filter((p) => p[0] >= now - span);
  const temps = pts.flatMap((p) => [p[1], p[2]]).filter((v) => v != null);
  let lo = Math.floor(Math.min(...temps) - 2), hi = Math.ceil(Math.max(...temps) + 2);
  if (hi - lo < 10) { const m = (hi + lo) / 2; lo = m - 5; hi = m + 5; }
  const padL = 34, padB = 4, padT = 16;
  const x = (s) => padL + (w - padL - 4) * (1 - (now - s) / span);
  const y = (v) => padT + (h - padT - padB) * (1 - (v - lo) / (hi - lo));
  g.font = "600 11px system-ui"; g.fillStyle = "#6f7785"; g.strokeStyle = "#232833"; g.lineWidth = 1;
  for (let i = 0; i <= 3; i++) {
    const v = lo + (hi - lo) * i / 3;
    g.beginPath(); g.moveTo(padL, y(v)); g.lineTo(w, y(v)); g.stroke();
    g.fillText(Math.round(toU(v)) + "°", 4, y(v) + 4);
  }
  g.fillText(t("chart_title"), padL + 4, 11);
  // power as soft bars
  g.fillStyle = "rgba(255,122,61,.12)";
  for (const p of pts) { const ph = (h - padT - padB) * p[3] / 100; g.fillRect(x(p[0]) - 1, h - padB - ph, 2.5, ph); }
  const line = (idx, color, dash) => {
    g.beginPath(); g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = 2.4; let on = false;
    for (const p of pts) { if (p[idx] == null) { on = false; continue; } on ? g.lineTo(x(p[0]), y(p[idx])) : g.moveTo(x(p[0]), y(p[idx])); on = true; }
    g.stroke(); g.setLineDash([]);
  };
  line(2, "rgba(255,255,255,.45)", [5, 5]);
  line(1, "#f5a524");
}

function heatEta(k) {
  // Estimate from the last few minutes of history (process seconds).
  if (k.temp == null || history.length < 6) return null;
  const last = history[history.length - 1], from = history.find((p) => p[0] >= last[0] - 180 && p[1] != null);
  if (!from || last[0] - from[0] < 30) return null;
  const rate = (last[1] - from[1]) / (last[0] - from[0]);
  const goal = k.mode === "auto" ? k.target : k.boil_detect_c;
  if (rate <= 0.002 || goal == null) return null;
  return (goal - k.temp) / rate;
}

// ---------------------------------------------------------------- state & render
let S = null;
let lastEventId = null;
let view = "brew";
let gaugeBrew, gaugeManual;

function kettleOf(snap) { return snap.kettles.find((k) => k.id === (snap.session?.kettle || "main")) || snap.kettles[0]; }

function chipFor(k, sess) {
  if (k.locked) return { cls: "locked", text: t("locked") };
  if (k.mode === "autotune") return { cls: k.output > 0 ? "heating" : "holding", text: `${t("autotuning")} ${deg(k.target)}` };
  if (sess && sess.state === "paused") return { cls: "", text: t("paused") };
  if (k.output > 0 && k.temp != null && k.temp >= k.boil_detect_c) return { cls: "heating", text: t("phase_boiling") };
  if (k.output > 0 && (k.mode === "power" || (k.target != null && k.temp != null && k.temp < k.target - 0.3))) return { cls: "heating", text: t("heating") };
  if (k.mode === "auto") return { cls: "holding", text: t("phase_holding", { t: deg(k.target) }) };
  return { cls: "", text: t("mode_off") };
}

let pageVersion = null;
function render(snap) {
  // BurPi was updated (maybe from another screen): load the new UI, which then shows what's new.
  if (pageVersion && snap.version !== pageVersion) { location.reload(); return; }
  pageVersion = snap.version;
  const first = !S;
  S = snap;
  if (snap.temp_unit && snap.temp_unit !== unit) { unit = snap.temp_unit; localStorage.setItem("burpi.unit", unit); settingsKey = ""; timelineKey = ""; }
  if (snap.language && snap.language !== lang && STRINGS[snap.language]) { lang = snap.language; localStorage.setItem("burpi.lang", lang); applyStrings(); renderRecipes(); }
  const k = kettleOf(snap);
  const sess = snap.session;
  tellAppBusy(!!(sess && (sess.state === "running" || sess.state === "paused"))
    || snap.kettles.some((x) => x.mode && x.mode !== "off"));

  // history
  const lastP = history[history.length - 1];
  const restarted = lastP && snap.process_s < lastP[0] - 60;
  if (!lastP || snap.process_s - lastP[0] >= 5 || restarted) {
    if (restarted) history.length = 0;
    history.push([snap.process_s, k.temp, k.mode === "auto" || k.mode === "autotune" ? k.target : null, k.output]);
    if (history.length > 5000) history.splice(0, history.length - 5000);
  }

  // top bar
  const simB = $("#sim-badge");
  simB.hidden = !snap.simulate;
  simB.textContent = `${t("simulator")}${snap.speed > 1 ? ` ×${snap.speed}` : ""}`;
  $("#top-title").textContent = sess && (sess.state === "running" || sess.state === "paused") ? sess.recipe.name : snap.name;

  // faults
  const fault = snap.faults[0];
  $("#fault").hidden = !fault;
  if (fault) {
    const msg = snap.faults.map((f) => t(`fault_${f.code}`, { ...f.params,
      value: f.params.value != null ? deg(f.params.value) : f.params.value,
      limit: f.params.limit != null ? deg(f.params.limit, 0) : f.params.limit }));
    // A fresh install has no sensor wired up yet: point to the brewer and simulator choice.
    if (!snap.simulate && snap.faults.some((f) => f.code === "sensor_fault")) msg.push(t("fault_no_hardware"));
    $("#fault-msg").textContent = msg.join(" ");
  }

  // events
  const maxId = snap.events.length ? snap.events[snap.events.length - 1].id : 0;
  if (lastEventId === null || first) lastEventId = maxId;
  for (const e of snap.events) if (e.id > lastEventId) onEvent(e);
  lastEventId = Math.max(lastEventId, maxId);

  gaugeBrew(k, chipFor(k, sess));
  gaugeManual(k, chipFor(k, sess));
  renderBrew(snap, k, sess);
  renderManual(snap, k, sess);
  renderSettings(snap);
  renderTopTemp(k);
  renderNetwork(snap.network);
  syncWelcome(snap);
  drawChart(snap.speed);
}

function onEvent(e) {
  const p = { ...e };
  if (e.target != null) p.target = deg(e.target);
  if (e.limit != null) p.limit = deg(e.limit, 0);
  if (e.type === "autotune_done") { p.kp = num(e.kp, 1); p.ki = num(e.ki, 3); }
  if (e.type === "autotune_failed") p.reason = STRINGS.en[`at_reason_${e.reason}`] ? t(`at_reason_${e.reason}`) : e.reason;
  switch (e.type) {
    case "hop_addition": showAlert(t("hop_now"), `${e.name}`, e.amount); break;
    case "action_required": showAlert(t("action_needed"), e.name, e.message); break;
    case "boil_started": chime(2); toast(t("ev_boil_started")); notifyApp(t("ev_boil_started"), ""); break;
    case "session_done": showAlert("🍺", t("session_done_title"), t("session_done_text")); break;
    case "fault": chime(4); notifyApp(t("fault_title"), STRINGS.en[`fault_${e.code}`] ? t(`fault_${e.code}`, p) : t("ev_fault")); break;
    case "autotune_done": chime(2); toast(t("ev_autotune_done", p)); break;
    case "step_started": break;
    default: { const key = `ev_${e.type}`; if (STRINGS.en[key]) toast(t(key, p)); }
  }
}

// ---------------------------------------------------------------- brew view
let timelineKey = "";
function renderBrew(snap, k, sess) {
  const active = sess && (sess.state === "running" || sess.state === "paused");
  const finished = sess && (sess.state === "done" || sess.state === "stopped");
  $("#idle-panel").hidden = !!sess;
  $("#done-panel").hidden = !finished;
  $("#step-panel").hidden = !active;
  $("#timeline").hidden = !active;
  if (finished) {
    $("#done-title").textContent = sess.state === "done" ? t("session_done_title") : t("session_stopped_title");
    $("#done-text").textContent = sess.recipe.name;
  }
  $("#done-log").hidden = !snap.brew_log_id;
  renderBfDone(sess);
  if (!active) return;

  const step = sess.steps[sess.index];
  $("#step-count").textContent = t("step_of", { n: sess.index + 1, total: sess.steps.length });
  $("#step-total").textContent = sess.remaining_total_s > 0 ? t("remaining_total", { time: duration(sess.remaining_total_s) }) : "";
  $("#step-name").textContent = step.name;

  const phaseEl = $("#step-phase");
  const eta = heatEta(k);
  let phaseText = "";
  if (sess.phase === "heating") {
    if (step.type === "boil") phaseText = eta ? `${t("phase_heating_boil")} · ${duration(eta)}` : t("phase_heating_boil");
    else if (step.type === "heat") phaseText = t("phase_heating", { t: deg(step.target) });
    else phaseText = eta ? t("phase_heating_eta", { t: deg(step.target), eta: duration(eta) }) : t("phase_heating", { t: deg(step.target) });
  } else if (sess.phase === "holding") phaseText = t("phase_holding", { t: deg(step.target) });
  else if (sess.phase === "boiling") phaseText = `${t("phase_boiling")} · ${num(step.power, 0)} %`;
  else if (sess.phase === "cooling") phaseText = t("phase_cooling", { t: deg(step.target) });
  else if (sess.phase === "waiting_user") phaseText = t("phase_waiting_user");
  phaseEl.textContent = phaseText;
  phaseEl.hidden = sess.waiting_for_user;
  $("#btn-next").hidden = sess.waiting_for_user;
  phaseEl.className = `phase ${sess.phase}`;

  const paused = $("#step-paused");
  paused.hidden = sess.state !== "paused";
  paused.textContent = sess.recovered ? t("paused_recovered") : t("paused_manual");

  const timed = step.minutes != null;
  const timerWrap = $("#step-timer-wrap"), timer = $("#step-timer");
  timerWrap.hidden = step.type === "action";
  if (timed) {
    timer.textContent = clockTime(sess.remaining_step_s);
    timer.classList.toggle("dim", sess.phase === "heating");
    $("#step-progress").style.width = `${Math.min(100, 100 * sess.elapsed_s / Math.max(1, step.minutes * 60))}%`;
  } else {
    timer.textContent = eta ? clockTime(eta) : "––:––";
    timer.classList.add("dim");
    $("#step-progress").style.width = step.type === "heat" && k.temp != null ? `${Math.min(100, 100 * k.temp / step.target)}%` : "0%";
  }

  $("#step-action").hidden = !sess.waiting_for_user;
  $("#step-message").textContent = step.message || "";

  const hop = sess.next_hop;
  $("#step-hop").hidden = !hop;
  if (hop) {
    $("#hop-name").textContent = hop.name;
    $("#hop-amount").textContent = hop.amount;
    $("#hop-in").textContent = sess.phase === "boiling" ? t("in_time", { time: clockTime(hop.in_s) }) : `${num(hop.minutes, 0)} min`;
  }

  const pauseBtn = $("#btn-pause");
  pauseBtn.textContent = sess.state === "paused" ? t("resume") : t("pause");
  pauseBtn.className = `btn ${sess.state === "paused" ? "btn-primary" : "btn-secondary"}`;

  const key = `${sess.recipe.id}:${sess.index}:${lang}`;
  if (key !== timelineKey) {
    timelineKey = key;
    const tl = $("#timeline");
    tl.replaceChildren(...sess.steps.map((s, i) =>
      el("div", { class: `tl ${i < sess.index ? "done" : i === sess.index ? "current" : ""}` },
        el("span", { class: "n" }, i < sess.index ? "✓" : String(i + 1)),
        s.name + (s.minutes ? ` · ${num(s.minutes, 0)} min` : s.target != null && s.type !== "action" ? ` · ${num(toU(s.target), 0)}°` : ""))));
    const cur = tl.children[sess.index];
    // Only sideways: scrollIntoView would also scroll a phone's screen down, away from the temperature.
    if (cur) {
      const c = cur.getBoundingClientRect(), box = tl.getBoundingClientRect();
      tl.scrollBy({ left: c.left + c.width / 2 - (box.left + box.width / 2), behavior: "smooth" });
    }
  }
}

$("#btn-pause").addEventListener("click", () => api(`session/${S.session.state === "paused" ? "resume" : "pause"}`, {}));
$("#btn-confirm").addEventListener("click", () => api("session/confirm", {}));
$("#btn-next").addEventListener("click", async () => { if (await confirmDialog(t("next_step_title"), t("next_step_text"))) api("session/next", {}); });
$("#btn-stopbrew").addEventListener("click", async () => { if (await confirmDialog(t("stop_brew_title"), t("stop_brew_text"), t("stop_brew"))) api("session/stop", {}); });
$("#done-new").addEventListener("click", () => api("session/clear", {}));

// ---------------------------------------------------------------- manual view
let pendingTarget = null, targetTimer = null;
function renderManual(snap, k, sess) {
  $("#manual-note").hidden = !(sess && sess.state === "running");
  $$("#mode-seg button").forEach((b) => b.classList.toggle("on", b.dataset.mode === k.mode));
  $("#auto-ctrl").hidden = k.mode === "power";
  $("#power-ctrl").hidden = k.mode !== "power";
  const shownTarget = pendingTarget ?? k.target ?? Math.round(k.temp ?? 20);
  $("#target-val").textContent = num(toU(shownTarget), 1);
  $("#target-unit").textContent = uSym();
  $$("#temp-presets button").forEach((b) => {
    b.classList.toggle("on", k.mode === "auto" && +b.dataset.v === k.target);
    b.textContent = `${num(toU(+b.dataset.v), 0)}°`;
  });
  const slider = $("#power-slider");
  if (document.activeElement !== slider) slider.value = k.manual_power;
  slider.style.setProperty("--p", `${slider.value}%`);
  $("#power-val").textContent = num(+slider.value, 0);
  $$("#power-presets button").forEach((b) => b.classList.toggle("on", k.mode === "power" && +b.dataset.v === k.manual_power));

  const pumpKey = k.pumps.map((p) => p.id + p.on).join() + lang;
  const tiles = $("#pump-tiles");
  if (tiles.dataset.key !== pumpKey) {
    tiles.dataset.key = pumpKey;
    const all = k.pumps.length > 1 ? [el("button", { class: `tile ${k.pumps.every((p) => p.on) ? "on" : ""}`, onclick: () => api(`kettles/${k.id}`, { pumps: !k.pumps.every((p) => p.on) }) },
      el("span", { class: "t-name" }, t("both_pumps")), el("span", { class: "t-state" }, k.pumps.every((p) => p.on) ? t("on") : t("off")))] : [];
    tiles.replaceChildren(...all, ...k.pumps.map((p) => el("button", { class: `tile ${p.on ? "on" : ""}`, onclick: () => api(`switches/${p.id}`, { on: !p.on }) },
      el("span", { class: "t-name" }, p.name), el("span", { class: "t-state" }, p.on ? t("on") : t("off")))));
  }
  const others = snap.switches.filter((s) => !s.kettle_pump);
  $("#other-outputs").hidden = !others.length;
  const swKey = others.map((s) => s.id + s.on).join() + lang;
  const st = $("#switch-tiles");
  if (st.dataset.key !== swKey) {
    st.dataset.key = swKey;
    st.replaceChildren(...others.map((s) => el("button", { class: `tile ${s.on ? "on" : ""}`, onclick: () => api(`switches/${s.id}`, { on: !s.on }) },
      el("span", { class: "t-name" }, s.name), el("span", { class: "t-state" }, s.on ? t("on") : t("off")))));
  }
}

function sendTarget(v, exact = false) {
  // Round to half degrees in the unit the brewer sees.
  const c = exact ? v : fromU(Math.round(toU(v) * 2) / 2);
  pendingTarget = Math.max(0, Math.min(100, Math.round(c * 100) / 100));
  $("#target-val").textContent = num(toU(pendingTarget), 1);
  clearTimeout(targetTimer);
  targetTimer = setTimeout(async () => {
    const k = kettleOf(S);
    try { await api(`kettles/${k.id}`, { mode: "auto", target: pendingTarget }); } finally { pendingTarget = null; }
  }, 450);
}
$$("#mode-seg button").forEach((b) => b.addEventListener("click", () => {
  const k = kettleOf(S), mode = b.dataset.mode;
  api(`kettles/${k.id}`, mode === "auto" ? { mode, target: k.target ?? Math.round(k.temp ?? 20) } : { mode });
}));
$$(".stepper button").forEach((b) => b.addEventListener("click", () => {
  const k = kettleOf(S);
  sendTarget((pendingTarget ?? k.target ?? Math.round(k.temp ?? 20)) + (unit === "F" ? +b.dataset.dt * 5 / 9 : +b.dataset.dt));
}));
$("#temp-presets").append(...[38, 52, 63, 66, 72, 78].map((v) => el("button", { "data-v": v, onclick: () => sendTarget(v, true) }, `${v}°`)));
$("#power-presets").append(...[0, 25, 50, 75, 100].map((v) => el("button", { "data-v": v, onclick: () => api(`kettles/${kettleOf(S).id}`, { mode: "power", power: v }) }, `${v} %`)));
const slider = $("#power-slider");
slider.addEventListener("input", () => { slider.style.setProperty("--p", `${slider.value}%`); $("#power-val").textContent = slider.value; });
slider.addEventListener("change", () => api(`kettles/${kettleOf(S).id}`, { mode: "power", power: +slider.value }));

// ---------------------------------------------------------------- recipes
let recipes = [];
async function loadRecipes() {
  recipes = await api("recipes");
  renderRecipes();
}
function stepCountLabel(r) { return [t("steps", { n: r.steps }), r.minutes ? t("timed", { min: Math.round(r.minutes) }) : null, r.batch_l ? `${num(r.batch_l, 0)} L` : null].filter(Boolean); }
function renderRecipes() {
  const list = $("#recipe-list");
  list.replaceChildren(...recipes.map((r) => el("div", { class: "recipe" },
    el("div", {}, el("div", { class: "r-name" }, r.name), el("div", { class: "muted small" }, r.style || "")),
    el("div", { class: "r-meta" }, ...stepCountLabel(r).map((s) => el("span", { class: "pill" }, s)),
      r.source?.type === "brewfather" ? el("span", { class: "pill bf" }, r.source.batch_no != null ? `Brewfather #${r.source.batch_no}` : "Brewfather") : null),
    el("div", { class: "row gap" },
      r.source?.type === "brewfather" ? el("button", { class: "btn btn-ghost", onclick: () => openRecipeInfo(r.id) }, t("bf_details")) : null,
      el("button", { class: "btn btn-ghost", onclick: () => openEditor(r.id) }, t("edit")),
      el("button", { class: "btn btn-primary", onclick: () => startBrew(r) }, t("start"))))));
  const quick = $("#quick-recipes");
  // The whole tile starts the brew (easier to hit on a tablet); the Start button does the same.
  quick.replaceChildren(...recipes.slice(0, 3).map((r) => el("div", { class: "quick", role: "button", tabindex: "0",
    onclick: () => startBrew(r), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); startBrew(r); } } },
    el("div", { class: "q-text" }, el("div", { class: "q-name" }, r.name), el("div", { class: "q-meta" }, stepCountLabel(r).join(" · "))),
    el("button", { class: "btn btn-primary", onclick: (e) => { e.stopPropagation(); startBrew(r); } }, t("start")))));
}
async function startBrew(r) {
  if (!(await confirmDialog(`${t("start_brew_title")}`, `${r.name}. ${t("start_brew_text")}`, t("start")))) return;
  await api("session/start", { recipe_id: r.id });
  go("brew");
}
$("#import-file").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const res = await api("recipes/import", await f.text());
  e.target.value = "";
  toast(t("import_ok", { n: res.imported.length }));
  loadRecipes();
});
$("#btn-new-recipe").addEventListener("click", () => openEditor(null));

// --- editor
const STEP_DEFAULTS = {
  heat: { type: "heat", name: "", target: 66, pumps: true },
  rest: { type: "rest", name: "", target: 66, minutes: 60, pumps: true },
  action: { type: "action", name: "", message: "", target: "", pumps: false },
  boil: { type: "boil", name: "", minutes: 60, power: 85, pumps: false, hops: [] },
  cool: { type: "cool", name: "", target: 20, pumps: false },
};
let draft = null, draftIsNew = false;
async function openEditor(id) {
  draftIsNew = !id;
  draft = id ? await api(`recipes/${encodeURIComponent(id)}`) : { name: "", style: "", notes: "", batch_l: 50, steps: [
    { ...STEP_DEFAULTS.heat, name: t("type_heat"), target: 66 }, { ...STEP_DEFAULTS.rest, name: t("type_rest") },
    { ...STEP_DEFAULTS.boil, name: t("type_boil"), hops: [] }, { ...STEP_DEFAULTS.cool, name: t("type_cool") }] };
  renderEditor();
  $("#editor").hidden = false;
}
const field = (label, input, cls = "") => el("label", { class: `field ${cls}` }, label, input);
const bind = (obj, key, attrs = {}, cast = (v) => v) => {
  const i = el("input", { value: obj[key] ?? "", ...attrs });
  i.addEventListener("input", () => { obj[key] = cast(i.value); });
  return i;
};
const numCast = (v) => (v === "" ? "" : Number(v.replace(",", ".")));
function renderEditor() {
  const ed = $("#editor");
  const steps = draft.steps.map((s, i) => {
    const typeSel = el("select", {}, ...Object.keys(STEP_DEFAULTS).map((ty) => el("option", { value: ty, selected: ty === s.type }, t(`type_${ty}`))));
    typeSel.addEventListener("change", () => { draft.steps[i] = { ...STEP_DEFAULTS[typeSel.value], name: s.name || t(`type_${typeSel.value}`) }; renderEditor(); });
    const grid = el("div", { class: "estep-grid" }, field(t("step_type"), typeSel), field(t("name"), bind(s, "name"), "wide"));
    if (["heat", "rest", "cool"].includes(s.type)) grid.append(field(`${t("target")} ${uSym()}`, bindTemp(s, "target")));
    if (s.type === "action") grid.append(field(`${t("hold_temp")} ${uSym()}`, bindTemp(s, "target")));
    if (["rest", "boil"].includes(s.type)) grid.append(field(t("minutes"), bind(s, "minutes", { inputmode: "numeric" }, numCast)));
    if (s.type === "boil") grid.append(field(t("boil_power"), bind(s, "power", { inputmode: "numeric" }, numCast)));
    const pumps = el("input", { type: "checkbox", checked: !!s.pumps });
    pumps.addEventListener("change", () => { s.pumps = pumps.checked; });
    grid.append(el("label", { class: "check" }, pumps, t("pumps")));
    const box = el("div", { class: "estep" },
      el("div", { class: "estep-head" }, el("span", { class: "n" }, String(i + 1)), el("strong", { style: "flex:1" }, s.name || t(`type_${s.type}`)),
        el("button", { class: "btn btn-ghost btn-icon", disabled: i === 0, onclick: () => { [draft.steps[i - 1], draft.steps[i]] = [draft.steps[i], draft.steps[i - 1]]; renderEditor(); } }, "↑"),
        el("button", { class: "btn btn-ghost btn-icon", disabled: i === draft.steps.length - 1, onclick: () => { [draft.steps[i + 1], draft.steps[i]] = [draft.steps[i], draft.steps[i + 1]]; renderEditor(); } }, "↓"),
        el("button", { class: "btn btn-ghost btn-icon btn-danger-text", onclick: () => { draft.steps.splice(i, 1); renderEditor(); } }, "✕")),
      grid);
    if (s.type === "action") {
      const ta = el("textarea", {}, s.message || "");
      ta.addEventListener("input", () => { s.message = ta.value; });
      box.append(field(t("message"), ta));
    }
    if (s.type === "boil") {
      s.hops = s.hops || [];
      box.append(el("div", { class: "hops" }, el("div", { class: "eyebrow" }, t("hops")),
        ...s.hops.map((h, j) => el("div", { class: "hop-row" },
          field(t("name"), bind(h, "name")), field(t("amount"), bind(h, "amount")),
          field(t("hop_minutes"), bind(h, "minutes", { inputmode: "numeric" }, numCast)),
          el("button", { class: "btn btn-ghost btn-icon btn-danger-text", onclick: () => { s.hops.splice(j, 1); renderEditor(); } }, "✕"))),
        el("button", { class: "btn btn-ghost btn-sm", onclick: () => { s.hops.push({ name: "", amount: "", minutes: 10 }); renderEditor(); } }, `+ ${t("add_hop")}`)));
    }
    return box;
  });
  const addStep = el("select", { class: "btn btn-ghost" }, el("option", { value: "" }, `+ ${t("add_step")}`),
    ...Object.keys(STEP_DEFAULTS).map((ty) => el("option", { value: ty }, t(`type_${ty}`))));
  addStep.addEventListener("change", () => { if (!addStep.value) return; draft.steps.push({ ...STEP_DEFAULTS[addStep.value], name: t(`type_${addStep.value}`), hops: addStep.value === "boil" ? [] : undefined }); renderEditor(); });

  const notes = el("textarea", {}, draft.notes || "");
  notes.addEventListener("input", () => { draft.notes = notes.value; });
  ed.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { ed.hidden = true; } }, t("cancel")),
      el("h2", {}, t("edit_recipe")),
      draftIsNew ? null : el("button", { class: "btn btn-ghost btn-danger-text", onclick: deleteDraft }, t("delete")),
      el("button", { class: "btn btn-primary", onclick: saveDraft }, t("save"))),
    el("div", { class: "editor-body" },
      el("div", { class: "card" }, el("div", { class: "estep-grid" },
        field(t("name"), bind(draft, "name"), "wide"), field(t("style"), bind(draft, "style"), "wide"),
        field(t("batch"), bind(draft, "batch_l", { inputmode: "decimal" }, numCast))), field(t("notes"), notes)),
      ...steps, addStep));
}
async function saveDraft() {
  const body = { ...draft, _overwrite: !draftIsNew };
  const saved = await api("recipes", body);
  if (!draftIsNew && draft.id && saved.id !== draft.id) await api(`recipes/${encodeURIComponent(draft.id)}`, undefined, "DELETE");
  $("#editor").hidden = true;
  toast(t("saved"));
  loadRecipes();
}
async function deleteDraft() {
  if (!(await confirmDialog(t("delete_recipe_title"), draft.name, t("delete")))) return;
  await api(`recipes/${encodeURIComponent(draft.id)}`, undefined, "DELETE");
  $("#editor").hidden = true;
  toast(t("deleted"));
  loadRecipes();
}

// ---------------------------------------------------------------- BurPi Pro (license)
let pro = null;          // from /api/license
let proKey = "";
async function loadPro() {
  try { pro = await api("license"); } catch { pro = null; }
  renderPro();
}
function renderPro() {
  const host = $("#pro-body");
  if (!pro) { host.replaceChildren(); return; }
  const day = (s) => new Date(s * 1000).toLocaleDateString(locale());
  const parts = [];
  if (pro.state === "active" || pro.state === "grace") {
    parts.push(el("p", { class: "small bf-ok" }, `✓ ${t("pro_active")}`));
    if (pro.licensee) parts.push(el("p", { class: "small" }, t("pro_licensee", { name: pro.licensee })));
    parts.push(el("p", { class: "muted small" }, pro.expires ? t("pro_until", { date: day(pro.expires) }) : t("pro_lifetime")));
    if (pro.state === "grace") parts.push(el("p", { class: "small bf-short" }, t("pro_grace", { date: day(pro.expires), until: day(pro.grace_until) })));
  } else {
    parts.push(el("p", { class: "muted small" }, t("pro_help")));
    if (pro.state === "expired") parts.push(el("p", { class: "small bf-short" }, t("pro_expired", { date: day(pro.expires) })));
  }
  if (pro.state !== "active") {
    const input = el("textarea", { rows: 3, autocomplete: "off", spellcheck: "false", placeholder: "BURPI1-…" });
    input.value = proKey;
    input.addEventListener("input", () => { proKey = input.value; });
    parts.push(field(t("pro_key"), input));
    parts.push(el("div", { class: "row gap" },
      el("button", { class: "btn btn-primary", onclick: async () => {
        pro = await api("license", { key: proKey });
        proKey = ""; toast(t("pro_active")); renderPro(); loadBf();
      } }, t("pro_activate")),
      playBuild ? null : el("a", { class: "btn btn-ghost", href: pro.info_url, target: "_blank", rel: "noopener" }, t("pro_get"))));
  }
  if (pro.state !== "none") {
    parts.push(el("div", { class: "row gap" }, el("button", { class: "btn btn-ghost btn-danger-text", onclick: async () => {
      if (!(await confirmDialog(t("pro_remove_title"), t("pro_remove_text"), t("pro_remove")))) return;
      pro = await api("license", undefined, "DELETE"); renderPro(); loadBf();
    } }, t("pro_remove"))));
  }
  host.replaceChildren(...parts);
}

// ---------------------------------------------------------------- Brewfather
let bf = null;           // public settings from /api/brewfather
let bfTab = "batches", bfRows = [], bfBusy = false, bfInvKind = "fermentables";
const BF_MEASURE = ["measuredMashPh", "measuredPreBoilGravity", "measuredBoilSize", "measuredOg", "measuredKettleSize", "measuredBatchSize"];
async function loadBf() {
  try { bf = await api("brewfather"); } catch { bf = null; }
  renderBfSettings();
}
const fmtSg = (v) => (v == null ? "–" : Number(v).toFixed(3));
const bfDate = (ms) => (ms ? new Date(ms).toLocaleDateString(locale()) : "");

function renderBfSettings() {
  const host = $("#bf-settings");
  if (!bf) { host.replaceChildren(el("p", { class: "muted small" }, t("bf_unavailable"))); return; }
  if (!bf.pro) {
    const parts = [el("p", { class: "muted small" }, t("bf_pro_locked")),
      el("div", { class: "row gap" }, el("button", { class: "btn btn-secondary", onclick: () => $("#pro-card").scrollIntoView({ behavior: "smooth" }) }, t(playBuild ? "pro_key" : "pro_get")))];
    // A key saved before the license ended can still be removed.
    if (bf.configured) parts[1].append(el("button", { class: "btn btn-ghost btn-danger-text", onclick: async () => {
      if (!(await confirmDialog(t("bf_forget_title"), t("bf_forget_text"), t("bf_forget")))) return;
      bf = await api("brewfather/settings", { forget: true }); renderBfSettings();
    } }, t("bf_forget")));
    host.replaceChildren(...parts);
    return;
  }
  const f = { user_id: bf.user_id, api_key: "", stream_id: bf.stream_id, stream_name: bf.stream_name };
  const toggle = (key, label) => {
    const i = el("input", { type: "checkbox", checked: !!bf[key] });
    i.addEventListener("change", async () => { bf = await api("brewfather/settings", { [key]: i.checked }); renderBfSettings(); });
    return el("label", { class: "check" }, i, label);
  };
  const parts = [el("p", { class: "muted small" }, t("bf_help"))];
  parts.push(el("div", { class: "form-row" },
    field(t("bf_user_id"), bind(f, "user_id", { autocomplete: "off", spellcheck: "false" })),
    field(t("bf_api_key"), bind(f, "api_key", { type: "password", autocomplete: "new-password", placeholder: bf.api_key_hint || "" }))));
  parts.push(el("div", { class: "row gap" },
    el("button", { class: "btn btn-primary", onclick: async () => {
      bf = await api("brewfather/settings", { user_id: f.user_id, api_key: f.api_key });
      renderBfSettings();
      try { await api("brewfather/test", {}); toast(t("bf_connected")); } catch { /* toast shown */ }
    } }, bf.configured ? t("save") : t("bf_connect")),
    bf.configured ? el("button", { class: "btn btn-ghost btn-danger-text", onclick: async () => {
      if (!(await confirmDialog(t("bf_forget_title"), t("bf_forget_text"), t("bf_forget")))) return;
      bf = await api("brewfather/settings", { forget: true }); renderBfSettings();
    } }, t("bf_forget")) : null));
  if (bf.configured) {
    parts.push(el("p", { class: "small bf-ok" }, `✓ ${t("bf_is_connected")}`));
    parts.push(toggle("auto_status", t("bf_auto_status")));
    parts.push(el("div", { class: "eyebrow" }, t("bf_stream")));
    parts.push(el("p", { class: "muted small" }, t("bf_stream_help")));
    parts.push(el("div", { class: "form-row" },
      field(t("bf_stream_id"), bind(f, "stream_id", { autocomplete: "off", spellcheck: "false" })),
      field(t("bf_stream_name"), bind(f, "stream_name"))));
    parts.push(el("div", { class: "row gap" },
      el("button", { class: "btn btn-secondary", onclick: async () => { bf = await api("brewfather/settings", { stream_id: f.stream_id, stream_name: f.stream_name }); toast(t("saved")); renderBfSettings(); } }, t("save"))));
    parts.push(toggle("stream_enabled", t("bf_stream_on")));
    if (bf.simulate) parts.push(el("p", { class: "muted small" }, t("bf_sim_note")));
    if (bf.stream_error) parts.push(el("p", { class: "small bf-short" }, bf.stream_error));
    else if (bf.stream_last) parts.push(el("p", { class: "muted small" }, t("bf_stream_last", { time: new Date(bf.stream_last * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) })));
  }
  host.replaceChildren(el("div", { class: "ctrl" }, ...parts));
}

async function openBf(tab) {
  if (!bf) await loadBf();
  if (bf && !bf.pro) { toast(t("pro_required")); go("settings"); return; }
  if (!bf || !bf.configured) { toast(t("bf_setup_first")); go("settings"); return; }
  bfTab = tab || bfTab;
  $("#bf").hidden = false;
  await loadBfTab(false);
}
async function loadBfTab(refresh) {
  bfBusy = true; bfRows = []; renderBf();
  const q = refresh ? "?refresh=1" : "";
  try {
    if (bfTab === "batches") bfRows = await api(`brewfather/batches${q}`);
    else if (bfTab === "recipes") bfRows = await api(`brewfather/recipes${q}`);
    else bfRows = await api(`brewfather/inventory/${bfInvKind}${q}`);
  } catch { bfRows = []; }
  bfBusy = false; renderBf();
}
async function bfImport(body) {
  const r = await api("brewfather/import", body);
  toast(t("bf_imported", { name: r.name }));
  loadRecipes();
  await loadBfTab(false);
}
function renderBf() {
  const host = $("#bf");
  const tabs = el("div", { class: "segmented" }, ...["batches", "recipes", "inventory"].map((k) =>
    el("button", { class: bfTab === k ? "on" : "", onclick: () => { bfTab = k; loadBfTab(false); } }, t(`bf_tab_${k}`))));
  let rows;
  if (bfBusy) rows = [el("p", { class: "muted" }, t("bf_loading"))];
  else if (bfTab === "inventory") {
    rows = [el("div", { class: "segmented" }, ...["fermentables", "hops", "miscs", "yeasts"].map((k) =>
      el("button", { class: bfInvKind === k ? "on" : "", onclick: () => { bfInvKind = k; loadBfTab(false); } }, t(`bf_inv_${k}`)))),
    bfRows.length ? el("table", { class: "bf-table" }, ...bfRows.map((i) => el("tr", {},
      el("td", {}, el("strong", {}, i.name), i.detail ? el("div", { class: "muted small" }, i.detail) : null),
      el("td", { class: `num ${i.amount > 0 ? "" : "muted"}` }, i.amount == null ? "–" : `${num(i.amount, i.unit === "g" ? 0 : 2)} ${i.unit}`))))
      : el("p", { class: "muted" }, t("bf_empty"))];
  } else if (!bfRows.length) rows = [el("p", { class: "muted" }, t("bf_empty"))];
  else rows = [el("div", { class: "bf-list" }, ...bfRows.map((r) => {
    const isBatch = bfTab === "batches";
    const meta = isBatch
      ? [r.batch_no != null ? `#${r.batch_no}` : null, t(`bf_status_${r.status}`), r.style, bfDate(r.brew_date)]
      : [r.style, r.batch_l ? `${num(r.batch_l, 0)} L` : null, r.og ? `OG ${fmtSg(r.og)}` : null, r.abv ? `${num(r.abv, 1)} %` : null, r.ibu ? `${num(r.ibu, 0)} IBU` : null];
    return el("div", { class: "bf-row" },
      el("div", { class: "bf-main" }, el("div", { class: "bf-name" }, isBatch ? r.recipe_name || r.name : r.name),
        el("div", { class: "bf-meta" }, ...meta.filter(Boolean).map((m) => el("span", { class: "pill" }, m)),
          r.local_id ? el("span", { class: "pill bf" }, `✓ ${t("bf_on_burpi")}`) : null)),
      el("button", { class: `btn ${r.local_id ? "btn-ghost" : "btn-primary"}`, onclick: () => bfImport(isBatch ? { batch_id: r.id } : { recipe_id: r.id }) },
        r.local_id ? t("bf_update") : t("bf_import")));
  }))];
  host.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { host.hidden = true; loadRecipes(); } }, t("close")),
      el("h2", {}, "Brewfather"),
      el("button", { class: "btn btn-ghost", disabled: bfBusy, onclick: () => loadBfTab(true) }, t("bf_refresh")),
      el("button", { class: "btn btn-primary", disabled: bfBusy, onclick: bfSync }, t("bf_sync"))),
    el("div", { class: "editor-body" }, tabs,
      el("p", { class: "muted small" }, t(`bf_help_${bfTab}`)), ...rows));
}
async function bfSync() {
  bfBusy = true; renderBf();
  try {
    const r = await api("brewfather/sync", {});
    toast(t("bf_synced", { added: r.added, updated: r.updated }));
    if (r.errors.length) toast(r.errors.join("; "), true);
  } catch { /* toast shown */ }
  bfBusy = false;
  loadRecipes();
  await loadBfTab(false);
}
$("#btn-brewfather").addEventListener("click", () => openBf());

// --- recipe details (ingredients, targets, inventory) for imported recipes
async function openRecipeInfo(id) {
  const r = await api(`recipes/${encodeURIComponent(id)}`);
  const info = r.info || {}, src = r.source || {};
  const host = $("#bf");
  const stat = (label, v) => (v == null || v === "" ? null : el("div", { class: "bf-stat" }, el("b", {}, v), el("span", {}, label)));
  const table = (title, items, cols) => (items && items.length ? el("div", { class: "card" }, el("div", { class: "eyebrow" }, title),
    el("table", { class: "bf-table" }, ...items.map((i) => el("tr", {}, ...cols(i).map((c, n) => el("td", { class: n ? "num" : "" }, c ?? "")))))) : null);
  const invBox = el("div", { class: "card" });
  const renderInv = (check) => {
    const parts = [el("div", { class: "eyebrow" }, t("bf_inventory_check"))];
    if (!check) parts.push(el("button", { class: "btn btn-secondary", onclick: async () => renderInv(await api(`brewfather/check/${encodeURIComponent(id)}`)) }, t("bf_check_stock")));
    else {
      parts.push(el("table", { class: "bf-table" }, ...check.items.map((i) => el("tr", {},
        el("td", {}, i.name), el("td", { class: "num" }, `${num(i.need, i.unit === "g" ? 0 : 2)} ${i.unit}`),
        el("td", { class: `num ${i.enough ? "bf-ok" : "bf-short"}` }, i.have == null ? t("bf_not_in_stock") : `${i.enough ? "✓" : "✕"} ${num(i.have, i.unit === "g" ? 0 : 2)}`)))));
      if (check.deducted) parts.push(el("p", { class: "muted small" }, t("bf_deducted_at", { date: new Date(check.deducted * 1000).toLocaleString(locale()) })));
      else parts.push(el("button", { class: "btn btn-secondary", onclick: async () => {
        if (!(await confirmDialog(t("bf_deduct_title"), t("bf_deduct_text"), t("bf_deduct")))) return;
        const res = await api(`brewfather/deduct/${encodeURIComponent(id)}`, {});
        toast(t("bf_deduct_done", { n: res.deducted.length }));
        if (res.not_in_inventory.length) toast(`${t("bf_not_in_stock")}: ${res.not_in_inventory.join(", ")}`, true);
        renderInv(await api(`brewfather/check/${encodeURIComponent(id)}`));
      } }, t("bf_deduct")));
    }
    invBox.replaceChildren(...parts);
  };
  renderInv(null);
  const w = info.water || {};
  host.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { host.hidden = true; } }, t("close")),
      el("h2", {}, r.name),
      src.recipe_id || src.batch_id ? el("button", { class: "btn btn-ghost", onclick: async () => {
        await api("brewfather/import", src.batch_id ? { batch_id: src.batch_id } : { recipe_id: src.recipe_id });
        toast(t("saved")); loadRecipes(); openRecipeInfo(id);
      } }, t("bf_update")) : null,
      el("button", { class: "btn btn-primary", onclick: () => { host.hidden = true; startBrew({ id: r.id, name: r.name }); } }, t("start"))),
    el("div", { class: "editor-body" },
      el("div", { class: "bf-stats" },
        stat("OG", info.og && fmtSg(info.og)), stat("FG", info.fg && fmtSg(info.fg)), stat("ABV", info.abv != null ? `${num(info.abv, 1)} %` : null),
        stat("IBU", info.ibu), stat("EBC", info.color_ebc), stat(t("batch"), info.batch_l), stat(t("bf_boil_min"), info.boil_min),
        stat(t("bf_mash_water"), w.mash_l), stat(t("bf_sparge_water"), w.sparge_l), stat("pH", info.mash_ph),
        stat(t("bf_efficiency"), info.efficiency != null ? `${info.efficiency} %` : null),
        src.batch_status ? stat("Brewfather", t(`bf_status_${src.batch_status}`)) : null),
      table(t("bf_inv_fermentables"), info.fermentables, (f) => [f.name, f.amount, f.color_ebc != null ? `${f.color_ebc} EBC` : ""]),
      table(t("bf_inv_hops"), info.hops, (h) => [h.name, h.amount, `${h.use}${h.use === "Dry Hop" ? (h.day != null ? ` · ${t("bf_day")} ${h.day}` : "") : h.time != null ? ` · ${h.time} min` : ""}${h.temp ? ` · ${deg(h.temp, 0)}` : ""}`]),
      table(t("bf_inv_miscs"), info.miscs, (m) => [m.name, m.amount, `${m.use}${m.time ? ` · ${m.time} ${m.time_is_days ? t("bf_days") : "min"}` : ""}`]),
      table(t("bf_inv_yeasts"), info.yeasts, (y) => [`${y.name}${y.lab ? ` (${y.lab})` : ""}`, y.amount != null ? `${num(y.amount, 0)} ${y.unit}` : "", y.attenuation ? `${y.attenuation} %` : ""]),
      table(t("bf_fermentation"), info.fermentation, (s) => [s.type, s.temp != null ? deg(s.temp) : "", s.days != null ? `${s.days} ${t("bf_days")}` : ""]),
      info.fermentables ? invBox : null,
      r.notes ? el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("notes")), el("p", {}, r.notes)) : null));
  host.hidden = false;
}

// --- after the brew: send measurements and the new status to the Brewfather batch
let bfDoneKey = "";
function renderBfDone(sess) {
  const box = $("#done-bf");
  const src = sess && sess.state === "done" && S && S.pro ? sess.recipe.source : null;
  const show = !!(src && src.batch_id);
  $("#done-panel").classList.toggle("with-bf", show);
  if (!show) { box.hidden = true; bfDoneKey = ""; return; }
  const key = `${src.batch_id}:${lang}`;
  box.hidden = false;
  if (key === bfDoneKey) return;
  bfDoneKey = key;
  const m = { status: "Fermenting" };
  const status = el("select", {}, ...["Brewing", "Fermenting", "Conditioning"].map((s) => el("option", { value: s, selected: s === m.status }, t(`bf_status_${s}`))));
  status.addEventListener("change", () => { m.status = status.value; });
  box.replaceChildren(
    el("div", { class: "eyebrow" }, t("bf_send_title")),
    el("div", { class: "bf-form" }, ...BF_MEASURE.map((k) => field(t(`bf_${k}`), bind(m, k, { inputmode: "decimal" })))),
    field(t("bf_status"), status),
    el("button", { class: "btn btn-secondary", onclick: async () => {
      const r = await api(`brewfather/batches/${encodeURIComponent(src.batch_id)}`, m);
      toast(t("bf_sent", { n: Object.keys(r.sent).length }));
    } }, t("bf_send")));
}

// ---------------------------------------------------------------- brew log
// Every brew is logged on BurPi (the last 30 or more are kept). Look at one, add measurements and
// notes, download it (ZIP, CSV for spreadsheets, JSON, a text summary) or copy brews to a USB stick.
let logs = null;
async function loadLogs() {
  try { logs = await api("brews"); } catch { logs = null; }
  renderLogs();
}
const dateTime = (ts) => (ts ? new Date(ts * 1000).toLocaleString(locale(), { dateStyle: "medium", timeStyle: "short" }) : "–");
function resultPill(r) {
  const cls = r.result === "done" ? "pill ok" : r.result === "running" ? "pill bf" : "pill warn";
  return el("span", { class: cls }, t(`log_result_${r.result}`));
}
function renderLogs() {
  const list = $("#log-list");
  $("#logs-help").textContent = logs ? t("logs_help", { n: logs.keep }) : "";
  const any = logs && logs.brews.length;
  $("#logs-download-all").hidden = !any;
  $("#logs-usb").disabled = !any;
  if (!any) { list.replaceChildren(el("p", { class: "muted" }, t("logs_empty"))); return; }
  list.replaceChildren(...logs.brews.map((r) => el("div", { class: "recipe log-card", role: "button", tabindex: "0",
    onclick: () => openLog(r.id), onkeydown: (e) => { if (e.key === "Enter") openLog(r.id); } },
    el("div", {}, el("div", { class: "r-name" }, r.name), el("div", { class: "muted small" }, [dateTime(r.started_at), r.brewer].filter(Boolean).join(" · "))),
    el("div", { class: "r-meta" }, resultPill(r),
      r.duration_s ? el("span", { class: "pill" }, duration(r.duration_s)) : null,
      r.max_temp_c != null ? el("span", { class: "pill" }, `max ${deg(r.max_temp_c, 1)}`) : null,
      r.faults ? el("span", { class: "pill warn" }, t("log_faults", { n: r.faults })) : null,
      r.brewfather?.sent_at ? el("span", { class: "pill bf" }, `✓ Brewfather`) : r.batch_id ? el("span", { class: "pill bf" }, "Brewfather") : null))));
}
$("#logs-usb").addEventListener("click", () => openUsb(null));

function drawLogChart(c, points) {
  const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  c.width = w * dpr; c.height = h * dpr;
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (points.length < 2) return;
  const t0 = points[0][0], t1 = points[points.length - 1][0] || 1;
  const temps = points.flatMap((p) => [p[1], p[2]]).filter((v) => v != null);
  let lo = Math.floor(Math.min(...temps) - 2), hi = Math.ceil(Math.max(...temps) + 2);
  if (hi - lo < 10) { const m = (hi + lo) / 2; lo = m - 5; hi = m + 5; }
  const padL = 34, padB = 18, padT = 8;
  const x = (m) => padL + (w - padL - 6) * (m - t0) / Math.max(1, t1 - t0);
  const y = (v) => padT + (h - padT - padB) * (1 - (v - lo) / (hi - lo));
  g.font = "600 11px system-ui"; g.fillStyle = "#6f7785"; g.strokeStyle = "#232833"; g.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = lo + (hi - lo) * i / 4;
    g.beginPath(); g.moveTo(padL, y(v)); g.lineTo(w, y(v)); g.stroke();
    g.fillText(Math.round(toU(v)) + "°", 4, y(v) + 4);
  }
  const stepMin = Math.max(15, Math.ceil((t1 - t0) / 6 / 15) * 15);
  const hm = (m) => `${Math.floor(m / 60)}:${String(Math.round(m % 60)).padStart(2, "0")}`;
  for (let m = 0; m <= t1; m += stepMin) g.fillText(hm(m), Math.min(x(m) - 8, w - 30), h - 4);
  g.fillStyle = "rgba(255,122,61,.10)";
  const bw = Math.max(1, (w - padL) / points.length);
  for (const p of points) if (p[3]) { const ph = (h - padT - padB) * p[3] / 100; g.fillRect(x(p[0]), h - padB - ph, bw, ph); }
  const line = (idx, color, dash) => {
    g.beginPath(); g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = 2; let on = false;
    for (const p of points) { if (p[idx] == null) { on = false; continue; } on ? g.lineTo(x(p[0]), y(p[idx])) : g.moveTo(x(p[0]), y(p[idx])); on = true; }
    g.stroke(); g.setLineDash([]);
  };
  line(2, "rgba(255,255,255,.45)", [5, 5]);
  line(1, "#f5a524");
}

const LOG_HIDDEN_EVENTS = new Set(["step_started", "session_started"]);
function eventText(e) {
  const key = `log_ev_${e.type}`;
  const code = e.code && STRINGS.en[`fault_${e.code}`] ? t(`fault_${e.code}`, e) : e.code ?? "";
  const text = t(key, { name: e.name ?? e.step ?? "", amount: e.amount ?? "", target: e.target != null ? deg(e.target, 1) : "", code });
  return text === key ? e.type : text;
}
async function openLog(id) {
  const d = await api(`brews/${encodeURIComponent(id)}`);
  const host = $("#brewlog");
  const s = d.summary, sync = d.sync;
  const q = encodeURIComponent(id);
  const m = { ...d.measurements };
  const notes = { notes: d.notes || "" };
  const notesInput = el("textarea", {}, notes.notes);
  notesInput.addEventListener("input", () => { notes.notes = notesInput.value; });
  const save = async (send) => {
    await api(`brews/${q}`, { measurements: m, notes: notes.notes, send });
    toast(t("saved"));
    loadLogs();
  };
  const chart = el("canvas", { class: "log-chart" });
  const steps = (d.steps || []).map((st) => el("tr", {},
    el("td", { class: "num" }, new Date(st.started_at * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })),
    el("td", {}, st.name),
    el("td", { class: "num" }, st.ended_at ? duration(st.ended_at - st.started_at) : "…")));
  const events = (d.events || []).filter((e) => !LOG_HIDDEN_EVENTS.has(e.type)).map((e) => el("tr", {},
    el("td", { class: "num" }, new Date(e.time * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" })),
    el("td", {}, eventText(e))));

  // Brewfather: BurPi Pro sends the measurements and the batch status to the linked batch.
  const bfParts = [el("div", { class: "eyebrow" }, t("log_bf_title"))];
  if (!sync.batch_id) bfParts.push(el("p", { class: "muted small" }, t("log_bf_not_linked")));
  else if (!sync.pro) bfParts.push(el("div", { class: "pro-lock" }, el("b", {}, "BurPi Pro"), " · ", t("log_bf_pro")),
    el("div", { class: "row gap" }, el("button", { class: "btn btn-secondary", onclick: () => {
      host.hidden = true; go("settings"); setTimeout(() => $("#pro-card")?.scrollIntoView({ behavior: "smooth" }), 100);
    } }, t(playBuild ? "pro_key" : "pro_get"))));
  else if (!sync.configured) bfParts.push(el("p", { class: "muted small" }, t("bf_setup_first")));
  else {
    const st = sync.state;
    bfParts.push(el("p", { class: "muted small" }, t("log_bf_help")));
    if (st?.sent_at) bfParts.push(el("p", { class: "small bf-ok" }, `✓ ${t("log_bf_sent", { time: dateTime(st.sent_at) })}`));
    else if (st?.pending) bfParts.push(el("p", { class: "small bf-short" }, t("log_bf_pending")));
    else if (st?.error) bfParts.push(el("p", { class: "small bf-short" }, st.error));
    bfParts.push(el("button", { class: "btn btn-secondary", onclick: async () => {
      await api(`brews/${q}`, { measurements: m, notes: notes.notes });
      try { await api(`brews/${q}/brewfather`, {}); toast(t("log_bf_done")); } catch { /* toast shown */ }
      openLog(id); loadLogs();
    } }, t("log_bf_send")));
  }

  const dl = (fmt, label) => el("a", { class: "btn btn-ghost", href: `/api/brews/${q}/download?format=${fmt}`, download: "" }, label);
  host.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { host.hidden = true; } }, t("close")),
      el("h2", {}, s.name),
      s.result !== "running" ? el("button", { class: "btn btn-ghost btn-danger-text", onclick: async () => {
        if (!(await confirmDialog(t("log_delete_title"), t("log_delete_text"), t("delete")))) return;
        await api(`brews/${q}`, undefined, "DELETE");
        host.hidden = true; loadLogs();
      } }, t("delete")) : null),
    el("div", { class: "editor-body" },
      el("div", { class: "r-meta row gap" }, resultPill(s), el("span", { class: "pill" }, dateTime(s.started_at)),
        s.duration_s ? el("span", { class: "pill" }, duration(s.duration_s)) : null,
        s.brewer ? el("span", { class: "pill" }, s.brewer) : null,
        s.faults ? el("span", { class: "pill warn" }, t("log_faults", { n: s.faults })) : null),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("log_chart")), chart),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("log_download")),
        el("div", { class: "log-downloads" }, dl("zip", t("log_dl_zip")), dl("csv", t("log_dl_csv")), dl("json", "JSON"), dl("txt", t("log_dl_txt")),
          el("button", { class: "btn btn-ghost", onclick: () => openUsb([id]) }, t("logs_usb")))),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("log_measurements")),
        el("div", { class: "bf-form" }, ...BF_MEASURE.map((k) => field(t(`bf_${k}`), bind(m, k, { inputmode: "decimal" })))),
        field(t("notes"), notesInput),
        el("div", { class: "row gap" }, el("button", { class: "btn btn-primary", onclick: () => save(false) }, t("save")))),
      el("div", { class: "card" }, ...bfParts),
      steps.length ? el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("log_steps")), el("table", { class: "log-table" }, ...steps)) : null,
      events.length ? el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("log_events")), el("div", { class: "log-events" }, el("table", { class: "log-table" }, ...events))) : null));
  host.hidden = false;
  requestAnimationFrame(() => drawLogChart(chart, d.points || []));
}
$("#done-log").addEventListener("click", () => { if (S?.brew_log_id) { go("logs"); openLog(S.brew_log_id); } });

// --- copy brews to a USB stick
let usbIds = null, usbBusy = false;
async function openUsb(ids) {
  usbIds = ids;
  $("#usb").hidden = false;
  await renderUsb();
}
async function renderUsb() {
  const host = $("#usb");
  let drives = [];
  try { drives = (await api("usb")).drives; } catch { /* toast shown */ }
  const what = usbIds ? t("usb_what_one") : t("usb_what_all", { n: logs?.brews.length ?? "" });
  host.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { host.hidden = true; } }, t("close")),
      el("h2", {}, t("usb_title")),
      el("button", { class: "btn btn-ghost", disabled: usbBusy, onclick: renderUsb }, t("bf_refresh"))),
    el("div", { class: "editor-body" },
      el("p", { class: "muted" }, `${what} ${t("usb_help")}`),
      drives.length ? el("div", { class: "ctrl" }, ...drives.map((d) => el("div", { class: "usb-row" },
        el("div", { class: "bf-main" }, el("div", { class: "bf-name" }, d.label), el("div", { class: "muted small" }, [d.size_label, d.fstype].filter(Boolean).join(" · "))),
        el("button", { class: "btn btn-primary", disabled: usbBusy, onclick: () => usbExport(d) }, usbBusy ? t("usb_copying") : t("usb_copy")))))
        : el("p", { class: "notice" }, t("usb_none"))));
}
async function usbExport(d) {
  usbBusy = true; renderUsb();
  try {
    const r = await api("brews/usb", { device: d.device, ids: usbIds || "all" });
    showAlert("USB", t("usb_done_title", { n: r.written }), `${t("usb_done_text", { folder: r.folder })} ${r.safe_to_remove ? t("usb_safe") : t("usb_not_ejected")}${r.error ? ` (${r.error})` : ""}`);
    $("#usb").hidden = true;
  } catch { /* toast shown */ }
  usbBusy = false;
  if (!$("#usb").hidden) renderUsb();
}

// ---------------------------------------------------------------- brewers (machine profiles)
let brewers = null;      // from /api/brewers
let brewerPick = null;   // { brewer, simulate } chosen in the picker, applied with the button
async function loadBrewers() {
  try { brewers = await api("brewers"); } catch { brewers = null; }
  brewerPick = brewers ? { brewer: brewers.active, simulate: brewers.simulate } : null;
  renderBrewers();
}
const brewerLabel = (b) => (b.kind === "custom" ? `${b.name} · ${t("brewer_custom")}` : b.kind === "site" ? `${b.name} · config.toml` : b.name);
const brewerSummary = (b) => (b.error ? b.error : [b.volume_l ? `${num(b.volume_l, 0)} L` : null, `${num(b.watts, 0)} W`,
  `${b.heaters}× ${t("heater").toLowerCase()}`, `${b.pumps}× ${t("pump").toLowerCase()}`, b.sensors.join(", ")].filter(Boolean).join(" · "));
function renderBrewers() {
  const host = $("#brewer-picker");
  if (!brewers) { host.replaceChildren(); return; }
  const cur = brewers.brewers.find((b) => b.id === brewerPick.brewer) || brewers.brewers[0];
  const sel = el("select", {}, ...brewers.brewers.map((b) => el("option", { value: b.id, selected: b.id === cur.id }, brewerLabel(b))));
  sel.addEventListener("change", () => { brewerPick.brewer = sel.value; renderBrewers(); });
  const seg = el("div", { class: "segmented" }, ...[[false, "brewer_hardware"], [true, "simulator"]].map(([v, key]) =>
    el("button", { class: brewerPick.simulate === v ? "on" : "", disabled: brewers.simulate_forced && !v,
      onclick: () => { brewerPick.simulate = v; renderBrewers(); } }, t(key))));
  const changed = cur.id !== brewers.active || brewerPick.simulate !== brewers.simulate;
  const parts = [
    brewers.error ? el("p", { class: "notice" }, brewers.error) : null,
    field(t("brewer_choose"), sel),
    el("p", { class: "muted small" }, brewerSummary(cur)),
    seg,
    el("p", { class: "muted small" }, t(brewerPick.simulate ? "brewer_sim_help" : "brewer_hw_help")),
    changed ? el("button", { class: "btn btn-primary", disabled: !!cur.error, onclick: applyBrewer }, t("brewer_apply")) : null,
    el("div", { class: "row gap wrap" },
      el("button", { class: "btn btn-secondary", onclick: () => openBrewerEditor(newBrewer(), null) }, `+ ${t("brewer_add")}`),
      cur.error ? null : el("button", { class: "btn btn-ghost", onclick: () => editBrewer(cur) }, t("edit")),
      cur.error ? null : el("button", { class: "btn btn-ghost", onclick: () => copyBrewer(cur) }, t("brewer_copy")),
      cur.kind === "custom" && cur.id !== brewers.active ? el("button", { class: "btn btn-ghost btn-danger-text", onclick: () => deleteBrewer(cur) }, t("delete")) : null),
  ];
  host.replaceChildren(el("div", { class: "ctrl" }, ...parts));
}
async function applyBrewer() {
  const b = brewers.brewers.find((x) => x.id === brewerPick.brewer);
  const text = brewerPick.simulate ? t("brewer_apply_sim") : t("brewer_apply_hw");
  if (!(await confirmDialog(t("brewer_apply_title", { name: b.name }), text, t("brewer_apply")))) return;
  await api("brewers/activate", brewerPick);
  toast(t("brewer_switched", { name: b.name }));
  setTimeout(() => location.reload(), 600);
}
async function copyBrewer(b) {
  const spec = await api(`brewers/${encodeURIComponent(b.id)}`);
  openBrewerEditor({ ...spec, name: t("brewer_copy_name", { name: spec.name }) }, null);
}
// Custom brewers are edited in place. Built-in profiles and config.toml can't be changed from the
// UI, so editing one saves your version as a custom brewer (and switches to it if it was running).
let bdraftFrom = null;
async function editBrewer(b) {
  const spec = await api(`brewers/${encodeURIComponent(b.id)}`);
  openBrewerEditor(spec, b.editable ? b.id : null);
  bdraftFrom = b.editable ? null : b;
  renderBrewerEditor();
}
async function deleteBrewer(b) {
  if (!(await confirmDialog(t("brewer_delete_title"), b.name, t("delete")))) return;
  brewers = await api(`brewers/${encodeURIComponent(b.id)}`, undefined, "DELETE");
  brewerPick = { brewer: brewers.active, simulate: brewerPick.simulate };
  toast(t("deleted"));
  renderBrewers();
}

const newBrewer = () => ({
  name: "", volume_l: 30, sensor: { driver: "ds18b20", address: "", offset_c: 0 },
  heaters: [{ name: t("heater"), pin: 17, watts: 2000 }], pumps: [{ name: t("pump"), pin: 22 }], contactor_pin: null, active_high: true,
  max_temp_c: 105, boil_detect_c: 98.5, pump_max_c: 90, pid: { kp: 25, ki: 0.04, kd: 0, ramp_band: 3 }, pump_cycle: { on_s: 0, off_s: 0 },
});
let bdraft = null, bdraftId = null;
function openBrewerEditor(spec, id) {
  bdraft = JSON.parse(JSON.stringify(spec));
  bdraftId = id;
  bdraftFrom = null;
  renderBrewerEditor();
  $("#brewer-ed").hidden = false;
}
function renderBrewerEditor() {
  const d = bdraft, ed = $("#brewer-ed");
  const opt = (v, label, cur) => el("option", { value: v, selected: String(cur) === String(v) }, label);
  const drv = el("select", {}, opt("ds18b20", "DS18B20 (1-wire)", d.sensor.driver), opt("max31865", "PT100 / PT1000 (MAX31865)", d.sensor.driver),
    opt("ntc", t("brewer_ntc"), d.sensor.driver));
  drv.addEventListener("change", () => {
    const offset_c = d.sensor.offset_c || 0;
    d.sensor = drv.value === "ds18b20" ? { driver: "ds18b20", address: "", offset_c }
      : drv.value === "ntc" ? { driver: "ntc", r25: 10000, beta: 3950, series_resistor: 10000, channel: 0, i2c_address: 0x48, offset_c }
      : { driver: "max31865", rtd_nominal: 1000, ref_resistor: 4300, wires: 2, spi_device: 0, offset_c };
    renderBrewerEditor();
  });
  const sensorGrid = el("div", { class: "estep-grid" }, field(t("step_type"), drv, "wide"));
  if (d.sensor.driver === "ds18b20") {
    sensorGrid.append(field(t("brewer_ds_address"), bind(d.sensor, "address", { placeholder: "28-0123456789ab" }), "wide"));
  } else if (d.sensor.driver === "ntc") {
    const ch = el("select", {}, ...[0, 1, 2, 3].map((c) => opt(c, `A${c}`, d.sensor.channel)));
    ch.addEventListener("change", () => { d.sensor.channel = +ch.value; });
    const addr = el("select", {}, ...[0x48, 0x49, 0x4a, 0x4b].map((a) => opt(a, `0x${a.toString(16)}`, d.sensor.i2c_address)));
    addr.addEventListener("change", () => { d.sensor.i2c_address = +addr.value; });
    sensorGrid.append(field(t("brewer_ntc_r25"), bind(d.sensor, "r25", { inputmode: "numeric" }, numCast)),
      field(t("brewer_ntc_beta"), bind(d.sensor, "beta", { inputmode: "numeric" }, numCast)),
      field(t("brewer_ntc_series"), bind(d.sensor, "series_resistor", { inputmode: "numeric" }, numCast)),
      field(t("brewer_ntc_channel"), ch), field(t("brewer_ntc_address"), addr),
      el("p", { class: "muted small wide" }, t("brewer_ntc_help")));
  } else {
    const rtd = el("select", {}, opt(1000, "PT1000", d.sensor.rtd_nominal), opt(100, "PT100", d.sensor.rtd_nominal));
    rtd.addEventListener("change", () => { d.sensor.rtd_nominal = +rtd.value; d.sensor.ref_resistor = +rtd.value === 100 ? 430 : 4300; renderBrewerEditor(); });
    const wires = el("select", {}, ...[2, 3, 4].map((w) => opt(w, t("brewer_wires", { n: w }), d.sensor.wires)));
    wires.addEventListener("change", () => { d.sensor.wires = +wires.value; });
    sensorGrid.append(field(t("brewer_rtd"), rtd), field(t("brewer_wiring"), wires),
      field(t("brewer_ref"), bind(d.sensor, "ref_resistor", { inputmode: "numeric" }, numCast)));
  }
  sensorGrid.append(field(t("brewer_offset", { u: uSym() }), bindTemp(d.sensor, "offset_c", true)));

  const outRows = (list, heater) => list.map((o, i) => el("div", { class: "hop-row" },
    field(t("name"), bind(o, "name")),
    field(t("brewer_pin"), bind(o, "pin", { inputmode: "numeric" }, numCast)),
    heater ? field(t("watt"), bind(o, "watts", { inputmode: "numeric" }, numCast)) : el("span"),
    el("button", { class: "btn btn-ghost btn-icon btn-danger-text", disabled: heater && list.length === 1, onclick: () => { list.splice(i, 1); renderBrewerEditor(); } }, "✕")));
  const activeLow = el("input", { type: "checkbox", checked: !d.active_high });
  activeLow.addEventListener("change", () => { d.active_high = !activeLow.checked; });

  ed.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { ed.hidden = true; } }, t("cancel")),
      el("h2", {}, bdraftId || bdraftFrom ? t("brewer_edit") : t("brewer_add")),
      el("button", { class: "btn btn-primary", onclick: saveBrewer }, t("save"))),
    el("div", { class: "editor-body" },
      bdraftFrom ? el("p", { class: "notice" }, t("brewer_edit_copy", { name: bdraftFrom.name })) : null,
      el("div", { class: "card" }, el("div", { class: "estep-grid" },
        field(t("name"), bind(d, "name", { placeholder: t("brewer_name_hint") }), "wide"),
        field(t("brewer_volume"), bind(d, "volume_l", { inputmode: "decimal" }, numCast)))),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("brewer_sensor")), sensorGrid),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("brewer_heaters")),
        el("p", { class: "muted small" }, t("brewer_pin_help")),
        ...outRows(d.heaters, true),
        d.heaters.length < 4 ? el("button", { class: "btn btn-ghost btn-sm", onclick: () => { d.heaters.push({ name: `${t("heater")} ${d.heaters.length + 1}`, pin: "", watts: 2000 }); renderBrewerEditor(); } }, `+ ${t("brewer_add_heater")}`) : null),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("pumps")),
        ...outRows(d.pumps, false),
        d.pumps.length < 4 ? el("button", { class: "btn btn-ghost btn-sm", onclick: () => { d.pumps.push({ name: `${t("pump")} ${d.pumps.length + 1}`, pin: "" }); renderBrewerEditor(); } }, `+ ${t("brewer_add_pump")}`) : null,
        el("label", { class: "check" }, activeLow, t("brewer_active_low")),
        el("div", { class: "estep-grid" }, field(t("brewer_contactor"), bind(d, "contactor_pin", { inputmode: "numeric" }, numCast), "wide")),
        el("p", { class: "muted small" }, t("brewer_contactor_help")),
        el("p", { class: "muted small" }, t("brewer_pump_help")),
        el("div", { class: "estep-grid" },
          field(t("brewer_pump_on"), bind(d.pump_cycle, "on_s", { inputmode: "numeric" }, numCast)),
          field(t("brewer_pump_off"), bind(d.pump_cycle, "off_s", { inputmode: "numeric" }, numCast)),
          field(t("brewer_pump_max", { u: uSym() }), bindTemp(d, "pump_max_c"))),
        el("p", { class: "muted small" }, t("brewer_pump_max_help"))),
      el("div", { class: "card" }, el("div", { class: "eyebrow" }, t("brewer_limits")),
        el("div", { class: "estep-grid" },
          field(t("brewer_max_temp", { u: uSym() }), bindTemp(d, "max_temp_c")),
          field(t("brewer_boil_detect", { u: uSym() }), bindTemp(d, "boil_detect_c"))),
        el("div", { class: "eyebrow" }, t("pid_title")),
        el("div", { class: "estep-grid" }, ...["kp", "ki", "kd"].map((n) => field(n[0].toUpperCase() + n.slice(1), bind(d.pid, n, { inputmode: "decimal" }, numCast))),
          field(t("brewer_ramp", { u: uSym() }), bindTemp(d.pid, "ramp_band", true))))));
}
async function saveBrewer() {
  const wasActive = bdraftId && brewers && bdraftId === brewers.active;
  const replaces = bdraftFrom && brewers && bdraftFrom.id === brewers.active ? bdraftFrom : null;
  const res = await api(bdraftId ? `brewers/${encodeURIComponent(bdraftId)}` : "brewers", bdraft);
  $("#brewer-ed").hidden = true;
  toast(t("saved"));
  if (replaces) {
    try {
      await api("brewers/activate", { brewer: res.id, simulate: brewers.simulate });
      setTimeout(() => location.reload(), 600);
      return;
    } catch { /* busy brewing: saved, the brewer can switch later */ }
  }
  if (wasActive) { setTimeout(() => location.reload(), 600); return; }
  brewers = res;
  brewerPick = { brewer: res.id, simulate: brewerPick ? brewerPick.simulate : res.simulate };
  renderBrewers();
}

// ---------------------------------------------------------------- settings
// The touch screen on the Pi runs a kiosk browser that can't open other web pages, so there the
// donation page is a QR code to scan with a phone. Elsewhere it is a plain link.
const onKiosk = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
let supportUrl = null;
function renderSupport(url) {
  $("#support-card").hidden = !url || playBuild;
  if (!url || playBuild || url === supportUrl) return;
  supportUrl = url;
  const shown = url.replace(/^https?:\/\//, "");
  $("#support-body").replaceChildren(onKiosk
    ? el("div", { class: "support-qr" },
      el("img", { src: "donate-qr.svg", alt: "", width: 140, height: 140 }),
      el("p", { class: "small" }, el("span", { "data-t": "support_scan" }, t("support_scan")), el("br"), el("b", {}, shown)))
    : el("a", { class: "btn btn-primary support-link", href: url, target: "_blank", rel: "noopener" },
      el("span", { "data-t": "support_button" }, t("support_button")), ` · ${shown}`));
}
let settingsKey = "";
function renderSettings(snap) {
  $("#lang-select").value = lang;
  $$("#unit-seg button").forEach((b) => b.classList.toggle("on", b.dataset.unit === unit));
  $("#version").textContent = snap.version;
  renderSupport(snap.donate_url);
  const key = `${lang}:${unit}:${snap.kettles.map((k) => `${k.pid.kp},${k.pid.ki},${k.pid.kd}`).join()}:${!!snap.sim}`;
  if (key !== settingsKey) {
    settingsKey = key;
    const k = snap.kettles[0];
    const kv = $("#machine-info");
    kv.replaceChildren(el("dl", { class: "kv" },
      el("dt", {}, t("machine")), el("dd", {}, `${snap.name}${snap.simulate ? ` · ${t("simulator")}` : ""}`),
      ...snap.kettles.flatMap((kt) => [el("dt", {}, kt.name), el("dd", {}, `${num(kt.total_watts, 0)} W · ${kt.heaters.length}× ${t("heater")} · ${kt.pumps.length}× ${t("pumps").toLowerCase()}`)]),
      el("dt", {}, t("sensors")), el("dd", {}, snap.sensors.map((s) => `${s.name} (${s.driver})`).join(", ")),
      el("dt", {}, t("outputs")), el("dd", {}, [...k.heaters.map((h) => h.name), ...snap.switches.map((s) => s.name), ...(snap.contactor ? [snap.contactor.name] : [])].join(", "))));
    const form = $("#pid-form");
    form.replaceChildren(...snap.kettles.map((kt) => {
      const g = { ...kt.pid };
      return el("div", { class: "ctrl" },
        snap.kettles.length > 1 ? el("strong", {}, kt.name) : null,
        el("div", { class: "form-row" }, ...["kp", "ki", "kd"].map((n) => field(n[0].toUpperCase() + n.slice(1), bind(g, n, { inputmode: "decimal" }, numCast)))),
        el("button", { class: "btn btn-secondary", onclick: async () => { await api("settings", { pid: { [kt.id]: g } }); toast(t("saved")); } }, t("save")),
        autotuneForm(kt));
    }));
    $("#sim-card").hidden = !snap.sim;
    if (snap.sim) {
      const sk = snap.kettles[0];
      const w = { water_c: 20 };
      $("#sim-controls").replaceChildren(el("div", { class: "ctrl" },
        el("div", { class: "tiles" },
          el("button", { class: "tile", id: "sim-disc", onclick: () => api(`sim/${sk.id}`, { disconnected: !S.sim[sk.id].disconnected }) }, el("span", { class: "t-name" }, t("sim_disconnect")), el("span", { class: "t-state" })),
          el("button", { class: "tile", id: "sim-dry", onclick: () => api(`sim/${sk.id}`, { dry: !S.sim[sk.id].dry }) }, el("span", { class: "t-name" }, t("sim_dry")), el("span", { class: "t-state" }))),
        el("div", { class: "row gap" }, field(`${t("sim_water")} ${uSym()}`, bindTemp(w, "water_c")),
          el("button", { class: "btn btn-secondary", style: "align-self:flex-end", onclick: () => api(`sim/${sk.id}`, { water_c: w.water_c }) }, t("confirm")))));
    }
  }
  for (const kt of snap.kettles) renderAutotune(kt);
  if (snap.sim) {
    const s = snap.sim[snap.kettles[0].id];
    for (const [id, on] of [["#sim-disc", s.disconnected], ["#sim-dry", s.dry]]) {
      const b = $(id);
      if (!b) continue;
      b.classList.toggle("on", on);
      $(".t-state", b).textContent = on ? t("on") : t("off");
    }
  }
}
function autotuneForm(kt) {
  const w = { target: kt.autotune?.target ?? 65 };
  return el("div", { class: "ctrl autotune", "data-kettle": kt.id },
    el("div", { class: "eyebrow" }, t("at_title")),
    el("p", { class: "muted small" }, t("at_help")),
    el("div", { class: "row gap at-idle" }, field(t("at_target", { u: uSym() }), bindTemp(w, "target")),
      el("button", { class: "btn btn-secondary", style: "align-self:flex-end", onclick: () => api(`autotune/${kt.id}`, { target: w.target }) }, t("at_start"))),
    el("div", { class: "ctrl at-run" },
      el("p", { class: "at-status" }),
      el("button", { class: "btn btn-secondary", onclick: () => api(`autotune/${kt.id}/cancel`, {}) }, t("at_cancel"))),
    el("p", { class: "muted small at-last" }));
}
function renderAutotune(kt) {
  const box = $(`.autotune[data-kettle="${CSS.escape(kt.id)}"]`);
  if (!box) return;
  const at = kt.autotune, running = kt.mode === "autotune" && at;
  $(".at-idle", box).hidden = !!running;
  $(".at-run", box).hidden = !running;
  if (running) {
    $(".at-status", box).textContent = at.state === "heating" ? t("at_heating", { t: deg(at.target) })
      : t("at_tuning", { t: deg(at.target), n: at.cycles + 1, min: at.min_cycles, time: duration(at.elapsed_s), low: num(at.out_low, 0), high: num(at.out_high, 0) });
  }
  const r = at && at.result;
  $(".at-last", box).textContent = r ? t("at_last", { kp: num(r.kp, 1), ki: num(r.ki, 3), kd: num(r.kd, 1), ku: num(r.ku, 0), tu: duration(r.tu_s) }) : "";
}
$("#lang-select").append(...LANGUAGES.map((l) => el("option", { value: l.code }, l.name)));
$("#lang-select").value = lang;
function setLang(code) {
  lang = code;
  localStorage.setItem("burpi.lang", lang);
  applyStrings();
  timelineKey = "";
  $("#lang-select").value = lang;
  renderUpdate();
  renderPro();
  renderBfSettings();
  renderBrewers();
  if (S) renderNetwork(S.network);
  renderWelcome();
  return api("settings", { language: lang });
}
$("#lang-select").addEventListener("change", (e) => setLang(e.target.value));

$$("#unit-seg button").forEach((b) => b.addEventListener("click", () => {
  unit = b.dataset.unit;
  localStorage.setItem("burpi.unit", unit);
  settingsKey = "";
  timelineKey = "";
  renderBrewers();
  api("settings", { temp_unit: unit });
}));

// ---------------------------------------------------------------- top bar temperature & network
function renderTopTemp(k) {
  const box = $("#top-temp");
  box.hidden = false;
  const hasSet = k.mode === "auto" && k.target != null;
  const reached = hasSet && k.temp != null && Math.abs(k.temp - k.target) <= (k.target_tolerance_c ?? 0.5);
  $(".tt-cur", box).textContent = num(toU(k.temp), 1);
  $(".tt-set-wrap", box).hidden = !hasSet;
  if (hasSet) {
    const set = toU(k.target);
    $(".tt-set", box).textContent = num(set, Math.abs(set - Math.round(set)) < 0.05 ? 0 : 1);
  }
  $(".tt-unit", box).textContent = uSym();
  box.classList.toggle("reached", reached);
  box.classList.toggle("idle", !hasSet);
  box.title = hasSet ? `${t("temp")} / ${t("target")}` : t("temp");
}

// Icons: wifi arcs light up by signal strength; a struck-through wifi means no network at all.
function netIcon(kind, signal) {
  if (kind === "ethernet") return `<svg viewBox="0 0 24 24"><rect x="3" y="8" width="18" height="11" rx="2"/><path d="M9 8V5h6v3M7.5 19v-4M10.5 19v-4M13.5 19v-4M16.5 19v-4"/></svg>`;
  const bars = kind === "wifi" ? (signal == null || signal >= 67 ? 3 : signal >= 34 ? 2 : 1) : 0;
  const cls = (n) => (bars >= n ? "" : ` class="dim"`);
  return `<svg viewBox="0 0 24 24"><path${cls(3)} d="M2.5 9a14 14 0 0 1 19 0"/><path${cls(2)} d="M5.5 12.5a9.5 9.5 0 0 1 13 0"/><path${cls(1)} d="M8.7 15.9a4.8 4.8 0 0 1 6.6 0"/><circle cx="12" cy="19.3" r="1.2" fill="currentColor" stroke="none"${kind ? "" : ` class="dim"`}/>${kind ? "" : `<path d="M4 4l16 16"/>`}</svg>`;
}
const netKind = (n) => n.primary || (n.ethernet.connected ? "ethernet" : n.wifi.connected ? "wifi" : null);

let netTopKey = "", netKey = "";
function renderNetwork(n) {
  if (!n) return;
  const b = $("#net");
  b.hidden = !n.available;
  const kind = netKind(n);
  const topKey = `${lang}:${kind}:${n.wifi.signal}:${n.wifi.ssid}`;
  if (n.available && topKey !== netTopKey) {
    netTopKey = topKey;
    b.className = `net ${kind || "none"}`;
    b.innerHTML = netIcon(kind, n.wifi.signal);
    b.title = kind === "wifi" ? `${t("net_wifi")} · ${n.wifi.ssid || ""}` : kind === "ethernet" ? t("net_ethernet") : t("net_none");
  }
  const key = `${lang}:${JSON.stringify(n)}`;
  if (key === netKey) return;
  renderNetPop();
  netKey = key;
  const body = $("#net-body");
  if (!n.available) { body.replaceChildren(el("p", { class: "muted small" }, t("net_unavailable"))); return; }
  const both = n.ethernet.connected && n.wifi.connected;
  const line = (kind, s, name, detail) => {
    const sub = !s.present ? t("net_no_adapter") : s.connecting ? t("net_connecting") : !s.connected ? t("net_not_connected")
      : [detail, s.ip, s.ipv4 ? t(s.ipv4.method === "manual" ? "net_static" : "net_dhcp") : null,
        both && n.primary === kind ? t("net_in_use") : null].filter(Boolean).join(" · ");
    const icon = el("span");
    icon.innerHTML = netIcon(s.connected ? kind : kind === "wifi" ? null : "ethernet", s.signal);
    // WiFi needs a network to attach the address to; Ethernet can be set up before the cable is in.
    const canIp = s.present && (kind === "ethernet" || s.connected);
    return el("div", { class: `net-line ${s.connected ? "on" : ""}` }, icon.firstChild,
      el("div", { class: "nl-text" }, el("strong", {}, name), el("span", { class: "nl-sub" }, sub)),
      canIp ? el("button", { class: "btn btn-ghost btn-sm", onclick: () => openIp(kind) }, t("net_ip_settings")) : null);
  };
  const prio = el("div", { class: "segmented" }, ...["ethernet", "wifi"].map((p) =>
    el("button", { class: n.priority === p ? "on" : "", onclick: () => setNetPriority(p) }, t(`net_prio_${p}`))));
  body.replaceChildren(
    line("ethernet", n.ethernet, t("net_ethernet"), t("net_connected")),
    line("wifi", n.wifi, t("net_wifi"), n.wifi.ssid ? `${n.wifi.ssid}${n.wifi.signal != null ? ` (${n.wifi.signal} %)` : ""}` : t("net_connected")),
    el("div", { class: "row gap" },
      el("button", { class: "btn btn-primary", disabled: !n.wifi.present, onclick: openWifi }, t("net_setup_wifi")),
      n.wifi.connected ? el("button", { class: "btn btn-ghost", onclick: disconnectWifi }, t("net_disconnect_wifi")) : null),
    el("div", { class: "eyebrow" }, t("net_priority")), prio,
    el("p", { class: "muted small" }, t("net_priority_help")),
    n.error ? el("p", { class: "small bf-short" }, n.error) : null,
    n.simulated ? el("p", { class: "muted small" }, t("net_simulated")) : null);
}
function setNetwork(n) {
  if (S) S.network = n;
  renderNetwork(n);
}
async function setNetPriority(p) {
  if (S && S.network.priority === p) return;
  setNetwork(await api("network/priority", { priority: p }));
  toast(t("saved"));
}
async function disconnectWifi() {
  if (!(await confirmDialog(t("net_disconnect_title"), t("net_disconnect_text"), t("net_disconnect_wifi")))) return;
  setNetwork(await api("network/disconnect", {}));
}
// Tapping the icon in the top bar opens a small panel with the connection details.
function renderNetPop() {
  const pop = $("#net-pop");
  if (pop.hidden || !S) return;
  const n = S.network;
  const parts = [el("div", { class: "eyebrow" }, t("network"))];
  if (!n.available) parts.push(el("p", { class: "muted small" }, t("net_unavailable")));
  else {
    for (const kind of ["ethernet", "wifi"]) {
      const s = n[kind];
      if (!s.present) continue;
      const icon = el("span");
      icon.innerHTML = netIcon(s.connected ? kind : kind === "wifi" ? null : "ethernet", s.signal);
      const state = s.connecting ? t("net_connecting") : s.connected
        ? (n.ethernet.connected && n.wifi.connected && n.primary === kind ? `${t("net_connected")} · ${t("net_in_use")}` : t("net_connected"))
        : t("net_not_connected");
      parts.push(el("div", { class: `net-line ${s.connected ? "on" : ""}` }, icon.firstChild,
        el("div", { class: "nl-text" }, el("strong", {}, t(kind === "wifi" ? "net_wifi" : "net_ethernet")), el("span", { class: "nl-sub" }, state))));
      if (s.connected) {
        const rows = [];
        if (kind === "wifi" && s.ssid) rows.push(["SSID", s.ssid]);
        if (kind === "wifi" && s.signal != null) rows.push([t("net_signal"), `${s.signal} %`]);
        if (s.ip) rows.push([t("net_ip_address"), s.prefix ? `${s.ip}/${s.prefix}` : s.ip]);
        if (s.ipv4) rows.push([t("net_ip_settings"), t(s.ipv4.method === "manual" ? "net_static" : "net_dhcp")]);
        if (s.gateway) rows.push([t("net_gateway"), s.gateway]);
        if (s.dns && s.dns.length) rows.push([t("net_dns"), s.dns.join(", ")]);
        parts.push(el("dl", { class: "kv" }, ...rows.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])));
      }
    }
    if (n.simulated) parts.push(el("p", { class: "muted small" }, t("net_simulated")));
  }
  parts.push(el("div", { class: "row gap" },
    // Connected: the details above say it all. No WiFi yet: offer to set it up right here.
    n.available && n.wifi.present && !n.wifi.connected ? el("button", { class: "btn btn-primary btn-sm", onclick: () => { closeNetPop(); openWifi(); } }, t("net_connect_network")) : null,
    el("button", { class: "btn btn-ghost btn-sm", onclick: () => { closeNetPop(); go("settings"); } }, t("net_settings_btn"))));
  pop.replaceChildren(el("div", { class: "net-pop-card" }, ...parts));
}
function closeNetPop() { $("#net-pop").hidden = true; }
$("#net").addEventListener("click", () => {
  const pop = $("#net-pop");
  pop.hidden = !pop.hidden;
  renderNetPop();
});
$("#net-pop").addEventListener("click", (e) => { if (e.target.id === "net-pop") closeNetPop(); });

// ---------------------------------------------------------------- WiFi setup
let wifiNets = [], wifiBusy = "", wifiSel = null, wifiShowPw = false, osk = true, oskShift = false, oskSym = false, oskTarget = null;
const OSK_LETTERS = ["1234567890", "qwertyuiopå", "asdfghjkløæ", "zxcvbnm-_."];
const OSK_SYMBOLS = ["1234567890", "!@#$%^&*()", "-_=+[]{};:", "'\"\\|,.<>/?~`"];

async function openWifi() {
  wifiSel = null; wifiShowPw = false;
  $("#wifi").hidden = false;
  await scanWifi();
}
async function scanWifi() {
  wifiBusy = "scan"; renderWifi();
  try { wifiNets = await api("network/scan"); } catch { wifiNets = []; }
  wifiBusy = ""; renderWifi();
}
function pickWifi(net) {
  wifiSel = net ? { ssid: net.ssid, secure: net.secure, hidden: false, password: "" } : { ssid: "", secure: true, hidden: true, password: "" };
  oskTarget = null;
  renderWifi();
}
async function wifiConnect() {
  if (!wifiSel || !wifiSel.ssid) return;
  wifiBusy = "connect"; renderWifi();
  try {
    setNetwork(await api("network/connect", { ssid: wifiSel.ssid, password: wifiSel.password, hidden: wifiSel.hidden }));
    toast(t("net_connected_to", { ssid: wifiSel.ssid }));
    $("#wifi").hidden = true;
  } catch { /* the error is shown as a toast */ }
  wifiBusy = "";
  if (!$("#wifi").hidden) renderWifi();
}
function oskPress(key) {
  const i = oskTarget;
  if (!i) return;
  if (key === "⌫") i.value = i.value.slice(0, -1);
  else i.value += key;
  i.dispatchEvent(new Event("input"));
  if (oskShift && key.length === 1) { oskShift = false; renderOsk(); }
}
const keepFocus = (e) => e.preventDefault();  // keep the caret in the field while tapping keys
const OSK_IP = ["123", "456", "789", ".0,"];
function renderOsk(sel = "#osk", layout = "text") {
  const host = $(sel);
  if (!host) return;
  if (layout === "ip") {
    host.replaceChildren(...OSK_IP.map((r) => el("div", { class: "osk-row" },
      ...[...r].map((c) => el("button", { onmousedown: keepFocus, onclick: () => oskPress(c) }, c)))),
    el("div", { class: "osk-row" }, el("button", { class: "wide", onmousedown: keepFocus, onclick: () => oskPress("⌫") }, "⌫")));
    return;
  }
  const rows = (oskSym ? OSK_SYMBOLS : OSK_LETTERS).map((r) =>
    el("div", { class: "osk-row" }, ...[...r].map((c) => {
      const ch = oskShift ? c.toUpperCase() : c;
      return el("button", { onmousedown: keepFocus, onclick: () => oskPress(ch) }, ch);
    })));
  rows.push(el("div", { class: "osk-row" },
    el("button", { onmousedown: keepFocus, class: `wide ${oskShift ? "on" : ""}`, onclick: () => { oskShift = !oskShift; renderOsk(); } }, "⇧"),
    el("button", { onmousedown: keepFocus, class: "wide", onclick: () => { oskSym = !oskSym; oskShift = false; renderOsk(); } }, oskSym ? "abc" : "?123"),
    el("button", { onmousedown: keepFocus, class: "wide", style: "max-width:260px;flex:4", onclick: () => oskPress(" ") }, "␣"),
    el("button", { onmousedown: keepFocus, class: "wide", onclick: () => oskPress("⌫") }, "⌫")));
  host.replaceChildren(...rows);
}
function renderWifi() {
  const box = $("#wifi");
  const head = el("div", { class: "editor-head" },
    el("button", { class: "btn btn-ghost", onclick: () => { if (wifiSel) { wifiSel = null; renderWifi(); } else box.hidden = true; } }, wifiSel ? "‹" : t("close")),
    el("h2", {}, wifiSel && !wifiSel.hidden ? wifiSel.ssid : t("net_setup_wifi")),
    wifiSel ? null : el("button", { class: "btn btn-ghost", disabled: !!wifiBusy, onclick: scanWifi }, t("net_scan")));
  let content;
  if (!wifiSel) {
    const rows = wifiNets.map((n) => {
      const icon = el("span");
      icon.innerHTML = netIcon("wifi", n.signal);
      return el("button", { class: `wifi-row ${n.active ? "on" : ""}`, onclick: () => pickWifi(n) }, icon.firstChild,
        el("span", { class: "w-name" }, n.ssid),
        el("span", { class: "w-meta" }, [n.active ? t("net_connected") : null, n.secure ? "🔒" : t("net_open")].filter(Boolean).join(" · ")));
    });
    content = [
      S && S.network.simulated ? el("p", { class: "notice" }, t("net_simulated")) : null,
      wifiBusy === "scan" ? el("p", { class: "muted" }, t("net_scanning")) : !rows.length ? el("p", { class: "muted" }, t("net_no_networks")) : null,
      el("div", { class: "wifi-list" }, ...rows,
        el("button", { class: "wifi-row", onclick: () => pickWifi(null) }, el("span", { class: "w-name" }, `${t("net_hidden")} …`)))];
  } else {
    const input = (key, type) => {
      const i = el("input", { value: wifiSel[key], type, autocomplete: "off", autocapitalize: "off", spellcheck: "false", inputmode: osk ? "none" : "text" });
      i.addEventListener("input", () => { wifiSel[key] = i.value; });
      i.addEventListener("focus", () => { oskTarget = i; });
      if (!oskTarget) oskTarget = i;
      return i;
    };
    const connectBtn = el("button", { class: "btn btn-primary", disabled: !!wifiBusy, onclick: wifiConnect }, wifiBusy === "connect" ? t("net_connecting") : t("net_connect"));
    const rows = [];
    if (wifiSel.hidden) rows.push(field(t("net_ssid"), input("ssid", "text")));
    if (wifiSel.secure) rows.push(field(t("net_password"), input("password", wifiShowPw ? "text" : "password")));
    const last = rows.pop();
    const checks = el("div", { class: "row gap" });
    if (wifiSel.secure) {
      const show = el("input", { type: "checkbox", checked: wifiShowPw });
      show.addEventListener("change", () => { wifiShowPw = show.checked; oskTarget = null; renderWifi(); });
      checks.append(el("label", { class: "check" }, show, t("show_password")));
    }
    if (last) {
      const kb = el("input", { type: "checkbox", checked: osk });
      kb.addEventListener("change", () => { osk = kb.checked; localStorage.setItem("burpi.osk", osk ? "1" : "0"); oskTarget = null; renderWifi(); });
      checks.append(el("label", { class: "check" }, kb, t("net_keyboard")));
    }
    content = [el("div", { class: "card wifi-form" }, ...rows,
      el("div", { class: "wifi-go" }, last, connectBtn),
      checks.children.length ? checks : null,
      osk && last ? el("div", { id: "osk", class: "osk" }) : null,
      el("p", { class: "muted small" }, t("net_switch_note")))];
  }
  box.replaceChildren(head, el("div", { class: "editor-body" }, ...content));
  renderOsk();
  if (oskTarget && wifiSel) oskTarget.focus({ preventScroll: true });
}
osk = localStorage.getItem("burpi.osk") !== "0";


// ---------------------------------------------------------------- IP address (DHCP or static)
let ipDraft = null, ipBusy = false;
function openIp(kind) {
  const s = S.network[kind];
  const cfg = s.ipv4 || { method: "auto" };
  const [addr, prefix] = (cfg.address || "").split("/");
  // Static fields start from the saved static setup, or else from what DHCP handed out now.
  ipDraft = { link: kind, method: cfg.method, oldIp: s.ip,
    address: addr || s.ip || "", prefix: prefix || String(s.prefix || 24),
    gateway: cfg.method === "manual" ? cfg.gateway || "" : s.gateway || "",
    dns: (cfg.method === "manual" ? cfg.dns : s.dns || []).join(", ") };
  oskTarget = null;
  $("#ipcfg").hidden = false;
  renderIp();
}
function renderIp() {
  const box = $("#ipcfg");
  const d = ipDraft;
  const seg = el("div", { class: "segmented" }, ...["auto", "manual"].map((m) =>
    el("button", { class: d.method === m ? "on" : "", onclick: () => { d.method = m; oskTarget = null; renderIp(); } }, t(m === "auto" ? "net_dhcp" : "net_static"))));
  const input = (key, label, cls = "") => {
    const i = el("input", { value: d[key], inputmode: osk ? "none" : "decimal", autocomplete: "off", spellcheck: "false" });
    i.addEventListener("input", () => { d[key] = i.value; });
    i.addEventListener("focus", () => { oskTarget = i; });
    if (!oskTarget) oskTarget = i;
    return field(label, i, cls);
  };
  const parts = [seg];
  if (d.method === "manual") {
    parts.push(el("div", { class: "ip-grid" },
      input("address", t("net_ip_address")), input("prefix", t("net_ip_subnet")),
      input("gateway", t("net_ip_gateway")), input("dns", t("net_ip_dns"))));
    const kb = el("input", { type: "checkbox", checked: osk });
    kb.addEventListener("change", () => { osk = kb.checked; localStorage.setItem("burpi.osk", osk ? "1" : "0"); oskTarget = null; renderIp(); });
    parts.push(el("label", { class: "check" }, kb, t("net_keyboard")));
    if (osk) parts.push(el("div", { id: "osk-ip", class: "osk osk-ip" }));
  } else parts.push(el("p", { class: "muted small" }, t("net_dhcp_help")));
  parts.push(el("p", { class: "muted small" }, t("net_ip_note")));
  box.replaceChildren(
    el("div", { class: "editor-head" },
      el("button", { class: "btn btn-ghost", onclick: () => { box.hidden = true; } }, t("cancel")),
      el("h2", {}, `${t("net_ip_settings")} · ${t(d.link === "wifi" ? "net_wifi" : "net_ethernet")}`),
      el("button", { class: "btn btn-primary", disabled: ipBusy, onclick: saveIp }, ipBusy ? t("net_connecting") : t("save"))),
    el("div", { class: "editor-body" }, el("div", { class: "card" }, ...parts)));
  renderOsk("#osk-ip", "ip");
  if (oskTarget) oskTarget.focus({ preventScroll: true });
}
async function saveIp() {
  const d = ipDraft;
  const text = d.method === "manual" ? t("net_ip_confirm_static", { ip: d.address.split("/")[0] }) : t("net_ip_confirm_dhcp");
  if (!(await confirmDialog(t("net_ip_confirm_title"), text, t("save")))) return;
  ipBusy = true; renderIp();
  try {
    setNetwork(await api("network/ip", { link: d.link, method: d.method, address: d.address, prefix: d.prefix, gateway: d.gateway, dns: d.dns }));
    $("#ipcfg").hidden = true;
    toast(t("saved"));
    // This page was opened at the old address: follow BurPi to the new one.
    const newIp = S.network[d.link].ip;
    if (d.oldIp && location.hostname === d.oldIp && newIp && newIp !== d.oldIp) {
      setTimeout(() => { location.href = `${location.protocol}//${newIp}${location.port ? `:${location.port}` : ""}/`; }, 1500);
    }
  } catch { /* the error is shown as a toast */ }
  ipBusy = false;
  if (!$("#ipcfg").hidden) renderIp();
}

// ---------------------------------------------------------------- software updates
let upd = null, updBusy = false;
const UPD_FINAL = ["done", "failed", "rolled_back"];
async function loadUpdate(refresh = false) {
  updBusy = true; renderUpdate();
  try { upd = await api(refresh ? "update?refresh=1" : "update"); } catch { upd = null; }
  updBusy = false; renderUpdate();
}
function renderUpdate() {
  const ch = upd ? upd.channel : null;
  $$("#channel-seg button").forEach((b) => b.classList.toggle("on", b.dataset.channel === ch));
  const body = $("#update-body");
  if (!upd) { body.replaceChildren(el("p", { class: "muted small" }, updBusy ? t("update_checking") : t("update_error"))); return; }
  const parts = [el("dl", { class: "kv" }, el("dt", {}, t("version")), el("dd", {}, upd.current),
    ...(upd.latest ? [el("dt", {}, t("update_newest", { channel: t(`channel_${upd.channel}`) })), el("dd", {}, upd.latest.tag_name)] : []))];
  const st = upd.status;
  if (upd.pending || (st && !UPD_FINAL.includes(st.state) && Date.now() / 1000 - st.time < 900)) {
    parts.push(el("p", { class: "notice" }, t("update_running", { tag: st ? st.tag : "" }), st && st.message ? ` ${st.message}` : ""));
  } else if (st && Date.now() / 1000 - st.time < 3600) {
    parts.push(el("p", { class: st.state === "done" ? "small" : "notice" }, t(`update_${st.state}`, { tag: st.tag }), st.state === "done" ? "" : ` ${st.message}`));
  }
  if (upd.error) parts.push(el("p", { class: "muted small" }, t("update_error")));
  else if (!upd.latest) parts.push(el("p", { class: "muted small" }, t("update_none")));
  else if (upd.available) {
    if (upd.latest.body) parts.push(el("pre", { class: "release-notes" }, upd.latest.body));
    if (!upd.can_install) parts.push(el("p", { class: "muted small" }, t(upd.container ? "update_docker" : "update_not_installed")));
    parts.push(el("button", { class: "btn btn-primary", disabled: !upd.can_install || upd.pending,
      onclick: () => installUpdate(upd.latest.tag_name) }, t("update_install", { tag: upd.latest.tag_name })));
  } else parts.push(el("p", { class: "muted small" }, t("update_latest")));
  parts.push(el("button", { class: "btn btn-ghost", disabled: updBusy, onclick: () => loadUpdate(true) }, updBusy ? t("update_checking") : t("update_check")));
  body.replaceChildren(el("div", { class: "ctrl" }, ...parts));
}
async function installUpdate(tag) {
  if (!(await confirmDialog(t("update_confirm_title", { tag }), t("update_confirm_text"), t("update_install", { tag })))) return;
  await api("update/install", { tag });
  toast(t("update_running", { tag }));
  watchUpdate(tag);
}
function watchUpdate(tag) {
  const until = Date.now() + 5 * 60 * 1000;
  const poll = async () => {
    try {
      upd = await fetch("/api/update").then((r) => r.json());
      renderUpdate();
      const st = upd.status;
      if (st && st.tag === tag && UPD_FINAL.includes(st.state) && !upd.pending) {
        toast(t(`update_${st.state}`, { tag }), st.state !== "done");
        if (st.state === "done") setTimeout(() => location.reload(), 1500);
        return;
      }
    } catch { /* BurPi is restarting */ }
    if (Date.now() < until) setTimeout(poll, 3000);
  };
  setTimeout(poll, 2000);
}
$$("#channel-seg button").forEach((b) => b.addEventListener("click", async () => {
  upd = await api("update/channel", { channel: b.dataset.channel });
  renderUpdate();
}));

// ---------------------------------------------------------------- welcome & what's new
// First run (or a reinstall): choose a language, then set up WiFi. After an upgrade the page
// reloads and shows the release notes instead. Never shown over a running brew or a fault.
let wel = null, welKey = "";
function syncWelcome(snap) {
  const busy = (snap.session && snap.session.active) || snap.faults.length || snap.kettles.some((k) => k.output > 0 || k.mode === "autotune");
  const want = busy ? null : snap.welcome;
  if (!want) {
    if (wel && !snap.welcome) { wel = null; $("#welcome").hidden = true; }
    else if (wel && busy) $("#welcome").hidden = true;
    return;
  }
  if (!wel || wel.kind !== want) {
    wel = { kind: want, step: 0, notes: null };
    welKey = "";
    if (want === "whats_new") loadWhatsNew();
  }
  $("#welcome").hidden = false;
  renderWelcome();
}
async function loadWhatsNew() {
  try { wel.notes = await api("whats_new"); } catch { wel.notes = { releases: [], error: "offline" }; }
  welKey = "";
  renderWelcome();
}
async function finishWelcome() {
  wel = null;
  $("#welcome").hidden = true;
  try { render(await api("welcome/done", {})); } catch { /* the next update from BurPi brings it back */ }
}
// GitHub's generated release notes, as plain elements: headings, lists and text. Links and the
// "Full Changelog" compare link point to pages a kiosk can't open, so they become plain text.
function releaseNotes(body) {
  const out = [];
  let list = null;
  const clean = (s) => s
    .replace(/ by @[\w-]+(?= in https?:)/g, "")
    .replace(/ in https?:\/\/\S+\/pull\/(\d+)/g, " (#$1)")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/\*\*|__|`/g, "")
    .trim();
  for (const raw of (body || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (/^\**full changelog\**/i.test(line)) continue;
    const item = line.match(/^[-*+]\s+(.*)$/);
    if (item) {
      if (!list) { list = el("ul"); out.push(list); }
      list.append(el("li", {}, clean(item[1])));
      continue;
    }
    list = null;
    if (!line) continue;
    const head = line.match(/^#{1,6}\s+(.*)$/);
    out.push(head ? el("h4", {}, clean(head[1])) : el("p", {}, clean(line)));
  }
  return out;
}
function renderWelcome() {
  const box = $("#welcome");
  if (!wel || box.hidden) return;
  const n = S ? S.network : null;
  const key = `${lang}:${wel.kind}:${wel.step}:${wel.notes ? 1 : 0}:${wel.step === 1 && n ? JSON.stringify([n.available, n.wifi.present, n.ethernet.connected, n.wifi.connected, n.wifi.ssid]) : ""}`;
  if (key === welKey) return;
  welKey = key;
  if (wel.kind === "whats_new") {
    const notes = wel.notes;
    let content;
    if (!notes) content = [el("p", { class: "muted" }, t("whats_new_loading"))];
    else if (!notes.releases.length) content = [el("p", { class: "muted" }, notes.error ? t("whats_new_offline") : t("whats_new_empty"))];
    else content = notes.releases.map((r) => el("section", { class: "wn-release" },
      el("h3", {}, r.tag_name, r.published_at ? el("span", { class: "muted small" }, ` · ${new Date(r.published_at).toLocaleDateString(locale())}`) : null),
      ...releaseNotes(r.body)));
    box.replaceChildren(el("div", { class: "welcome-card wn" },
      el("div", { class: "eyebrow" }, "BurPi"),
      el("h2", {}, t("whats_new_title", { version: S ? S.version : "" })),
      el("div", { class: "wn-notes" }, ...content),
      el("div", { class: "welcome-actions" }, el("button", { class: "btn btn-primary btn-xl", onclick: finishWelcome }, t("whats_new_ok")))));
    return;
  }
  const steps = el("div", { class: "eyebrow" }, t("welcome_step", { n: wel.step + 1, total: 2 }));
  if (wel.step === 0) {
    box.replaceChildren(el("div", { class: "welcome-card" }, steps,
      el("h2", {}, t("welcome_title")),
      el("p", { class: "muted" }, t("welcome_lang")),
      el("div", { class: "lang-grid" }, ...LANGUAGES.map((l) =>
        el("button", { class: `lang-btn ${l.code === lang ? "on" : ""}`, lang: l.code, onclick: () => setLang(l.code) }, l.name))),
      el("div", { class: "welcome-actions" },
        el("button", { class: "btn btn-primary btn-xl", onclick: () => { wel.step = 1; renderWelcome(); } }, t("welcome_next")))));
    return;
  }
  let status;
  if (!n || !n.available) status = el("p", { class: "muted" }, t("net_unavailable"));
  else if (n.wifi.connected) status = el("p", { class: "notice ok" }, t("net_connected_to", { ssid: n.wifi.ssid || t("net_wifi") }));
  else if (n.ethernet.connected) status = el("p", { class: "notice ok" }, `${t("net_ethernet")} · ${t("net_connected")}`);
  else status = null;
  const online = n && (n.wifi.connected || n.ethernet.connected);
  box.replaceChildren(el("div", { class: "welcome-card" }, steps,
    el("h2", {}, t("welcome_net_title")),
    el("p", { class: "muted" }, t("welcome_net_text")),
    status,
    n && n.available && n.wifi.present ? el("button", { class: `btn ${online ? "btn-secondary" : "btn-primary"} btn-xl`, onclick: openWifi }, t("net_setup_wifi")) : null,
    el("div", { class: "welcome-actions" },
      el("button", { class: "btn btn-ghost", onclick: () => { wel.step = 0; renderWelcome(); } }, t("welcome_back")),
      el("button", { class: `btn ${online ? "btn-primary" : "btn-ghost"} btn-xl`, onclick: finishWelcome }, online ? t("welcome_finish") : t("welcome_skip")))));
}

// ---------------------------------------------------------------- navigation & global
function go(v) {
  view = v;
  $$(".view").forEach((s) => { s.hidden = s.id !== `view-${v}`; });
  $$(".tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
  if (v === "recipes") loadRecipes();
  if (v === "logs") loadLogs();
  if (v === "settings" && !upd && !updBusy) loadUpdate();
  if (v === "settings") { loadPro(); loadBf(); loadBrewers(); }
  if (S) drawChart(S.speed);
}
$$(".tabbar button").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
$$("[data-goto]").forEach((b) => b.addEventListener("click", () => go(b.dataset.goto)));
$("#estop").addEventListener("click", async () => {
  if (await confirmDialog(t("stop_all_title"), t("stop_all_text"), t("stop_all"))) api("stop", {});
});
$("#fault-ack").addEventListener("click", async () => {
  const r = await api("faults/ack", {});
  if (r.still_active?.length) toast(t("fault_still_active"), true);
});
setInterval(() => {
  $("#clock").textContent = new Date().toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}, 1000);
window.addEventListener("resize", () => S && drawChart(S.speed));

function connect() {
  const es = new EventSource("/api/stream");
  const conn = $("#conn");
  es.onmessage = (m) => {
    conn.classList.remove("down");
    conn.title = t("connected");
    try { render(JSON.parse(m.data)); } catch (err) { console.error(err); }
  };
  es.onerror = () => { conn.classList.add("down"); conn.title = t("disconnected"); };
}

async function init() {
  applyStrings();
  gaugeBrew = makeGauge($("#brew-gauge"));
  gaugeManual = makeGauge($("#manual-gauge"));
  go("brew");
  const snap = await api("state");
  const k = kettleOf(snap);
  const h = await fetch(`/api/history/${k.id}`).then((r) => r.json());
  history.splice(0, history.length, ...h.points);
  render(snap);
  loadRecipes();
  connect();
}
init();
