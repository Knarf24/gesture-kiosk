# ✋ Touchless Gesture Kiosk

**Live demo:** https://knarf24.github.io/gesture-kiosk/

**The problem:** shared touchscreens in clinics, offices and shops are touched by everyone all day, and they are
hard to use for some people (gloves, wet or dirty hands, reach, limited grip).

**The app:** a self-service kiosk you control **without touching it**. Hold up **1 to 5 fingers** for a second to choose,
make a **fist** to go back, **pinch** with your other hand to change the **brightness**, and show **two open hands**
to call a member of staff. Animated demo hands are built in, so it works without a camera.

The gesture logic is written in **Python** (NumPy) and runs **inside your browser** with [Pyodide](https://pyodide.org).
Hands are found by Google's [MediaPipe](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker) hand model.
It is hosted free on GitHub Pages.

> 🔒 **Privacy:** the camera picture is analysed on the device and is never uploaded or saved.

Built by combining three GeeksforGeeks Python projects:

| GeeksforGeeks project | What it does here |
|---|---|
| [Right and Left Hand Detection](https://www.geeksforgeeks.org/python/right-and-left-hand-detection-using-python/) | Tells the two hands apart, so one hand chooses and the other sets brightness (swappable for left-handed people) |
| [Finger Counter](https://www.geeksforgeeks.org/computer-vision/creating-a-finger-counter-using-computer-vision-and-opencv-in-python/) | Counts raised fingers; 1 to 5 picks that option, 0 (a fist) goes back, 5 + 5 calls staff |
| [Brightness Control With Hand Detection](https://www.geeksforgeeks.org/python/brightness-control-with-hand-detection-using-opencv-in-python/) | Thumb-to-index gap mapped to brightness with `np.interp`, like the original |

## How it works

1. **Hand landmarks:** MediaPipe finds up to two hands per frame, 21 points each.
2. **Left or right:** MediaPipe names hands as if the picture were a mirror; `kiosk.py` corrects this for a normal camera.
3. **Finger counter:** a finger is up when its tip is clearly farther from the wrist than its middle joint (works even when
   the hand is tilted); the thumb is up when it sticks out from the palm. Counts are smoothed over 5 frames.
4. **Hold to press:** a gesture must be held for 1 second (adjustable) and then released before the next press,
   so a hand passing by never presses anything.
5. **Brightness:** with middle, ring and little finger folded, the thumb-index gap (divided by hand size, so distance
   to the camera doesn't matter) sets the kiosk's brightness.

## How it fits together

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture/architecture-dark.svg">
  <img src="docs/architecture/architecture-light.svg" alt="Architecture diagram of the Touchless Gesture Kiosk: webcam frames (or demo hands) go to the bundled MediaPipe hand model; the page sends the hand points to kiosk.py, which counts fingers, handles hold-to-press and brightness, and walks the menu from kiosk.json; desktop.py runs the same Python on a computer." width="640">
</picture>

MediaPipe turns each camera frame into hand points, and the page hands them to `kiosk.py` every frame. The Python decides what was pressed and sends back the screen to draw. Everything runs in the browser, so the camera picture is never uploaded.
Every box is linked to the code it describes in the [interactive version](https://frank-ncube-portfolio.vercel.app/architecture/gesture-kiosk.html).
The diagram was made with [Archify](https://github.com/tt-a1i/archify) from `docs/architecture/architecture.archify.json`, checked against commit `5a459be`.

## Make it your own

The menu is `kiosk.json`: titles, icons, text, sub-menus (up to 5 options each) and queue tickets
(`"action": "ticket", "prefix": "P"`). Edit it and push; GitHub Pages updates the site.
Press **Full-screen kiosk** on the page to use a spare screen and webcam as a real kiosk.

## Run it on a computer

```bash
pip install -r requirements.txt
python desktop.py            # webcam; q quits, f full screen
python desktop.py --screen   # also changes the real screen brightness (pip install screen-brightness-control)
```

## Files

| File | What it is |
|---|---|
| `kiosk.py` | The Python brain: left/right hands, finger counting, hold-to-press, brightness, menu |
| `kiosk.json` | The kiosk's menu |
| `tests/test_kiosk.py` | Offline tests with the demo hands: finger counting, hold-to-press, brightness, menu (`python tests/test_kiosk.py`) |
| `desktop.py` | Desktop version with OpenCV and the MediaPipe Python package |
| `web/` | The web page; Pyodide and MediaPipe are included so nothing loads from other sites |
| `models/hand_landmarker.task` | MediaPipe hand model (Apache 2.0) |
| `build_site.sh`, `.github/workflows/pages.yml` | Publish to GitHub Pages |

Licence: MIT. Pyodide (MPL 2.0) and MediaPipe (Apache 2.0) keep their own licences.

## Fast loading

The page shows straight away and Python starts in the background, so nothing waits on a
"Starting Python" screen. Anything that needs Python simply waits for it if you are quicker.

- **Saved on the device** (`web/sw.js`): after the first visit, Python (Pyodide) and its packages are kept in
  the browser, so a refresh or a later visit doesn't download them again. Every app on the same site shares
  that one saved copy. The app's own files are still fetched fresh, so updates show up right away.
- **Quick restart** (`web/pyfast.js`): the first visit also saves a snapshot of a freshly started Python.
  Later visits restore it instead of starting Python from scratch (about 1.2 s down to 0.3 s on a laptop).
  If the snapshot can't be used (for example after a Pyodide upgrade), Python starts normally and a new one
  is saved.
- `build_site.sh` writes the Pyodide version into `sw.js`, so upgrading `web/pyodide/` needs no other change.
