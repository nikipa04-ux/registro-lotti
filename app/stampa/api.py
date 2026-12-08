"""API di stampa (RIFIN 84): /api/stampa.

Il corpo JSON è NEUTRO (nome_prodotto, ingredienti, allergeni, codice_lotto,
date, conservazione): sono i dati del verbale GIÀ calcolati dal modulo
produzioni, la UI del dettaglio produzione li cabla qui così l'etichetta
stampata è la stessa che l'app calcola per il PDF.

- GET  /api/stampa/stampanti                 → le stampanti di config/stampanti.toml
- POST /api/stampa?stampante=X&anteprima=1   → il PNG per il nastro di X
  (renderizzato, senza stampare: serve solo Pillow)
- POST /api/stampa?stampante=X               → stampa reale; 503 col messaggio
  leggibile se la stampante non risponde
- PUT  /api/stampa/stampanti/X/font          → salva le grandezze font di X
  nel config (RIFIN 86: i predefiniti della stampante)
"""
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Query, Response
from pydantic import BaseModel

from .adapters import ADATTATORI, ErroreStampante
from .config import (leggi_stampanti, salva_font_stampante, trova_stampante)
from .template import EtichettaIngredienti

router = APIRouter(prefix="/api/stampa", tags=["stampa"])


class EtichettaIn(BaseModel):
    """Corpo neutro della stampa: i dati dell'etichetta calcolata dal
    verbale (fusione, ordine per quantità, allergeni ereditati).
    altezza_mm (RIFIN 85) è la lunghezza FISSA del nastro richiesta
    dall'utente: None = automatica (quanto serve il testo)."""
    nome_prodotto: str
    ingredienti: list[str]
    allergeni: list[str] = []
    codice_lotto: str
    data_produzione: str | None = None
    data_scadenza: str | None = None
    conservazione: str | None = None
    altezza_mm: float | None = None
    # RIFIN 86: grandezza dei font in mm (None = quella della stampante,
    # che a sua volta ha i default nel template). Il dialogo li spedisce
    # così l'anteprima segue le prove dell'utente PRIMA di salvare
    font_titolo_mm: float | None = None
    font_ingredienti_mm: float | None = None
    font_footer_mm: float | None = None
    # RIFIN 88: senso della scritta ('normale' | 'ruotata'); RIFIN 92:
    # anche 'ruotata-inversa' (l'altro verso). None = il predefinito
    # della stampante
    senso: str | None = None


@router.get("/stampanti")
def elenco_stampanti():
    """Le stampanti note: la UI ci fa i chip del dialogo di stampa."""
    return {"stampanti": leggi_stampanti()}


