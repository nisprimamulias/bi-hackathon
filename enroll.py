"""Enroll the owner: captures ~10 face samples from the webcam."""
import sys
import time
import cv2
import numpy as np
from facelock import actions
from facelock.config import Config, DATA, OWNER_FILE
from facelock.engine import FaceEngine

N = 10
PROMPTS = ["Look straight at the camera", "Turn slightly left", "Turn slightly right",
           "Chin up a little", "Chin down a little", "Smile", "Neutral face",
           "Glasses on/off if you use them", "Lean back a bit", "Lean closer"]


def main():
    cfg = Config.load()
    name = " ".join(sys.argv[1:]).strip() or input("Your name (spoken in the warning): ").strip() or "Owner"
    cfg.owner_name = name
    engine = FaceEngine(cfg)
    cap = cv2.VideoCapture(cfg.camera_index)
    if not cap.isOpened():
        raise SystemExit("Cannot open camera. Allow camera access for your terminal in "
                         "System Settings > Privacy & Security > Camera.")
    feats, last, tries = [], 0.0, 0
    print(f"Enrolling {name}: {N} samples. Follow the prompts. Press q to abort.")
    while len(feats) < N and tries < 600:
        tries += 1
        ok, frame = cap.read()
        if not ok:
            continue
        small, faces = engine.detect(frame)
        prompt = PROMPTS[len(feats) % len(PROMPTS)]
        good = len(faces) == 1 and min(faces[0][2:4]) >= 80
        if good and time.time() - last > 1.2:
            feats.append(engine.embed(small, faces[0]))
            last = time.time()
            print(f"  [{len(feats)}/{N}] captured. Next: {PROMPTS[len(feats) % len(PROMPTS)]}")
            actions.say("click", background=True)
        vis = small.copy()
        for f in faces:
            x, y, w, h = (int(v) for v in f[:4])
            cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 200, 0) if good else (0, 0, 220), 2)
        msg = prompt if good else "Need exactly ONE clear face, closer to the camera"
        cv2.putText(vis, f"{len(feats)}/{N}  {msg}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        try:
            cv2.imshow("Enroll", vis)
            if cv2.waitKey(30) & 0xFF == ord("q"):
                break
        except cv2.error:
            time.sleep(0.03)
    cap.release()
    cv2.destroyAllWindows()
    if len(feats) < 5:
        raise SystemExit("Not enough samples captured; try again in better light.")
    DATA.mkdir(parents=True, exist_ok=True)
    np.save(OWNER_FILE, np.stack(feats))
    cfg.save()
    print(f"Saved {len(feats)} samples to {OWNER_FILE} (stays on this laptop).")


if __name__ == "__main__":
    main()
