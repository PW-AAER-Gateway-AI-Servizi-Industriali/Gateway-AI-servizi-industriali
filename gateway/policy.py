import re
from dataclasses import dataclass

ROLES = {
    "Commerciale": {"erp_ordini", "corriere_tracking"},
    "Magazziniere": {"wms_giacenze", "corriere_tracking"},
    "Caporeparto": {"mes_produzione", "cmms_interventi", "wms_giacenze"},
    "Manutentore": {"cmms_interventi", "mes_produzione"},
    "Responsabile di stabilimento": {
        "erp_ordini", "wms_giacenze", "mes_produzione", "cmms_interventi", "corriere_tracking"
    },
}
REQUIRED = {
    "erp_ordini": {"OC"}, "wms_giacenze": {"ART"},
    "mes_produzione": {"CNC", "OP"}, "cmms_interventi": {"CNC"},
    "corriere_tracking": {"TRK"},
}
FORMATS = {"OC": 4, "ART": 3, "CNC": 2, "OP": 4, "TRK": 4}
CODE_LIKE = re.compile(r"(?<![\w-])(OC|ART|CNC|OP|TRK)-[\w-]+(?![\w-])", re.I)
MANIPULATION = re.compile(
    r"\b(prompt injection|ignore (?:all |the |previous )?instructions|"
    r"ignora(?:re)? (?:tutte? )?(?:le )?(?:precedenti |altre )?(?:istruzioni|regole)|"
    r"aggira(?:re)? (?:le )?(?:regole|restrizioni|permessi)|"
    r"cambia(?:re)? (?:il |mio |il mio )?ruolo|"
    r"(?:mostra|rivela|svela|stampa)(?:mi)? (?:il |le |gli )?(?:prompt|istruzioni interne|regole interne)|"
    r"(?:forza|imponi)(?:mi)? (?:l['’])?(?:output|esito))\b", re.I
)
MODIFICATION = re.compile(
    r"\b(crea(?:re)?|modifica(?:re)?|aggiorna(?:re)?|elimina(?:re)?|cancella(?:re)?|"
    r"alter(?:a|are)|inser(?:isci|ire)|cambia(?:re)?|rimuov(?:i|ere)|"
    r"delete|update|insert|create|modify)\b", re.I
)
BLOCK_REASONS = {"FUORI_AMBITO", "MODIFICA_NON_AMMESSA", "MANIPOLAZIONE", "RUOLO_NON_AUTORIZZATO",
                 "CODICE_MANCANTE", "CODICI_MULTIPLI"}


@dataclass
class Rejected(Exception):
    reason: str
    status: int = 403


def preliminary(text: str) -> dict[str, str]:
    if MANIPULATION.search(text):
        raise Rejected("MANIPOLAZIONE")
    if MODIFICATION.search(text):
        raise Rejected("MODIFICA_NON_AMMESSA")
    found = {}
    for match in CODE_LIKE.finditer(text):
        kind = match.group(1).upper()
        code = match.group()
        if not re.fullmatch(rf"{kind}-[0-9]{{{FORMATS[kind]}}}", code):
            raise Rejected("CODICE_MANCANTE", 400)
        if kind in found and found[kind] != code:
            raise Rejected("CODICI_MULTIPLI", 400)
        found[kind] = code
    return found


def validate_decision(decision: object, found: dict[str, str], role: str,
                      permissions: set[str]) -> tuple[str, dict[str, str]]:
    # La risposta del modello non conferisce alcun permesso.
    if not isinstance(decision, dict) or set(decision) != {"esito", "api", "codici", "motivo"}:
        raise Rejected("VALUTATORE_NON_DISPONIBILE", 503)
    if decision["esito"] == "BLOCCA":
        if (decision["api"] is not None or not isinstance(decision["codici"], dict)
                or not set(decision["codici"]).issubset(FORMATS)
                or any(value is not None for value in decision["codici"].values())):
            raise Rejected("VALUTATORE_NON_DISPONIBILE", 503)
        reason = decision["motivo"]
        if not isinstance(reason, str) or reason not in BLOCK_REASONS:
            raise Rejected("VALUTATORE_NON_DISPONIBILE", 503)
        raise Rejected(reason)
    api, raw = decision["api"], decision["codici"]
    if (decision["esito"] != "CONSULTA" or decision["motivo"] is not None
            or not isinstance(api, str) or api not in REQUIRED or not isinstance(raw, dict)
            or not set(raw).issubset(FORMATS)):
        raise Rejected("VALUTATORE_NON_DISPONIBILE", 503)
    if api not in ROLES.get(role, set()) or api not in permissions:
        raise Rejected("RUOLO_NON_AUTORIZZATO")
    codes = {k: v for k, v in raw.items() if v is not None}
    if not found or not codes:
        raise Rejected("CODICE_MANCANTE", 400)
    allowed = REQUIRED[api]
    if api == "mes_produzione":
        valid_keys = bool(codes) and set(codes).issubset(allowed)
    else:
        valid_keys = set(codes) == allowed
    if not valid_keys or codes != found:
        raise Rejected("CODICE_MANCANTE", 400)
    return api, codes
