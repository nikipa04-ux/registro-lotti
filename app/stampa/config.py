"""Config delle stampanti: config/stampanti.toml, il file LOCALE del PC.

Nel repo c'è solo stampanti.example.toml da copiare e adattare (canali
e code veri): qui si LEGGE, non si decide niente. Vive fuori da api.py
perché non ha bisogno di fastapi: la logica del config si collauda
dappertutto, anche nel runner del progetto (che fastapi non ce l'ha).
"""
from __future__ import annotations

from pathlib import Path

# modulo globale per restare sostituibile nei test
PERCORSO_CONFIG = Path(__file__).resolve().parents[2] / "config" / "stampanti.toml"


def _leggi_toml(testo):
    """tomllib (Python 3.11+) e, se non c'è, un parser minimale che legge
    il NOSTRO stampanti.toml: sezioni [stampanti.nome] e chiave = valore."""
    try:
        import tomllib
        return tomllib.loads(testo)
    except ImportError:
        return _toml_minimale(testo)


def _toml_minimale(testo):
    """Parser di ripiego per Python senza tomllib (< 3.11): le stesse
    sezioni e chiavi, i numeri arrivano come stringhe e li converte chi
    li usa (leggi_stampanti fa float())."""
    radice = {}
    nodo = None
    for riga in testo.splitlines():
        riga = riga.strip()
        if not riga or riga.startswith("#"):
            continue
        if riga.startswith("[") and riga.endswith("]"):
            nodo = radice
            for chiave in riga[1:-1].split("."):
                nodo = nodo.setdefault(chiave.strip(), {})
        elif "=" in riga and nodo is not None:
            chiave, _, valore = riga.partition("=")
            nodo[chiave.strip()] = valore.strip().strip('"').strip("'")
    return radice


def leggi_stampanti(percorso=None):
    """Le stampanti dichiarate nel config (lista vuota se il file non c'è:
    l'app parte sempre, l'utente copia l'example quando serve)."""
    p = Path(percorso) if percorso else PERCORSO_CONFIG
    if not p.exists():
        return []
    dati = _leggi_toml(p.read_text(encoding="utf-8"))
    stampanti = []
    for nome, sezione in (dati.get("stampanti") or {}).items():
        if not isinstance(sezione, dict):
            continue
        stampanti.append({
            "nome": nome,
            "marca": str(sezione.get("marca", "")).strip().lower(),
            "modello": str(sezione.get("modello", "")).strip(),
            "coda": str(sezione.get("coda", "")).strip(),
            "canale": str(sezione.get("canale", "")).strip(),
            "larghezza_mm": float(sezione.get("larghezza_mm") or 62),
            "px_per_mm": float(sezione.get("px_per_mm") or 11.25),
            # RIFIN 86: grandezza dei font in mm, separata per parte.
            # Chi non li dichiara ha i default collaudati (62 mm)
            "font_titolo_mm": float(sezione.get("font_titolo_mm") or 2.8),
            "font_ingredienti_mm": float(sezione.get("font_ingredienti_mm") or 2.0),
            "font_footer_mm": float(sezione.get("font_footer_mm") or 1.9),
            # RIFIN 88: senso della scritta sul nastro
            "senso": _senso_config(sezione.get("senso")),
        })
    return stampanti


def _senso_config(valore):
    """'normale', 'ruotata' o 'ruotata-inversa' (RIFIN 92: l'altro verso
    della ruotata, per i nastri montati al contrario) dal config: i
    valori sporchi ricadono nel senso collaudato (le righe attraversano
    il nastro)."""
    v = str(valore or "").strip().lower()
    if v in ("ruotata", "ruotato", "90"):
        return "ruotata"
    if v in ("ruotata-inversa", "ruotata_inversa", "inversa", "270", "-90"):
        return "ruotata-inversa"
    return "normale"


# le tre chiavi che il dialogo di stampa può salvare nel config
CHIAVI_FONT = ("font_titolo_mm", "font_ingredienti_mm", "font_footer_mm")


def _num(v):
    """Un numero da scrivere nel TOML: 3.1 resta '3.1', 2.0 diventa '2'."""
    return format(float(v), "g")


def _valore_toml(v):
    """Il valore come va nel TOML: i numeri nudi, le stringhe quotate."""
    if isinstance(v, str):
        return '"' + v + '"'
    return _num(v)


def salva_font_stampante(nome, titolo, ingredienti, footer, percorso=None,
                         senso=None):
    """Riscrive SOLO le tre chiavi font della sezione [stampanti.<nome>]
    (RIFIN 86), più il senso della scritta se passato (RIFIN 88): il resto
    del file, commenti compresi, resta com'era, riga per riga. False se la
    stampante non è dichiarata (o il file manca): l'API lo traduce in
    404/500, la UI spiega all'utente."""
    p = Path(percorso) if percorso else PERCORSO_CONFIG
    if not p.exists():
        return False
    valori = {"font_titolo_mm": titolo, "font_ingredienti_mm": ingredienti,
              "font_footer_mm": footer}
    if senso is not None:      # None = non toccarlo
        valori["senso"] = _senso_config(senso)
    righe = p.read_text(encoding="utf-8").splitlines()
    fuori, sezione, vista, trovate, inserimento = [], None, False, {}, None
    for riga in righe:
        nudo = riga.strip()
        if nudo.startswith("[") and nudo.endswith("]"):
            sezione = nudo[1:-1].strip()
            if sezione == "stampanti." + nome:
                vista = True
        fuori.append(riga)
        if sezione != "stampanti." + nome:
            continue
        if nudo.startswith("[") and nudo.endswith("]"):
            inserimento = len(fuori)      # la prima riga dopo la testata
        elif "=" in riga and not nudo.startswith("#"):
            chiave = riga.split("=", 1)[0].strip()
            if chiave in valori:
                trovate[chiave] = True
                fuori[-1] = chiave + " = " + _valore_toml(valori[chiave])
            inserimento = len(fuori)      # dopo l'ultima chiave della sezione
    if not vista:
        return False
    for chiave in valori:
        if chiave not in trovate:
            fuori.insert(inserimento,
                         chiave + " = " + _valore_toml(valori[chiave]))
            inserimento += 1
    p.write_text("\n".join(fuori) + "\n", encoding="utf-8")
    return True


def trova_stampante(nome, percorso=None):
    """La sezione config della stampante cercata, None se sconosciuta."""
    for s in leggi_stampanti(percorso):
        if s["nome"] == nome:
            return s
    return None
