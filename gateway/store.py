from datetime import timedelta

from .security import hash_password, verify_password


class PostgresStore:
    def __init__(self, database_url: str):
        self.database_url = database_url
        self.dummy_hash = hash_password("password-fittizia-non-utilizzata")

    def connect(self):
        import psycopg
        return psycopg.connect(self.database_url, connect_timeout=5)

    def login(self, username: str, password: str, ip: str, limit: int, block_seconds: int):
        # La riga per coppia serializza anche tentativi concorrenti.
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO tentativi_login_falliti (username, indirizzo_ip) VALUES (%s,%s) "
                "ON CONFLICT DO NOTHING", (username, ip))
            attempts, blocked = conn.execute(
                "SELECT tentativi, bloccato_fino_a FROM tentativi_login_falliti "
                "WHERE username=%s AND indirizzo_ip=%s FOR UPDATE", (username, ip)).fetchone()
            now = conn.execute("SELECT clock_timestamp()").fetchone()[0]
            if blocked and blocked > now:
                return None, "TROPPI_TENTATIVI"
            if blocked:
                attempts = 0
            row = conn.execute(
                "SELECT password_hash, ruolo, attivo FROM utenti WHERE username=%s", (username,)
            ).fetchone()
            valid = verify_password(password, row[0] if row else self.dummy_hash)
            if row and row[2] and valid:
                conn.execute(
                    "UPDATE tentativi_login_falliti SET tentativi=0, bloccato_fino_a=NULL, "
                    "ultimo_tentativo=now() WHERE username=%s AND indirizzo_ip=%s",
                    (username, ip))
                return row[1], None
            attempts += 1
            until = now + timedelta(seconds=block_seconds) if attempts >= limit else None
            conn.execute(
                "UPDATE tentativi_login_falliti SET tentativi=%s, bloccato_fino_a=%s, "
                "ultimo_tentativo=%s WHERE username=%s AND indirizzo_ip=%s",
                (attempts, until, now, username, ip))
            return None, "TROPPI_TENTATIVI" if until else "CREDENZIALI_NON_VALIDE"

    def user_role(self, username: str):
        with self.connect() as conn:
            row = conn.execute("SELECT ruolo FROM utenti WHERE username=%s AND attivo",
                               (username,)).fetchone()
            return row[0] if row else None

    def consume_quota(self, username: str, limit: int) -> bool:
        with self.connect() as conn:
            count = conn.execute(
                "INSERT INTO quote_orarie (username, finestra_ora, conteggio) "
                "VALUES (%s, date_trunc('hour', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC', 1) "
                "ON CONFLICT (username, finestra_ora) DO UPDATE "
                "SET conteggio=quote_orarie.conteggio+1 RETURNING conteggio",
                (username,)).fetchone()[0]
            return count <= limit

    def permissions(self, role: str) -> set[str]:
        with self.connect() as conn:
            return {row[0] for row in conn.execute(
                "SELECT api FROM permessi_ruolo WHERE ruolo=%s", (role,)).fetchall()}

    def audit(self, request_id, username, endpoint, status, reason, api, duration):
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO registro_chiamate "
                "(request_id, username, endpoint, codice_http, codice_motivo, api_chiamata, durata_ms) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (request_id, username, endpoint, status, reason, api, duration))
