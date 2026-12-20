import os
import html
import json
import time
import secrets
import sqlite3
import asyncio
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

NAME = 'Storage'
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env', interpolate=False)
os.umask(0o077)
DATA = ROOT / os.getenv('DATA_DIR', 'data')
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
URL = os.getenv('DATABASE_URL')
ORIGIN = os.getenv('PUBLIC_ORIGIN', '').rstrip('/')
PASSWORD = os.getenv('PASSWORD_HASH')
HUB_KEY = os.getenv('HUB_KEY')
if HUB_KEY and (len(HUB_KEY)<32 or not ORIGIN):
    raise RuntimeError('Invalid hub configuration')
if not PASSWORD and not HUB_KEY:
    raise RuntimeError('Run python setup.py before starting the server')
COOKIE = NAME.lower() + '_auth'
sessions = {}
attempts = deque()


@contextmanager
def database():
    if URL:
        import psycopg
        db = psycopg.connect(URL, connect_timeout=5)
    else:
        db = sqlite3.connect(DATA / (NAME + '.sqlite3'), timeout=10)
    try:
        def execute(query, args=()):
            return db.execute(query.replace('?', '%s') if URL else query, args)
        yield execute
        db.commit()
    finally:
        db.close()


with database() as sql:
    sql('CREATE TABLE IF NOT EXISTS personal_apps (app TEXT PRIMARY KEY, rev BIGINT NOT NULL, payload TEXT NOT NULL)')
    sql('INSERT INTO personal_apps VALUES (?,0,?) ON CONFLICT(app) DO NOTHING', (NAME, 'null'))


def read_state():
    with database() as sql:
        version, raw = sql('SELECT rev,payload FROM personal_apps WHERE app=?', (NAME,)).fetchone()
        return dict(version=version, data=json.loads(raw))


def write_state(version, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False)
    with database() as sql:
        changed = sql('UPDATE personal_apps SET rev=rev+1,payload=? WHERE app=? AND rev=?',
                      (raw, NAME, version)).rowcount
        if changed != 1:
            raise HTTPException(409, 'Version conflict')
    return {'version': version + 1}


@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        if NAME == 'Storage':
            await vault.close()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware('http')
async def guard(req: Request, call_next):
    if HUB_KEY:
        supplied = req.headers.get('x-hub-key','').encode()
        if not secrets.compare_digest(supplied, HUB_KEY.encode()) or req.url.path in ('/api/login','/api/logout'):
            return Response(status_code=403)
        req.state.hub = True
    if req.method not in ('GET', 'HEAD'):
        origin = req.headers.get('origin')
        if req.headers.get('x-app') != NAME or (origin and origin != (ORIGIN or str(req.base_url).rstrip('/'))):
            return Response(status_code=403)
    result = await call_next(req)
    result.headers.update({'Cache-Control': 'private, no-store', 'X-Frame-Options': 'DENY',
                           'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'same-origin',
                           'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})
    return result


def logged(req):
    return getattr(req.state, 'hub', False) or sessions.get(req.cookies.get(COOKIE), 0) > time.time()


def require(req: Request):
    if not logged(req):
        raise HTTPException(401)


@app.get('/api/version', dependencies=[Depends(require)])
def version():
    with database() as sql:
        rev = sql('SELECT rev FROM personal_apps WHERE app=?', (NAME,)).fetchone()[0]
    return dict(release=os.getenv('HUB_RELEASE','local'),owner=True,revision=rev)


@app.get('/')
def home(req: Request):
    if HUB_KEY:
        release = html.escape(os.getenv('HUB_RELEASE','local'), quote=True)
        page = (ROOT / 'index.html').read_text().replace('<html ', '<html data-server data-hub ', 1)
        marker = f'<meta name="hub-release" content="{release}"><script defer src="/install.js"></script>'
        return HTMLResponse(page.replace('<title>',marker+'<title>',1))
    if logged(req):
        return FileResponse(ROOT / 'index.html')
    return HTMLResponse((ROOT / 'login.html').read_text().replace('APPNAME', NAME))


@app.post('/api/login')
async def login(req: Request):
    now = time.time()
    while attempts and attempts[0] < now - 60:
        attempts.popleft()
    if len(attempts) >= 6:
        raise HTTPException(429)
    attempts.append(now)
    raw = await limited(req, 1024)
    try:
        await asyncio.to_thread(PasswordHasher().verify, PASSWORD, raw)
    except VerificationError:
        raise HTTPException(401)
    for token in list(sessions):
        if sessions[token] < now:
            del sessions[token]
    token = secrets.token_urlsafe(32)
    sessions[token] = now + 86400
    res = Response(status_code=204)
    res.set_cookie(COOKIE, token, max_age=86400, httponly=True, samesite='strict',
                   secure=ORIGIN.startswith('https:') or req.url.scheme == 'https')
    return res


@app.post('/api/logout')
def logout(req: Request):
    sessions.pop(req.cookies.get(COOKIE), None)
    res = Response(status_code=204)
    res.delete_cookie(COOKIE)
    return res


async def limited(req, limit):
    body = bytearray()
    async for chunk in req.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413)
        body.extend(chunk)
    return bytes(body)


if NAME == 'Storage':
    if os.getenv("TELEGRAM_ENV"):
        load_dotenv(os.environ["TELEGRAM_ENV"],interpolate=False)
    import vault
    vault.install(app, require, DATA, read_state, write_state, limited)
else:
    @app.get('/api/state', dependencies=[Depends(require)])
    def load():
        return read_state()

    @app.put('/api/state', dependencies=[Depends(require)])
    async def put(req: Request):
        try:
            body = json.loads(await limited(req, 16 * 1024 * 1024))
            payload = body['data']
            fields = ('tasks','projects','sessions') if NAME == 'Planner' else ('accounts','tx','bills','budgets','goals')
            if not isinstance(payload, dict) or not all(isinstance(payload.get(k), list) for k in fields):
                raise ValueError()
            if NAME == 'Planner' and not all(isinstance(payload.get(k), dict) for k in ('notes','clock')):
                raise ValueError()
            return await asyncio.to_thread(write_state, int(body['version']), payload)
        except (ValueError, KeyError, TypeError):
            raise HTTPException(422)
