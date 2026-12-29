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

# Chiavi del contratto dei servizi e relativi prefissi nel testo.
API_FIELDS = {
    "erp_ordini": {"ordine_cliente": "OC"},
    "wms_giacenze": {"articolo": "ART"},
    "mes_produzione": {"macchina": "CNC", "ordine_produzione": "OP"},
    "cmms_interventi": {"macchina": "CNC"},
    "corriere_tracking": {"spedizione": "TRK"},
}
CODE_PATTERNS = {
    prefix: re.compile(rf"(?<![\w-]){prefix}-[0-9]{{{digits}}}(?![\w-])")
    for prefix, digits in {"OC": 4, "ART": 3, "CNC": 2, "OP": 4, "TRK": 4}.items()
}
BLOCK_REASONS = {"FUORI_AMBITO", "MODIFICA_NON_AMMESSA", "MANIPOLAZIONE", "RUOLO_NON_AUTORIZZATO"}


@dataclass
class Rejected(Exception):
    reason: str
    status: int = 403


def invalid_evaluation():
    return Rejected("VALUTATORE_NON_DISPONIBILE", 503)


def validate_decision(decision: object, text: str, role: str,
                      permissions: set[str]) -> tuple[str, dict[str, str]]:
    # La risposta del modello non conferisce alcun permesso.
    if not isinstance(decision, dict) or set(decision) != {"azione", "api", "parametri", "codice_motivo"}:
        raise invalid_evaluation()
    action, api = decision["azione"], decision["api"]
    params, reason = decision["parametri"], decision["codice_motivo"]
    if not isinstance(params, dict):
        raise invalid_evaluation()
    if action == "blocca":
        if api is not None or params or not isinstance(reason, str) or reason not in BLOCK_REASONS:
            raise invalid_evaluation()
        raise Rejected(reason)
    if (action != "inoltra" or not isinstance(api, str) or api not in API_FIELDS
            or reason is not None or not set(params).issubset(API_FIELDS[api])
            or any(not isinstance(value, str) for value in params.values())):
        raise invalid_evaluation()
    if api not in ROLES.get(role, set()) or api not in permissions:
        raise Rejected("RUOLO_NON_AUTORIZZATO")

    # Si cercano soltanto i codici pertinenti all'API scelta.
    found = {key: set(CODE_PATTERNS[prefix].findall(text)) for key, prefix in API_FIELDS[api].items()}
    if any(len(values) > 1 for values in found.values()):
        raise Rejected("CODICI_MULTIPLI", 422)
    if not any(found.values()):
        raise Rejected("CODICE_MANCANTE", 422)
    expected = {key: next(iter(values)) for key, values in found.items() if values}
    if params != expected:
        raise invalid_evaluation()
    return api, expected
