"""Fetch the two small ONNX models from the official OpenCV Zoo (one time)."""
import urllib.request
from .config import MODELS

BASE = "https://github.com/opencv/opencv_zoo/raw/main/models"
FILES = {
    "face_detection_yunet_2023mar.onnx": f"{BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": f"{BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}


def ensure_models() -> dict:
    MODELS.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, url in FILES.items():
        p = MODELS / name
        if not p.exists() or p.stat().st_size < 100_000:
            print(f"Downloading {name} ...")
            urllib.request.urlretrieve(url, p)
            if p.stat().st_size < 100_000:
                p.unlink()
                raise RuntimeError(f"Download of {name} looks broken (too small)")
        paths[name] = str(p)
    return paths
