"""Ricette: il MASTER delle produzioni. Lista, dettaglio, salvataggio.

Le regole vivono in app/logic/ricette.py; qui si ricevono le richieste.
"""
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from ..db import connessione
from ..logic.foodcost import costo_ricetta, resa_numerica
from ..logic.ricette import (
    ErroreRicetta,
    dettaglio_ricetta,
    elimina_ricetta,
    lista_ricette,
    salva_ricetta,
)

router = APIRouter(prefix="/api/ricette", tags=["ricette"])


@router.get("")
def lista(testo: str = ""):
    """Tutte le ricette (ricerca per nome prodotto)."""
    with connessione() as conn:
        return lista_ricette(conn, testo)


@router.get("/libro.pdf")
def libro_pdf():
    """Il libro ricette in PDF (HACCP): per ogni prodotto gli ingredienti
    con le quantità per resa e gli allergeni calcolati (i semilavorati
    ereditano in ricorsione). Nasce dalla sola libreria standard.
    """
    from ..logic.libro_ricette_pdf import libro_ricette_pdf

    with connessione() as conn:
        pdf = libro_ricette_pdf(conn)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="libro-ricette.pdf"',
        },
    )


@router.get("/{prodotto_id}")
def dettaglio(prodotto_id: int):
    """La ricetta di un prodotto, con le righe complete e il food cost."""
    with connessione() as conn:
        r = dettaglio_ricetta(conn, prodotto_id)
        if not r:
            return {"errore": "Nessuna ricetta per questo prodotto"}
        # RIFIN 66: food cost della dose base, coi prezzi MEDI (ponderati)
        # delle fatture; ricorsivo sui semilavorati. Chi non ha nemmeno un
        # prezzo conta 0 e finisce tra i 'mancanti'
        ricetta = conn.execute(
            "SELECT id, resa FROM ricette WHERE prodotto_id = ?",
            (prodotto_id,),
        ).fetchone()
        mancanti = set()
        costo = costo_ricetta(conn, ricetta["id"], None, mancanti)
        numero = resa_numerica(r["resa"])
        r["foodcost"] = {
            "costo_dose": costo,
            "costo_unita": (costo / numero) if numero else None,
            "mancanti": sorted(mancanti),
        }
        return r


class NuovoProdottoLab(BaseModel):
    nome: str
    # l'u.m. non serve più al prodotto di laboratorio: la resa della
    # ricetta è già autosufficiente ('5 kg'). Campi per compatibilità.
    unita_misura: str | None = None
    sigla: str | None = None
    conservazione: str | None = None


@router.post("/nuovo-prodotto", status_code=201)
def crea_prodotto_lab(dati: NuovoProdottoLab):
    """Creazione rapida PRODOTTO DI LABORATORIO dalla modale ricetta.
    Nasce senza famiglia: gliela dà la ricetta che lo aspetta
    (se l'operatore annulla, il prodotto resta in anagrafica come tale)."""
    from ..logic.ricette import crea_prodotto_lab as _crea

    try:
        with connessione() as conn:
            p = _crea(conn, dati.model_dump())
            conn.commit()
            return p
    except ErroreRicetta as e:
        raise HTTPException(422, str(e))


class RigaRicetta(BaseModel):
    ingrediente_id: int
    quantita: float
    um: str | None = None   # RIFIN 51/69: u.m. come la scrive il laboratorio ('500'+'g'):
                             # il modello ora la conserva invece di buttarla via
    facoltativa: bool | None = False   # RIFIN 56/69: la UI manda null per le righe
                                       # normali: bool non-Optional respingeva il null
                                       # con un 422 su OGNI salvataggio di ricetta


class RicettaIn(BaseModel):
    prodotto_id: int
    famiglia_id: int | None = None
    famiglia_nuova: str | None = None   # se compilato, la famiglia nasce qui
    resa: str | None = None
    procedimento: str | None = None
    righe: list[RigaRicetta]


@router.post("", status_code=201)
def salva(dati: RicettaIn):
    """Crea o aggiorna la ricetta (upsert per prodotto)."""
    with connessione() as conn:
        try:
            r = salva_ricetta(conn, dati.model_dump())
        except ErroreRicetta as e:
            raise HTTPException(422, str(e))
        conn.commit()
        return r


@router.delete("/{prodotto_id}", status_code=204)
def elimina(prodotto_id: int):
    """Eliminazione protetta: rifiutata se il prodotto ha produzioni."""
    with connessione() as conn:
        try:
            elimina_ricetta(conn, prodotto_id)
        except ErroreRicetta as e:
            raise HTTPException(422, str(e))
        conn.commit()
