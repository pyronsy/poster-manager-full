"""Theater locations. Every location has its own database and its own settings file.

The first location, "main", keeps the files this app has always used (posters.db and config.json), so an existing
install keeps working with no changes. Each new location gets its own folder under data/locations/ and
config/locations/. A small shared "platform" database (platform.db) holds the list of locations, sign-up
invitations and the library of poster designs that locations share with each other.
"""
import contextvars
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .db import config_dir, data_dir

MAIN = "main"
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$")
RESERVED = {MAIN, "new", "platform", "static", "images", "login", "logout", "setup"}

_current = contextvars.ContextVar("location", default=MAIN)


def current() -> str:
    return _current.get()


@contextmanager
def use(slug: str):
    """Run the code inside this block against another location's database and settings."""
    token = _current.set(slug)
    try:
        yield
    finally:
        _current.reset(token)


def set_current(slug: str):
    return _current.set(slug)


def reset_current(token) -> None:
    _current.reset(token)


def data_path(slug: str) -> Path:
    return data_dir() if slug == MAIN else data_dir() / "locations" / slug


def db_file(slug: str) -> Path:
    return data_path(slug) / "posters.db"


def config_file(slug: str) -> Path:
    return config_dir() / "config.json" if slug == MAIN else config_dir() / "locations" / slug / "config.json"


# ---------- the shared platform database ----------

PLATFORM_SCHEMA = """
CREATE TABLE IF NOT EXISTS locations (
  slug TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Poster designs any location has added a picture for. Other locations can pick from these instead of
-- finding the picture again.
CREATE TABLE IF NOT EXISTS shared_designs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tmdb_id INTEGER,
  title TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('one_sheet', 'bus_shelter', 'shelter', 'banner')),
  name TEXT NOT NULL,
  image_url TEXT,
  image_file TEXT,
  location TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS shared_designs_title ON shared_designs (tmdb_id, title);
-- Site admins run the server. They are not part of any theater: they can list theaters and repair them, nothing more.
CREATE TABLE IF NOT EXISTS site_admins (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  failed_logins INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,                               -- set after repeated wrong passwords; clears itself
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Everything a site admin does to a theater is written here (and to that theater's own activity log).
CREATE TABLE IF NOT EXISTS site_audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  admin TEXT NOT NULL,
  slug TEXT,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
"""

_ready = set()
_ready_lock = threading.Lock()


def reset() -> None:
    """Forget which platform databases were set up (used by the tests when they wipe the data folder)."""
    with _ready_lock:
        _ready.clear()


def upgrade_platform(conn) -> None:
    """The shared design library of an older install only allows one-sheets and standees. Rebuild it to allow the newer kinds."""
    import re
    pattern = r"kind\s+IN\s*\(\s*'one_sheet'\s*,\s*'bus_shelter'\s*\)"
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'shared_designs'").fetchone()
    if not row or not re.search(pattern, row["sql"]):
        return
    ddl = re.sub(pattern, "kind IN ('one_sheet', 'bus_shelter', 'shelter', 'banner')", row["sql"], count=1)
    ddl = re.sub(r"CREATE TABLE\s+(IF NOT EXISTS\s+)?\"?shared_designs\"?", "CREATE TABLE shared_designs_new", ddl, count=1, flags=re.I)
    conn.commit()
    conn.executescript(f"BEGIN; {ddl}; INSERT INTO shared_designs_new SELECT * FROM shared_designs; DROP TABLE shared_designs; "
                       "ALTER TABLE shared_designs_new RENAME TO shared_designs; COMMIT;")
    conn.executescript(PLATFORM_SCHEMA)                        # the rebuilt table lost its index


def platform_path() -> Path:
    return data_dir() / "platform.db"


@contextmanager
def platform_db():
    path = platform_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        with _ready_lock:
            missing = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'shared_designs'").fetchone() is None
            if str(path) not in _ready or missing:
                conn.executescript(PLATFORM_SCHEMA)
                upgrade_platform(conn)
                conn.execute("INSERT OR IGNORE INTO locations (slug, name) VALUES (?, ?)", (MAIN, "Main location"))
                conn.commit()
                _ready.add(str(path))
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- locations ----------

def list_locations(active_only: bool = False) -> list:
    where = "WHERE active = 1" if active_only else ""
    with platform_db() as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM locations {where} ORDER BY slug != ?, name COLLATE NOCASE", (MAIN,))]


def get_location(slug: str):
    with platform_db() as conn:
        row = conn.execute("SELECT * FROM locations WHERE slug = ?", (slug,)).fetchone()
    return dict(row) if row else None


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-")


def create_location(name: str) -> str:
    """Add a theater. Returns its sign-in code: the name plus a few random characters, so codes are unique
    and can't be guessed from a theater's name. Raises ValueError with a message people can read."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("Enter the name of the theater.")
    if len(name) > 60:
        raise ValueError("That theater name is too long.")
    base = slugify(name)[:22].strip("-") or "theater"
    with platform_db() as conn:
        while True:
            slug = f"{base}-{secrets.token_hex(3)}"
            if slug not in RESERVED and not conn.execute("SELECT 1 FROM locations WHERE slug = ?", (slug,)).fetchone():
                break
        conn.execute("INSERT INTO locations (slug, name) VALUES (?, ?)", (slug, name))
    return slug


def rename_location(slug: str, name: str) -> str:
    """Give a theater a new display name. The sign-in code never changes. Returns the cleaned name."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("Enter the name of the theater.")
    if len(name) > 60:
        raise ValueError("That theater name is too long.")
    with platform_db() as conn:
        conn.execute("UPDATE locations SET name = ? WHERE slug = ?", (name, slug))
    return name


def set_active(slug: str, active: bool) -> None:
    with platform_db() as conn:
        conn.execute("UPDATE locations SET active = ? WHERE slug = ?", (1 if active else 0, slug))


# ---------- picture bookkeeping across locations ----------

def image_files_in_use() -> set:
    """Every saved picture any location's variants, or the shared library, still uses."""
    found = set()
    with platform_db() as conn:
        found |= {r[0] for r in conn.execute("SELECT image_file FROM shared_designs WHERE image_file IS NOT NULL")}
        slugs = [r[0] for r in conn.execute("SELECT slug FROM locations")]
    for slug in slugs:
        path = db_file(slug)
        if not path.exists():
            continue
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                found |= {r[0] for r in conn.execute("SELECT image_file FROM poster_variants WHERE image_file IS NOT NULL")}
            finally:
                conn.close()
        except sqlite3.Error:
            continue
    return found


def user_count(slug: str) -> int:
    """How many accounts a location has (read straight from its database file)."""
    path = db_file(slug)
    if not path.exists():
        return 0
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return 0
