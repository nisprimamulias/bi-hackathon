"""Pause protection, e.g. while screen-sharing.

  .venv/bin/python pause.py 15      pause for 15 minutes (then protection turns back on)
  .venv/bin/python pause.py forever pause until you run `pause.py off`
  .venv/bin/python pause.py off     resume now
  .venv/bin/python pause.py status
"""
import sys
from facelock import pause

arg = sys.argv[1] if len(sys.argv) > 1 else "status"
if arg == "off":
    pause.resume()
elif arg == "forever":
    pause.pause_forever()
elif arg != "status":
    pause.pause_for(float(arg))
print("Protection:", pause.fmt(pause.remaining()))
