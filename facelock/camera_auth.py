"""Ask macOS for camera access from the main thread (OpenCV cannot prompt from a worker thread)."""
import threading


def ensure_camera_access(timeout: float = 90.0) -> bool:
    try:
        from AVFoundation import AVCaptureDevice, AVMediaTypeVideo
    except Exception:
        return True    # binding missing: let OpenCV try (works when run from a terminal that has access)
    status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeVideo)
    if status == 3:
        return True
    if status != 0:    # 1 restricted, 2 denied
        return False
    done, result = threading.Event(), {}

    def handler(granted):
        result["ok"] = bool(granted)
        done.set()

    AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeVideo, handler)
    done.wait(timeout)
    return result.get("ok", False)
