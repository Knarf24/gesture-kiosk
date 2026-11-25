"""Desktop version: the same kiosk (kiosk.py) with a webcam, in an OpenCV window.

    pip install -r requirements.txt
    python desktop.py                 # webcam 0
    python desktop.py --camera 1      # another camera
    python desktop.py --video file.mp4
    python desktop.py --screen        # also change the real screen brightness (pip install screen-brightness-control)

Keys: q = quit, r = restart, f = full screen.
"""

import argparse
import json
import os
import time

import cv2
import numpy as np
import mediapipe as mp

from kiosk import Kiosk

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "models", "hand_landmarker.task")
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


def make_landmarker():
    vision = mp.tasks.vision
    opts = vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=MODEL),
        running_mode=vision.RunningMode.VIDEO, num_hands=2)
    return vision.HandLandmarker.create_from_options(opts)


def detect(landmarker, frame_bgr, t_ms):
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    res = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(t_ms))
    hands = []
    for lm, hd in zip(res.hand_landmarks, res.handedness):
        hands.append({"label": hd[0].category_name, "score": hd[0].score,
                      "landmarks": [[p.x, p.y, p.z] for p in lm]})
    return hands


def draw(frame, hands, state, size=(1280, 720)):
    """Kiosk screen on the left, mirrored camera with the hand skeleton on the right."""
    W, H = size
    screen = np.zeros((H, W, 3), np.uint8)
    screen[:] = (67, 42, 15)
    sc = state["screen"]
    put = lambda img, text, xy, scale=0.8, color=(255, 255, 255), th=2: cv2.putText(
        img, text, xy, cv2.FONT_HERSHEY_SIMPLEX, scale, color, th, cv2.LINE_AA)
    put(screen, " > ".join(sc["crumbs"]), (30, 40), 0.6, (200, 210, 220), 1)
    put(screen, sc["title"], (30, 95), 1.5, th=3)
    y = 135
    for line in (sc["text"] or "").split("\n"):
        put(screen, line, (30, y), 0.7, (230, 230, 230), 1)
        y += 30
    held = state.get("gesture")
    for i, it in enumerate(sc["items"]):
        x0, y0 = 30 + (i % 3) * 270, max(y + 20, 230) + (i // 3) * 150
        active = held == f"pick:{it['n']}" and state.get("progress", 0) > 0
        cv2.rectangle(screen, (x0, y0), (x0 + 250, y0 + 130), (255, 255, 255), -1)
        if active:
            cv2.rectangle(screen, (x0, y0), (x0 + int(250 * state["progress"]), y0 + 10), (184, 165, 0), -1)
        put(screen, str(it["n"]), (x0 + 110, y0 + 55), 1.4, (60, 35, 16), 3)
        put(screen, it["title"], (x0 + 15, y0 + 105), 0.7, (60, 35, 16), 2)
    if sc["depth"]:
        put(screen, "Fist = back", (30, H - 70), 0.7, (200, 230, 255), 2)
    put(screen, "1-5 fingers: choose   fist: back   pinch (other hand): brightness   two open hands: staff",
        (30, H - 30), 0.55, (200, 210, 220), 1)
    if state.get("message"):
        m = state["message"]
        cv2.rectangle(screen, (150, 220), (W - 450, 420), (255, 255, 255), -1)
        put(screen, m["title"], (180, 300), 1.0, (40, 30, 20), 2)
        put(screen, m["text"], (180, 350), 0.6, (40, 30, 20), 1)
    # brightness: dim the kiosk screen like the browser version
    screen = (screen * (state["brightness"] / 100.0)).astype(np.uint8)
    put(screen, f"Brightness {round(state['brightness'])}%", (W - 640, 40), 0.6, (0, 202, 255), 2)

    cam = frame.copy()
    h, w = cam.shape[:2]
    for hd in hands:
        pts = [(int(x * w), int(y * h)) for x, y, _ in hd["landmarks"]]
        for a, b in BONES:
            cv2.line(cam, pts[a], pts[b], (225, 208, 77), 2)
        for p in pts:
            cv2.circle(cam, p, 4, (255, 255, 255), -1)
    cam = cv2.flip(cam, 1)
    for info in state.get("hands", []):
        put(cam, f"{info['side']}: {info['fingers']}", (10, 30 if info["side"] == "Right" else 60), 0.8, (0, 255, 0), 2)
    pw = 400
    cam = cv2.resize(cam, (pw, int(h * pw / w)))
    screen[H - cam.shape[0] - 10:H - 10, W - pw - 10:W - 10] = cam
    return screen


def main():
    ap = argparse.ArgumentParser(description="Touchless Gesture Kiosk (desktop)")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--video", help="use a video file instead of the webcam")
    ap.add_argument("--menu", default=os.path.join(HERE, "kiosk.json"))
    ap.add_argument("--screen", action="store_true", help="also set the real screen brightness")
    ap.add_argument("--no-window", action="store_true", help="print events only (for testing)")
    args = ap.parse_args()

    with open(args.menu, encoding="utf-8") as f:
        kiosk = Kiosk(json.load(f))
    sbc = None
    if args.screen:
        import screen_brightness_control as sbc  # the library used in the GeeksforGeeks project
    cap = cv2.VideoCapture(args.video if args.video else args.camera)
    landmarker = make_landmarker()
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    t0, frame_no, last_set = time.time(), 0, None
    win = "Touchless Gesture Kiosk"
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_no += 1
        t_ms = frame_no * 1000 / fps if args.video else (time.time() - t0) * 1000
        hands = detect(landmarker, frame, t_ms)
        state = json.loads(kiosk.process(json.dumps(hands), frame.shape[1], frame.shape[0], t_ms))
        if state["event"]:
            print(f"{t_ms / 1000:6.1f}s  {state['event']}  ->  {state['screen']['title']}")
        if sbc and state["bright_active"]:
            level = int(round(state["brightness"]))
            if level != last_set:
                sbc.set_brightness(level)
                last_set = level
        if args.no_window:
            continue
        cv2.imshow(win, draw(frame, hands, state))
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("r"):
            kiosk.reset()
        if key == ord("f"):
            full = cv2.getWindowProperty(win, cv2.WND_PROP_FULLSCREEN) == cv2.WINDOW_FULLSCREEN
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN,
                                  cv2.WINDOW_NORMAL if full else cv2.WINDOW_FULLSCREEN)
    cap.release()
    landmarker.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
