import sqlite3

import pytest

from app import locations, siteadmin
from app.auth import verify_password
from app.db import config_dir, data_dir, db, init_db
import shutil


@pytest.fixture(autouse=True)
def clean():
    locations.platform_path().unlink(missing_ok=True)
    shutil.rmtree(data_dir() / "locations", ignore_errors=True)
    shutil.rmtree(config_dir() / "locations", ignore_errors=True)
    locations.reset()


def theater(name="Riverside", admin=True, locked=False):
    slug = locations.create_location(name)
    with locations.use(slug):
        init_db()
        with db() as conn:
            if admin:
                conn.execute("INSERT INTO users (username, display_name, role, password_hash, email, locked, failed_logins) VALUES ('river', 'River', 'admin', 'x', 'r@example.com', ?, ?)",
                             (1 if locked else 0, 3 if locked else 0))
            conn.execute("INSERT INTO users (username, display_name, role, password_hash, verified) VALUES ('kim', 'Kim', 'crew', 'x', 0)")
    return slug


def test_site_admin_passwords_are_long_and_usernames_unique():
    with pytest.raises(ValueError):
        siteadmin.create("owner", "short")
    with pytest.raises(ValueError):
        siteadmin.create("o", "a-long-enough-password")
    siteadmin.create("owner", "a-long-enough-password")
    with pytest.raises(ValueError):
        siteadmin.create("OWNER", "another-long-password")
    admin, message = siteadmin.authenticate("owner", "a-long-enough-password")
    assert admin["username"] == "owner" and message is None


def test_wrong_passwords_lock_the_site_admin_for_a_while_and_say_nothing_about_which_part_was_wrong():
    siteadmin.create("owner", "a-long-enough-password")
    unknown = siteadmin.authenticate("nobody", "whatever-whatever")[1]
    assert unknown == siteadmin.authenticate("owner", "wrong-wrong-wrong")[1] == siteadmin.SAME_ANSWER
    for _ in range(siteadmin.LOCK_AFTER - 2):
        siteadmin.authenticate("owner", "wrong-wrong-wrong")
    assert siteadmin.authenticate("owner", "wrong-wrong-wrong")[1] == siteadmin.SAME_ANSWER        # the 5th wrong one locks it
    admin, message = siteadmin.authenticate("owner", "a-long-enough-password")
    assert admin is None and "Try again" in message                                              # even the right password waits
    assert siteadmin.unlock("owner")
    assert siteadmin.authenticate("owner", "a-long-enough-password")[0] is not None


def test_overview_counts_accounts_and_health_without_touching_inventory():
    slug = theater()
    info = siteadmin.overview(slug)
    assert info["users"] == 2 and info["admins"] == 1 and info["unverified"] == 1 and info["error"] is None
    locations.db_file(slug).unlink()
    assert "missing" in siteadmin.overview(slug)["error"]
    assert siteadmin.accounts(slug) == []


def test_unlocking_gives_a_temporary_password_and_is_logged_in_both_places():
    slug = theater(locked=True)
    with locations.use(slug):
        with db() as conn:
            user_id = conn.execute("SELECT id FROM users WHERE username = 'river'").fetchone()[0]
    username, temp = siteadmin.unlock_account("owner", slug, user_id)
    assert username == "river" and len(temp) == 8
    with locations.use(slug):
        with db() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            logged = conn.execute("SELECT username, action FROM audit_log WHERE action = 'unlock_account'").fetchone()
    assert row["locked"] == 0 and row["must_change_password"] == 1 and verify_password(temp, row["password_hash"])
    assert logged["username"] == "site admin owner"                                              # the theater can see who did it
    assert siteadmin.recent_log(slug=slug)[0]["action"] == "unlock_account"
    assert siteadmin.unlock_account("owner", slug, 9999) is None


def test_a_site_admin_can_fix_an_email_and_add_an_admin_to_a_theater_with_none():
    slug = theater(admin=False)
    assert siteadmin.overview(slug)["admins"] == 0
    temp, problem = siteadmin.add_admin("owner", slug, "newbie", "New Admin", "new@example.com")
    assert problem is None and temp
    assert siteadmin.add_admin("owner", slug, "newbie", "", "x@example.com")[1].startswith("That theater already has")
    assert siteadmin.add_admin("owner", slug, "a b", "", "x@example.com")[1].startswith("Usernames")
    assert siteadmin.add_admin("owner", slug, "other", "", "nope")[1].startswith("Enter the new admin")
    user_id = siteadmin.accounts(slug)[0]["id"]
    assert siteadmin.set_email("owner", slug, user_id, "fixed@example.com") and not siteadmin.set_email("owner", slug, user_id, "bad")
    assert siteadmin.accounts(slug)[0]["email"] == "fixed@example.com"


def test_check_and_repair_recreates_a_missing_database_and_reports_health():
    slug = theater()
    locations.db_file(slug).unlink()
    lines = siteadmin.check_and_repair("owner", slug)
    assert any("new empty one was created" in line for line in lines) and any("Integrity check: ok" in line for line in lines)
    assert any("no active admin" in line for line in lines)
    assert locations.db_file(slug).exists() and siteadmin.overview(slug)["error"] is None
    again = siteadmin.check_and_repair("owner", slug)
    assert any("up to date" in line for line in again)


def test_renaming_keeps_the_code_and_switching_off_keeps_the_data():
    slug = theater()
    assert locations.rename_location(slug, "  Riverside   Cinema 2 ") == "Riverside Cinema 2"
    assert locations.get_location(slug)["slug"] == slug
    with pytest.raises(ValueError):
        locations.rename_location(slug, "  ")
    locations.set_active(slug, False)
    assert siteadmin.overview(slug)["users"] == 2


def test_the_command_line_creates_and_unlocks(monkeypatch, capsys):
    answers = iter(["a-long-enough-password", "a-long-enough-password"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert siteadmin.main(["create", "owner"]) == 0 and "created" in capsys.readouterr().out
    assert siteadmin.main(["list"]) == 0 and "owner" in capsys.readouterr().out
    assert siteadmin.main(["unlock", "owner"]) == 0 and siteadmin.main(["unlock", "ghost"]) == 0
    assert siteadmin.main([]) == 2
