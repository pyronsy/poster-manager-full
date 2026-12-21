"""The site admin: whoever runs the server. Not part of any theater.

A site admin signs in at /site, sees every theater (names, codes, how many accounts, whether the database is healthy) and can
repair one: unlock an account, give it a temporary password, fix an admin's email address, add a missing admin, rename or
switch off a theater, and run a database check. A site admin can NOT open a theater's inventory, requests or layouts, and
everything they do is written to a log.

Accounts are made on the server only:

    docker compose exec -it posters python -m app.siteadmin create <username>
    docker compose exec -it posters python -m app.siteadmin password <username>
    docker compose exec posters python -m app.siteadmin unlock <username>
    docker compose exec posters python -m app.siteadmin list
"""
import getpass
import hashlib
import re
import sqlite3
import sys
from contextlib import closing

from . import config, locations
from .auth import hash_password, new_temp_password, verify_password
from .db import db, init_db, log

MIN_LENGTH = 12
LOCK_AFTER = 5            # wrong passwords in a row
LOCK_MINUTES = 15         # then no sign-in for this long (a timer, so a stranger can't lock the owner out for good)
USERNAME_RE = re.compile(r"[A-Za-z0-9._-]{3,32}")
SAME_ANSWER = "Wrong username or password."
_DUMMY = hash_password("not-a-real-password")      # so an unknown username takes as long to check as a real one


def password_problem(password: str):
    if len(password) < MIN_LENGTH:
        return f"Site admin passwords need at least {MIN_LENGTH} characters."
    return None


def create(username: str, password: str) -> None:
    username = username.strip()
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("Usernames are 3 to 32 letters, numbers, dots, dashes or underscores.")
    problem = password_problem(password)
    if problem:
        raise ValueError(problem)
    try:
        with locations.platform_db() as conn:
            conn.execute("INSERT INTO site_admins (username, password_hash) VALUES (?, ?)", (username, hash_password(password)))
    except sqlite3.IntegrityError:
        raise ValueError(f"There is already a site admin named {username}.")
    audit(username, None, "create_site_admin", "Created on the server")


def set_password(username: str, password: str) -> bool:
    problem = password_problem(password)
    if problem:
        raise ValueError(problem)
    with locations.platform_db() as conn:
        done = conn.execute("UPDATE site_admins SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE username = ?",
                            (hash_password(password), username.strip())).rowcount
    if done:
        audit(username.strip(), None, "set_site_admin_password", "Changed on the server")
    return bool(done)


def unlock(username: str) -> bool:
    with locations.platform_db() as conn:
        return bool(conn.execute("UPDATE site_admins SET failed_logins = 0, locked_until = NULL WHERE username = ?",
                                 (username.strip(),)).rowcount)


def get(admin_id: int):
    with locations.platform_db() as conn:
        row = conn.execute("SELECT id, username FROM site_admins WHERE id = ?", (admin_id,)).fetchone()
    return dict(row) if row else None


def authenticate(username: str, password: str):
    """(admin, message). The message never says which part was wrong; a locked account says to wait."""
    with locations.platform_db() as conn:
        row = conn.execute("SELECT *, locked_until > datetime('now') AS is_locked FROM site_admins WHERE username = ?",
                           (username.strip(),)).fetchone()
        if row is None:
            verify_password(password, _DUMMY)
            return None, SAME_ANSWER
        if row["is_locked"]:
            return None, f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes."
        if verify_password(password, row["password_hash"]):
            conn.execute("UPDATE site_admins SET failed_logins = 0 WHERE id = ?", (row["id"],))
            return {"id": row["id"], "username": row["username"]}, None
        conn.execute("UPDATE site_admins SET "
                     "locked_until = CASE WHEN failed_logins + 1 >= ? THEN datetime('now', ?) END, "
                     "failed_logins = CASE WHEN failed_logins + 1 >= ? THEN 0 ELSE failed_logins + 1 END WHERE id = ?",
                     (LOCK_AFTER, f"+{LOCK_MINUTES} minutes", LOCK_AFTER, row["id"]))
    return None, SAME_ANSWER


def change_password(admin_id: int, current: str, new: str):
    """A problem message, or None when the password was changed."""
    with locations.platform_db() as conn:
        row = conn.execute("SELECT password_hash FROM site_admins WHERE id = ?", (admin_id,)).fetchone()
    if row is None or not verify_password(current, row["password_hash"]):
        return "That isn't your current password."
    problem = password_problem(new)
    if problem:
        return problem
    with locations.platform_db() as conn:
        conn.execute("UPDATE site_admins SET password_hash = ? WHERE id = ?", (hash_password(new), admin_id))
    return None


# ---------- the log ----------

def audit(admin: str, slug, action: str, detail: str = "") -> None:
    with locations.platform_db() as conn:
        conn.execute("INSERT INTO site_audit (admin, slug, action, detail) VALUES (?, ?, ?, ?)", (admin, slug, action, detail))


def recent_log(limit: int = 200, slug: str = None) -> list:
    with locations.platform_db() as conn:
        where, args = ("WHERE slug = ?", (slug, limit)) if slug else ("", (limit,))
        return [dict(r) for r in conn.execute(f"SELECT * FROM site_audit {where} ORDER BY id DESC LIMIT ?", args)]


# ---------- looking at a theater (accounts and health only: never its inventory) ----------

