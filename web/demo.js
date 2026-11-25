// Demo mode: an animated pair of hands, so the kiosk can be tried without a camera.
// It produces the same 21 points per hand that the real hand model gives, and they go
// through exactly the same Python code (kiosk.py) as camera hands do.

const FINGERS = [ // [knuckle offset x, knuckle offset y, angle (deg from straight up), segment lengths]
  { dx: 0.40, dy: -0.95, ang: -8, len: [0.42, 0.26, 0.22] },  // index
  { dx: 0.12, dy: -1.00, ang: -1, len: [0.47, 0.29, 0.24] },  // middle
  { dx: -0.14, dy: -0.95, ang: 6, len: [0.44, 0.27, 0.22] },  // ring
  { dx: -0.38, dy: -0.82, ang: 14, len: [0.35, 0.21, 0.19] }, // pinky
];

function rot(a) { a = a * Math.PI / 180; return [Math.sin(a), -Math.cos(a)]; }

// One hand, as 21 [x, y, z] points in "hand units" (wrist at 0,0, y up is negative).
// pose: { up: [thumb, index, middle, ring, pinky] (0..1 each), pinch: 0..1 (1 = touching) }
function handShape(pose) {
  const P = new Array(21);
  P[0] = [0, 0, 0];
  // Fingers
  FINGERS.forEach((f, i) => {
    const base = 5 + i * 4;
    const mcp = [f.dx, f.dy, 0];
    P[base] = mcp;
    const u = pose.up[i + 1];
    // extended direction, and a curled path folding back toward the palm
    const d = rot(f.ang);
    const ext = [];
    let cur = mcp;
    for (const L of f.len) { cur = [cur[0] + d[0] * L, cur[1] + d[1] * L, 0]; ext.push(cur); }
    const fold = [
      [mcp[0] + d[0] * f.len[0] * 0.55, mcp[1] + d[1] * f.len[0] * 0.55, -0.25],
      [mcp[0] + d[0] * 0.05, mcp[1] + 0.12, -0.32],
      [mcp[0] - d[0] * 0.05, mcp[1] + 0.30, -0.22],
    ];
    for (let k = 0; k < 3; k++) P[base + 1 + k] = lerp3(fold[k], ext[k], u);
  });
  // Thumb (sticks out to the side; folded it lies across the palm)
  const t = pose.up[0];
  const tExt = [[0.30, -0.18, 0], [0.62, -0.38, 0], [0.86, -0.56, 0], [1.05, -0.72, 0]];
  const tFold = [[0.30, -0.18, 0], [0.46, -0.40, -0.12], [0.34, -0.62, -0.22], [0.12, -0.70, -0.25]];
  for (let k = 0; k < 4; k++) P[1 + k] = lerp3(tFold[k], tExt[k], t);
  // Pinch: bring thumb tip and index tip together
  if (pose.pinch) {
    const mid = lerp3(P[4], P[8], 0.5);
    const s = pose.pinch;
    P[4] = lerp3(P[4], mid, s); P[3] = lerp3(P[3], lerp3(P[3], mid, 0.5), s);
    P[8] = lerp3(P[8], mid, s); P[7] = lerp3(P[7], lerp3(P[7], mid, 0.5), s);
  }
  return P;
}

function lerp3(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; }

const POSES = {
  fist: [0, 0, 0, 0, 0], one: [0, 1, 0, 0, 0], two: [0, 1, 1, 0, 0], three: [0, 1, 1, 1, 0],
  four: [0, 1, 1, 1, 1], five: [1, 1, 1, 1, 1], pinch: [1, 1, 0, 0, 0],
};

// Timeline: [start seconds, right-hand pose or null, left-hand pose or null, left pinch 0..1, caption]
const SCRIPT = [
  [0.0, null, null, 0, "Demo: watch the hands control the kiosk"],
  [1.0, "three", null, 0, "Right hand: 3 fingers held for a second opens option 3"],
  [3.0, "one", null, 0, "1 finger picks “Payments” and prints a queue ticket"],
  [5.2, "fist", null, 0, "A fist goes back"],
  [7.0, null, "pinch", 0.0, "Left hand: pinch thumb and index to set brightness"],
  [8.2, null, "pinch", 0.97, "Closing the gap dims the screen"],
  [9.6, null, "pinch", 0.25, "Opening it brightens it again"],
  [11.0, "two", null, 0, "2 fingers: Find a room"],
  [13.0, "four", null, 0, "4 fingers: Toilets"],
  [15.0, "fist", null, 0, "Fist: back"],
  [16.4, null, null, 0, "Fist again: back to the start"],
  [16.7, "fist", null, 0, "Fist again: back to the start"],
  [18.4, "five", "five", 0, "Two open hands call a member of staff"],
  [21.0, null, null, 0, "Your turn: press “Use my camera”"],
  [23.0, null, null, 0, ""],
];
export const DEMO_LENGTH = 23.0;

function poseAt(t, which) {
  let i = 0;
  while (i + 1 < SCRIPT.length && SCRIPT[i + 1][0] <= t) i++;
  const cur = SCRIPT[i], prev = SCRIPT[Math.max(0, i - 1)];
  const name = which === "R" ? cur[1] : cur[2];
  const prevName = which === "R" ? prev[1] : prev[2];
  if (!name) return null;
  const blend = Math.min(1, (t - cur[0]) / 0.35); // quick move from the previous pose
  const target = POSES[name];
  const from = prevName ? POSES[prevName] : target;
  const up = target.map((v, k) => from[k] + (v - from[k]) * blend);
  let pinch = which === "L" ? cur[3] : 0;
  if (which === "L" && prevName === "pinch") pinch = prev[3] + (cur[3] - prev[3]) * Math.min(1, (t - cur[0]) / 1.0);
  return { up, pinch };
}

export function captionAt(t) {
  let i = 0;
  while (i + 1 < SCRIPT.length && SCRIPT[i + 1][0] <= t) i++;
  return SCRIPT[i][4];
}

// Hands for time t (seconds), in normalised picture coordinates like the real model gives,
// for a camera that is NOT mirrored. MediaPipe names hands as if the picture were mirrored,
// so the person's right hand is labelled "Left" here, exactly as the real model would.
export function demoHands(t) {
  const out = [];
  const sway = (k) => 0.012 * Math.sin(t * 1.7 + k) ;
  const R = poseAt(t, "R"), L = poseAt(t, "L");
  // Person faces the camera: their right hand appears on the left of the picture,
  // palm towards the camera, thumb pointing to the middle.
  if (R) out.push({ label: "Left", score: 0.97, landmarks: place(handShape(R), 0.30 + sway(0), 0.86 + sway(1), 0.30, false) });
  if (L) out.push({ label: "Right", score: 0.97, landmarks: place(handShape(L), 0.70 + sway(2), 0.86 + sway(3), 0.30, true) });
  return out;
}

function place(P, cx, cy, scale, flip) {
  const aspect = 4 / 3; // picture is 4:3; keep the hand's shape
  return P.map(([x, y, z]) => [cx + (flip ? -x : x) * scale / aspect, cy + y * scale, z * scale]);
}
