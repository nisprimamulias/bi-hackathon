"""Headless monitor.  Usage: .venv/bin/python run.py [--debug]"""
import argparse
import signal
import time
from facelock.config import Config
from facelock.monitor import Monitor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true", help="print what the camera sees each tick")
    ap.add_argument("--dry-run", action="store_true", help="never lock, just print events")
    args = ap.parse_args()
    m = Monitor(Config.load(), on_status=lambda s: print("status:", s), debug=args.debug)
    if args.dry_run:
        from facelock import actions
        actions.lock_screen = lambda: print(">>> (dry-run) would lock now")
    signal.signal(signal.SIGINT, lambda *_: m.stop.set())
    m.run()


if __name__ == "__main__":
    main()
