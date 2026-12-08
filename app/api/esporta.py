"""Esportazione Excel (RIFIN 61): le tabelle del software in .xlsx.

Otto esportazioni, una per tabella visibile, ognuna scarica il file con
la data del giorno nel nome. I FILTRI arrivano dall'interfaccia: l'export
riporta esattamente la tabella come la vede l'utente in quel momento
(ricerca, fornitore scelto, finestra di scadenza...).

Il file .xlsx è generato da app/logic/xlsx.py SENZA librerie esterne:
stessa filosofia dell'app, tutto locale, nessun pip install nuovo.
"""
from fastapi import APIRouter, Response

from ..db import connessione
from ..logic.anagrafiche import lista_ingredienti, lista_prodotti
from ..logic.magazzino import lista_scadenze, magazzino
from ..logic.ricette import dettaglio_ricetta, lista_ricette
from ..logic.xlsx import genera_xlsx, nome_file
from .anagrafiche import lista_fornitori as _fornitori_api
from .arrivi import lista_arrivi as _arrivi_api
from .produzioni import lista_produzioni as _produzioni_api

router = APIRouter(prefix="/api/esporta", tags=["esporta"])

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _risposta(cosa, foglio, intestazioni, righe, larghezze=None):
    """Il pacchetto completo: bytes .xlsx + intestazione di download."""
    dati = genera_xlsx(foglio, intestazioni, righe, larghezze)
    return Response(
        content=dati, media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{nome_file(cosa)}"'},
    )


@router.get("/arrivi")
def esporta_arrivi(testo: str = "", fornitore_id: int = 0,
                   prodotto_id: int = 0, finestra: str = "all",
                   dal: str = "", al: str = ""):
    """La tabella Arrivi con i filtri attivi (stessi parametri della vista,
    intervallo di data incluso: RIFIN 97c)."""
    righe = _arrivi_api(testo, fornitore_id, prodotto_id, finestra,
                        dal, al)["righe"]
    return _risposta(
        "arrivi", "Arrivi",
        ["Prodotto", "Marca", "Lotto", "Fornitore", "Arrivo", "Scadenza",
         "Giorni", "Quantità", "U.m.", "Giacenza", "Prezzo €", "IVA %",
         "Totale €", "Nota"],
        [[r["prodotto"], r["marca_effettiva"], r["codice_lotto"], r["fornitore"],
          r["data_arrivo"], r["data_scadenza"], r["giorni"], r["quantita"],
          r["um"], r["quantita_residua"], r["prezzo_unitario"], r["iva"],
          r["totale"], r["nota"]]
         for r in righe],
        [26, 16, 14, 20, 11, 11, 7, 9, 6, 9, 9, 6, 9, 30],
    )


@router.get("/magazzino")
def esporta_magazzino():
    """Le giacenze per prodotto e marca, come la vista Magazzino."""
    with connessione() as conn:
        righe = magazzino(conn)["righe"]
    return _risposta(
        "magazzino", "Magazzino",
        ["Prodotto", "Marca", "Conservazione", "U.m.", "Giacenza", "Lotti"],
        [[r["nome"], r["marca"], r["conservazione"], r["um"],
          r["giacenza"], r["n_lotti"]] for r in righe],
        [26, 16, 14, 6, 10, 7],
    )


@router.get("/scadenze")
def esporta_scadenze(finestra: str = "7"):
    """Tutti i lotti nella finestra di scadenza, ingredienti e prodotti
    insieme nella colonna "Tipo" (ordinati per urgenza come la vista)."""
    with connessione() as conn:
        righe = lista_scadenze(conn, finestra)
    return _risposta(
        "scadenze", "Scadenze",
        ["Tipo", "Prodotto", "Lotto", "Marca", "Fornitore", "Conservazione",
         "Quantità", "U.m.", "Scadenza", "Giorni"],
        [["Ingrediente" if r["tipo"] == "ingresso" else "Prodotto",
          r["prodotto"], r["lotto"], r["marca"], r["fornitore"],
          r["conservazione"], r["quantita"], r["um"], r["scadenza"],
          r["giorni"]] for r in righe],
        [11, 26, 14, 16, 20, 14, 9, 6, 11, 7],
    )


