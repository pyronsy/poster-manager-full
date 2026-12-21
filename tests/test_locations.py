import re
import shutil

from app import config, images, library, locations
from app.db import config_dir, data_dir, db, db_path, init_db

PNG_A = b"\x89PNG\r\n\x1a\n" + b"a" * 64
PNG_B = b"\x89PNG\r\n\x1a\n" + b"b" * 64


def fresh():
    """Back to a single empty main location with an empty platform database and no saved pictures."""
    locations.platform_path().unlink(missing_ok=True)
    shutil.rmtree(data_dir() / "locations", ignore_errors=True)
    shutil.rmtree(config_dir() / "locations", ignore_errors=True)
    shutil.rmtree(images.images_dir(), ignore_errors=True)
    for path in (db_path(), config.config_path()):
        path.unlink(missing_ok=True)
    locations.reset()
    config.reset_cache()
    init_db()


def add_theater(name):
    slug = locations.create_location(name)
    with locations.use(slug):
        init_db()
    return slug


def add_movie(title, tmdb_id=None):
    with db() as conn:
        return conn.execute("INSERT INTO movies (title, tmdb_id) VALUES (?, ?)", (title, tmdb_id)).lastrowid


def add_variant(movie_id, name, kind="one_sheet", image_file=None, image_url=None):
    with db() as conn:
        return conn.execute("INSERT INTO poster_variants (movie_id, name, kind, copies, image_file, image_url) VALUES (?, ?, ?, 1, ?, ?)",
                            (movie_id, name, kind, image_file, image_url)).lastrowid


def test_each_theater_has_its_own_database_and_settings():
    fresh()
    slug = add_theater("Downtown Cinema")
    assert re.fullmatch(r"downtown-cinema-[0-9a-f]{6}", slug)
    add_movie("Main Only")
    with locations.use(slug):
        assert db_path() == data_dir() / "locations" / slug / "posters.db"
        with db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0] == 0
            conn.execute("INSERT INTO users (username, display_name, role, password_hash) VALUES ('a', 'A', 'admin', 'x')")
        add_movie("Downtown Only")
        config.save(area_name_inside="Lobby")
        assert config.get("area_name_inside") == "Lobby"
    with db() as conn:
        assert [r["title"] for r in conn.execute("SELECT title FROM movies")] == ["Main Only"]
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert config.get("area_name_inside") == "Inside"                       # the main location is untouched
    assert locations.current() == locations.MAIN
    assert locations.user_count(slug) == 1 and locations.user_count("main") == 0


def test_each_theater_has_its_own_tmdb_key():
    fresh()
    slug = add_theater("Second")
    config.save(tmdb_api_key="main-key")
    with locations.use(slug):
        assert config.get("tmdb_api_key") == ""
        config.save(tmdb_api_key="second-key")
    assert config.get("tmdb_api_key") == "main-key"


def test_theater_codes_are_unique_and_do_not_reveal_other_theaters():
    fresh()
    first, second = locations.create_location("Riverside 12"), locations.create_location("Riverside 12")
    assert first != second and re.fullmatch(r"riverside-12-[0-9a-f]{6}", first)       # the same name is fine; the codes differ
    for bad, words in (("", "Enter the name"), ("x" * 61, "too long")):
        try:
            locations.create_location(bad)
        except ValueError as err:
            assert words in str(err)
        else:
            raise AssertionError(f"{bad!r} was accepted")
    assert locations.create_location("!!!").startswith("theater-")
    assert all(locations.SLUG_RE.match(p["slug"]) for p in locations.list_locations())
    locations.set_active(first, False)
    assert first not in [p["slug"] for p in locations.list_locations(active_only=True)]


