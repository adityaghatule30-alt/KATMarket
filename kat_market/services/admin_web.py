"""Owner Admin web dashboard (V50).

Run: KAT_ADMIN_WEB_PORT=8090 python -m kat_market.services.admin_web
Routes: GET/POST /admin/login, GET /admin, GET /admin/api/stats,
POST /admin/rotate, POST /admin/logout. Every protected route
validates the server-side session; frontend checks mean nothing.
"""

import asyncio
import html
import os

from kat_market.services import owner_auth

COOKIE = "kat_admin_session"

LOGIN_PAGE = """<!doctype html><html><head><title>KAT Admin
Login</title><meta name="viewport" content="width=device-width">
<style>body{font-family:sans-serif;background:#14101f;color:#eee;
display:grid;place-items:center;min-height:100vh;margin:0}
.card{background:#221a38;padding:2rem;border-radius:16px;
width:min(92vw,380px)}input{width:100%;padding:.7rem;margin:.4rem 0
1rem;border-radius:8px;border:1px solid #554}button{width:100%;
padding:.8rem;border:0;border-radius:8px;background:#8b5cf6;
color:#fff;font-weight:700}.err{color:#f88}</style></head>
<body><form class="card" method="post" action="/admin/login">
<h1>🐱 KAT Owner Admin</h1>{error}
<label>Discord User ID</label>
<input name="discord_id" required autocomplete="username">
<label>Admin Access Code</label>
<input name="code" type="password" required
 autocomplete="current-password">
<button>Login</button></form></body></html>"""


def _cookie_secure(request):
    return (os.getenv("KAT_ADMIN_COOKIE_SECURE") == "1"
            or request.headers.get("X-Forwarded-Proto") == "https"
            or request.scheme == "https")


def build_app(pool):
    from aiohttp import web

    async def require_owner(request):
        token = request.cookies.get(COOKIE, "")
        owner = await owner_auth.validate_session(pool, token)
        if owner is None:
            raise web.HTTPFound("/admin/login")
        return owner

    async def login_page(request):
        return web.Response(
            text=LOGIN_PAGE.format(error=""),
            content_type="text/html")

    async def login_submit(request):
        data = await request.post()
        try:
            token = await owner_auth.login(
                pool, discord_id=str(data.get("discord_id", "")),
                code=str(data.get("code", "")),
                ip=request.remote or "")
        except ValueError as exc:
            return web.Response(
                status=401,
                text=LOGIN_PAGE.format(
                    error=f'<p class="err">{html.escape(str(exc))}</p>'),
                content_type="text/html")
        response = web.HTTPFound("/admin")
        response.set_cookie(
            COOKIE, token, httponly=True,
            secure=_cookie_secure(request), samesite="Lax",
            max_age=owner_auth.SESSION_HOURS * 3600, path="/admin")
        return response

    async def dashboard(request):
        owner = await require_owner(request)
        stats = await owner_auth.dashboard_stats(pool)
        cards = "".join(
            f"<div class='card'><h2>{html.escape(str(v))}</h2>"
            f"<p>{html.escape(k.replace('_', ' ').title())}</p></div>"
            for k, v in stats.items())
        page = f"""<!doctype html><html><head>
<title>KAT Owner Dashboard</title>
<meta name="viewport" content="width=device-width">
<style>body{{font-family:sans-serif;background:#14101f;
color:#eee;margin:2rem}}.grid{{display:grid;gap:1rem;
grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}}
.card{{background:#221a38;padding:1rem;border-radius:14px}}
button{{padding:.6rem 1rem;border:0;border-radius:8px;
background:#8b5cf6;color:#fff}}</style></head><body>
<h1>👑 KAT Owner Dashboard</h1>
<p>Owner: {html.escape(str(owner))}</p>
<div class="grid">{cards}</div>
<h2>Sections</h2><p>User management • Partner servers •
Applications • Bot • Economy • Transactions • Reports •
Security logs • Settings — live counts above, detailed
management in Discord /owner, /staff, /set.</p>
<form method="post" action="/admin/rotate">
<button>Rotate Access Code</button></form>
<form method="post" action="/admin/logout">
<button>Logout</button></form>
</body></html>"""
        return web.Response(text=page, content_type="text/html")

    async def api_stats(request):
        await require_owner(request)
        return web.json_response(
            await owner_auth.dashboard_stats(pool))

    async def rotate(request):
        await require_owner(request)
        code = await owner_auth.generate_access_code(pool)
        # Shown once to the authenticated owner; sessions were
        # invalidated by rotation, so they must log in again.
        response = web.Response(
            text=f"New access code (shown once): {code}\n"
                 "All sessions invalidated. Log in again.",
            content_type="text/plain")
        response.del_cookie(COOKIE, path="/admin")
        return response

    async def logout(request):
        await owner_auth.logout(
            pool, request.cookies.get(COOKIE, ""))
        response = web.HTTPFound("/admin/login")
        response.del_cookie(COOKIE, path="/admin")
        return response

    app = web.Application()
    app.router.add_get("/admin/login", login_page)
    app.router.add_post("/admin/login", login_submit)
    app.router.add_get("/admin", dashboard)
    app.router.add_get("/admin/api/stats", api_stats)
    app.router.add_post("/admin/rotate", rotate)
    app.router.add_post("/admin/logout", logout)
    return app


async def run_server():
    from aiohttp import web
    from kat_market.database.connection import (
        get_pool, initialize_database)
    await initialize_database()
    port = int(os.getenv("KAT_ADMIN_WEB_PORT", "8090"))
    runner = web.AppRunner(build_app(get_pool()))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    print(f"[KAT] Owner Admin listening on port {port}")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(run_server())
