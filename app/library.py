"""The shared library of poster designs.

Whenever a location saves a picture for a poster variant, the design is also added to the library. Another
location adding the same title can then pick one of those designs (name, type and picture) instead of finding
the picture again. Pictures live in one shared folder, so nothing is copied.
"""
from . import locations


def publish(movie: dict, variant: dict, location: str = None) -> bool:
    """Add a variant's design to the library. Returns False if it has no picture or is already there."""
    image_file, image_url = variant.get("image_file"), variant.get("image_url")
    if not (image_file or image_url):
        return False
    with locations.platform_db() as conn:
        same = conn.execute(
            """SELECT 1 FROM shared_designs WHERE kind = ? AND title = ? COLLATE NOCASE
               AND ((? IS NOT NULL AND image_file = ?) OR (? IS NULL AND image_url = ?))""",
            (variant["kind"], movie["title"], image_file, image_file, image_file, image_url)).fetchone()
        if same:
            return False
        conn.execute(
            "INSERT INTO shared_designs (tmdb_id, title, kind, name, image_url, image_file, location) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (movie.get("tmdb_id"), movie["title"], variant["kind"], variant["name"], image_url, image_file,
             location or locations.current()))
    return True


def designs_for(movie: dict, own_variants=()) -> list:
    """Library designs for this title (matched by TMDB id, or by title), minus any picture this movie already has."""
    with locations.platform_db() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT * FROM shared_designs WHERE (tmdb_id IS NOT NULL AND tmdb_id = ?) OR title = ? COLLATE NOCASE
               ORDER BY kind, name COLLATE NOCASE, id""", (movie.get("tmdb_id"), movie["title"]))]
    have_files = {v["image_file"] for v in own_variants if v.get("image_file")}
    have_urls = {v["image_url"] for v in own_variants if v.get("image_url")}
    return [r for r in rows if not ((r["image_file"] and r["image_file"] in have_files)
                                    or (not r["image_file"] and r["image_url"] in have_urls))]


def get(design_id: int):
    with locations.platform_db() as conn:
        row = conn.execute("SELECT * FROM shared_designs WHERE id = ?", (design_id,)).fetchone()
    return dict(row) if row else None


def publish_all() -> int:
    """Add every existing picture in every location to the library (done at start-up, so older installs fill it)."""
    from .db import db
    added = 0
    for place in locations.list_locations():
        if not locations.db_file(place["slug"]).exists():
            continue
        with locations.use(place["slug"]):
            with db() as conn:
                rows = conn.execute(
                    """SELECT v.name, v.kind, v.image_url, v.image_file, m.title, m.tmdb_id
                       FROM poster_variants v JOIN movies m ON m.id = v.movie_id
                       WHERE v.image_file IS NOT NULL OR v.image_url IS NOT NULL""").fetchall()
            for row in rows:
                added += publish({"title": row["title"], "tmdb_id": row["tmdb_id"]}, dict(row), place["slug"])
    return added
