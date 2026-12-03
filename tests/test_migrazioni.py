"""Migrazioni dei DB esistenti: il DB di Nicolas, nato prima di una RIFIN,
ci arriva da solo al riavvio (regola di progetto: mai rifare il DB a mano).

RIFIN 83: fino alla RIFIN 82 il form degli arrivi aveva un solo campo
("Prezzo unitario") dove in pratica si scriveva il TOTALE esente IVA della
fattura: l'app lo moltiplicava per la quantità. La migrazione divide i
prezzi già salvati per la quantità del lotto, UNA volta sola (flag nella
tabella impostazioni: dopo, i prezzi veri al kg non si toccano più).
"""
import os
import tempfile

import pytest

from app import db


def _seed_minimo(conn):
    """Il minimo per un lotto in ingresso: un fornitore e un ingrediente."""
    conn.execute("INSERT INTO fornitori (id, nome) VALUES (1, 'Caseificio')")
    conn.execute(
        "INSERT INTO prodotti (id, nome, unita_misura) "
        "VALUES (1, 'Farina', 'kg')"
    )
    conn.commit()


def _lotto(conn, codice, qta, prezzo):
    """Un lotto in ingresso con quantità e prezzo scelti (residua = qta)."""
    conn.execute(
        "INSERT INTO lotti_ingresso (prodotto_id, fornitore_id, codice_lotto, "
        "data_arrivo, data_scadenza, quantita, quantita_residua, prezzo_unitario) "
        "VALUES (1, 1, ?, '2026-12-01', '2026-12-10', ?, ?, ?)",
        (codice, qta, qta, prezzo),
    )
    conn.commit()


def _prezzi(conn):
    return {r["codice_lotto"]: r["prezzo_unitario"] for r in conn.execute(
        "SELECT codice_lotto, prezzo_unitario FROM lotti_ingresso"
    ).fetchall()}


def test_prezzi_storici_divisi_una_sola_volta():
    """Il DB di prima della RIFIN 83 ha i TOTALI nel campo prezzo: al primo
    riavvio col codice nuovo ogni prezzo si divide per la quantità del suo
    lotto; ai riavvii successivi non si tocca più nulla."""
    percorso = os.path.join(tempfile.mkdtemp(), "db-storico.sqlite")
    conn = db.inizializza(percorso)
    # il DB è nato PRIMA della RIFIN 83: il flag non c'è ancora
    conn.execute("DELETE FROM impostazioni WHERE chiave = 'rifin83_prezzi_storici'")
    conn.commit()
    _seed_minimo(conn)
    _lotto(conn, "TOT-10KG", 10, 45.0)      # totale 45 € su 10 kg → 4,50 €/kg
    _lotto(conn, "TOT-3KG", 3, 10.0)        # totale 10 € su 3 kg → 3,33 €/kg
    _lotto(conn, "NO-PREZZO", 5, None)      # senza prezzo resta senza prezzo
    conn.close()

    # PRIMO riavvio col codice nuovo: migrazione UNA TANTUM
    conn = db.inizializza(percorso)
    prezzi = _prezzi(conn)
    assert prezzi["TOT-10KG"] == pytest.approx(4.5)
    assert prezzi["TOT-3KG"] == pytest.approx(10.0 / 3)
    assert prezzi["NO-PREZZO"] is None
    # un arrivo NUOVO, già col prezzo al kg vero, entra dopo la migrazione
    _lotto(conn, "NUOVO", 4, 3.0)
    conn.close()

    # SECONDO riavvio: la migrazione non ridivide NIENTE (flag)
    conn = db.inizializza(percorso)
    prezzi = _prezzi(conn)
    assert prezzi["TOT-10KG"] == pytest.approx(4.5)
    assert prezzi["TOT-3KG"] == pytest.approx(10.0 / 3)
    assert prezzi["NUOVO"] == pytest.approx(3.0)
    conn.close()


def test_db_nuovo_marca_subito_la_migrazione():
    """Un DB nato col codice nuovo marca la migrazione subito (zero lotti):
    i prezzi scritti da qui in poi sono già al kg vero e non si toccano."""
    percorso = os.path.join(tempfile.mkdtemp(), "db-nuovo.sqlite")
    conn = db.inizializza(percorso)
    flag = conn.execute(
        "SELECT valore FROM impostazioni WHERE chiave = 'rifin83_prezzi_storici'"
    ).fetchone()
    assert flag is not None, "la migrazione non ha lasciato il flag"
    _seed_minimo(conn)
    _lotto(conn, "PREZZO-VERO", 5, 2.0)
    conn.close()

    conn = db.inizializza(percorso)
    assert _prezzi(conn)["PREZZO-VERO"] == pytest.approx(2.0)
    conn.close()
