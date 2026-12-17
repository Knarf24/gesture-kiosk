// Page code: camera, hand model, drawing. The kiosk's decisions are made in Python (kiosk.py).
import { demoHands, captionAt, DEMO_LENGTH } from "./demo.js";

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);

let py = null, K = null;           // Pyodide and the Python Kiosk object
let landmarker = null;            // MediaPipe HandLandmarker (loaded when the camera starts)
let mode = "demo";
let stream = null;
let demoStart = performance.now();
let lastVideoTime = -1;
let lastState = null;
let lastEventAt = 0;

const view = $("view"), vctx = view.getContext("2d");
const pip = $("pipCanvas"), pctx = pip.getContext("2d");
const video = $("video");

// ---------- start-up: Python + kiosk menu ----------
// The page is usable while Python starts in the background; the kiosk screen comes alive once it is ready.
async function startPython() {
  const files = Promise.all([
    fetch("kiosk.py").then((r) => { if (!r.ok) throw new Error("kiosk.py missing"); return r.text(); }),
    fetch("kiosk.json").then((r) => { if (!r.ok) throw new Error("kiosk.json missing"); return r.text(); }),
  ]);
  py = await loadPyodideFast();
  $("loadText").textContent = "Loading NumPy…";
  await py.loadPackage(["numpy"]);
  $("loadText").textContent = "Loading the kiosk…";
  const [code, menu] = await files;
  py.FS.writeFile("/home/pyodide/kiosk.py", code);
  py.globals.set("MENU", menu);
  py.runPython("import json, kiosk\nK = kiosk.Kiosk(json.loads(MENU))");
  K = py.globals.get("K");
  applySettings();
  render(JSON.parse(K.state_json()));
}

function applySettings() {
  if (!K) return;
  const s = { pointing_hand: $("pointHand").value, hold_seconds: parseFloat($("hold").value), mirrored: false };
  K.configure(JSON.stringify(s));
  $("holdVal").textContent = s.hold_seconds.toFixed(1) + " s";
  const other = s.pointing_hand === "Right" ? "Left" : "Right";
  $("hand-" + s.pointing_hand).querySelector(".role").textContent = "choose";
  $("hand-" + other).querySelector(".role").textContent = "brightness";
  try { localStorage.setItem("gk-settings", JSON.stringify(s)); } catch (e) { /* private mode */ }
}

function loadSettings() {
  try {
    const s = JSON.parse(localStorage.getItem("gk-settings") || "null");
    if (s) { $("pointHand").value = s.pointing_hand || "Right"; $("hold").value = s.hold_seconds || 1.0; }
  } catch (e) { /* ignore */ }
}

// ---------- hand model (MediaPipe) ----------
async function loadLandmarker() {
  if (landmarker) return landmarker;
  $("camStatus").textContent = "Loading the hand model (8 MB)…";
  const { FilesetResolver, HandLandmarker } = await import("./vision/vision_bundle.mjs");
  const files = await FilesetResolver.forVisionTasks(new URL("vision/", location.href).href);
  const opts = (delegate) => ({
    baseOptions: { modelAssetPath: new URL("models/hand_landmarker.task", location.href).href, delegate },
    runningMode: "VIDEO", numHands: 2,
    minHandDetectionConfidence: 0.5, minHandPresenceConfidence: 0.5, minTrackingConfidence: 0.5,
  });
  try {
    landmarker = await HandLandmarker.createFromOptions(files, opts(params.has("cpu") ? "CPU" : "GPU"));
  } catch (e) {
    landmarker = await HandLandmarker.createFromOptions(files, opts("CPU"));
  }
  return landmarker;
}

async function startCamera() {
  try {
    await loadLandmarker();
    $("camStatus").textContent = "Asking for the camera…";
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
    video.srcObject = stream;
    await video.play();
    mode = "camera";
    K.reset();
    $("camStatus").textContent = "Camera on. Hold your hand up about an arm's length from the camera.";
    $("caption").textContent = "";
  } catch (e) {
    $("camStatus").textContent = "Could not start the camera: " + (e.message || e) + ". The demo keeps running.";
    setTab("demo");
  }
}