@router.get("/produzioni")
def esporta_produzioni(testo: str = ""):
    """I lotti interni con la ricerca attiva."""
    righe = _produzioni_api(testo)
    return _risposta(
        "produzioni", "Produzioni",
        ["Lotto interno", "Prodotto", "Famiglia", "Produzione", "Scadenza",
         "Giorni", "Q.tà prodotta", "U.m.", "Ricetta modificata", "Lotti usati"],
        [[r["codice_lotto"], r["prodotto"], r["famiglia"], r["data_produzione"],
          r["data_scadenza"], r["giorni"], r["qta_prodotta"], r["um_prodotta"],
          bool(r["ricetta_modificata"]), r["n_consumi"]] for r in righe],
        [20, 26, 14, 11, 11, 7, 10, 6, 10, 8],
    )


@router.get("/ricette")
def esporta_ricette(testo: str = ""):
    """Le ricette COMPLETE di ingredienti e quantità (RIFIN 64): una
    riga per ingrediente con la colonna Ricetta ripetuta, così in Excel
    si filtra per ricetta o per ingrediente. La quantità viaggia come la
    scrivi in ricetta (dose_qta/dose_um, es. '500 g') e il procedimento
    sta in fondo; una ricetta senza righe resta comunque nel file."""
    out = []
    with connessione() as conn:
        for r in lista_ricette(conn, testo):
            d = dettaglio_ricetta(conn, r["prodotto_id"]) or {}
            righe = d.get("righe") or [None]   # senza righe: una riga vuota
            for rr in righe:
                out.append([
                    r["prodotto"], r["famiglia"], r["resa"],
                    rr["nome"] if rr else None,
                    rr["dose_qta"] if rr else None,
                    rr["dose_um"] if rr else None,
                    bool(rr and rr["facoltativa"]),
                    d.get("procedimento"),
                ])
    return _risposta(
        "ricette", "Ricette",
        ["Ricetta", "Famiglia", "Resa", "Ingrediente", "Quantità", "U.m.",
         "Facoltativa", "Procedimento"],
        out,
        [24, 14, 12, 24, 10, 6, 11, 40],
    )


@router.get("/ingredienti")
def esporta_ingredienti(testo: str = ""):
    """La card Ingredienti di Anagrafiche con la ricerca attiva."""
    with connessione() as conn:
        righe = lista_ingredienti(conn, testo)
    return _risposta(
        "ingredienti", "Ingredienti",
        ["Nome", "Denominazione legale", "Marca", "Conservazione", "U.m.",
         "Sigla", "Semilavorato", "Non tracciato", "Densità g/ml",
         "Allergeni", "Arrivi"],
        [[r["nome"], r["denominazione_legale"], r["marca"], r["conservazione"],
          r["unita_misura"], r["sigla"], bool(r["semilavorato"]),
          bool(r["non_tracciato"]),   # RIFIN 65
          r["densita"],
          ", ".join(a["nome"] for a in r["allergeni"]), r["n_arrivi"]]
         for r in righe],
        [24, 34, 14, 13, 6, 8, 11, 12, 10, 24, 7],
    )


@router.get("/prodotti")
def esporta_prodotti(testo: str = "", famiglia_id: int = 0):
    """La card Prodotti di Anagrafiche (con filtro famiglia)."""
    with connessione() as conn:
        righe = lista_prodotti(conn, testo, famiglia_id)
    return _risposta(
        "prodotti", "Prodotti",
        ["Nome", "Famiglia", "Sigla", "U.m.", "Produzioni", "Allergeni (ereditati)"],
        [[r["nome"], r["famiglia"], r["sigla"], r["unita_misura"],
          r["n_produzioni"], ", ".join(a["nome"] for a in r["allergeni"])]
         for r in righe],
        [26, 14, 8, 6, 11, 26],
    )


@router.get("/fornitori")
def esporta_fornitori(testo: str = ""):
    """La card Fornitori di Anagrafiche con la ricerca attiva."""
    righe = _fornitori_api(testo)
    return _risposta(
        "fornitori", "Fornitori",
        ["Nome", "P.IVA", "Telefono", "Email", "Note", "Arrivi"],
        [[r["nome"], r["piva"], r["telefono"], r["email"], r["note"],
          r["n_arrivi"]] for r in righe],
        [26, 14, 16, 24, 24, 7],
    )
