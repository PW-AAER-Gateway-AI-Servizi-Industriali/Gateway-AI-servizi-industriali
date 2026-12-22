-- Schema PostgreSQL iniziale per il Gateway AI dei servizi industriali

-- 1. Utenti (password salvata esclusivamente come hash, mai in chiaro)
CREATE TABLE IF NOT EXISTS utenti (
    id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    ruolo VARCHAR(50) NOT NULL,
    attivo BOOLEAN NOT NULL DEFAULT TRUE,
    creato_il TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT utenti_ruolo_valido CHECK (
        ruolo IN (
            'Commerciale',
            'Magazziniere',
            'Caporeparto',
            'Manutentore',
            'Responsabile di stabilimento'
        )
    )
);

-- 2. Permessi per ruolo (quali API può consultare ciascun ruolo)
CREATE TABLE IF NOT EXISTS permessi_ruolo (
    ruolo VARCHAR(50) NOT NULL,
    api VARCHAR(50) NOT NULL,
    PRIMARY KEY (ruolo, api),
    CONSTRAINT permessi_api_valida CHECK (
        api IN (
            'erp_ordini',
            'wms_giacenze',
            'mes_produzione',
            'cmms_interventi',
            'corriere_tracking'
        )
    )
);

INSERT INTO permessi_ruolo (ruolo, api) VALUES
    ('Commerciale', 'erp_ordini'),
    ('Commerciale', 'corriere_tracking'),
    ('Magazziniere', 'wms_giacenze'),
    ('Magazziniere', 'corriere_tracking'),
    ('Caporeparto', 'mes_produzione'),
    ('Caporeparto', 'cmms_interventi'),
    ('Caporeparto', 'wms_giacenze'),
    ('Manutentore', 'cmms_interventi'),
    ('Manutentore', 'mes_produzione'),
    ('Responsabile di stabilimento', 'erp_ordini'),
    ('Responsabile di stabilimento', 'wms_giacenze'),
    ('Responsabile di stabilimento', 'mes_produzione'),
    ('Responsabile di stabilimento', 'cmms_interventi'),
    ('Responsabile di stabilimento', 'corriere_tracking')
ON CONFLICT (ruolo, api) DO NOTHING;

-- 3. Quote orarie per utente
CREATE TABLE IF NOT EXISTS quote_orarie (
    username VARCHAR(100) NOT NULL REFERENCES utenti(username) ON DELETE CASCADE,
    finestra_ora TIMESTAMPTZ NOT NULL,
    conteggio INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, finestra_ora)
);

-- 4. Tentativi di login falliti per coppia username + indirizzo IP
-- (nessuna foreign key su utenti, così si contano anche username inesistenti)
CREATE TABLE IF NOT EXISTS tentativi_login_falliti (
    username VARCHAR(100) NOT NULL,
    indirizzo_ip VARCHAR(45) NOT NULL,
    tentativi INTEGER NOT NULL DEFAULT 0,
    bloccato_fino_a TIMESTAMPTZ,
    ultimo_tentativo TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (username, indirizzo_ip)
);

-- 5. Registro delle chiamate
-- IMPORTANTE: non salvare MAI testo della domanda, risposta, password o token
CREATE TABLE IF NOT EXISTS registro_chiamate (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL,
    username VARCHAR(100),
    endpoint VARCHAR(100) NOT NULL,
    codice_http INTEGER NOT NULL,
    codice_motivo VARCHAR(50),
    api_chiamata VARCHAR(50),
    durata_ms INTEGER,
    creato_il TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_registro_chiamate_creato_il
    ON registro_chiamate (creato_il);

CREATE INDEX IF NOT EXISTS idx_registro_chiamate_username
    ON registro_chiamate (username);
