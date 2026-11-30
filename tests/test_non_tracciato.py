"""RIFIN 65: ingredienti NON TRACCIATI (sale, acqua, lievito padre).

Il flag nasce in anagrafica, come il semilavorato: l'ingrediente entra
in ricetta come tutti gli altri, ma nel verbale si consuma SENZA lotto
(niente FEFO, niente 'mancante', nessuno scarico di giacenza) e va
nell'etichetta HACCP con la quantità usata.
"""
import pytest

from app import db
from app.logic.anagrafiche import crea_ingrediente, salva_prodotto
from app.logic.etichetta import ingredienti_lotto
from app.logic.produzioni import (
    ErroreProduzione,
    proponi_produzione,
    registra_produzione,
)


@pytest.fixture()
def conn():
    c = db.connessione(":memory:")
    with open(db.SCHEMA, encoding="utf-8") as f:
        c.executescript(f.read())
    c.execute("INSERT INTO fornitori (id, nome) VALUES (1, 'Molino')")
    c.execute("INSERT INTO famiglie (id, nome) VALUES (1, 'Lievitati')")
    # farina TRACCIATA: arriva a lotti, si scarica dalla FEFO
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura, "
        "denominazione_legale) VALUES (1, 'Farina 00', 'Magazzino', 'kg', "
        "'Farina di grano tenero tipo 00')"
    )
    # acqua NON tracciata: si consuma senza lotto
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura, "
        "denominazione_legale, non_tracciato) VALUES (2, 'Acqua', "
        "'Magazzino', 'lt', 'Acqua', 1)"
    )
    # sale NON tracciato
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura, "
        "denominazione_legale, non_tracciato) VALUES (3, 'Sale', "
        "'Magazzino', 'kg', 'Sale commune', 1)"
    )
    # prodotto finito: la brioche
    c.execute(
        "INSERT INTO prodotti (id, nome, sigla, unita_misura) "
        "VALUES (4, 'Brioche', 'BRI', 'pz')"
    )
    c.execute(
        "INSERT INTO ricette (id, prodotto_id, famiglia_id, resa) "
        "VALUES (10, 4, 1, '60 pz')"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (10, 1, 1)"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (10, 2, 0.5)"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (10, 3, 0.02)"
    )
    # un lotto di farina, solo per la riga tracciata
    c.execute(
        "INSERT INTO lotti_ingresso (id, prodotto_id, fornitore_id, codice_lotto, "
        "data_arrivo, data_scadenza, quantita, quantita_residua) "
        "VALUES (100, 1, 1, 'FAR-A', '2026-11-10', '2027-11-10', 10, 10)"
    )
    c.commit()
    yield c
    c.close()


OGGI = "2026-11-16"


# ---- anagrafica ----

def test_crea_ingrediente_non_tracciato(conn):
    """Il flag si dichiara alla creazione, come il semilavorato."""
    p = crea_ingrediente(conn, {
        "nome": "Lievito padre", "conservazione": "Frigo",
        "unita_misura": "kg", "denominazione_legale": "Lievito madre",
        "non_tracciato": True,
    }, da_anagrafica=True)
    assert p["non_tracciato"] == 1


def test_salva_prodotto_toggle_non_tracciato(conn):
    """In scheda il flag si accende e si spegne."""
    d = salva_prodotto(conn, {"id": 1, "nome": "Farina 00",
                              "conservazione": "Magazzino",
                              "unita_misura": "kg",
                              "denominazione_legale": "Farina di grano tenero tipo 00",
                              "non_tracciato": True})
    assert d["non_tracciato"] == 1
    d = salva_prodotto(conn, {"id": 1, "nome": "Farina 00",
                              "conservazione": "Magazzino",
                              "unita_misura": "kg",
                              "denominazione_legale": "Farina di grano tenero tipo 00",
                              "non_tracciato": False})
    assert d["non_tracciato"] == 0


# ---- proposta FEFO ----

