"""Entry point of the standalone app. One executable, three roles chosen by a flag:

    (none)             menu bar app (first launch shows the enrolment window)
    --enroll           friendly enrolment window
    --alert TEXT       centered warning popup (with pause buttons)
"""
import os
import sys

os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")


def _log_to_file():
    """In the packaged app there is no terminal: keep a log next to the user's data."""
    from facelock.config import DATA
    DATA.mkdir(parents=True, exist_ok=True)
    fd = os.open(DATA / "app.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    os.dup2(fd, 1)
    os.dup2(fd, 2)


def main():
    args = sys.argv[1:]
    if getattr(sys, "frozen", False) and not args:
        _log_to_file()
    if args[:1] == ["--alert"]:
        sys.argv = [sys.argv[0]] + args[1:]
        from facelock import alert_window
        alert_window.main()
    elif args[:1] == ["--enroll"]:
        from facelock import enroll_gui
        enroll_gui.main()
    else:
        import menubar
        menubar.run()


if __name__ == "__main__":
    main()
