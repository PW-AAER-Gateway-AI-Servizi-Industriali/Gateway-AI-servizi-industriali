import json, re, time, uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .clients import ModelClient, ServiceClient
from .config import ROOT, Settings
from .policy import Rejected, preliminary, validate_decision
from .security import issue_token, token_username
from .store import PostgresStore

MESSAGES = json.loads((ROOT / "config" / "messaggi.json").read_text(encoding="utf-8"))
MAX_BODY = 16384


def error_response(reason: str, status: int, request_id):
    return JSONResponse(status_code=status, content={
        "codice_motivo": reason, "messaggio": MESSAGES.get(reason, "Richiesta non disponibile."),
        "request_id": str(request_id),
    })


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Chiave duplicata")
        result[key] = value
    return result


async def read_object(request: Request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise Rejected("RICHIESTA_NON_VALIDA", 400)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise Rejected("RICHIESTA_NON_VALIDA", 413)
        body.extend(chunk)
    try:
        obj = json.loads(body, object_pairs_hook=unique_object)
        if not isinstance(obj, dict):
            raise ValueError()
        return obj
    except (ValueError, UnicodeError, RecursionError):
        raise Rejected("RICHIESTA_NON_VALIDA", 400) from None


def create_app(settings=None, store=None, model=None, services=None):
    settings = settings or Settings.from_env()
    store = store or PostgresStore(settings.database_url)
    model = model or ModelClient(settings, (ROOT / "config" / "regole_aziendali.txt").read_text(encoding="utf-8"))
    services = services or ServiceClient(settings)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def audit_middleware(request: Request, call_next):
        started = time.monotonic()
        request.state.request_id = uuid.uuid4()
        request.state.username = None
        request.state.api = None
        request.state.reason = None
        endpoint = request.url.path if request.url.path in {"/login", "/consulta"} else "sconosciuto"
        try:
            response = await call_next(request)
        except Rejected as exc:
            request.state.reason = exc.reason
            response = error_response(exc.reason, exc.status, request.state.request_id)
        except Exception:
            request.state.reason = "SERVIZIO_NON_DISPONIBILE"
            response = error_response(request.state.reason, 503, request.state.request_id)
        try:
            await run_in_threadpool(store.audit, request.state.request_id, request.state.username,
                                   endpoint, response.status_code, request.state.reason, request.state.api,
                                   int((time.monotonic() - started) * 1000))
        except Exception:
            response = error_response("SERVIZIO_NON_DISPONIBILE", 503, request.state.request_id)
        response.headers["X-Request-ID"] = str(request.state.request_id)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Rejected)
    async def rejected_handler(request: Request, exc: Rejected):
        request.state.reason = exc.reason
        return error_response(exc.reason, exc.status, request.state.request_id)

    @app.post("/login")
    async def login(request: Request):
        body = await read_object(request)
        username, password = body.get("username"), body.get("password")
        if (set(body) != {"username", "password"} or not isinstance(username, str)
                or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", username)
                or not isinstance(password, str) or not 1 <= len(password) <= 1024):
            raise Rejected("RICHIESTA_NON_VALIDA", 400)
        request.state.username = username
        ip = request.client.host if request.client else "unknown"
        role, reason = await run_in_threadpool(store.login, username, password, ip,
                                                settings.login_attempts, settings.login_block_seconds)
        if reason:
            raise Rejected(reason, 429 if reason == "TROPPI_TENTATIVI" else 401)
        return {"token": issue_token(username, settings.token_secret, settings.token_seconds),
                "tipo": "Bearer", "scadenza_secondi": settings.token_seconds, "ruolo": role}

    @app.post("/consulta")
    async def consult(request: Request):
        authorization = request.headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        username = token_username(token, settings.token_secret) if scheme.lower() == "bearer" else None
        if not username:
            raise Rejected("TOKEN_NON_VALIDO", 401)
        role = await run_in_threadpool(store.user_role, username)
        if not role:
            raise Rejected("TOKEN_NON_VALIDO", 401)
        request.state.username = username
        body = await read_object(request)
        text = body.get("testo")
        if set(body) != {"testo"} or not isinstance(text, str) or not 1 <= len(text.strip()) <= 4000:
            raise Rejected("RICHIESTA_NON_VALIDA", 400)
        if not await run_in_threadpool(store.consume_quota, username, settings.hourly_quota):
            raise Rejected("QUOTA_ESAURITA", 429)
        found = preliminary(text)
        decision = await model.evaluate(text, role)
        permissions = await run_in_threadpool(store.permissions, role)
        api, codes = validate_decision(decision, found, role, permissions)
        request.state.api = api
        data = await services.consult(api, codes)
        return {"request_id": str(request.state.request_id), "api": api, "dati": data}

    return app
