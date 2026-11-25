"""Touchless Gesture Kiosk: the brain of the kiosk, in plain Python + NumPy.

A hand-landmark model (MediaPipe Hands) gives 21 points per hand. This module turns
those points into kiosk actions:

* Right / left hand detection: which hand is which (the GeeksforGeeks "Right and Left
  Hand Detection" project), so each hand can have its own job.
* Finger counter: how many fingers each hand holds up (the "Finger Counter" project).
  Holding up 1 to 5 fingers on the pointing hand for a moment picks that option on screen.
  A fist held for a moment goes back. Two open hands call a member of staff.
* Brightness control: the distance between thumb and index finger on the other hand
  sets the screen brightness (the "Brightness Control With Hand Detection" project),
  mapped with np.interp just like the original.

The same file runs in the browser (Pyodide) and on a desktop (desktop.py).
"""

import json
from collections import deque

import numpy as np

# Landmark numbers used by MediaPipe Hands.
WRIST = 0
THUMB = (1, 2, 3, 4)          # CMC, MCP, IP, TIP
FINGERS = {                    # MCP, PIP, DIP, TIP
    "index": (5, 6, 7, 8),
    "middle": (9, 10, 11, 12),
    "ring": (13, 14, 15, 16),
    "pinky": (17, 18, 19, 20),
}
FINGER_NAMES = ["thumb", "index", "middle", "ring", "pinky"]

HOLD_SECONDS = 1.0        # how long a gesture must be held to count as a "press"
HELP_SECONDS = 1.5        # two open hands, held a little longer
SMOOTH_FRAMES = 5         # finger counts are smoothed over the last few frames
BRIGHT_MIN, BRIGHT_MAX = 20, 100


def _pts(landmarks, width, height):
    """21 landmarks (normalised x, y, z) -> NumPy array in pixel-like units."""
    a = np.asarray(landmarks, dtype=float).reshape(21, -1)[:, :3].copy()
    a[:, 0] *= width
    a[:, 1] *= height
    a[:, 2] *= width          # MediaPipe's z uses roughly the same scale as x
    return a


def _dist(a, b):
    return float(np.linalg.norm(a - b))


def hand_size(p):
    """Wrist to middle-finger knuckle: a size that does not change when fingers bend."""
    return max(_dist(p[WRIST], p[9]), 1e-6)


def fingers_up(p):
    """Which fingers are held up: list of 5 booleans, thumb first.

    A finger is up when its tip is clearly farther from the wrist than its middle joint.
    Comparing distances (not just "tip above joint" like the simple tutorial) means it
    still works when the hand is tilted or pointing sideways.
    """
    up = []
    # Thumb: the tip must stick out away from the palm, past the thumb's own joint,
    # and away from the index knuckle.
    size = hand_size(p)
    pinky_mcp, index_mcp = p[17], p[5]
    tip, ip, mcp = p[4], p[3], p[2]
    thumb_out = (_dist(tip, pinky_mcp) > _dist(ip, pinky_mcp) * 1.05
                 and _dist(tip, index_mcp) > 0.55 * size
                 and _dist(tip, mcp) > 0.45 * size)
    up.append(bool(thumb_out))
    for mcp_i, pip_i, _dip_i, tip_i in FINGERS.values():
        tip_far = _dist(p[tip_i], p[WRIST]) > _dist(p[pip_i], p[WRIST]) * 1.15
        straight = _dist(p[tip_i], p[mcp_i]) > 0.55 * size
        up.append(bool(tip_far and straight))
    return up


def pinch_ratio(p):
    """Thumb-tip to index-tip distance, divided by hand size (so distance to camera doesn't matter)."""
    return _dist(p[4], p[8]) / hand_size(p)


def real_side(label, mirrored):
    """MediaPipe names hands as if the picture were a mirror (selfie view).
    For a normal, un-mirrored camera picture the names must be swapped."""
    label = (label or "").capitalize()
    if mirrored:
        return label
    return {"Left": "Right", "Right": "Left"}.get(label, label)