function stopCamera() {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
  video.srcObject = null;
}

function setTab(which) {
  $("tabDemo").classList.toggle("active", which === "demo");
  $("tabCam").classList.toggle("active", which === "camera");
  if (which === "demo") {
    stopCamera();
    mode = "demo";
    demoStart = performance.now();
    if (K) K.reset();
    $("camStatus").textContent = "";
  } else {
    startCamera();
  }
}

// ---------- main loop ----------
function frame() {
  requestAnimationFrame(frame);
  if (!K) return;
  const now = performance.now();
  let hands = [], w = 640, h = 480;

  if (mode === "camera" && video.readyState >= 2) {
    w = video.videoWidth; h = video.videoHeight;
    if (video.currentTime === lastVideoTime) return;
    lastVideoTime = video.currentTime;
    const res = landmarker.detectForVideo(video, now);
    hands = (res.landmarks || []).map((lm, i) => ({
      label: res.handedness[i][0].categoryName,
      score: res.handedness[i][0].score,
      landmarks: lm.map((p) => [p.x, p.y, p.z]),
    }));
  } else if (mode === "demo") {
    let t = (now - demoStart) / 1000;
    if (t > DEMO_LENGTH) { demoStart = now; t = 0; K.reset(); }
    hands = demoHands(t);
    $("caption").textContent = captionAt(t);
  } else {
    return;
  }

  const state = JSON.parse(K.process(JSON.stringify(hands), w, h, now));
  drawView(vctx, view, hands, state, mode === "camera");
  if (document.fullscreenElement) drawView(pctx, pip, hands, state, mode === "camera");
  render(state);
}

// ---------- drawing ----------
const BONES = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17]];
const TIPS = [4, 8, 12, 16, 20];

function drawView(ctx, cv, hands, state, camera) {
  const W = cv.width, H = cv.height;
  ctx.save();
  // Show a mirror image, like a mirror: moving your right hand moves the hand on the right.
  ctx.translate(W, 0); ctx.scale(-1, 1);
  if (camera) {
    ctx.drawImage(video, 0, 0, W, H);
  } else {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, "#0e1a22"); g.addColorStop(1, "#070d12");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    // faint sensor dot grid
    ctx.fillStyle = "rgba(95,227,242,.14)";
    const step = Math.round(W / 40);
    for (let y = step / 2; y < H; y += step) for (let x = step / 2; x < W; x += step) ctx.fillRect(x, y, 1.5, 1.5);
  }
  const bySide = {};
  (state.hands || []).forEach((h) => { bySide[h.side] = h; });
  hands.forEach((hd) => {
    const side = hd.label; // the model gets the un-mirrored camera picture, so this is the real hand
    const info = bySide[side];
    const color = info && info.role === "pointing" ? "#5fe3f2" : "#ffb547";
    const P = hd.landmarks.map(([x, y]) => [x * W, y * H]);
    ctx.lineWidth = Math.max(2, W / 160); ctx.strokeStyle = color; ctx.lineCap = "round";
    BONES.forEach(([a, b]) => { ctx.beginPath(); ctx.moveTo(...P[a]); ctx.lineTo(...P[b]); ctx.stroke(); });
    P.forEach((p, i) => {
      const tip = TIPS.indexOf(i);
      const up = info && tip >= 0 && info.up[tip];
      ctx.beginPath(); ctx.arc(p[0], p[1], tip >= 0 ? W / 70 : W / 130, 0, Math.PI * 2);
      ctx.shadowColor = color; ctx.shadowBlur = up ? W / 40 : 0;
      ctx.fillStyle = up ? "#ffffff" : (tip >= 0 ? "rgba(219,231,238,.55)" : color); ctx.fill();
      ctx.shadowBlur = 0;
    });
    if (info && info.role === "brightness" && state.bright_active) {
      ctx.setLineDash([6, 6]); ctx.strokeStyle = "#ffb547"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(...P[4]); ctx.lineTo(...P[8]); ctx.stroke(); ctx.setLineDash([]);
    }
    if (info) {
      // label, drawn un-mirrored
      const x = W - P[0][0], y = P[0][1] + W / 25;
      ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.font = `700 ${Math.round(W / 26)}px "Chakra Petch", system-ui, sans-serif`; ctx.textAlign = "center";
      ctx.fillStyle = "rgba(5,10,15,.75)";
      const label = `${side}: ${info.role === "pointing" ? info.fingers + " finger" + (info.fingers === 1 ? "" : "s") : "brightness"}`;
      const tw = ctx.measureText(label).width;
      ctx.fillRect(x - tw / 2 - 6, y - W / 26, tw + 12, W / 20);
      ctx.fillStyle = color; ctx.fillText(label, x, y);
      ctx.restore();
    }
  });
  ctx.restore();
}

