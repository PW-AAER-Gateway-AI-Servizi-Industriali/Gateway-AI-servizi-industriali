import json
import re
import time
import uuid

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from .clients import ModelClient, ServiceClient
from .config import ROOT, Settings
from .policy import Rejected, preliminary, validate_decision
from .security import issue_token, token_username
from .store import PostgresStore

MESSAGES = json.loads((ROOT / "config" / "messaggi.json").read_text(encoding="utf-8"))
MAX_BODY = 16384


def error_response(reason: str, status: int, request_id):
    return jsonify(
        codice_motivo=reason,
        messaggio=MESSAGES.get(reason, "Richiesta non disponibile."),
        request_id=str(request_id),
    ), status


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Chiave duplicata")
        result[key] = value
    return result


def read_object():
    if request.mimetype != "application/json":
        raise Rejected("RICHIESTA_NON_VALIDA", 400)
    try:
        body = request.get_data(cache=False)
        obj = json.loads(body, object_pairs_hook=unique_object)
        if not isinstance(obj, dict):
            raise ValueError()
        return obj
    except RequestEntityTooLarge:
        raise Rejected("RICHIESTA_NON_VALIDA", 413) from None
    except (ValueError, UnicodeError, RecursionError):
        raise Rejected("RICHIESTA_NON_VALIDA", 400) from None


def create_app(settings=None, store=None, model=None, services=None):
    settings = settings or Settings.from_env()
    store = store or PostgresStore(settings.database_url)
    model = model or ModelClient(settings, (ROOT / "config" / "regole_aziendali.txt").read_text(encoding="utf-8"))
    services = services or ServiceClient(settings)
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY

    @app.before_request
    def begin_audit():
        g.started = time.monotonic()
        g.request_id = uuid.uuid4()
        g.username = None
        g.api = None
        g.reason = None

    @app.errorhandler(Rejected)
    def rejected_handler(exc):
        g.reason = exc.reason
        return error_response(exc.reason, exc.status, g.request_id)

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        if isinstance(exc, HTTPException):
            return exc
        g.reason = "SERVIZIO_NON_DISPONIBILE"
        return error_response(g.reason, 503, g.request_id)

    @app.after_request
    def finish_audit(response):
        endpoint = request.path if request.path in {"/login", "/consulta"} else "sconosciuto"
        try:
            store.audit(g.request_id, g.username, endpoint, response.status_code, g.reason, g.api,
                        int((time.monotonic() - g.started) * 1000))
        except Exception:
            response = app.make_response(error_response("SERVIZIO_NON_DISPONIBILE", 503, g.request_id))
        response.headers["X-Request-ID"] = str(g.request_id)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/login", provide_automatic_options=False)
    def login():
        body = read_object()
        username, password = body.get("username"), body.get("password")
        if (set(body) != {"username", "password"} or not isinstance(username, str)
                or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", username)
                or not isinstance(password, str) or not 1 <= len(password) <= 1024):
            raise Rejected("RICHIESTA_NON_VALIDA", 400)
        g.username = username
        ip = request.remote_addr or "unknown"
        role, reason = store.login(username, password, ip, settings.login_attempts, settings.login_block_seconds)
        if reason:
            raise Rejected(reason, 429 if reason == "TROPPI_TENTATIVI" else 401)
        return jsonify(token=issue_token(username, settings.token_secret, settings.token_seconds),
                       tipo="Bearer", scadenza_secondi=settings.token_seconds, ruolo=role)

    @app.post("/consulta", provide_automatic_options=False)
    def consult():
        authorization = request.headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        username = token_username(token, settings.token_secret) if scheme.lower() == "bearer" else None
        if not username:
            raise Rejected("TOKEN_NON_VALIDO", 401)
        role = store.user_role(username)
        if not role:
            raise Rejected("TOKEN_NON_VALIDO", 401)
        g.username = username
        body = read_object()
        text = body.get("testo")
        if set(body) != {"testo"} or not isinstance(text, str) or not 1 <= len(text.strip()) <= 4000:
            raise Rejected("RICHIESTA_NON_VALIDA", 400)
        if not store.consume_quota(username, settings.hourly_quota):
            raise Rejected("QUOTA_ESAURITA", 429)
        found = preliminary(text)
        decision = model.evaluate(text, role)
        permissions = store.permissions(role)
        api, codes = validate_decision(decision, found, role, permissions)
        g.api = api
        data = services.consult(api, codes)
        return jsonify(request_id=str(g.request_id), api=api, dati=data)

    return app
