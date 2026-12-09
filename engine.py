"""FocusCam AI engine: face/iris tracking, gaze estimation, natural gaze correction.

Pipeline per frame:
  1. FaceTracker       -> 478 face-mesh landmarks (incl. iris)
  2. eye_geometry      -> per-eye iris offset from the eye centre (gaze proxy)
  3. SustainGate       -> only correct *sustained* off-camera gaze, never brief glances
  4. warp_eye          -> rigid iris shift inside the eye opening, blink-safe, feathered
"""
from __future__ import annotations

import json
import math
import time
import urllib.request
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import cv2
import numpy as np

APP_DIR = Path.home() / ".focuscam"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
MODEL_PATH = APP_DIR / "face_landmarker.task"
SETTINGS_PATH = APP_DIR / "settings.json"


# --------------------------------------------------------------------------- settings
@dataclass
class Settings:
    camera_index: int = 0
    width: int = 1280
    height: int = 720
    fps: int = 30
    correction_enabled: bool = True
    intensity: float = 0.35          # 0..1, how far the iris is moved toward the lens
    sustain_s: float = 0.7           # off-camera time before correction fades in
    ramp_in_s: float = 0.30
    ramp_out_s: float = 0.15
    gaze_thresh_x: float = 0.06      # iris offset (fraction of eye width) = "off camera"
    gaze_thresh_y: float = 0.04
    max_yaw: float = 0.22            # head turned further than this -> don't fake it
    base_gx: float = 0.0             # calibration: your "looking at the lens" offset
    base_gy: float = 0.0
    use_virtual_cam: bool = True
    mirror_preview: bool = True
    show_corrected_preview: bool = False

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(SETTINGS_PATH.read_text())
            known = {f.name for f in fields(cls)}
            for k, v in data.items():
                if k in known:
                    setattr(s, k, v)
        except Exception:
            pass
        return s


def strength_label(intensity: float) -> str:
    if intensity <= 0.2:
        return "Subtle"
    if intensity <= 0.5:
        return "Gentle"
    if intensity <= 0.75:
        return "Balanced"
    return "Strong"


# --------------------------------------------------------------------------- landmarks
@dataclass(frozen=True)
class EyeIdx:
    outer: int
    inner: int
    upper: int
    lower: int
    iris: int
    ring: tuple
    contour: tuple


RIGHT_EYE = EyeIdx(
    outer=33, inner=133, upper=159, lower=145, iris=468, ring=(469, 470, 471, 472),
    contour=(33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7),
)
LEFT_EYE = EyeIdx(
    outer=263, inner=362, upper=386, lower=374, iris=473, ring=(474, 475, 476, 477),
    contour=(263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249),
)
NOSE_TIP, CHEEK_L, CHEEK_R = 1, 234, 454


def ensure_model() -> Path:
    """Return the face-landmarker model path. Prefers a copy shipped with the app
    (models/ next to the code, or inside a PyInstaller bundle); otherwise downloads
    it once (about 4 MB) into ~/.focuscam."""
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    bundled = base / "models" / "face_landmarker.task"
    if bundled.exists() and bundled.stat().st_size > 1_000_000:
        return bundled
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 1_000_000:
        return MODEL_PATH
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".part")
    urllib.request.urlretrieve(MODEL_URL, tmp)
    tmp.replace(MODEL_PATH)
    return MODEL_PATH


class FaceTracker:
    """MediaPipe FaceLandmarker (Tasks API) returning pixel-space landmarks."""

    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(ensure_model())),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._ts = 0

    def process(self, bgr: np.ndarray, now: float) -> np.ndarray | None:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        self._ts = max(self._ts + 1, int(now * 1000))
        res = self._lm.detect_for_video(img, self._ts)
        if not res.face_landmarks:
            return None
        pts = res.face_landmarks[0]
        if len(pts) < 478:      # iris landmarks missing
            return None
        return np.array([[p.x * w, p.y * h] for p in pts], dtype=np.float32)

    def close(self) -> None:
        self._lm.close()