def test_proposta_non_tracciata_niente_fefo_niente_mancante(conn):
    """La riga non tracciata non cerca lotti e non segnala 'mancante':
    si consuma senza lotto, che ci sia o no merce in arrivo."""
    prop = proponi_produzione(conn, 4, oggi=OGGI)
    farina = next(r for r in prop["righe"] if r["nome"] == "Farina 00")
    acqua = next(r for r in prop["righe"] if r["nome"] == "Acqua")
    sale = next(r for r in prop["righe"] if r["nome"] == "Sale")
    # la riga tracciata resta FEFO
    assert farina["non_tracciato"] is False
    assert farina["mancante"] == 0
    assert farina["proposta"][0]["codice_lotto"] == "FAR-A"
    # le non tracciate: nessun lotto, nessuna proposta, nessun mancante
    for r in (acqua, sale):
        assert r["non_tracciato"] is True
        assert r["lotti"] == []
        assert r["proposta"] == []
        assert r["mancante"] == 0


def test_proposta_non_tracciata_senza_giacenze_non_piange(conn):
    """Un ingrediente tracciato senza lotti urla 'mancante'; l'acqua no."""
    c = conn
    c.execute("DELETE FROM lotti_ingresso")   # via il lotto di farina
    c.commit()
    prop = proponi_produzione(conn, 4, oggi=OGGI)
    farina = next(r for r in prop["righe"] if r["nome"] == "Farina 00")
    acqua = next(r for r in prop["righe"] if r["nome"] == "Acqua")
    assert farina["mancante"] == 1        # kg chiesto e mai arrivato
    assert acqua["mancante"] == 0         # senza lotto non può mancare


# ---- verbale: consumo senza lotto ----

def _verbale(consumi):
    return {
        "prodotto_id": 4,
        "data_produzione": OGGI,
        "data_scadenza": "2026-11-20",
        "qta_prodotta": 60,
        "consumi": consumi,
    }


def test_verbale_consumo_senza_lotto(conn):
    """Il verbale consuma la farina dal lotto e l'acqua SENZA lotto:
    la riga consumi porta il prodotto e la quantità, non il lotto."""
    lotto = registra_produzione(conn, _verbale([
        {"origine": "ingresso", "lotto_origine_id": 100, "quantita_usata": 1},
        {"origine": "non_tracciato", "prodotto_id": 2, "quantita_usata": 0.5},
        {"origine": "non_tracciato", "prodotto_id": 3, "quantita_usata": 0.02},
    ]))
    assert lotto["ricetta_modificata"] == 0   # tutti gli obbligatori usati
    # la farina si scarica, l'acqua e il sale no (non hanno lotti da scaricare)
    residua = conn.execute(
        "SELECT quantita_residua FROM lotti_ingresso WHERE id = 100"
    ).fetchone()["quantita_residua"]
    assert residua == 9
    # i consumi non tracciati: lotto NULL, prodotto e quantità veri
    nt = conn.execute(
        "SELECT * FROM consumi WHERE origine = 'non_tracciato' ORDER BY prodotto_id"
    ).fetchall()
    assert [(r["prodotto_id"], r["quantita_usata"], r["lotto_origine_id"])
            for r in nt] == [(2, 0.5, None), (3, 0.02, None)]


def test_verbale_non_tracciato_duplicato_rifiutato(conn):
    """Stesso ingrediente non tracciato due volte: si uniscono le quantità."""
    with pytest.raises(ErroreProduzione, match="due volte"):
        registra_produzione(conn, _verbale([
            {"origine": "non_tracciato", "prodotto_id": 2, "quantita_usata": 0.3},
            {"origine": "non_tracciato", "prodotto_id": 2, "quantita_usata": 0.2},
        ]))


def test_consumo_senza_lotto_su_tracciato_rifiutato(conn):
    """Il 'senza lotto' vale SOLO per chi è dichiarato non tracciato:
    la farina ha i suoi lotti e si consuma da quelli."""
    with pytest.raises(ErroreProduzione, match="non è un ingrediente non tracciato"):
        registra_produzione(conn, _verbale([
            {"origine": "ingresso", "lotto_origine_id": 100, "quantita_usata": 1},
            {"origine": "non_tracciato", "prodotto_id": 1, "quantita_usata": 0.5},
        ]))


