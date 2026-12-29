import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gateway.security import hash_password
from gateway.store import PostgresStore

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL non configurato")
class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg import sql

        cls.schema = "test_gateway_" + uuid.uuid4().hex
        cls.admin = psycopg.connect(TEST_DATABASE_URL, autocommit=True)
        cls.admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        try:
            class IsolatedStore(PostgresStore):
                def connect(self):
                    return psycopg.connect(self.database_url, options=f"-c search_path={cls.schema}")

            cls.store = IsolatedStore(TEST_DATABASE_URL)
            schema_sql = (Path(__file__).resolve().parents[2] / "db" / "schema.sql").read_text(encoding="utf-8")
            with cls.store.connect() as conn:
                conn.execute(schema_sql)
                conn.execute("INSERT INTO utenti (username, password_hash, ruolo) VALUES (%s,%s,%s)",
                             ("mario", hash_password("password di prova"), "Commerciale"))
        except Exception:
            cls.admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))
            cls.admin.close()
            raise

    @classmethod
    def tearDownClass(cls):
        from psycopg import sql
        cls.admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))
        cls.admin.close()

    def test_login_block_and_expiry(self):
        self.assertEqual(self.store.login("mario", "errata", "127.0.0.1", 2, 60)[1],
                         "CREDENZIALI_NON_VALIDE")
        self.assertEqual(self.store.login("mario", "errata", "127.0.0.1", 2, 60)[1],
                         "TROPPI_TENTATIVI")
        self.assertEqual(self.store.login("mario", "password di prova", "127.0.0.1", 2, 60)[1],
                         "TROPPI_TENTATIVI")
        self.assertEqual(self.store.login("mario", "password di prova", "127.0.0.2", 2, 60),
                         ("Commerciale", None))
        with self.store.connect() as conn:
            conn.execute("UPDATE tentativi_login_falliti SET bloccato_fino_a=now()-interval '1 second' "
                         "WHERE username=%s AND indirizzo_ip=%s", ("mario", "127.0.0.1"))
        self.assertEqual(self.store.login("mario", "password di prova", "127.0.0.1", 2, 60),
                         ("Commerciale", None))

    def test_atomic_quota_and_permissions(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.store.consume_quota("mario", 3), range(12)))
        self.assertEqual(sum(results), 3)
        self.assertEqual(self.store.user_role("mario"), "Commerciale")
        self.assertEqual(self.store.permissions("Commerciale"), {"erp_ordini", "corriere_tracking"})

    def test_audit(self):
        request_id = uuid.uuid4()
        self.store.audit(request_id, "mario", "/consulta", 403, "MANIPOLAZIONE", None, 12)
        with self.store.connect() as conn:
            row = conn.execute("SELECT codice_http, codice_motivo, durata_ms FROM registro_chiamate "
                               "WHERE request_id=%s", (request_id,)).fetchone()
        self.assertEqual(row, (403, "MANIPOLAZIONE", 12))