class Kiosk:
    """Keeps the kiosk's state and turns hand landmarks into actions."""

    def __init__(self, menu=None):
        self.menu = menu or {"title": "Home", "items": []}
        self.settings = {
            "pointing_hand": "Right",   # the hand that picks options; the other one sets brightness
            "mirrored": False,          # True if the frames given to the model are already mirror images
            "hold_seconds": HOLD_SECONDS,
        }
        self.brightness = 100.0
        self.ticket_counter = 0
        self.reset()

    # ----- set-up -------------------------------------------------------------------
    def load_menu(self, menu_json):
        self.menu = json.loads(menu_json)
        self.reset()
        return self.state_json()

    def configure(self, settings_json):
        s = json.loads(settings_json or "{}")
        if s.get("pointing_hand") in ("Left", "Right"):
            self.settings["pointing_hand"] = s["pointing_hand"]
        if "mirrored" in s:
            self.settings["mirrored"] = bool(s["mirrored"])
        if "hold_seconds" in s:
            self.settings["hold_seconds"] = float(np.clip(float(s["hold_seconds"]), 0.4, 3.0))
        return json.dumps(self.settings)

    def reset(self):
        self.path = []              # indexes of opened items, from Home down
        self.history = {"Left": deque(maxlen=SMOOTH_FRAMES), "Right": deque(maxlen=SMOOTH_FRAMES)}
        self.hold_gesture = None    # e.g. "pick:3", "back", "help"
        self.hold_start = 0.0
        self.need_release = False   # after a press, wait until the gesture changes
        self.message = None
        self.help_called_at = None
        self.last_event = None

    # ----- menu -----------------------------------------------------------------------
    def screen(self):
        node = self.menu
        for i in self.path:
            node = node["items"][i]
        return node

    def _open(self, n, now):
        node = self.screen()
        items = node.get("items") or []
        if n < 1 or n > len(items):
            return None
        item = items[n - 1]
        if item.get("action") == "ticket":
            self.ticket_counter += 1
            prefix = item.get("prefix", "A")
            self.message = {
                "kind": "ticket",
                "title": f"Your ticket: {prefix}{self.ticket_counter:03d}",
                "text": item.get("text", "Please wait until your number is called."),
                "until": now + 8000,
            }
            return f"ticket {prefix}{self.ticket_counter:03d}"
        if item.get("items") or item.get("text"):
            self.path.append(n - 1)
            self.message = None
            return f"open {item.get('title', n)}"
        return None

    def _back(self):
        self.message = None
        if self.path:
            self.path.pop()
            return "back"
        return None

    # ----- one camera frame -------------------------------------------------------------
    def process(self, hands_json, width, height, now_ms):
        """hands_json: [{"label": "Left"|"Right", "score": 0.9, "landmarks": [[x, y, z], ...21]}].
        Returns the kiosk state as JSON for the page to draw."""
        hands = json.loads(hands_json)
        now = float(now_ms)
        point_side = self.settings["pointing_hand"]
        other_side = "Left" if point_side == "Right" else "Right"

        seen = {}
        for h in hands:
            side = real_side(h.get("label"), self.settings["mirrored"])
            if side in seen and seen[side]["score"] >= h.get("score", 0):
                continue
            p = _pts(h["landmarks"], width, height)
            up = fingers_up(p)
            seen[side] = {"score": h.get("score", 0), "points": p, "up": up}

        info = []
        for side in ("Left", "Right"):
            if side in seen:
                self.history[side].append(sum(seen[side]["up"]))
            else:
                self.history[side].clear()

        def steady(side):
            hist = self.history[side]
            if len(hist) < min(3, SMOOTH_FRAMES):
                return None
            vals, counts = np.unique(np.array(hist), return_counts=True)
            return int(vals[np.argmax(counts)])

        point_count = steady(point_side)
        other_count = steady(other_side)

        # Brightness: other hand in a "pinch" pose (middle, ring and pinky folded).
        bright_active = False
        if other_side in seen:
            up = seen[other_side]["up"]
            if not any(up[2:]):
                ratio = pinch_ratio(seen[other_side]["points"])
                # Same idea as the GeeksforGeeks project: np.interp maps finger gap to brightness.
                target = float(np.interp(ratio, [0.15, 1.1], [BRIGHT_MIN, BRIGHT_MAX]))
                self.brightness = 0.7 * self.brightness + 0.3 * target
                bright_active = True

        # Which gesture is being held right now?
        gesture = None
        if point_count == 5 and other_count == 5:
            gesture = "help"
        elif point_count is not None:
            if point_count == 0:
                gesture = "back"
            elif 1 <= point_count <= 5:
                gesture = f"pick:{point_count}"

        hold_needed = self.settings["hold_seconds"] * 1000 * (HELP_SECONDS / HOLD_SECONDS if gesture == "help" else 1)
        event = None
        progress = 0.0
        if gesture != self.hold_gesture:
            self.hold_gesture = gesture
            self.hold_start = now
            self.need_release = False
        elif gesture is not None and not self.need_release:
            progress = min(1.0, (now - self.hold_start) / hold_needed)
            if progress >= 1.0:
                event = self._fire(gesture, now)
                self.need_release = True
                progress = 1.0

        # A "pick" for a number that has no option shows no progress (nothing would happen).
        if gesture and gesture.startswith("pick:"):
            n = int(gesture.split(":")[1])
            if n > len(self.screen().get("items") or []):
                progress = 0.0
        if gesture == "back" and not self.path and not self.message:
            progress = 0.0

        if self.message and self.message.get("until") and now > self.message["until"]:
            self.message = None
        if event:
            self.last_event = {"text": event, "at": now}

        for side in ("Left", "Right"):
            if side in seen:
                s = seen[side]
                info.append({
                    "side": side,
                    "role": "pointing" if side == point_side else "brightness",
                    "fingers": int(sum(s["up"])),
                    "steady": steady(side),
                    "up": s["up"],
                    "pinch": round(pinch_ratio(s["points"]), 3),
                })

        return self.state_json(extra={
            "hands": info,
            "gesture": gesture,
            "progress": round(progress, 3),
            "released": not self.need_release,
            "event": event,
            "bright_active": bright_active,
        })

    def _fire(self, gesture, now):
        if gesture == "back":
            return self._back()
        if gesture == "help":
            self.help_called_at = now
            self.message = {
                "kind": "help",
                "title": "A member of staff is on the way",
                "text": "Please stay at the kiosk. Someone will be with you shortly.",
                "until": now + 8000,
            }
            return "help"
        if gesture.startswith("pick:"):
            return self._open(int(gesture.split(":")[1]), now)
        return None

    def state_json(self, extra=None):
        node = self.screen()
        crumbs = [self.menu.get("title", "Home")]
        n = self.menu
        for i in self.path:
            n = n["items"][i]
            crumbs.append(n.get("title", ""))
        state = {
            "screen": {
                "title": node.get("title", ""),
                "icon": node.get("icon", ""),
                "text": node.get("text", ""),
                "items": [{"n": i + 1, "title": it.get("title", ""), "icon": it.get("icon", ""),
                           "hint": it.get("hint", "")}
                          for i, it in enumerate(node.get("items") or [])][:5],
                "depth": len(self.path),
                "crumbs": crumbs,
            },
            "message": self.message,
            "brightness": round(self.brightness, 1),
            "tickets": self.ticket_counter,
            "settings": self.settings,
        }
        if extra:
            state.update(extra)
        return json.dumps(state)
