"""Accounts: SQLite + scrypt + signed HttpOnly cookie (stdlib only)."""
import hashlib, hmac, os, secrets, sqlite3, time
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from .config import get_cache_dir

router = APIRouter()
FRONT = Path(os.getenv("FRONTEND_DIR", Path(__file__).resolve().parents[2] / "frontend"))
OPEN = {"/login", "/api/health", "/api/auth/login", "/api/auth/register"}

def _db():
    c = sqlite3.connect(get_cache_dir() / "users.db")
    c.execute("CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB)")
    return c

def _key():
    p = get_cache_dir() / "secret.key"
    if not p.exists():
        p.write_bytes(secrets.token_bytes(32))
    return p.read_bytes()

def _hash(pw, salt):
    return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)

def _sign(msg):
    return hmac.new(_key(), msg.encode(), "sha256").hexdigest()

def user_of(req):
    try:
        name, exp, sig = req.cookies["session"].split(".")
        if hmac.compare_digest(sig, _sign(f"{name}.{exp}")) and int(exp) > time.time():
            return name
    except (KeyError, ValueError, TypeError):
        pass

class Creds(BaseModel):
    username: str = Field(..., pattern=r"^[A-Za-z0-9_-]{3,30}$")
    password: str = Field(..., min_length=8, max_length=128)

def _start(res, name):
    body = f"{name}.{int(time.time()) + 604800}"
    res.set_cookie("session", f"{body}.{_sign(body)}", max_age=604800, httponly=True, samesite="lax")
    return {"username": name}

@router.post("/api/auth/register")
def register(c: Creds, res: Response):
    salt = secrets.token_bytes(16)
    db = _db()
    try:
        with db:
            db.execute("INSERT INTO users VALUES(?,?,?)", (c.username.lower(), salt, _hash(c.password, salt)))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That username is taken.")
    finally:
        db.close()
    return _start(res, c.username.lower())

@router.post("/api/auth/login")
def login(c: Creds, res: Response):
    db = _db()
    row = db.execute("SELECT salt, hash FROM users WHERE name=?", (c.username.lower(),)).fetchone()
    db.close()
    if not row or not hmac.compare_digest(row[1], _hash(c.password, row[0])):
        raise HTTPException(401, "Wrong username or password.")
    return _start(res, c.username.lower())

@router.post("/api/auth/logout")
def logout(res: Response):
    res.delete_cookie("session")
    return {}

@router.get("/login")
def page():
    return FileResponse(FRONT / "login.html")

async def guard(request: Request, call_next):
    path = request.url.path
    if path in OPEN or user_of(request):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "Sign in first."}, 401)
    return RedirectResponse("/login")
