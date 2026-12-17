"""Offline tests for kiosk.py: finger counting, left/right, hold-to-press, brightness and the menu.
The hands are the same made-up hands the page's demo mode draws (web/demo.js), so no camera is needed.
Run: python tests/test_kiosk.py  (or python -m pytest tests)"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import kiosk  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 640, 480

# ---- the demo hands from web/demo.js, in Python -------------------------------------
FINGERS = [  # knuckle offset x, y, angle (deg), segment lengths
    (0.40, -0.95, -8, (0.42, 0.26, 0.22)),
    (0.12, -1.00, -1, (0.47, 0.29, 0.24)),
    (-0.14, -0.95, 6, (0.44, 0.27, 0.22)),
    (-0.38, -0.82, 14, (0.35, 0.21, 0.19)),
]
POSES = {
    "fist": [0, 0, 0, 0, 0], "one": [0, 1, 0, 0, 0], "two": [0, 1, 1, 0, 0], "three": [0, 1, 1, 1, 0],
    "four": [0, 1, 1, 1, 1], "five": [1, 1, 1, 1, 1], "pinch": [1, 1, 0, 0, 0],
}


def lerp3(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def hand_shape(up, pinch=0.0):
    P = [None] * 21
    P[0] = [0, 0, 0]
    for i, (dx, dy, ang, lens) in enumerate(FINGERS):
        base = 5 + i * 4
        mcp = [dx, dy, 0]
        P[base] = mcp
        a = math.radians(ang)
        d = (math.sin(a), -math.cos(a))
        ext, cur = [], mcp
        for L in lens:
            cur = [cur[0] + d[0] * L, cur[1] + d[1] * L, 0]
            ext.append(cur)
        fold = [
            [mcp[0] + d[0] * lens[0] * 0.55, mcp[1] + d[1] * lens[0] * 0.55, -0.25],
            [mcp[0] + d[0] * 0.05, mcp[1] + 0.12, -0.32],
            [mcp[0] - d[0] * 0.05, mcp[1] + 0.30, -0.22],
        ]
        for k in range(3):
            P[base + 1 + k] = lerp3(fold[k], ext[k], up[i + 1])
    t_ext = [[0.30, -0.18, 0], [0.62, -0.38, 0], [0.86, -0.56, 0], [1.05, -0.72, 0]]
    t_fold = [[0.30, -0.18, 0], [0.46, -0.40, -0.12], [0.34, -0.62, -0.22], [0.12, -0.70, -0.25]]
    for k in range(4):
        P[1 + k] = lerp3(t_fold[k], t_ext[k], up[0])
    if pinch:
        mid = lerp3(P[4], P[8], 0.5)
        P[4] = lerp3(P[4], mid, pinch)
        P[3] = lerp3(P[3], lerp3(P[3], mid, 0.5), pinch)
        P[8] = lerp3(P[8], mid, pinch)
        P[7] = lerp3(P[7], lerp3(P[7], mid, 0.5), pinch)
    return P


def place(P, cx, cy, scale, flip):
    aspect = 4 / 3
    return [[cx + (-x if flip else x) * scale / aspect, cy + y * scale, z * scale] for x, y, z in P]


def right_hand(pose, pinch=0.0):
    """The person's right hand, as the real model labels it for a normal (un-mirrored) camera."""
    return {"label": "Right", "score": 0.97, "landmarks": place(hand_shape(POSES[pose], pinch), 0.30, 0.86, 0.30, False)}


def left_hand(pose, pinch=0.0):
    return {"label": "Left", "score": 0.97, "landmarks": place(hand_shape(POSES[pose], pinch), 0.70, 0.86, 0.30, True)}


def points(h):
    return kiosk._pts(h["landmarks"], W, H)


# ---- helpers ---------------------------------------------------------------------------
def new_kiosk():
    with open(os.path.join(HERE, "..", "kiosk.json"), encoding="utf-8") as f:
        return kiosk.Kiosk(json.load(f))


def hold(k, hands, start_ms, seconds, step_ms=50):
    """Feeds the same hands for a while; returns every state and the time after."""
    states, t = [], start_ms
    while t <= start_ms + seconds * 1000:
        states.append(json.loads(k.process(json.dumps(hands), W, H, t)))
        t += step_ms
    return states, t


def events(states):
    return [s["event"] for s in states if s["event"]]


# ---- finger counting -----------------------------------------------------------------
def test_counts_fingers_for_every_pose():
    expected = {"fist": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    for pose, n in expected.items():
        for h in (right_hand(pose), left_hand(pose)):
            up = kiosk.fingers_up(points(h))
            assert up == [bool(v) for v in POSES[pose]], (pose, up)
            assert sum(up) == n


def test_counting_survives_a_tilted_hand():
    h = right_hand("three")
    cx, cy = h["landmarks"][0][0], h["landmarks"][0][1]
    a = math.radians(70)
    tilted = [[cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a),
               cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a), z] for x, y, z in h["landmarks"]]
    p = kiosk._pts(tilted, W, W)  # square units so the rotation keeps the hand's shape
    assert sum(kiosk.fingers_up(p)) == 3