def _read_only(slug: str):
    path = locations.db_file(slug)
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def overview(slug: str) -> dict:
    """Counts and health for one theater. `error` says what is wrong when the database can't be read."""
    info = {"slug": slug, "users": 0, "admins": 0, "locked": 0, "unverified": 0, "size_kb": 0, "last_activity": None, "error": None}
    path = locations.db_file(slug)
    if not path.exists():
        info["error"] = "Its database file is missing."
        return info
    info["size_kb"] = round(path.stat().st_size / 1024)
    try:
        with closing(_read_only(slug)) as conn:
            info["users"], info["admins"], info["locked"], info["unverified"] = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(role = 'admin' AND active = 1), 0), COALESCE(SUM(locked), 0), "
                "COALESCE(SUM(verified = 0), 0) FROM users").fetchone()
            row = conn.execute("SELECT MAX(created_at) FROM audit_log").fetchone()
            info["last_activity"] = row[0] if row else None
    except sqlite3.Error as err:
        info["error"] = f"Its database can't be read: {err}"
    return info


def accounts(slug: str) -> list:
    """Admins, plus anyone locked: the accounts a site admin may need to fix. No passwords, no other details."""
    try:
        conn = _read_only(slug)
        if conn is None:
            return []
        with closing(conn):
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(
                "SELECT id, username, display_name, role, email, active, locked, verified FROM users "
                "WHERE role = 'admin' OR locked = 1 ORDER BY role != 'admin', username COLLATE NOCASE")]
    except sqlite3.Error:
        return []


# ---------- repairs ----------

def _note(admin: str, slug: str, action: str, detail: str) -> None:
    """Record a repair both in the site log and in the theater's own activity log, so the theater can see it happened."""
    audit(admin, slug, action, detail)
    with locations.use(slug):
        with db() as conn:
            log(conn, {"id": None, "username": f"site admin {admin}"}, action, detail)


def check_and_repair(admin: str, slug: str) -> list:
    """Create what is missing, bring the database up to date and check it. Returns plain lines for the page."""
    lines = []
    with locations.use(slug):
        existed = locations.db_file(slug).exists()
        try:
            init_db()
            lines.append("Database file was missing, so a new empty one was created." if not existed
                         else "Database structure is up to date.")
        except sqlite3.Error as err:
            audit(admin, slug, "repair_failed", str(err))
            return [f"The database could not be opened or upgraded: {err}"]
        try:
            config.ensure_file()
            lines.append("Settings file is present.")
        except config.ConfigError as err:
            lines.append(f"Settings file problem: {err}")
        with closing(sqlite3.connect(locations.db_file(slug), timeout=10)) as conn:
            result = [r[0] for r in conn.execute("PRAGMA integrity_check")]
            lines.append("Integrity check: ok." if result == ["ok"] else "Integrity check found problems: " + "; ".join(result[:5]))
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            lines.append("Links between records: ok." if not broken else f"{len(broken)} records point at something that is gone.")
            conn.execute("REINDEX")
            admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
        if not admins:
            lines.append("This theater has no active admin. Add one below.")
    _note(admin, slug, "check_and_repair", " ".join(lines))
    return lines


def unlock_account(admin: str, slug: str, user_id: int):
    """Unlock one account and give it a temporary password it must change. Returns (username, temp password) or None."""
    temp = new_temp_password()
    with locations.use(slug):
        with db() as conn:
            row = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE users SET locked = 0, failed_logins = 0, must_change_password = 1, active = 1, password_hash = ? WHERE id = ?",
                         (hash_password(temp), user_id))
            conn.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
    _note(admin, slug, "unlock_account", f"{row['username']}: unlocked, temporary password issued")
    return row["username"], temp


def set_email(admin: str, slug: str, user_id: int, email: str) -> bool:
    from .mailer import valid_email
    email = email.strip()
    if not valid_email(email):
        return False
    with locations.use(slug):
        with db() as conn:
            row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))
    _note(admin, slug, "set_email", f"{row['username']}: email address changed")
    return True


def add_admin(admin: str, slug: str, username: str, display_name: str, email: str):
    """Add an admin to a theater (for one that lost all of theirs). Returns (temp password, None) or (None, problem)."""
    from .mailer import valid_email
    username, email = username.strip(), email.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,32}", username):
        return None, "Usernames are 2 to 32 letters, numbers, dots, dashes or underscores."
    if not valid_email(email):
        return None, "Enter the new admin's email address."
    temp = new_temp_password()
    try:
        with locations.use(slug):
            with db() as conn:
                conn.execute("INSERT INTO users (username, display_name, role, password_hash, email, must_change_password) "
                             "VALUES (?, ?, 'admin', ?, ?, 1)", (username, display_name.strip()[:60] or username, hash_password(temp), email))
    except sqlite3.IntegrityError:
        return None, f"That theater already has a user named {username}."
    _note(admin, slug, "add_admin", f"Added admin {username}")
    return temp, None


# ---------- command line ----------

def main(argv) -> int:
    if not argv or argv[0] not in ("create", "password", "unlock", "list"):
        print(__doc__)
        return 2
    command = argv[0]
    try:
        if command == "list":
            with locations.platform_db() as conn:
                for row in conn.execute("SELECT username, created_at, locked_until FROM site_admins ORDER BY username"):
                    print(f"{row['username']}  (created {row['created_at']}){'  LOCKED until ' + row['locked_until'] if row['locked_until'] else ''}")
            return 0
        if len(argv) != 2:
            print(__doc__)
            return 2
        username = argv[1]
        if command == "unlock":
            print("Unlocked." if unlock(username) else f"No site admin named {username}.")
            return 0
        first = getpass.getpass("New password: ")
        if first != getpass.getpass("Type it again: "):
            print("The two passwords don't match.")
            return 1
        if command == "create":
            create(username, first)
            print(f"Site admin {username} created. Sign in at /site/login.")
        else:
            print("Password changed." if set_password(username, first) else f"No site admin named {username}.")
        return 0
    except ValueError as err:
        print(err)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