def test_verbale_senza_acqua_marca_ricetta_modificata(conn):
    """L'acqua è una riga OBBLIGATORIA della ricetta: non usarla è una
    divergenza dal master, come per ogni altro ingrediente."""
    lotto = registra_produzione(conn, _verbale([
        {"origine": "ingresso", "lotto_origine_id": 100, "quantita_usata": 1},
        {"origine": "non_tracciato", "prodotto_id": 3, "quantita_usata": 0.02},
    ]))
    assert lotto["ricetta_modificata"] == 1


def test_consumo_non_tracciato_prodotto_inesistente(conn):
    with pytest.raises(ErroreProduzione, match="inesistente"):
        registra_produzione(conn, _verbale([
            {"origine": "non_tracciato", "prodotto_id": 999, "quantita_usata": 1},
        ]))


# ---- etichetta HACCP ----

def test_etichetta_include_non_tracciato(conn):
    """L'acqua finisce nell'etichetta del lotto con la quantità usata:
    si calcola dai consumi veri, lotto o no."""
    lotto = registra_produzione(conn, _verbale([
        {"origine": "ingresso", "lotto_origine_id": 100, "quantita_usata": 1},
        {"origine": "non_tracciato", "prodotto_id": 2, "quantita_usata": 0.5},
        {"origine": "non_tracciato", "prodotto_id": 3, "quantita_usata": 0.02},
    ]))
    ing = ingredienti_lotto(conn, lotto["id"])
    assert ing == {1: 1, 2: 0.5, 3: 0.02}


# ---- migrazione del DB già in uso ----

def test_migrazione_consumi_preserva_i_dati():
    """Il DB nato prima di RIFIN 65 ha una consumi senza 'non_tracciato':
    inizializza la ricrea e le righe ci arrivano tutte."""
    import tempfile
    import os
    percorso = os.path.join(tempfile.mkdtemp(), "vecchio.db")
    conn = db.connessione(percorso)
    with open(db.SCHEMA, encoding="utf-8") as f:
        # si crea lo schema NUOVO, poi si simula il VECCHIO consumo:
        # la migrazione è idempotente, qui si verifica il caso limite
        conn.executescript(f.read())
    conn.execute("DROP TABLE consumi")
    conn.execute("""
        CREATE TABLE consumi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lotto_interno_id INTEGER NOT NULL REFERENCES lotti_interni(id),
            origine TEXT NOT NULL CHECK (origine IN ('ingresso', 'interno')),
            lotto_origine_id INTEGER NOT NULL,
            quantita_usata REAL,
            UNIQUE (lotto_interno_id, origine, lotto_origine_id)
        )""")
    conn.execute(
        "INSERT INTO fornitori (id, nome) VALUES (1, 'Molino')"
    )
    conn.execute(
        "INSERT INTO prodotti (id, nome, sigla, unita_misura) "
        "VALUES (1, 'Brioche', 'BRI', 'pz')"
    )
    conn.execute(
        "INSERT INTO lotti_interni (id, prodotto_id, codice_lotto, "
        "data_produzione, data_scadenza, qta_prodotta) "
        "VALUES (7, 1, 'BRI-1', '2026-11-01', '2026-11-05', 10)"
    )
    conn.execute(
        "INSERT INTO consumi (lotto_interno_id, origine, lotto_origine_id, "
        "quantita_usata) VALUES (7, 'ingresso', 100, 2.5)"
    )
    conn.commit()
    conn.close()

    # il riavvio migra da solo
    conn = db.inizializza(percorso)
    colonne = [r["name"] for r in conn.execute("PRAGMA table_info(consumi)")]
    assert "prodotto_id" in colonne
    r = conn.execute("SELECT * FROM consumi").fetchone()
    assert (r["origine"], r["lotto_origine_id"], r["quantita_usata"]) == (
        "ingresso", 100, 2.5)
    # e la migrazione è idempotente: al secondo avvio non rifa niente
    conn.close()
    conn = db.inizializza(percorso)
    assert conn.execute("SELECT COUNT(*) n FROM consumi").fetchone()["n"] == 1
    conn.close()
    import shutil
    shutil.rmtree(os.path.dirname(percorso), ignore_errors=True)
