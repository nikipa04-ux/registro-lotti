"""RIFIN 66: food cost.

In RICETTA l'ingrediente vale la MEDIA PONDERATA dei prezzi delle
fatture (arrivi), i semilavorati il costo della loro ricetta; chi non
ha prezzi conta 0 e finisce tra i 'mancanti' (i non tracciati no: non
avranno mai un prezzo per progetto). In PRODUZIONE il costo è REALE:
viene dai lotti consumati dal verbale, ognuno col prezzo della sua
fattura.
"""
import pytest

from app import db
from app.logic.foodcost import (
    costo_lotto_interno,
    costo_ricetta,
    media_costo_ingrediente,
    resa_numerica,
)
from app.logic.produzioni import registra_produzione


@pytest.fixture()
def conn():
    c = db.connessione(":memory:")
    with open(db.SCHEMA, encoding="utf-8") as f:
        c.executescript(f.read())
    c.execute("INSERT INTO fornitori (id, nome) VALUES (1, 'Molino')")
    c.execute("INSERT INTO famiglie (id, nome) VALUES (1, 'Lievitati')")
    # farina: una sola fattura, 10 kg a 2 €/kg
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura) "
        "VALUES (1, 'Farina 00', 'Magazzino', 'kg')"
    )
    # acqua NON tracciata: nessuna fattura, mai
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura, "
        "non_tracciato) VALUES (2, 'Acqua', 'Magazzino', 'lt', 1)"
    )
    # latte: DUE fatture per la media ponderata
    c.execute(
        "INSERT INTO prodotti (id, nome, conservazione, unita_misura) "
        "VALUES (3, 'Latte intero', 'Frigo', 'lt')"
    )
    # crema: prodotto di laboratorio, ricetta resa '2 kg' con 2 lt di latte
    c.execute(
        "INSERT INTO prodotti (id, nome, sigla, unita_misura) "
        "VALUES (4, 'Crema pasticcera', 'CRP', 'kg')"
    )
    # brioche: farina 1 kg + acqua 0,5 lt + crema 1 kg, resa '60 pz'
    c.execute(
        "INSERT INTO prodotti (id, nome, sigla, unita_misura) "
        "VALUES (5, 'Brioche', 'BRI', 'pz')"
    )
    c.execute(
        "INSERT INTO ricette (id, prodotto_id, resa) VALUES (10, 4, '2 kg')"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (10, 3, 2)"
    )
    c.execute(
        "INSERT INTO ricette (id, prodotto_id, famiglia_id, resa) "
        "VALUES (11, 5, 1, '60 pz')"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (11, 1, 1)"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (11, 2, 0.5)"
    )
    c.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (11, 4, 1)"
    )
    # le fatture: farina 10 kg x 2 €; latte 10 lt x 1 € e 2 lt x 2,50 €
    c.execute(
        "INSERT INTO lotti_ingresso (id, prodotto_id, fornitore_id, codice_lotto, "
        "data_arrivo, data_scadenza, quantita, quantita_residua, prezzo_unitario) "
        "VALUES (100, 1, 1, 'FAR-A', '2026-11-01', '2027-11-01', 10, 10, 2)"
    )
    c.execute(
        "INSERT INTO lotti_ingresso (id, prodotto_id, fornitore_id, codice_lotto, "
        "data_arrivo, data_scadenza, quantita, quantita_residua, prezzo_unitario) "
        "VALUES (101, 3, 1, 'LAT-A', '2026-11-01', '2026-11-10', 10, 10, 1)"
    )
    c.execute(
        "INSERT INTO lotti_ingresso (id, prodotto_id, fornitore_id, codice_lotto, "
        "data_arrivo, data_scadenza, quantita, quantita_residua, prezzo_unitario) "
        "VALUES (102, 3, 1, 'LAT-B', '2026-11-05', '2026-11-15', 2, 2, 2.5)"
    )
    c.commit()
    yield c
    c.close()


OGGI = "2026-11-16"


# ---- media ponderata sulle fatture ----

def test_media_ponderata_sulle_quantita(conn):
    # (10 lt x 1 € + 2 lt x 2,50 €) / 12 lt = 1,25 €/lt
    assert media_costo_ingrediente(conn, 3) == pytest.approx(1.25)


def test_media_una_sola_fattura(conn):
    assert media_costo_ingrediente(conn, 1) == pytest.approx(2)


