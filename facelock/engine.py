"""Face detection (YuNet) + recognition (SFace), 100% local via OpenCV."""
from dataclasses import dataclass, field
import cv2
import numpy as np
from .models import ensure_models
from .config import Config


@dataclass
class Observation:
    owner: bool = False
    owner_score: float = 0.0
    strangers: list = field(default_factory=list)  # [(x, y, w, h, score)]
    n_faces: int = 0


class FaceEngine:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        p = ensure_models()
        self.det = cv2.FaceDetectorYN.create(
            p["face_detection_yunet_2023mar.onnx"], "", (320, 320),
            score_threshold=0.85, nms_threshold=0.3, top_k=10)
        self.rec = cv2.FaceRecognizerSF.create(p["face_recognition_sface_2021dec.onnx"], "")

    def detect(self, frame):
        h, w = frame.shape[:2]
        scale = 640 / w if w > 640 else 1.0
        small = cv2.resize(frame, (int(w * scale), int(h * scale))) if scale != 1.0 else frame
        self.det.setInputSize((small.shape[1], small.shape[0]))
        _, faces = self.det.detect(small)
        if faces is None:
            return small, []
        return small, list(faces)

    def embed(self, small, face) -> np.ndarray:
        feat = self.rec.feature(self.rec.alignCrop(small, face))
        feat = feat.flatten().astype(np.float32)
        return feat / (np.linalg.norm(feat) + 1e-9)

    @staticmethod
    def similarity(feat, owner_feats: np.ndarray) -> float:
        """Best cosine similarity against any enrolled owner sample."""
        return float(np.max(owner_feats @ feat))

    def observe(self, frame, owner_feats: np.ndarray) -> Observation:
        small, faces = self.detect(frame)
        obs = Observation(n_faces=len(faces))
        best = 0.0
        for f in faces:
            score = self.similarity(self.embed(small, f), owner_feats)
            best = max(best, score)
            x, y, w, h = (float(v) for v in f[:4])
            if score >= self.cfg.match_threshold:
                obs.owner = True
            elif min(w, h) >= self.cfg.min_face_px:
                obs.strangers.append((x, y, w, h, score))
        obs.owner_score = best
        return obs