# --------------------------------------------------------------------------- gaze maths
@dataclass
class EyeGeo:
    iris: np.ndarray
    center: np.ndarray
    width: float
    openness: float
    iris_r: float
    gx: float            # iris offset along the eye axis / eye width (image +x = user's left)
    gy: float            # iris offset downward / eye width
    contour: np.ndarray


def eye_geometry(pts: np.ndarray, idx: EyeIdx) -> EyeGeo:
    a, b = pts[idx.outer], pts[idx.inner]
    if a[0] > b[0]:
        a, b = b, a
    w = float(np.linalg.norm(b - a)) + 1e-6
    u = (b - a) / w
    n = np.array([-u[1], u[0]], dtype=np.float32)       # points down in image space
    up, lo = pts[idx.upper], pts[idx.lower]
    lid_mid = (up + lo) / 2
    center = a + u * (w / 2) + n * float(np.dot(lid_mid - a, n))
    iris = pts[idx.iris]
    off = iris - center
    iris_r = float(np.mean(np.linalg.norm(pts[list(idx.ring)] - iris, axis=1)))
    return EyeGeo(
        iris=iris.copy(), center=center.astype(np.float32), width=w,
        openness=float(abs(np.dot(lo - up, n))) / w, iris_r=max(iris_r, 2.0),
        gx=float(np.dot(off, u)) / w, gy=float(np.dot(off, n)) / w,
        contour=pts[list(idx.contour)].copy(),
    )


def head_yaw(pts: np.ndarray) -> float:
    left, right, nose = pts[CHEEK_L], pts[CHEEK_R], pts[NOSE_TIP]
    return float((nose[0] - (left[0] + right[0]) / 2) / (abs(right[0] - left[0]) + 1e-6))


