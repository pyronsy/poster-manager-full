"""The site admin pages (/site). See siteadmin.py for what a site admin can and cannot do."""
import time

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from . import locations, siteadmin


def make_router(render, go, flash) -> APIRouter:
    """Built by main.py, which hands over its page helpers (this file can't import main without a loop)."""
    router = APIRouter(prefix="/site")

    SESSION_HOURS = 8          # a site admin session is short, unlike a crew member's month-long one

    def require_site(request: Request):
        started = request.session.get("site_at") or 0
        admin = siteadmin.get(request.session.get("site_admin") or 0) if time.time() - started < SESSION_HOURS * 3600 else None
        if admin is None:
            raise HTTPException(status_code=303, headers={"Location": "/site/login"})
        return admin

    def page(request, name, admin, status_code=200, **context):
        response = render(request, name, None, status_code=status_code, site=admin, **context)
        response.headers["Cache-Control"] = "no-store"
        return response

    def known(slug: str) -> dict:
        place = locations.get_location(slug) if locations.SLUG_RE.match(slug) else None
        if place is None:
            raise HTTPException(status_code=404, detail="No such theater.")
        return place

    # ---------- sign in ----------

    @router.get("/login")
    def login_form(request: Request):
        if siteadmin.get(request.session.get("site_admin") or 0) and time.time() - (request.session.get("site_at") or 0) < SESSION_HOURS * 3600:
            return go("/site")
        return render(request, "site_login.html", None)

    @router.post("/login")
    def login_submit(request: Request, username: str = Form(""), password: str = Form("")):
        admin, message = siteadmin.authenticate(username, password)
        if admin is None:
            return render(request, "site_login.html", None, status_code=401, error=message, username=username)
        request.session.clear()                         # never carries a theater sign-in along
        request.session["site_admin"] = admin["id"]
        request.session["site_at"] = int(time.time())
        siteadmin.audit(admin["username"], None, "sign_in", "")
        return go("/site")

    @router.post("/logout")
    def logout(request: Request):
        request.session.clear()
        return go("/site/login")

    @router.post("/password")
    def change_password(request: Request, current: str = Form(""), new: str = Form(""), confirm: str = Form(""),
                        admin=Depends(require_site)):
        problem = "The two passwords don't match." if new != confirm else siteadmin.change_password(admin["id"], current, new)
        if problem:
            return page(request, "site_home.html", admin, status_code=400, error=problem, theaters=theaters())
        siteadmin.audit(admin["username"], None, "change_password", "")
        flash(request, "Password changed.")
        return go("/site")

    # ---------- the list ----------

    def theaters():
        found = []
        for place in locations.list_locations():
            found.append({**place, **siteadmin.overview(place["slug"])})
        return found

    @router.get("")
    def home(request: Request, admin=Depends(require_site)):
        return page(request, "site_home.html", admin, theaters=theaters())

    @router.get("/log")
    def audit_log(request: Request, admin=Depends(require_site)):
        return page(request, "site_log.html", admin, entries=siteadmin.recent_log(), places={p["slug"]: p["name"] for p in locations.list_locations()})

    # ---------- one theater ----------

    def theater_page(request, admin, slug, status_code=200, **context):
        place = known(slug)
        return page(request, "site_theater.html", admin, status_code=status_code, place=place, info=siteadmin.overview(slug),
                    accounts=siteadmin.accounts(slug), entries=siteadmin.recent_log(20, slug), **context)

    @router.get("/{slug}")
    def theater(request: Request, slug: str, admin=Depends(require_site)):
        return theater_page(request, admin, slug)

    @router.post("/{slug}/repair")
    def repair(request: Request, slug: str, admin=Depends(require_site)):
        known(slug)
        return theater_page(request, admin, slug, report=siteadmin.check_and_repair(admin["username"], slug))

    @router.post("/{slug}/rename")
    def rename(request: Request, slug: str, name: str = Form(""), admin=Depends(require_site)):
        known(slug)
        try:
            new_name = locations.rename_location(slug, name)
        except ValueError as err:
            return theater_page(request, admin, slug, status_code=400, error=str(err))
        siteadmin.audit(admin["username"], slug, "rename", new_name)
        flash(request, "Renamed. The sign-in code is unchanged.")
        return go(f"/site/{slug}")

    @router.post("/{slug}/active")
    def active(request: Request, slug: str, on: str = Form(""), admin=Depends(require_site)):
        known(slug)
        locations.set_active(slug, bool(on))
        siteadmin.audit(admin["username"], slug, "switch_on" if on else "switch_off", "")
        flash(request, "Theater switched on." if on else "Theater switched off. Nobody can sign in to it until it is switched on.")
        return go(f"/site/{slug}")

    @router.post("/{slug}/accounts/{user_id}/unlock")
    def unlock(request: Request, slug: str, user_id: int, admin=Depends(require_site)):
        known(slug)
        done = siteadmin.unlock_account(admin["username"], slug, user_id)
        if done is None:
            raise HTTPException(status_code=404, detail="No such account.")
        return page(request, "site_secret.html", admin, place=known(slug), username=done[0], temp=done[1])

    @router.post("/{slug}/accounts/{user_id}/email")
    def email(request: Request, slug: str, user_id: int, email: str = Form(""), admin=Depends(require_site)):
        known(slug)
        if not siteadmin.set_email(admin["username"], slug, user_id, email):
            return theater_page(request, admin, slug, status_code=400, error="Enter a valid email address for an existing account.")
        flash(request, "Email address changed.")
        return go(f"/site/{slug}")

    @router.post("/{slug}/admins")
    def add_admin(request: Request, slug: str, username: str = Form(""), display_name: str = Form(""),
                  email: str = Form(""), admin=Depends(require_site)):
        known(slug)
        temp, problem = siteadmin.add_admin(admin["username"], slug, username, display_name, email)
        if problem:
            return theater_page(request, admin, slug, status_code=400, error=problem)
        return page(request, "site_secret.html", admin, place=known(slug), username=username.strip(), temp=temp)

    return router