def test_pinch_ratio_shrinks_as_the_gap_closes():
    open_gap = kiosk.pinch_ratio(points(left_hand("pinch", 0.0)))
    closed = kiosk.pinch_ratio(points(left_hand("pinch", 0.97)))
    assert closed < 0.15 < open_gap


def test_real_side_swaps_only_for_a_normal_camera():
    assert kiosk.real_side("Left", mirrored=False) == "Left"
    assert kiosk.real_side("right", mirrored=False) == "Right"
    assert kiosk.real_side("Left", mirrored=True) == "Right"
    assert kiosk.real_side(None, mirrored=False) == ""


# ---- presses ---------------------------------------------------------------------------
def test_hold_three_fingers_opens_option_three_once():
    k = new_kiosk()
    states, _ = hold(k, [right_hand("three")], 0, 2.5)
    assert events(states) == ["open Take a ticket"]
    first = next(i for i, s in enumerate(states) if s["event"])
    assert 0.95 <= first * 0.05 <= 1.2  # about one second
    assert states[first - 1]["progress"] > 0.9 and not states[-1]["released"]
    assert states[-1]["screen"]["crumbs"] == ["Welcome", "Take a ticket"]


def test_a_passing_hand_presses_nothing():
    k = new_kiosk()
    states, _ = hold(k, [right_hand("two")], 0, 0.6)
    assert events(states) == []


def test_ticket_then_back_then_back():
    k = new_kiosk()
    s1, t = hold(k, [right_hand("three")], 0, 1.3)
    s2, t = hold(k, [right_hand("one")], t, 1.3)
    assert events(s1 + s2) == ["open Take a ticket", "ticket P001"]
    assert s2[-1]["message"]["title"] == "Your ticket: P001"
    s3, t = hold(k, [right_hand("fist")], t, 1.3)
    assert events(s3) == ["back"] and s3[-1]["message"] is None
    assert s3[-1]["screen"]["depth"] == 0
    s4, t = hold(k, [right_hand("fist")], t, 1.3)
    assert events(s4) == []  # must let go first
    s5, t = hold(k, [], t, 0.3)
    s6, t = hold(k, [right_hand("fist")], t, 1.3)
    assert events(s6) == [] and s6[-1]["progress"] == 0  # back on Home does nothing


def test_pick_with_no_such_option_shows_no_progress():
    k = new_kiosk()
    hold(k, [right_hand("three")], 0, 1.3)  # "Take a ticket" has 3 options
    states, _ = hold(k, [right_hand("five")], 2000, 1.3)
    assert events(states) == [] and all(s["progress"] == 0 for s in states)


def test_two_open_hands_call_staff_after_a_longer_hold():
    k = new_kiosk()
    states, _ = hold(k, [right_hand("five"), left_hand("five")], 0, 2.0)
    assert events(states) == ["help"]
    first = next(i for i, s in enumerate(states) if s["event"])
    assert first * 0.05 >= 1.45
    assert states[-1]["message"]["kind"] == "help"


def test_left_hand_pinch_sets_brightness():
    k = new_kiosk()
    dim, t = hold(k, [left_hand("pinch", 0.97)], 0, 1.5)
    assert dim[-1]["bright_active"] and dim[-1]["brightness"] < 30
    bright, _ = hold(k, [left_hand("pinch", 0.0)], t, 1.5)
    assert bright[-1]["brightness"] > 85


def test_left_handed_setting_swaps_the_roles():
    k = new_kiosk()
    k.configure(json.dumps({"pointing_hand": "Left"}))
    states, _ = hold(k, [left_hand("two")], 0, 1.3)
    assert events(states) == ["open Find a room"]
    assert states[-1]["hands"][0]["role"] == "pointing"


def test_settings_are_checked():
    k = new_kiosk()
    s = json.loads(k.configure(json.dumps({"pointing_hand": "Up", "hold_seconds": 9, "mirrored": 1})))
    assert s == {"pointing_hand": "Right", "mirrored": True, "hold_seconds": 3.0}
    assert json.loads(k.configure(json.dumps({"hold_seconds": 0.1})))["hold_seconds"] == 0.4


def test_menu_file_is_valid():
    k = new_kiosk()
    state = json.loads(k.state_json())
    assert 1 <= len(state["screen"]["items"]) <= 5

    def walk(node):
        assert len(node.get("items") or []) <= 5, node.get("title")
        for it in node.get("items") or []:
            assert it.get("title")
            walk(it)

    walk(k.menu)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
