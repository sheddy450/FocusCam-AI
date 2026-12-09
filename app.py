"""FocusCam AI desktop app (PySide6)."""
from __future__ import annotations

import sys
import time

import cv2
from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from engine import FaceTracker, FocusCamProcessor, Settings, VirtualCam, strength_label

QSS = """
* { font-family: 'Segoe UI', 'SF Pro Text', 'Inter', sans-serif; color: #f1f5f9; }
QWidget#root { background: #0b0f17; }
QFrame#card { background: #161c2a; border: 1px solid #222b3d; border-radius: 18px; }
QFrame#panel { background: #212a3c; border-radius: 14px; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#muted { color: #94a3b8; font-size: 13px; }
QLabel#value { font-size: 19px; font-weight: 600; }
QLabel#pct { font-size: 19px; font-weight: 600; }
QLabel#badge { background: #123626; color: #34d399; border-radius: 10px; padding: 4px 12px; font-size: 13px; }
QLabel#badge[off="true"] { background: #2a2f3d; color: #94a3b8; }
QPushButton#toggleBadge { background: #123626; color: #34d399; border: none; border-radius: 10px; padding: 4px 12px; font-size: 13px; }
QPushButton#toggleBadge[off="true"] { background: #2a2f3d; color: #94a3b8; }
QPushButton#link { background: transparent; border: none; color: #e2e8f0; font-size: 13px; text-align: left; padding: 0; }
QPushButton#start { background: #2a8a60; border: none; border-radius: 14px; padding: 18px; font-size: 16px; font-weight: 600; }
QPushButton#start:hover { background: #31a071; }
QPushButton#start[running="true"] { background: #8a2a3a; }
QPushButton#secondary { background: #212a3c; border: none; border-radius: 14px; padding: 18px; font-size: 16px; }
QPushButton#secondary:hover { background: #2a354b; }
QSlider::groove:horizontal { height: 8px; background: #3a4458; border-radius: 4px; }
QSlider::sub-page:horizontal { background: #60a5fa; border-radius: 4px; }
QSlider::handle:horizontal { background: #e2e8f0; width: 18px; margin: -6px 0; border-radius: 9px; }
QDialog { background: #161c2a; }
QCheckBox { spacing: 8px; }
QSpinBox { background: #212a3c; border: 1px solid #333e55; border-radius: 8px; padding: 4px 8px; }
QPushButton { background: #2a354b; border: none; border-radius: 10px; padding: 8px 14px; }
"""


# --------------------------------------------------------------------------- worker
class Worker(QThread):
    preview = Signal(QImage)
    status = Signal(dict)
    info = Signal(str)
    failed = Signal(str)
    vcam = Signal(str)

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.s = settings
        self.proc: FocusCamProcessor | None = None
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        s = self.s
        try:
            self.info.emit("Loading face model…")
            tracker = FaceTracker()          # downloads the model on first run
        except Exception as exc:
            self.failed.emit(f"Could not start face tracking.\n\n{type(exc).__name__}: {exc}\n\n"
                             "If the error mentions a download or network, check your internet "
                             "connection (first launch only). Otherwise a required library may be "
                             "missing or blocked by Windows.")
            return
        self.proc = FocusCamProcessor(s, tracker)

        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
        cap = cv2.VideoCapture(s.camera_index, backend)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, s.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, s.height)
        cap.set(cv2.CAP_PROP_FPS, s.fps)
        if not cap.isOpened():
            tracker.close()
            self.failed.emit(f"Could not open camera {s.camera_index}. Close other apps using it, "
                             "or pick another camera in Settings.")
            return

        vcam = VirtualCam()
        vcam_state = ""
        misses = 0
        try:
            while not self._stop:
                ok, frame = cap.read()
                if not ok:
                    misses += 1
                    if misses > 60:
                        self.failed.emit("The camera stopped sending frames.")
                        break
                    time.sleep(0.02)
                    continue
                misses = 0
                out, st = self.proc.process(frame)

                if s.use_virtual_cam:
                    ok_v = vcam.send(out, s.fps)
                    new = f"Virtual camera: {vcam.device}" if ok_v else "Virtual camera unavailable"
                    if not ok_v and vcam.error:
                        new += f" ({vcam.error[:80]})"
                    if new != vcam_state:
                        vcam_state = new
                        self.vcam.emit(new)
                elif vcam.cam is not None:
                    vcam.close()
                    self.vcam.emit("")
                    vcam_state = ""

                show = out if s.show_corrected_preview else frame
                if s.mirror_preview:
                    show = cv2.flip(show, 1)
                h, w = show.shape[:2]
                small = cv2.resize(show, (640, int(640 * h / w)), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                qh, qw = rgb.shape[:2]
                self.preview.emit(QImage(rgb.data, qw, qh, 3 * qw, QImage.Format_RGB888).copy())
                self.status.emit(st)
        finally:
            cap.release()
            vcam.close()
            tracker.close()


# --------------------------------------------------------------------------- widgets
class PreviewLabel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.pix: QPixmap | None = None
        self.setMinimumHeight(230)

    def set_image(self, img: QImage | None) -> None:
        self.pix = QPixmap.fromImage(img) if img is not None else None
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#0f1420"))
        if self.pix is None:
            p.setPen(QColor("#64748b"))
            p.drawText(self.rect(), Qt.AlignCenter, "Camera preview")
            return
        scaled = self.pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)


