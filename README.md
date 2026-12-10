# FocusCam AI

Desktop eye-contact assistant for video calls. While you read from your phone, a second
monitor or notes, it gently redirects your gaze toward the webcam and sends the result to
Zoom / Teams / Google Meet through a virtual camera.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

First launch downloads a ~4 MB face-landmark model to `~/.focuscam/` (needs internet once).

### One-time virtual camera setup
`pyvirtualcam` feeds a virtual webcam, which needs a driver:

| OS | Install |
|---|---|
| Windows / macOS | [OBS Studio](https://obsproject.com), then open it once and click **Start Virtual Camera** once, then close it |
| Linux | `sudo apt install v4l2loopback-dkms && sudo modprobe v4l2loopback exclusive_caps=1` |

In Zoom / Teams / Meet choose **OBS Virtual Camera** (Linux: the v4l2loopback device) as your camera.

## How it works (matches the five MVP functions)

| Function | Where |
|---|---|
| Webcam detection | `FaceTracker` - MediaPipe FaceLandmarker, 478 landmarks incl. both irises |
| Gaze detection | `eye_geometry` - iris offset from eye centre as a fraction of eye width |
| Natural correction | `warp_eye` - moves the iris rigidly toward the centre, blended through the live eyelid outline |
| Expression preservation | Only the iris pixels move; lids, lashes, brows and head are untouched, so blinks and expressions pass through |
| Virtual camera | `VirtualCam` - sends the processed frame, never mirrored |

**Reading mode "mixed".** `SustainGate` only fades correction in after you have looked away for
`sustain_s` (default 0.7 s) and fades it out in 0.15 s when you look back. Glances at a phone
or a second monitor stay natural; sustained reading gets corrected. The "Gaze direction" card shows
what it sees: camera-facing, looking down / left / right / up.

Guards that keep it natural: no warping while the eyes are closing (blink-safe), nothing when the
head is turned more than `max_yaw` (it would look fake), and the shift is capped at 25 % of eye width.

## Tuning
- **Calibrate** (Settings): look at the camera lens and click. This sets your personal "looking at
  the lens" baseline, which matters most if the webcam sits above the screen.
- **Intensity**: 35 % (Gentle) is subtle; 60-80 % is better if you read far from the lens.
- **Correct after**: lower it to react faster, raise it to ignore longer glances.
- Test offline on a recording: `python main.py --video call.mp4 -o fixed.mp4`.

## Honest limits
- A 2D iris shift works for small-to-moderate angles. Reading a phone held very low or a monitor far
  to the side exceeds what looks believable, so the head-turn guard simply switches correction off.
- Good, even front lighting improves iris tracking; glasses glare and strong side light can hurt it.
- v1.0 runs on CPU. A learned gaze-redirection network (see the roadmap) would look better at large angles.

## Roadmap
1. Learned gaze redirection (GPU/ONNX) for large angles
2. Per-reading-situation presets (phone / second monitor / notes)
3. System-tray mode, hotkey toggle, auto-start with meetings
4. Packaged installers (PyInstaller)

## Packaging for Windows (.exe and installer)
1. Install 64-bit Python 3.11 or 3.12 and [Inno Setup 6](https://jrsoftware.org/isinfo.php) (for the installer).
2. Run `build.bat` from this folder. It creates an isolated `.venv-build`, installs runtime/build dependencies, downloads and validates the face-landmark model, checks runtime imports, and builds the one-folder app. Internet is required during the first build if the model is not already present.
3. Output: `dist\FocusCamAI\FocusCamAI.exe`. Test the complete `dist\FocusCamAI` folder on a clean Windows x64 machine before distribution.
4. Optional installer: open `installer.iss` in Inno Setup 6 and Compile. Result: `installer_output\FocusCamAI-Setup-1.0.1-x64.exe`.
5. The installer includes the complete PyInstaller folder, including Qt plugins, native libraries, and the face model. Users do not need Python installed. Virtual-camera output still requires a compatible virtual-camera driver such as OBS Virtual Camera.
6. **Sign it before sharing.** Code signing improves publisher trust and reduces Smart App Control warnings. If the executable fails during diagnosis, temporarily set `console=True` in `focuscam.spec`.

## Files
`main.py` entry point, `focuscam.spec` / `build.bat` / `installer.iss` packaging, `app.py` UI, `engine.py` tracking + correction + virtual camera,
`tests.py` synthetic tests (`python tests.py`).
