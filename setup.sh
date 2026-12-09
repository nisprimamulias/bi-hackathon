#!/bin/bash
# One-time setup for a new laptop:  ./setup.sh "YourName"
set -e
cd "$(dirname "$0")"
NAME="${1:-}"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -U pip
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -c "from facelock.models import ensure_models; ensure_models()" 2>&1 | grep -v WARN || true
echo
echo "Next: look at the camera while enrolling (allow camera access when asked)."
if [ -n "$NAME" ]; then .venv/bin/python enroll.py "$NAME"; else .venv/bin/python enroll.py; fi
.venv/bin/python make_app.py
echo
echo "Done. Double-click 'Not You Locked.app' (or: open 'Not You Locked.app')."
