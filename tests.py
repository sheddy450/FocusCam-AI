"""Synthetic tests for the FocusCam engine (no webcam or model download needed)."""
import numpy as np
import cv2

from engine import (LEFT_EYE, RIGHT_EYE, FocusCamProcessor, Settings, SustainGate,
                    eye_geometry)

W, H = 640, 480
EYES = {"R": dict(idx=RIGHT_EYE, a=(230, 200), b=(290, 200)),
        "L": dict(idx=LEFT_EYE, a=(410, 200), b=(350, 200))}   # a=outer, b=inner


def make_pts(gaze=(0.0, 0.0), open_px=8.0):
    """Landmarks for a face whose irises sit `gaze` (fraction of eye width) off centre."""
    pts = np.zeros((478, 2), np.float32)
    pts[1] = (325, 230); pts[234] = (150, 220); pts[454] = (500, 220)
    for e in EYES.values():
        i = e["idx"]
        a, b = np.array(e["a"], np.float32), np.array(e["b"], np.float32)
        c = (a + b) / 2
        pts[i.outer], pts[i.inner] = a, b
        pts[i.upper], pts[i.lower] = c + (0, -open_px), c + (0, open_px)
        left, right = (a, b) if a[0] < b[0] else (b, a)
        wdt = right[0] - left[0]
        iris = c + np.array([gaze[0] * wdt, gaze[1] * wdt], np.float32)
        pts[i.iris] = iris
        for k, (dx, dy) in zip(i.ring, [(7, 0), (-7, 0), (0, 7), (0, -7)]):
            pts[k] = iris + (dx, dy)
        cont = i.contour
        for j, k in enumerate(cont):          # ellipse around the eye opening
            ang = 2 * np.pi * j / len(cont)
            pts[k] = c + (np.cos(ang) * wdt / 2, np.sin(ang) * max(open_px, 1.0))
    return pts


def render(pts):
    img = np.full((H, W, 3), (150, 170, 205), np.uint8)       # skin (BGR)
    for e in EYES.values():
        i = e["idx"]
        poly = pts[list(i.contour)].astype(np.int32)
        cv2.fillPoly(img, [poly], (245, 245, 245))
        m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [poly], 255)
        circ = np.zeros((H, W), np.uint8)
        cv2.circle(circ, tuple(int(v) for v in pts[i.iris]), 7, 255, -1)
        img[(m > 0) & (circ > 0)] = (30, 40, 20)
    return img


def iris_x(img, eye):
    e = EYES[eye]; x0 = int(min(e["a"][0], e["b"][0])) - 10; x1 = int(max(e["a"][0], e["b"][0])) + 10
    dark = np.where(img[180:220, x0:x1].sum(axis=2) < 150)
    return x0 + dark[1].mean() if len(dark[1]) else None


class FakeTracker:
    def __init__(self): self.pts = make_pts()
    def process(self, frame, now): return self.pts


def run(proc, tr, pts, seconds, t0, fps=30):
    out = st = None
    for k in range(int(seconds * fps)):
        tr.pts = pts
        out, st = proc.process(render(pts), now=t0 + k / fps)
    return out, st, t0 + seconds


def main():
    # 1. geometry
    g = eye_geometry(make_pts(gaze=(0.10, 0.0)), RIGHT_EYE)
    assert abs(g.gx - 0.10) < 0.005, g.gx
    print("geometry ok: iris offset", round(g.gx, 3))

    # 2. gate: brief glance (0.4 s) never corrects; 1.5 s look-away does
    s = Settings(); s.intensity = 1.0
    tr = FakeTracker(); proc = FocusCamProcessor(s, tr)
    straight, away = make_pts(), make_pts(gaze=(0.12, 0.0))
    _, st, t = run(proc, tr, straight, 1.0, 0.0)
    assert st["label"] == "Camera-facing"
    _, st, t = run(proc, tr, away, 0.4, t)
    assert not st["correcting"], "brief glance must not be corrected"
    _, st, t = run(proc, tr, straight, 1.0, t)
    out, st, t = run(proc, tr, away, 1.6, t)
    assert st["correcting"] and st["weight"] > 0.9, st
    print("gate ok: glance ignored, sustained look-away corrected (weight %.2f)" % st["weight"])

    # 3. the iris actually moved toward the eye centre, and by about the right amount
    raw = render(away)
    for eye in "RL":
        e = EYES[eye]; centre = (e["a"][0] + e["b"][0]) / 2
        before, after = iris_x(raw, eye), iris_x(out, eye)
        print(f"  eye {eye}: iris x {before:.1f} -> {after:.1f} (eye centre {centre:.1f})")
        assert abs(after - centre) < abs(before - centre) - 3
    # pixels away from the eyes are untouched
    assert np.array_equal(raw[:150], out[:150]) and np.array_equal(raw[300:], out[300:])
    print("correction ok: iris recentred, rest of frame untouched")

    # 4. returns to normal after looking back
    _, st, t = run(proc, tr, straight, 1.0, t)
    assert not st["correcting"]
    print("release ok")

    # 5. blink: lids closed -> no warping
    s2 = Settings(); s2.intensity = 1.0; tr2 = FakeTracker(); p2 = FocusCamProcessor(s2, tr2)
    run(p2, tr2, away, 1.5, 0.0)
    blink = make_pts(gaze=(0.12, 0.0), open_px=1.0)
    out_b, st_b, _ = run(p2, tr2, blink, 0.1, 1.5)
    assert np.array_equal(out_b, render(blink)), "frame must be untouched while eyes are closed"
    print("blink ok: no distortion when lids are closed")

    # 6. head turned too far -> refuse to fake it
    s3 = Settings(); tr3 = FakeTracker(); p3 = FocusCamProcessor(s3, tr3)
    turned = make_pts(gaze=(0.12, 0.0)); turned[1] = (420, 230)
    _, st3, _ = run(p3, tr3, turned, 2.0, 0.0)
    assert st3["label"] == "Head turned" and not st3["correcting"]
    print("head-turn guard ok")

    # 7. no face
    p4 = FocusCamProcessor(Settings(), None)
    f, st4 = p4.process(render(straight), now=0.0)
    assert st4["label"] == "No face detected"
    print("no-face ok\nALL TESTS PASSED")

    cv2.imwrite("/tmp/claude-0/-home-claude/7e53eeba-0cac-51ea-ba7c-cab95c5ba443/scratchpad/before_after.png",
                np.hstack([raw[150:250, 200:450], out[150:250, 200:450]]))


if __name__ == "__main__":
    main()