def test_media_senza_fatture_none(conn):
    # l'acqua non ha fatture: nessun prezzo, non un errore
    assert media_costo_ingrediente(conn, 2) is None


def test_fatture_senza_prezzo_non_contano(conn):
    conn.execute(
        "UPDATE lotti_ingresso SET prezzo_unitario = NULL WHERE id = 102"
    )
    conn.commit()
    assert media_costo_ingrediente(conn, 3) == pytest.approx(1)


# ---- costo ricetta (stima, media fatture) ----

def test_costo_ricetta_con_semilavorato_e_mancanti(conn):
    """Brioche: farina 1 kg x 2 € + crema 1 kg (2,50 € di latte per la
    dose da 2 kg -> 1,25 €/kg) = 3,25 €. L'acqua non tracciata vale 0 e
    NON è tra i mancanti; chi invece è tracciato e senza prezzi lo è."""
    mancanti = set()
    tot = costo_ricetta(conn, 11, None, mancanti)
    assert tot == pytest.approx(2 + 1.25)
    assert mancanti == set()          # l'acqua non tracciata non manca


def test_costo_ricetta_tracciato_senza_prezzo_e_mancante(conn):
    """Un tracciato senza fatture vale 0 ma SI vede tra i mancanti."""
    mancanti = set()
    tot = costo_ricetta(conn, 10, None, mancanti)   # crema: solo latte
    assert tot == pytest.approx(2 * 1.25)
    # ora tolgo il prezzo al latte: la crema costa 0 e il latte manca
    conn.execute("UPDATE lotti_ingresso SET prezzo_unitario = NULL")
    conn.commit()
    mancanti = set()
    assert costo_ricetta(conn, 10, None, mancanti) == 0
    assert mancanti == {"Latte intero"}


def test_resa_numerica():
    assert resa_numerica("60 pz") == 60
    assert resa_numerica("2,5 kg") == 2.5
    assert resa_numerica(None) is None
    assert resa_numerica("testo") is None


# ---- costo lotto interno (reale, dal verbale) ----

def test_costo_lotto_interno_reale(conn):
    """Il verbale paga il prezzo del LOTTO consumato, non la media:
    qui la crema usa il latto A (1 €/lt) anche se la media è 1,25."""
    crema = registra_produzione(conn, {
        "prodotto_id": 4, "data_produzione": OGGI,
        "data_scadenza": "2026-11-20", "qta_prodotta": 2,
        "consumi": [{"origine": "ingresso", "lotto_origine_id": 101,
                     "quantita_usata": 2}],
    })
    assert costo_lotto_interno(conn, crema["id"]) == pytest.approx(2)

    brioche = registra_produzione(conn, {
        "prodotto_id": 5, "data_produzione": OGGI,
        "data_scadenza": "2026-11-20", "qta_prodotta": 60,
        "consumi": [
            {"origine": "ingresso", "lotto_origine_id": 100,
             "quantita_usata": 1},
            # la crema consumata vale il costo del SUO verbale diviso
            # la sua quantità prodotta: 2 € / 2 kg = 1 €/kg
            {"origine": "interno", "lotto_origine_id": crema["id"],
             "quantita_usata": 1},
            # l'acqua non tracciata vale 0
            {"origine": "non_tracciato", "prodotto_id": 2,
             "quantita_usata": 0.5},
        ],
    })
    # 1 kg di farina a 2 € + 1 kg di crema a 1 €/kg + acqua 0
    assert costo_lotto_interno(conn, brioche["id"]) == pytest.approx(3)


def test_costo_lotto_interno_senza_prezzo_nel_lotto(conn):
    """Il verbale consuma un lotto la cui fattura non ha prezzo:
    quel consumo vale 0, il resto si conta."""
    lotto = registra_produzione(conn, {
        "prodotto_id": 4, "data_produzione": OGGI,
        "data_scadenza": "2026-11-20", "qta_prodotta": 2,
        "consumi": [
            {"origine": "ingresso", "lotto_origine_id": 102,
             "quantita_usata": 2},      # LAT-B: prezzo tolto sotto
        ],
    })
    conn.execute("UPDATE lotti_ingresso SET prezzo_unitario = NULL WHERE id = 102")
    conn.commit()
    assert costo_lotto_interno(conn, lotto["id"]) == 0