// ---------- kiosk screen ----------
let lastScreenKey = "";
function render(s) {
  const sc = s.screen;
  const key = sc.crumbs.join("/");
  if (key !== lastScreenKey) {
    lastScreenKey = key;
    $("crumbs").textContent = sc.crumbs.join("  ›  ");
    $("kTitle").textContent = (sc.icon ? sc.icon + " " : "") + sc.title;
    $("kText").textContent = sc.text || "";
    const tiles = $("tiles");
    tiles.innerHTML = "";
    sc.items.forEach((it) => {
      const d = document.createElement("div");
      d.className = "tile"; d.id = "tile-" + it.n;
      d.innerHTML = `<div class="ring"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="16" class="bg"/><circle cx="18" cy="18" r="16" class="fg"/></svg><span class="num"></span></div>
        <div class="t-hand">${handSVG(it.n)}</div><div class="t-icon"></div><div class="t-title"></div><div class="t-hint"></div>`;
      d.querySelector(".num").textContent = it.n;
      d.querySelector(".t-icon").textContent = it.icon;
      d.querySelector(".t-title").textContent = it.title;
      d.querySelector(".t-hint").textContent = it.hint || fingersText(it.n);
      tiles.appendChild(d);
    });
    if (sc.depth > 0) {
      const b = document.createElement("div");
      b.className = "tile back"; b.id = "tile-back";
      b.innerHTML = `<div class="ring"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="16" class="bg"/><circle cx="18" cy="18" r="16" class="fg"/></svg><span class="num">✊</span></div>
        <div class="t-hand">${handSVG(0)}</div><div class="t-icon">↩️</div><div class="t-title">Back</div><div class="t-hint">Make a fist</div>`;
      tiles.appendChild(b);
    }
  }
  // hold progress
  document.querySelectorAll(".tile").forEach((t) => { t.classList.remove("holding"); t.style.setProperty("--p", 0); });
  if (s.gesture && s.progress > 0) {
    const id = s.gesture === "back" ? "tile-back" : s.gesture.startsWith("pick:") ? "tile-" + s.gesture.split(":")[1] : null;
    const t = id && $(id);
    if (t) { t.classList.add("holding"); t.style.setProperty("--p", s.progress); }
  }
  // brightness
  const b = s.brightness;
  $("dim").style.opacity = String(Math.max(0, Math.min(0.85, 1 - b / 100)));
  $("brightVal").textContent = Math.round(b);
  document.querySelector(".k-bright").classList.toggle("active", !!s.bright_active);
  // message (ticket / help)
  const m = s.message;
  $("msg").hidden = !m;
  if (m) {
    $("msgIcon").textContent = m.kind === "help" ? "🙋" : "🎫";
    $("msgTitle").textContent = m.title;
    $("msgText").textContent = m.text;
  }
  // event toast + sound
  if (s.event && performance.now() - lastEventAt > 300) {
    lastEventAt = performance.now();
    beep(s.event === "back" ? 440 : 880);
    const toast = $("toast");
    toast.textContent = s.event === "help" ? "🙋 Staff called" : s.event === "back" ? "↩️ Back" : "✅ " + s.event.replace(/^open /, "");
    toast.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => (toast.hidden = true), 1200);
  }
  $("tickets").textContent = s.tickets;
  // hand panel
  ["Left", "Right"].forEach((side) => {
    const h = (s.hands || []).find((x) => x.side === side);
    const el = $("hand-" + side);
    el.classList.toggle("seen", !!h);
    el.querySelector(".val").textContent = !h ? "–" :
      h.role === "pointing" ? `${h.fingers} finger${h.fingers === 1 ? "" : "s"} up` :
      s.bright_active ? `pinch → ${Math.round(b)}%` : `${h.fingers} up (fold 3 fingers to pinch)`;
  });
  lastState = s;
}

