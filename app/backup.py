"""Nightly backups of every theater, safe to run while the app is running. Standard library only.

    python -m app.backup                   one backup now
    python -m app.backup --daemon          one every night (the "backup" service in deploy/docker-compose.yml does this)
    python -m app.backup restore FILE      put a backup back (stop the app first)

A backup is one .tar.gz file in BACKUP_DIR (default /backups) holding a consistent copy of every database (made with SQLite's
own backup call, so it is never half-written) and every settings folder, including the login key. Saved pictures are left out
by default: each has a name made from its contents and never changes, so the deployment copies them off-site separately and only
new ones are sent. Use --with-images to put them in the archive too (a single small server with no other copy).

The archive holds secrets (the login key and any saved API keys). Keep it private, and encrypt it before it leaves the server.
"""
import argparse
import os
import sqlite3
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from .db import config_dir, data_dir

NAME = "poster-{stamp}.tar.gz"


def backup_dir() -> Path:
    return Path(os.environ.get("BACKUP_DIR", "/backups"))


def copy_database(source: Path, target: Path) -> None:
    """Copy a live SQLite database into a new file, consistently."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def snapshot(destination: Path = None, with_images: bool = False, keep_days: int = None, now: datetime = None) -> Path:
    """Write one backup archive and delete the ones older than `keep_days`. Returns the archive's path."""
    destination = Path(destination or backup_dir())
    destination.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now()
    keep_days = int(os.environ.get("BACKUP_KEEP_DAYS", "14")) if keep_days is None else keep_days
    data, config = data_dir(), config_dir()
    final = destination / NAME.format(stamp=now.strftime("%Y%m%d-%H%M%S"))
    partial = final.with_name(final.name + ".partial")
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        for db_file in sorted(data.rglob("*.db")):
            if "images" in db_file.relative_to(data).parts:
                continue
            copy_database(db_file, scratch / "data" / db_file.relative_to(data))
        with tarfile.open(partial, "w:gz") as tar:
            if (scratch / "data").exists():
                tar.add(scratch / "data", arcname="data")
            if config.exists():
                for path in sorted(config.rglob("*")):
                    if path.is_file() and not path.name.endswith(".tmp"):
                        tar.add(path, arcname=str(Path("config") / path.relative_to(config)))
            if with_images and (data / "images").is_dir():
                tar.add(data / "images", arcname="data/images")
    os.chmod(partial, 0o600)
    os.replace(partial, final)                      # a finished archive appears all at once
    cutoff = now - timedelta(days=keep_days)
    for old in destination.glob("poster-*.tar.gz"):
        if old != final and datetime.fromtimestamp(old.stat().st_mtime) < cutoff:
            old.unlink()
    for stale in destination.glob("*.partial"):    # left by a backup that was interrupted
        if stale != partial and time.time() - stale.stat().st_mtime > 3600:
            stale.unlink()
    return final


def restore(archive: Path, data_target: Path = None, config_target: Path = None) -> int:
    """Unpack a backup over the data and settings folders. Run with the app stopped. Returns how many files were written."""
    data_target, config_target = Path(data_target or data_dir()), Path(config_target or config_dir())
    written = 0
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = Path(member.name).parts
            if not member.isfile() or not parts or parts[0] not in ("data", "config") or ".." in parts:
                continue
            target = (data_target if parts[0] == "data" else config_target).joinpath(*parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            temp = target.with_name(target.name + ".restoring")
            with open(temp, "wb") as out:
                out.write(source.read())
            os.replace(temp, target)
            for sidecar in (target.with_name(target.name + "-wal"), target.with_name(target.name + "-shm")):
                sidecar.unlink(missing_ok=True)        # leftovers from the broken database must not be replayed onto the good one
            written += 1
    return written


def seconds_until(clock: str, now: datetime = None) -> float:
    """Seconds from now until the next HH:MM on the local clock."""
    now = now or datetime.now()
    hour, minute = (int(x) for x in clock.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.backup", description=__doc__.split("\n")[0])
    parser.add_argument("action", nargs="?", choices=["restore"], help="restore FILE puts a backup back")
    parser.add_argument("file", nargs="?")
    parser.add_argument("--daemon", action="store_true", help="back up every night")
    parser.add_argument("--at", default=os.environ.get("BACKUP_AT", "03:30"), help="time of day for --daemon, HH:MM (default 03:30)")
    parser.add_argument("--with-images", action="store_true", default=os.environ.get("BACKUP_WITH_IMAGES", "") in ("1", "true", "yes"))
    args = parser.parse_args(argv)
    if args.action == "restore":
        if not args.file:
            parser.error("restore needs the backup file")
        print(f"Restored {restore(Path(args.file))} files. Start the app again.")
        return 0
    if not args.daemon:
        print(snapshot(with_images=args.with_images))
        return 0
    print(f"[backup] nightly at {args.at}; keeping {os.environ.get('BACKUP_KEEP_DAYS', '14')} days in {backup_dir()}", flush=True)
    while True:
        time.sleep(seconds_until(args.at))
        try:
            print(f"[backup] wrote {snapshot(with_images=args.with_images)}", flush=True)
        except Exception as err:                    # keep going: tomorrow's run may work
            print(f"[backup] FAILED: {err}", flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
