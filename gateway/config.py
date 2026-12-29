import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_PORTS = {
    "erp_ordini": 8001,
    "wms_giacenze": 8002,
    "mes_produzione": 8003,
    "cmms_interventi": 8004,
    "corriere_tracking": 8005,
}


@dataclass(frozen=True)
class Settings:
    database_url: str
    token_secret: str
    token_seconds: int
    login_attempts: int
    login_block_seconds: int
    hourly_quota: int
    ollama_url: str
    model: str
    service_urls: dict[str, str]
    timeout: float

    @classmethod
    def from_env(cls):
        # L'ambiente del processo prevale sul file .env.
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
        secret = os.environ.get("GATEWAY_TOKEN_SECRET", "")
        database = os.environ.get("DATABASE_URL", "")
        if len(secret.encode()) < 32 or not database:
            raise RuntimeError("Configurare DATABASE_URL e GATEWAY_TOKEN_SECRET (almeno 32 byte).")
        def positive(name, default):
            value = int(os.environ.get(name, default))
            if value <= 0:
                raise ValueError(f"{name} deve essere positivo")
            return value

        return cls(
            database, secret, positive("TOKEN_SECONDS", 3600),
            positive("LOGIN_ATTEMPTS", 5), positive("LOGIN_BLOCK_SECONDS", 900),
            positive("HOURLY_QUOTA", 60),
            os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
            os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
            {name: os.environ.get(name.upper() + "_URL", f"http://127.0.0.1:{port}").rstrip("/")
             for name, port in API_PORTS.items()},
            float(positive("HTTP_TIMEOUT_SECONDS", 30)),
        )
