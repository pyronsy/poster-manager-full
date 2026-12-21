import os
import shutil
import sqlite3
import tarfile
from datetime import datetime, timedelta

from app import backup, locations
from app.db import config_dir, data_dir, db, init_db


def fresh():
    locations.platform_path().unlink(missing_ok=True)
    shutil.rmtree(data_dir() / "locations", ignore_errors=True)
    shutil.rmtree(config_dir() / "locations", ignore_errors=True)
    shutil.rmtree(data_dir() / "images", ignore_errors=True)
    locations.reset()


def make_theaters():
    fresh()
    init_db()
    with db() as conn:
        conn.execute("INSERT INTO movies (title) VALUES ('Main Movie')")
    slug = locations.create_location("Riverside")
    with locations.use(slug):
        init_db()
        with db() as conn:
            conn.execute("INSERT INTO movies (title) VALUES ('River Movie')")
    (config_dir() / "locations" / slug).mkdir(parents=True, exist_ok=True)
    (config_dir() / "locations" / slug / "config.json").write_text('{"a": 1}')
    (config_dir() / "config.json").write_text('{"main": true}')
    (data_dir() / "images").mkdir(exist_ok=True)
    (data_dir() / "images" / "a.png").write_bytes(b"pic")
    return slug


def test_a_backup_holds_every_theaters_database_and_settings_but_not_pictures_by_default(tmp_path):
    slug = make_theaters()
    archive = backup.snapshot(tmp_path)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
    assert "data/posters.db" in names and "data/platform.db" in names and f"data/locations/{slug}/posters.db" in names
    assert "config/config.json" in names and f"config/locations/{slug}/config.json" in names
    assert not any(name.startswith("data/images") for name in names)
    assert oct(os.stat(archive).st_mode & 0o777) == "0o600"
    assert backup.snapshot(tmp_path, with_images=True) and any(n.startswith("data/images") for n in tarfile.open(sorted(tmp_path.glob("*.tar.gz"))[-1]).getnames())


def test_restoring_brings_back_a_damaged_theater(tmp_path):
    slug = make_theaters()
    archive = backup.snapshot(tmp_path)
    damaged = locations.db_file(slug)
    damaged.write_bytes(b"this is not a database")
    (damaged.parent / "posters.db-wal").write_bytes(b"junk")
    assert backup.restore(archive) >= 4
    assert not (damaged.parent / "posters.db-wal").exists()
    with locations.use(slug):
        with db() as conn:
            assert conn.execute("SELECT title FROM movies").fetchone()[0] == "River Movie"
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_old_backups_are_deleted_and_the_new_one_is_kept(tmp_path):
    make_theaters()
    old = tmp_path / "poster-20200101-000000.tar.gz"
    old.write_bytes(b"x")
    long_ago = (datetime.now() - timedelta(days=40)).timestamp()
    os.utime(old, (long_ago, long_ago))
    recent = tmp_path / "poster-20991231-000000.tar.gz"
    recent.write_bytes(b"x")
    new = backup.snapshot(tmp_path, keep_days=14)
    assert new.exists() and recent.exists() and not old.exists()


def test_restore_ignores_anything_outside_data_and_config(tmp_path):
    evil = tmp_path / "evil.tar.gz"
    payload = tmp_path / "payload"
    payload.write_text("owned")
    with tarfile.open(evil, "w:gz") as tar:
        tar.add(payload, arcname="../outside.txt")
        tar.add(payload, arcname="elsewhere/file.txt")
        tar.add(payload, arcname="data/../../escape.txt")
    target = tmp_path / "t"
    assert backup.restore(evil, target / "data", target / "config") == 0
    assert not (tmp_path / "outside.txt").exists() and not (tmp_path / "escape.txt").exists()


def test_the_nightly_timer_waits_for_the_next_occurrence():
    now = datetime(2026, 12, 6, 23, 0, 0)
    assert backup.seconds_until("03:30", now) == 4.5 * 3600
    assert backup.seconds_until("23:30", now) == 1800
    assert backup.seconds_until("23:00", now) == 24 * 3600
