"""Face detection and alignment.

Primary detector: OpenCV YuNet (a validated, lightweight CNN face detector,
shipped as an ONNX model with OpenCV Zoo, Apache-2.0). Fallback: OpenCV's
bundled Haar cascade when the YuNet model file is missing. RetinaFace is listed
as an alternative in the design documents; no RetinaFace weights are bundled.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

DEFAULT_MODEL = Path(__file__).resolve().parent / "models" / "face_detection_yunet_2023mar.onnx"


@dataclass
class FaceDetection:
    box: tuple[float, float, float, float]  # x, y, width, height in pixels
    confidence: float
    landmarks: np.ndarray | None  # (5, 2): right eye, left eye, nose, right mouth, left mouth
    backend: str
    frame_width: int
    frame_height: int

    def normalized_box(self) -> dict:
        x, y, w, h = self.box
        fw = max(1, self.frame_width)
        fh = max(1, self.frame_height)
        return {
            "x": round(x / fw, 5),
            "y": round(y / fh, 5),
            "w": round(w / fw, 5),
            "h": round(h / fh, 5),
        }

    def area(self) -> float:
        return max(self.box[2], 0.0) * max(self.box[3], 0.0)


class FaceDetector:
    def __init__(
        self,
        model_path: str | Path | None = None,
        score_threshold: float = 0.6,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
        prefer_yunet: bool = True,
    ):
        self._lock = threading.Lock()
        self.backend = "haar"
        self._yunet = None
        self._haar = None
        path = Path(model_path) if model_path else DEFAULT_MODEL
        if prefer_yunet and path.is_file() and hasattr(cv2, "FaceDetectorYN"):
            try:
                self._yunet = cv2.FaceDetectorYN.create(
                    str(path), "", (320, 320), score_threshold, nms_threshold, top_k
                )
                self.backend = "yunet"
            except Exception:
                self._yunet = None
        if self._yunet is None:
            cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            self._haar = cv2.CascadeClassifier(str(cascade_path))
            if self._haar.empty():
                raise RuntimeError("No face detector is available (YuNet model and Haar cascade missing)")

    def detect(self, frame_bgr: np.ndarray, max_faces: int = 5) -> list[FaceDetection]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []
        h, w = frame_bgr.shape[:2]
        if h < 20 or w < 20:
            return []
        faces: list[FaceDetection] = []
        with self._lock:
            if self._yunet is not None:
                self._yunet.setInputSize((w, h))
                try:
                    _, detections = self._yunet.detect(frame_bgr)
                except cv2.error:
                    detections = None
                if detections is not None:
                    for row in detections:
                        x, y, bw, bh = [float(v) for v in row[:4]]
                        conf = float(row[14])
                        landmarks = np.asarray(row[4:14], dtype=np.float32).reshape(5, 2)
                        faces.append(
                            FaceDetection(
                                box=_clip_box(x, y, bw, bh, w, h),
                                confidence=conf,
                                landmarks=landmarks,
                                backend="yunet",
                                frame_width=w,
                                frame_height=h,
                            )
                        )
            elif self._haar is not None:
                gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
                boxes = self._haar.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
                for (x, y, bw, bh) in boxes:
                    faces.append(
                        FaceDetection(
                            box=(float(x), float(y), float(bw), float(bh)),
                            confidence=0.5,
                            landmarks=None,
                            backend="haar",
                            frame_width=w,
                            frame_height=h,
                        )
                    )
        faces.sort(key=lambda f: f.area(), reverse=True)
        return faces[:max_faces]


def _clip_box(x: float, y: float, w: float, h: float, frame_w: int, frame_h: int) -> tuple[float, float, float, float]:
    x1 = max(0.0, min(x, frame_w - 1.0))
    y1 = max(0.0, min(y, frame_h - 1.0))
    x2 = max(x1 + 1.0, min(x + max(w, 1.0), float(frame_w)))
    y2 = max(y1 + 1.0, min(y + max(h, 1.0), float(frame_h)))
    return (round(x1, 2), round(y1, 2), round(x2 - x1, 2), round(y2 - y1, 2))


def align_face(frame_bgr: np.ndarray, face: FaceDetection, output_size: int = 160, margin: float = 0.32) -> np.ndarray | None:
    """Level the eyes and crop a square face region around the detected box."""
    frame_h, frame_w = frame_bgr.shape[:2]
    x, y, w, h = face.box
    cx, cy = x + w / 2.0, y + h / 2.0
    rotated = frame_bgr
    angle = 0.0
    if face.landmarks is not None:
        right_eye, left_eye = face.landmarks[0], face.landmarks[1]
        if np.all(right_eye > 0) and np.all(left_eye > 0):
            dx, dy = float(left_eye[0] - right_eye[0]), float(left_eye[1] - right_eye[1])
            if abs(dx) > 1e-3:
                angle = float(np.degrees(np.arctan2(dy, dx)))
                if abs(angle) > 25.0:
                    angle = 0.0
    if abs(angle) > 0.3:
        rot = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
        rotated = cv2.warpAffine(frame_bgr, rot, (frame_w, frame_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

    side = max(w, h) * (1.0 + 2.0 * margin)
    x1, y1 = int(round(cx - side / 2.0)), int(round(cy - side / 2.0))
    x2, y2 = int(round(cx + side / 2.0)), int(round(cy + side / 2.0))
    pad_l, pad_t = max(0, -x1), max(0, -y1)
    pad_r, pad_b = max(0, x2 - frame_w), max(0, y2 - frame_h)
    x1c, y1c, x2c, y2c = max(0, x1), max(0, y1), min(frame_w, x2), min(frame_h, y2)
    if x2c - x1c < 16 or y2c - y1c < 16:
        return None
    crop = rotated[y1c:y2c, x1c:x2c]
    if pad_l or pad_t or pad_r or pad_b:
        crop = cv2.copyMakeBorder(crop, pad_t, pad_b, pad_l, pad_r, cv2.BORDER_REFLECT_101)
    if crop.size == 0:
        return None
    interp = cv2.INTER_AREA if crop.shape[0] > output_size else cv2.INTER_LINEAR
    return cv2.resize(crop, (output_size, output_size), interpolation=interp)