def test_a_picture_added_by_one_theater_is_offered_to_the_others():
    fresh()
    movie = add_movie("Big Movie", tmdb_id=42)
    variant = add_variant(movie, "Teaser", image_file="a" * 40 + ".png")
    with db() as conn:
        row = dict(conn.execute("SELECT v.*, m.title, m.tmdb_id FROM poster_variants v JOIN movies m ON m.id = v.movie_id").fetchone())
    assert library.publish({"title": "Big Movie", "tmdb_id": 42}, row) is True
    assert library.publish({"title": "big movie", "tmdb_id": 42}, row) is False         # the same picture isn't listed twice
    assert library.publish({"title": "No Picture", "tmdb_id": None}, {"name": "x", "kind": "one_sheet"}) is False

    slug = add_theater("Second")
    with locations.use(slug):
        mine = {"id": add_movie("Big Movie (renamed locally)", tmdb_id=42), "title": "Big Movie (renamed locally)", "tmdb_id": 42}
        found = library.designs_for(mine)
        assert [(d["name"], d["location"]) for d in found] == [("Teaser", "main")]      # matched by TMDB id, whatever the title
        typed = {"title": "BIG MOVIE", "tmdb_id": None}
        assert [d["name"] for d in library.designs_for(typed)] == ["Teaser"]            # or by title
        assert library.designs_for({"title": "Other", "tmdb_id": 7}) == []
        assert library.designs_for(mine, [{"image_file": "a" * 40 + ".png"}]) == []     # already has that picture
    assert variant


def test_publish_all_fills_the_library_from_every_theater():
    fresh()
    movie = add_movie("Old Movie")
    add_variant(movie, "Teaser", image_url="https://example.com/a.png")
    slug = add_theater("Second")
    with locations.use(slug):
        add_variant(add_movie("Another"), "Final", kind="bus_shelter", image_file="b" * 40 + ".png")
    assert library.publish_all() == 2
    assert library.publish_all() == 0
    assert sorted((d["title"], d["location"]) for d in library.designs_for({"title": "Another", "tmdb_id": None})) == [("Another", slug)]


def test_cleanup_keeps_pictures_any_theater_or_the_library_still_uses():
    fresh()
    keep_main, keep_second, keep_library, drop = (images.store(p) for p in (PNG_A, PNG_B, PNG_A + b"1", PNG_B + b"2"))
    add_variant(add_movie("A"), "v", image_file=keep_main)
    slug = add_theater("Second")
    with locations.use(slug):
        add_variant(add_movie("B"), "v", image_file=keep_second)
    library.publish({"title": "C", "tmdb_id": None}, {"name": "v", "kind": "one_sheet", "image_file": keep_library, "image_url": None})
    assert images.sweep() == 1
    left = {p.name for p in images.images_dir().iterdir()}
    assert left == {keep_main, keep_second, keep_library} and drop not in left
    assert images.sweep() == 0


def test_the_shared_library_of_an_older_install_accepts_the_newer_kinds():
    import sqlite3
    from app import library
    locations.platform_path().unlink(missing_ok=True)
    locations.reset()
    old = sqlite3.connect(locations.platform_path())
    old.executescript(locations.PLATFORM_SCHEMA.replace("'one_sheet', 'bus_shelter', 'shelter', 'banner'", "'one_sheet', 'bus_shelter'"))
    old.execute("INSERT INTO shared_designs (title, kind, name, image_url, location) VALUES ('Film', 'one_sheet', 'Teaser', 'https://x/a.png', 'main')")
    old.commit(); old.close()
    locations.reset()
    for kind in ("shelter", "banner"):
        assert library.publish({"title": "Film", "tmdb_id": None}, {"kind": kind, "name": kind, "image_url": f"https://x/{kind}.png", "image_file": None})
    with locations.platform_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shared_designs").fetchone()[0] == 3
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'shared_designs_title'").fetchone()


def test_each_theater_has_its_own_page_design_and_logo():
    from app import design
    fresh()
    other = add_theater("Riverside 12")
    with db() as conn:
        design.save_site(conn, {"theme": "dark", "site_name": "Main Street Cinema"})
        design.save_logo(conn, PNG_B)
    with locations.use(other):
        with db() as conn:
            assert design.site(conn) == {} and design.logo(conn) is None and not design.has_logo(conn)
            design.save_site(conn, {"accent": "green"})
    with db() as conn:
        assert design.site(conn)["theme"] == "dark" and "accent" not in design.site(conn) and design.has_logo(conn)