def smoothstep(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class SustainGate:
    """Correction weight 0..1. Rises only after gaze has been off-camera for
    `sustain_s`; falls quickly when you look back. Short glances never trigger it."""

    def __init__(self) -> None:
        self.off_time = 0.0
        self.weight = 0.0

    def reset(self) -> None:
        self.off_time = 0.0
        self.weight = 0.0

    def update(self, off_camera: bool, can_correct: bool, dt: float, s: Settings) -> float:
        self.off_time = self.off_time + dt if off_camera else max(0.0, self.off_time - dt * 3)
        target = 1.0 if (self.off_time >= s.sustain_s and can_correct) else 0.0
        rate = dt / (s.ramp_in_s if target > self.weight else s.ramp_out_s)
        if target > self.weight:
            self.weight = min(target, self.weight + rate)
        else:
            self.weight = max(target, self.weight - rate)
        return smoothstep(self.weight)


# --------------------------------------------------------------------------- correction
def warp_eye(frame: np.ndarray, geo: EyeGeo, shift: np.ndarray) -> None:
    """Rigidly move the iris by `shift` px inside the eye opening (in place).

    Displacement field is flat over the iris disc (so it stays round) and fades
    out over one more iris radius. The result is blended through the *current*
    eyelid polygon, so lids, lashes and blinks are never distorted.
    """
    fh, fw = frame.shape[:2]
    pad = geo.width * 0.35
    x0 = int(max(geo.contour[:, 0].min() - pad, 0))
    y0 = int(max(geo.contour[:, 1].min() - pad, 0))
    x1 = int(min(geo.contour[:, 0].max() + pad, fw))
    y1 = int(min(geo.contour[:, 1].max() + pad, fh))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return
    roi = frame[y0:y1, x0:x1]
    h, w = roi.shape[:2]
    gxs, gys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    ic = geo.iris - np.array([x0, y0], dtype=np.float32)
    r = np.sqrt((gxs - ic[0]) ** 2 + (gys - ic[1]) ** 2)
    R = geo.iris_r
    t = np.clip((r - R) / R, 0, 1)
    falloff = 1 - t * t * (3 - 2 * t)
    map_x = gxs - shift[0] * falloff
    map_y = gys - shift[1] * falloff
    warped = cv2.remap(roi, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    poly = geo.contour - np.array([x0, y0], dtype=np.float32)
    c = poly.mean(axis=0)
    poly = c + (poly - c) * 0.94
    mask = np.zeros((h, w), np.float32)
    cv2.fillPoly(mask, [np.round(poly).astype(np.int32)], 1.0)
    k = max(3, int(geo.width * 0.12) // 2 * 2 + 1)
    mask = cv2.GaussianBlur(mask, (k, k), 0)[..., None]
    roi[:] = (roi * (1 - mask) + warped * mask).astype(np.uint8)


class FocusCamProcessor:
    """Frame in -> (frame out, status). Pass tracker=None to disable detection."""

    def __init__(self, settings: Settings, tracker=None) -> None:
        self.s = settings
        self.tracker = tracker
        self.gate = SustainGate()
        self._last = None
        self._sgx = self._sgy = None        # smoothed raw gaze

    def calibrate(self) -> bool:
        """Call while looking straight at the camera lens."""
        if self._sgx is None:
            return False
        self.s.base_gx, self.s.base_gy = float(self._sgx), float(self._sgy)
        self.s.save()
        return True

    def process(self, frame: np.ndarray, now: float | None = None):
        now = time.monotonic() if now is None else now
        dt = 1 / 30 if self._last is None else min(max(now - self._last, 0.001), 0.25)
        self._last = now
        s = self.s
        status = dict(face=False, label="No face detected", weight=0.0, correcting=False, gx=0.0, gy=0.0)

        pts = self.tracker.process(frame, now) if self.tracker is not None else None
        if pts is None:
            self.gate.reset()
            self._sgx = self._sgy = None
            return frame, status

        right, left = eye_geometry(pts, RIGHT_EYE), eye_geometry(pts, LEFT_EYE)
        gx, gy = (right.gx + left.gx) / 2, (right.gy + left.gy) / 2
        if self._sgx is None:
            self._sgx, self._sgy = gx, gy
        else:
            self._sgx += 0.4 * (gx - self._sgx)
            self._sgy += 0.4 * (gy - self._sgy)

        dx = (self._sgx - s.base_gx) / s.gaze_thresh_x
        dy = (self._sgy - s.base_gy) / s.gaze_thresh_y
        off = dx * dx + dy * dy > 1.0
        yaw = head_yaw(pts)
        turned = abs(yaw) > s.max_yaw

        if turned:
            label = "Head turned"
        elif not off:
            label = "Camera-facing"
        elif abs(dx) >= abs(dy):
            label = "Looking left" if dx > 0 else "Looking right"   # user's left = image +x
        else:
            label = "Looking down" if dy > 0 else "Looking up"

        weight = self.gate.update(off, not turned and s.correction_enabled, dt, s)
        status.update(face=True, label=label, gx=dx, gy=dy)

        if weight > 0.01:
            out = frame.copy()
            for geo in (right, left):
                lid_gate = smoothstep((geo.openness - 0.10) / 0.06)      # no warping during blinks
                eff = s.intensity * weight * lid_gate
                shift = (geo.center - geo.iris) * eff
                shift[1] *= 0.7                                          # vertical shifts look odd; soften
                cap = geo.width * 0.25
                mag = float(np.hypot(*shift))
                if mag > cap:
                    shift *= cap / mag
                if mag > 0.05:
                    warp_eye(out, geo, shift)
            status.update(weight=weight, correcting=True)
            return out, status
        status.update(weight=weight)
        return frame, status


# --------------------------------------------------------------------------- virtual camera
class VirtualCam:
    """Wraps pyvirtualcam. Needs OBS Virtual Camera (Win/macOS) or v4l2loopback (Linux)."""

    def __init__(self) -> None:
        self.cam = None
        self.error = ""

    def send(self, frame_bgr: np.ndarray, fps: int = 30) -> bool:
        try:
            if self.cam is None:
                import pyvirtualcam
                h, w = frame_bgr.shape[:2]
                self.cam = pyvirtualcam.Camera(width=w, height=h, fps=fps, fmt=pyvirtualcam.PixelFormat.BGR)
            self.cam.send(frame_bgr)
            return True
        except Exception as exc:        # driver missing, device busy, ...
            self.error = str(exc)
            self.close()
            return False

    @property
    def device(self) -> str:
        return getattr(self.cam, "device", "") if self.cam else ""

    def close(self) -> None:
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