@router.post("")
def stampa_etichetta(stampante: str = Query(...),
                     anteprima: int = Query(0),
                     copie: int = Query(1),
                     dati: EtichettaIn = Body(...)):
    """Anteprima (?anteprima=1, solo PNG, niente stampante) o stampa reale
    dell'etichetta del verbale. ?copie=N = quante etichette uscire
    (RIFIN 94): per l'anteprima non conta, alla stampa sì."""
    # RIFIN 94: il numero di copie lo valida l'API prima di tutto: il
    # messaggio dice il campo giusto, non un errore generico
    if not isinstance(copie, int) or copie < 1:
        raise HTTPException(
            400, "Il numero di copie non è valido: scrivi un numero "
            "intero da 1 in su (1 = una sola etichetta)")
    if copie > 50:
        raise HTTPException(
            400, f"Troppe copie ({copie}): massimo 50 per stampa. "
                 "Rilancia la stampa per le altre")
    cfg = trova_stampante(stampante)
    if cfg is None:
        raise HTTPException(
            404, f'Stampante "{stampante}" sconosciuta: copia '
            "config/stampanti.example.toml come config/stampanti.toml "
            "e controlla il nome della sezione")

    etichetta = EtichettaIngredienti(
        nome_prodotto=dati.nome_prodotto,
        ingredienti=dati.ingredienti,
        allergeni=dati.allergeni,
        codice_lotto=dati.codice_lotto,
        data_produzione=dati.data_produzione,
        data_scadenza=dati.data_scadenza,
        conservazione=dati.conservazione,
        larghezza_mm=cfg["larghezza_mm"],
        px_per_mm=cfg["px_per_mm"],
        altezza_mm=dati.altezza_mm,       # RIFIN 85: lunghezza fissa o auto
        # RIFIN 86: il corpo vince, poi il config della stampante, poi
        # i default del template (merge a tre livelli)
        font_titolo_mm=dati.font_titolo_mm or cfg["font_titolo_mm"],
        font_ingredienti_mm=dati.font_ingredienti_mm or cfg["font_ingredienti_mm"],
        font_footer_mm=dati.font_footer_mm or cfg["font_footer_mm"],
        # RIFIN 88: il senso della scritta, stesso merge a tre livelli
        senso=dati.senso or cfg["senso"],
    )
    try:
        img = etichetta.render()
    except RuntimeError as e:          # es. Pillow non installata
        raise HTTPException(503, str(e))
    except ValueError as e:            # es. lunghezza fissa troppo corta
        raise HTTPException(400, str(e))

    if anteprima:
        return Response(content=etichetta.png(), media_type="image/png")

    classe = ADATTATORI.get(cfg["marca"])
    if classe is None:
        raise HTTPException(
            503, f'Marca "{cfg["marca"]}" non supportata '
            f"(le marche note sono: {', '.join(sorted(ADATTATORI))})")
    if cfg["marca"] == "brother":
        adattatore = classe(modello=cfg["modello"] or "QL-700",
                            canale=cfg["canale"] or "auto")   # RIFIN 96
    else:
        adattatore = classe(coda=cfg["coda"], px_per_mm=cfg["px_per_mm"])
    try:
        report = adattatore.stampa(img, copie=copie)   # RIFIN 94
    except ErroreStampante as e:
        raise HTTPException(503, str(e))
    return {"report": report}


class FontIn(BaseModel):
    """Le grandezze dei font da salvare come PREDEFINITE della stampante
    (RIFIN 86), più il senso della scritta (RIFIN 88): finiscono nel
    config, riga per riga, commenti salvi."""
    font_titolo_mm: float
    font_ingredienti_mm: float
    font_footer_mm: float
    senso: str | None = None      # None = non toccarlo


@router.put("/stampanti/{nome}/font")
def salva_font(nome: str, font: FontIn = Body(...)):
    """Salva le tre grandezze (e il senso, se passato) per la stampante X
    nel config. Limite di misura: fino a 8 mm per parte (oltre non sta sul
    nastro da 62 mm)."""
    for valore, parte in ((font.font_titolo_mm, "titolo"),
                          (font.font_ingredienti_mm, "ingredienti"),
                          (font.font_footer_mm, "footer")):
        if not 0 < valore <= 8:
            raise HTTPException(
                400, f"Grandezza del font {parte} fuori misura: scrivi un "
                "numero di millimetri tra 0.1 e 8")
    if font.senso is not None and font.senso not in ("normale", "ruotata"):
        raise HTTPException(
            400, f'Senso di stampa "{font.senso}" non valido: "normale" '
            'oppure "ruotata"')
    if trova_stampante(nome) is None:
        raise HTTPException(
            404, f'Stampante "{nome}" sconosciuta: controlla il nome della '
            "sezione in config/stampanti.toml")
    if not salva_font_stampante(nome, font.font_titolo_mm,
                                font.font_ingredienti_mm,
                                font.font_footer_mm,
                                senso=font.senso):
        raise HTTPException(
            500, "config/stampanti.toml non è raggiungibile: aggiorna a mano "
            "le tre chiavi font_titolo_mm, font_ingredienti_mm, "
            "font_footer_mm")
    risposta = {"salvato": nome,
                "font_titolo_mm": font.font_titolo_mm,
                "font_ingredienti_mm": font.font_ingredienti_mm,
                "font_footer_mm": font.font_footer_mm}
    if font.senso is not None:
        risposta["senso"] = font.senso
    return risposta
