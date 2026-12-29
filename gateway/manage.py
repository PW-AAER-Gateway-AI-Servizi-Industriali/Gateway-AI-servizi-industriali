import argparse
import getpass

from .config import Settings
from .policy import ROLES
from .security import hash_password
from .store import PostgresStore


def main():
    parser = argparse.ArgumentParser(description="Gestione utenti del gateway")
    parser.add_argument("username")
    parser.add_argument("ruolo", choices=sorted(ROLES))
    args = parser.parse_args()
    import re
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", args.username):
        parser.error("Username non valido")
    password = getpass.getpass("Password (almeno 12 caratteri): ")
    if len(password) < 12 or len(password) > 1024 or password != getpass.getpass("Conferma password: "):
        parser.error("Password non valida o conferma diversa")
    settings = Settings.from_env()
    with PostgresStore(settings.database_url).connect() as conn:
        conn.execute("INSERT INTO utenti (username, password_hash, ruolo) VALUES (%s,%s,%s)",
                     (args.username, hash_password(password), args.ruolo))
    print("Utente creato.")


if __name__ == "__main__":
    main()