def panel() -> QFrame:
    f = QFrame()
    f.setObjectName("panel")
    return f


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, get_proc, parent=None) -> None:
        super().__init__(parent)
        self.s, self.get_proc = settings, get_proc
        self.setWindowTitle("FocusCam settings")
        form = QFormLayout(self)

        self.cam = QSpinBox(); self.cam.setRange(0, 9); self.cam.setValue(settings.camera_index)
        form.addRow("Camera index (restart camera to apply)", self.cam)

        self.sustain = QSlider(Qt.Horizontal); self.sustain.setRange(3, 25)
        self.sustain.setValue(int(settings.sustain_s * 10))
        self.sustain_lbl = QLabel(f"{settings.sustain_s:.1f} s")
        self.sustain.valueChanged.connect(lambda v: self.sustain_lbl.setText(f"{v / 10:.1f} s"))
        row = QHBoxLayout(); row.addWidget(self.sustain); row.addWidget(self.sustain_lbl)
        form.addRow("Correct after looking away for", row)

        self.vcam = QCheckBox("Send video to virtual camera (Zoom / Teams / Meet)")
        self.vcam.setChecked(settings.use_virtual_cam); form.addRow(self.vcam)
        self.mirror = QCheckBox("Mirror my preview (output is never mirrored)")
        self.mirror.setChecked(settings.mirror_preview); form.addRow(self.mirror)

        self.cal = QPushButton("Calibrate: look at the camera lens, then click")
        self.cal.clicked.connect(self.calibrate)
        form.addRow(self.cal)
        self.cal_lbl = QLabel(""); self.cal_lbl.setObjectName("muted"); form.addRow(self.cal_lbl)

        ok = QPushButton("Save"); ok.clicked.connect(self.accept); form.addRow(ok)

    def calibrate(self) -> None:
        proc = self.get_proc()
        if proc is not None and proc.calibrate():
            self.cal_lbl.setText("Calibrated to your current gaze.")
        else:
            self.cal_lbl.setText("Start the camera and keep your face in view first.")

    def apply(self) -> None:
        s = self.s
        s.camera_index = self.cam.value()
        s.sustain_s = self.sustain.value() / 10
        s.use_virtual_cam = self.vcam.isChecked()
        s.mirror_preview = self.mirror.isChecked()
        s.save()


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("FocusCam AI")
        self.setMinimumWidth(430)
        self.s = Settings.load()
        self.worker: Worker | None = None
        self._vcam_text = ""

        outer = QVBoxLayout(self); outer.setContentsMargins(14, 14, 14, 14)
        card = QFrame(); card.setObjectName("card"); outer.addWidget(card)
        col = QVBoxLayout(card); col.setContentsMargins(16, 16, 16, 16); col.setSpacing(12)

        # header
        head = QHBoxLayout()
        icon = QLabel("◉"); icon.setStyleSheet("font-size: 26px; color: #60a5fa;")
        title = QLabel("FocusCam AI"); title.setObjectName("title")
        self.badge = QLabel("Camera off"); self.badge.setObjectName("badge"); self.badge.setProperty("off", True)
        head.addWidget(icon); head.addWidget(title); head.addStretch()
        head.addWidget(self.badge, 0, Qt.AlignVCenter)
        col.addLayout(head)

        # preview
        pv = panel(); pvl = QVBoxLayout(pv); pvl.setContentsMargins(10, 10, 10, 10)
        self.preview = PreviewLabel(); pvl.addWidget(self.preview)
        cap = QHBoxLayout()
        self.src_btn = QPushButton(); self.src_btn.setObjectName("link"); self.src_btn.setCursor(Qt.PointingHandCursor)
        self.src_btn.clicked.connect(self.toggle_preview_source)
        self.src_note = QLabel("Preview only"); self.src_note.setObjectName("muted")
        cap.addWidget(self.src_btn); cap.addStretch(); cap.addWidget(self.src_note)
        pvl.addLayout(cap)
        col.addWidget(pv)

        # gaze + strength
        row = QHBoxLayout(); row.setSpacing(12)
        self.gaze_val = self._stat(row, "Gaze direction", "—")
        self.str_val = self._stat(row, "Correction strength", strength_label(self.s.intensity))
        col.addLayout(row)

        # natural correction
        nc = panel(); ncl = QVBoxLayout(nc); ncl.setContentsMargins(16, 14, 16, 14); ncl.setSpacing(6)
        top = QHBoxLayout()
        t = QLabel("Natural correction"); t.setStyleSheet("font-size: 17px; font-weight: 600;")
        self.enable_btn = QPushButton(); self.enable_btn.setObjectName("toggleBadge")
        self.enable_btn.setCursor(Qt.PointingHandCursor); self.enable_btn.clicked.connect(self.toggle_enabled)
        top.addWidget(t); top.addStretch(); top.addWidget(self.enable_btn)
        ncl.addLayout(top)
        d = QLabel("Preserve blinking and natural eye movement."); d.setObjectName("muted"); ncl.addWidget(d)
        r2 = QHBoxLayout(); r2.addWidget(QLabel("Correction intensity")); r2.addStretch()
        self.pct = QLabel(); self.pct.setObjectName("pct"); r2.addWidget(self.pct)
        ncl.addLayout(r2)
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 100)
        self.slider.setValue(int(self.s.intensity * 100))
        self.slider.valueChanged.connect(self.on_intensity)
        ncl.addWidget(self.slider)
        col.addWidget(nc)

        # buttons
        br = QHBoxLayout(); br.setSpacing(12)
        self.start_btn = QPushButton("▶  Start camera"); self.start_btn.setObjectName("start")
        self.start_btn.clicked.connect(self.toggle_camera)
        st = QPushButton("⚙  Settings"); st.setObjectName("secondary"); st.clicked.connect(self.open_settings)
        br.addWidget(self.start_btn); br.addWidget(st)
        col.addLayout(br)

        self.footer = QLabel(""); self.footer.setObjectName("muted"); self.footer.setWordWrap(True)
        col.addWidget(self.footer)

        self.on_intensity(self.slider.value())
        self.refresh_toggles()

    def _stat(self, row: QHBoxLayout, label: str, value: str) -> QLabel:
        p = panel(); l = QVBoxLayout(p); l.setContentsMargins(14, 12, 14, 12); l.setSpacing(4)
        a = QLabel(label); a.setObjectName("muted"); v = QLabel(value); v.setObjectName("value")
        l.addWidget(a); l.addWidget(v); row.addWidget(p)
        return v

    # ---- state helpers
    def refresh_toggles(self) -> None:
        on = self.s.correction_enabled
        self.enable_btn.setText("Enabled" if on else "Disabled")
        self.enable_btn.setProperty("off", not on); repolish(self.enable_btn)
        self.src_btn.setText("Corrected output" if self.s.show_corrected_preview else "Original camera")

    def toggle_enabled(self) -> None:
        self.s.correction_enabled = not self.s.correction_enabled
        self.refresh_toggles(); self.s.save()

    def toggle_preview_source(self) -> None:
        self.s.show_corrected_preview = not self.s.show_corrected_preview
        self.refresh_toggles(); self.s.save()

    def on_intensity(self, v: int) -> None:
        self.s.intensity = v / 100
        self.pct.setText(f"{v}%")
        self.str_val.setText(strength_label(self.s.intensity))
        self.s.save()

    def set_badge(self, text: str, on: bool) -> None:
        self.badge.setText(text); self.badge.setProperty("off", not on); repolish(self.badge)

    # ---- camera
    def toggle_camera(self) -> None:
        if self.worker is not None:
            self.stop_camera()
        else:
            self.start_camera()

    def start_camera(self) -> None:
        self.worker = Worker(self.s)
        self.worker.preview.connect(self.preview.set_image)
        self.worker.status.connect(self.on_status)
        self.worker.info.connect(lambda m: self.footer.setText(m))
        self.worker.vcam.connect(self.on_vcam)
        self.worker.failed.connect(self.on_failed)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()
        self.start_btn.setText("■  Stop camera"); self.start_btn.setProperty("running", True); repolish(self.start_btn)
        self.set_badge("Starting…", False)

    def stop_camera(self) -> None:
        if self.worker is not None:
            self.worker.stop(); self.worker.wait(3000)

    def on_finished(self) -> None:
        self.worker = None
        self.start_btn.setText("▶  Start camera"); self.start_btn.setProperty("running", False); repolish(self.start_btn)
        self.set_badge("Camera off", False)
        self.preview.set_image(None); self.gaze_val.setText("—"); self.footer.setText("")

    def on_failed(self, msg: str) -> None:
        QMessageBox.warning(self, "FocusCam AI", msg)

    def on_vcam(self, text: str) -> None:
        self._vcam_text = text; self.footer.setText(text)

    def on_status(self, st: dict) -> None:
        self.set_badge("Camera connected", True)
        self.gaze_val.setText(st["label"])
        if st.get("correcting"):
            self.src_note.setText(f"Correcting · {int(st['weight'] * 100)}%")
        else:
            self.src_note.setText("Preview only")

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.s, lambda: self.worker.proc if self.worker else None, self)
        if dlg.exec():
            dlg.apply()

    def closeEvent(self, e) -> None:
        self.stop_camera(); super().closeEvent(e)


def run() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    w = MainWindow(); w.show()
    return app.exec()
