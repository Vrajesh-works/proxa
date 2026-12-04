"""Wait for the candidate's resume review without spending model calls.

The Application routine runs this instead of checking review.md itself in a loop (each check would be a
full model call).

    python tools/wait_review.py "applications/<job folder>" --minutes 9 --until 20:00
    python tools/wait_review.py --any --minutes 9 --until 20:00 --until-minute 55

One folder: checks that folder's review.md every 20 seconds. --any: watches every review.md that is waiting
(Status PENDING or QUESTIONS), plus the folder when one is given, so a resume the candidate reviews in any
order is noticed. Either way it rewrites applications/run.lock every 20 seconds and exits as soon as a
watched review is no longer waiting (approved, rejected ...), when the minutes run out, at --until (HH:MM
today), or at --until-minute (that minute of the current hour). It prints one line, for example:

    STATUS APPROVED after 3 min
    STATUS APPROVED after 3 min; FOLDER 2026-11-16_Epic_SoftwareDeveloper        (--any)
    STATUS PENDING after 9 min; last change 2 min ago (candidate is mid-review)
    STATUS PENDING at cutoff 20:00
    STATUS PENDING at minute 55
    STATUS PENDING nothing is waiting                                             (--any, nothing to watch)
    STATUS MISSING after 2 min                                                    (a watched review.md was deleted)

For one folder only PENDING waits; a folder already at QUESTIONS returns at once. The lock is refreshed only
while run.lock still carries this run's id: a released or foreign lock is left alone (a warning goes to stderr).

Keep --minutes at 9 or less: the Aside shell tool allows about 10 minutes per call.
Times use this computer's local clock, like the rest of the routine.
"""
import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK_EVERY = 20  # seconds between looks at review.md (a local file read, no model call)
LOCK_EVERY = 20  # seconds between run.lock rewrites
ACTIVE_WINDOW = 10 * 60  # a change this recent means the candidate is mid-review
WAITING = ("PENDING", "QUESTIONS")  # review.md statuses that are waiting for the candidate


def status_of(review: Path) -> str:
    try:
        text = review.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "MISSING"
    m = re.search(r"^Status:\s*(\w+)", text, re.MULTILINE)
    return m.group(1).upper() if m else "UNKNOWN"


def last_change(folders) -> float:
    """Newest modification time among the files the candidate edits while reviewing."""
    times = []
    for folder in folders:
        for p in folder.glob("*"):
            if p.suffix.lower() in (".md", ".tex", ".pdf"):
                try:
                    if p.is_file():
                        times.append(p.stat().st_mtime)
                except OSError:
                    continue  # deleted between the listing and the stat
    return max(times, default=0.0)


def lock_run(lock: Path) -> str:
    """The " run=<id>" that tools/jh.py lock acquire wrote into run.lock, or ''."""
    try:
        found = re.search(r" run=\S+", lock.read_text(encoding="utf-8"))
    except OSError:
        return ""
    return found.group(0) if found else ""


def write_lock(lock: Path, run: str) -> bool:
    """Refresh the lock time under .lock.mutex, but only while run.lock is still this run's own.

    Returns False when it was not refreshed: the lock was released, or another run holds it now. Writing
    anyway would either block the next run for the stale window or keep a stranger's lock alive.
    """
    import os
    import secrets
    import jh  # sits next to this script
    try:
        with jh.mutex(lock.parent / ".lock.mutex"):
            if not lock.exists() or lock_run(lock) != run:
                return False
            tmp = lock.with_name(f"run.lock.tmp.{secrets.token_hex(4)}")
            tmp.write_text(datetime.now().strftime("%Y-%m-%d %H:%M") + run, encoding="utf-8")
            os.replace(tmp, lock)
            return True
    except (OSError, jh.Gate) as e:
        print(f"WARNING run.lock could not be refreshed: {e}", file=sys.stderr)
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default="", help="the job folder that holds review.md")
    ap.add_argument("--any", action="store_true", help="watch every review.md that is waiting, not only the folder")
    ap.add_argument("--minutes", type=float, default=9, help="how long to wait (max 9)")
    ap.add_argument("--until", default="", help="cutoff time HH:MM (24h); stop waiting then")
    ap.add_argument("--until-minute", type=int, default=-1, help="stop at this minute of the current hour")
    ap.add_argument("--root", default="", help="JobHunt folder (tests only)")
    a = ap.parse_args()

    root = Path(a.root) if a.root else ROOT
    apps, lock = root / "applications", root / "applications" / "run.lock"
    if not a.folder and not a.any:
        print("ERROR give a job folder or --any")
        return 1

    watched = []
    if a.folder:
        folder = Path(a.folder)
        folder = folder if folder.is_absolute() else root / folder
        if not (folder / "review.md").is_file():
            print(f"ERROR no review.md in {folder}")
            return 1
        watched.append(folder)
    if a.any:
        for review in sorted(apps.glob("*/review.md")):
            if review.parent not in watched and status_of(review) in WAITING:
                watched.append(review.parent)
        if not watched:
            print("STATUS PENDING nothing is waiting")
            return 0
    waiting_set = WAITING if a.any else ("PENDING",)

    minutes = max(0.0, min(a.minutes, 9.0))
    cutoff = None
    if a.until:
        try:
            h, m = (int(x) for x in a.until.split(":"))
            cutoff = datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
        except ValueError:
            print(f"ERROR --until must be HH:MM, got {a.until!r}")
            return 1
    minute_cutoff = None
    if a.until_minute >= 0:
        if a.until_minute > 59:
            print(f"ERROR --until-minute must be 0..59, got {a.until_minute}")
            return 1
        start_dt = datetime.now()
        minute_cutoff = start_dt.replace(minute=a.until_minute, second=0, microsecond=0)
        if start_dt.minute >= a.until_minute:
            from datetime import timedelta
            minute_cutoff += timedelta(hours=1)

    start, last_lock = time.time(), 0.0
    my_run, lock_lost = lock_run(lock), False
    while True:
        if time.time() - last_lock >= LOCK_EVERY:
            if not write_lock(lock, my_run) and not lock_lost:
                lock_lost = True
                print("WARNING run.lock is released or held by another run; not refreshing it", file=sys.stderr)
            last_lock = time.time()
        waited = round((time.time() - start) / 60)
        for folder in watched:
            status = status_of(folder / "review.md")
            if status not in waiting_set:
                print(f"STATUS {status} after {waited} min" + (f"; FOLDER {folder.name}" if a.any else ""))
                return 0
        now = datetime.now()
        if cutoff and now >= cutoff:
            print(f"STATUS PENDING at cutoff {a.until}")
            return 0
        if minute_cutoff and now >= minute_cutoff:
            print(f"STATUS PENDING at minute {a.until_minute}")
            return 0
        if time.time() - start >= minutes * 60:
            ago = time.time() - last_change(watched)
            note = " (candidate is mid-review)" if ago < ACTIVE_WINDOW else ""
            print(f"STATUS PENDING after {waited} min; last change {round(ago / 60)} min ago{note}")
            return 0
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    sys.exit(main())
