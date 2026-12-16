import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import db, users
from .config import ROOT, settings
from .gateway import auth, ratelimit
from .gateway.middleware import GatewayMiddleware
from .gateway.routes import router
from .pipeline import CallSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not settings.jwt_secret_from_env:
        log.warning("JWT_SECRET is not set: using a random secret, so logins reset on every restart")
    db.init_pool()
    db.init_schema()
    if settings.admin_email and settings.admin_password and not users.by_email(settings.admin_email):
        users.create(settings.admin_email, auth.hash_password(settings.admin_password), "Clinic Admin", "0000000000", "admin")
        log.info("created admin user %s", settings.admin_email)
    yield
    db.close_pool()


app = FastAPI(title="Clinic Voice Agent", lifespan=lifespan)
app.add_middleware(GatewayMiddleware)
app.include_router(router)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/admin")
async def admin_page():
    return FileResponse(ROOT / "static" / "admin.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.websocket("/ws/call")
async def call(ws: WebSocket):
    """Browsers can't set headers on WebSockets, so the first message must be {"token": "<access jwt>"}.
    This keeps the token out of URLs and access logs."""
    await ws.accept()
    try:
        ratelimit.enforce("auth", ws.client.host if ws.client else "unknown")
        first = await asyncio.wait_for(ws.receive_json(), timeout=5)
        user = await asyncio.to_thread(auth.user_from_token, str(first.get("token", "")))
    except Exception:
        with contextlib.suppress(Exception):
            await ws.close(code=4401)
        return
    await CallSession(ws, user).run()
