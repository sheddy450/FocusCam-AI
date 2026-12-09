"""FocusCam AI entry point.

  python main.py                          launch the desktop app
  python main.py --video in.mp4 -o out.mp4   run the correction on a recorded video (for tuning)
"""
import argparse
import sys


def process_video(src: str, dst: str) -> None:
    import cv2
    from engine import FaceTracker, FocusCamProcessor, Settings

    s = Settings.load()
    s.use_virtual_cam = False
    proc = FocusCamProcessor(s, FaceTracker())
    cap = cv2.VideoCapture(src)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    out = cv2.VideoWriter(dst, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    i = corrected = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        res, st = proc.process(frame, now=i / fps)
        corrected += st["correcting"]
        out.write(res)
        i += 1
    cap.release(); out.release()
    print(f"{i} frames written to {dst}; correction active on {corrected} of them")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--video")
    ap.add_argument("-o", "--out", default="focuscam_out.mp4")
    a = ap.parse_args()
    if a.video:
        process_video(a.video, a.out)
    else:
        from app import run
        sys.exit(run())