// A small outline hand that shows how many fingers to hold up (0 = a fist, for "back").
// Fingers fill in the same order the kiosk counts them: index, middle, ring, little finger, then thumb.
function handSVG(n) {
  const F = [[19, 8], [28, 3], [37, 7], [46, 15]]; // finger x, top when raised
  let s = '<svg viewBox="0 0 64 72" aria-hidden="true">';
  F.forEach(([x, top], i) => {
    const up = n >= i + 1;
    const y = up ? top : 26, h = up ? 40 - top : 12;
    s += `<rect class="hg-f ${up ? "up" : "down"}" x="${x - 4}" y="${y}" width="8.5" height="${h}" rx="4.25"/>`;
    if (up) s += `<circle class="hg-tip" cx="${x + 0.25}" cy="${top + 3}" r="3"/>`;
  });
  s += n >= 5
    ? '<rect class="hg-f up" x="12" y="28" width="8.5" height="28" rx="4.25" transform="rotate(-38 16 56)"/>'
    : '<rect class="hg-f down" x="10" y="44" width="16" height="9" rx="4.5"/>';
  return s + '<rect class="hg-palm" x="14" y="30" width="38" height="34" rx="12"/></svg>';
}

function fingersText(n) { return n === 1 ? "Hold up 1 finger" : `Hold up ${n} fingers`; }

let audio = null;
function beep(freq) {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state !== "running") return; // browsers only allow sound after a click
    const o = audio.createOscillator(), g = audio.createGain();
    o.frequency.value = freq; g.gain.value = 0.08;
    o.connect(g); g.connect(audio.destination);
    o.start(); o.stop(audio.currentTime + 0.12);
  } catch (e) { /* no sound */ }
}

// ---------- buttons ----------
$("tabDemo").onclick = () => setTab("demo");
$("tabCam").onclick = () => { if (audio && audio.resume) audio.resume(); setTab("camera"); };
$("pointHand").onchange = applySettings;
$("hold").oninput = applySettings;
$("resetBtn").onclick = () => { if (K) { K.reset(); render(JSON.parse(K.state_json())); } };
$("fullBtn").onclick = () => {
  const el = $("kiosk");
  if (document.fullscreenElement) document.exitFullscreen();
  else if (el.requestFullscreen) el.requestFullscreen();
};
document.addEventListener("click", () => {
  try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); } catch (e) { /* */ }
}, { once: true });

loadSettings();
document.documentElement.dataset.ui = "ready";
startPython().then(() => {
  $("loading").hidden = true;
  document.documentElement.dataset.py = "ready";
  // Keeps Python saved on this device so the next visit starts without downloading it (see sw.js).
  if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register("sw.js").catch(() => {});
  demoStart = performance.now();
  if (params.has("camera")) setTab("camera");
  requestAnimationFrame(frame);
}).catch((e) => {
  $("loading").classList.add("error");
  $("loadText").textContent = "Could not start: " + (e.message || e);
  document.querySelector(".spinner").hidden = true;
});
