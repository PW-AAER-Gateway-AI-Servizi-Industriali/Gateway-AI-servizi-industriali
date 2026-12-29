# Gateway AI

## Avvio locale

Da PowerShell, nella radice del repository

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"

Inserire il segreto generato in `.env` e configurare `DATABASE_URL`. Applicare `db/schema.sql` al database PostgreSQL. Creare un utente con la password richiesta interattivamente.

    .\.venv\Scripts\python.exe -m gateway.manage mario Commerciale

Avviare Ollama con il modello indicato da `OLLAMA_MODEL` e configurare gli indirizzi dei servizi in `.env`. Avviare il gateway.

    .\.venv\Scripts\python.exe -m uvicorn gateway.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers

## API

`POST /login` riceve `username` e `password` in JSON e restituisce un token Bearer. `POST /consulta` riceve il token nell'header `Authorization` e un JSON come `{"testo":"Qual è lo stato di OC-0142?"}`.

I servizi ricevono `GET /consultazione` con i soli codici validati come parametri in minuscolo, ad esempio `oc=OC-0142`. Per MES sono ammessi `cnc` e `op`. Le regole per ruoli e codici sono in `config/regole_aziendali.txt`.

## Test

    python -m unittest discover -s tests -t . -v

I test del gateway si trovano in `tests/gateway`. Per eseguire anche i test PostgreSQL, impostare `TEST_DATABASE_URL` verso un database di test.
