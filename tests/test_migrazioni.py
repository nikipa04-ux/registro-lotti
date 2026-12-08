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


def test_righe_ricetta_doppio_giro_ritoccate_una_sola_volta():
    """RIFIN 96d: fino a qui il form spediva la quantità GIÀ canonica con
    la u.m. scritta, e il server la riconvertiva: 500 g di farina su un
    ingrediente canonico in kg si salvavano 0,0005 kg (mezzo grammo).
    Al primo riavvio col codice nuovo le righe dello STESSO gruppo si
    riconducono (x fattore inverso); le righe col ponte densità si
    annullavano da sole e NON si toccano. Il flag impedisce il bis."""
    percorso = os.path.join(tempfile.mkdtemp(), "db-rifin96d.sqlite")
    conn = db.inizializza(percorso)
    # il DB è nato PRIMA della RIFIN 96d: il flag non c'è ancora
    conn.execute("DELETE FROM impostazioni WHERE chiave = 'rifin96d_doppio_giro_ricette'")
    conn.commit()
    conn.execute("INSERT INTO famiglie (id, nome) VALUES (1, 'Dolci')")
    # farina: canonica kg; latte: canonica lt con densità; zucchero: g
    conn.execute("INSERT INTO prodotti (id, nome, unita_misura) "
                 "VALUES (1, 'Farina', 'kg')")
    conn.execute("INSERT INTO prodotti (id, nome, unita_misura, densita) "
                 "VALUES (2, 'Latte', 'lt', 1.03)")
    conn.execute("INSERT INTO prodotti (id, nome, unita_misura) VALUES (3, 'Zucchero', 'g')")
    conn.execute("INSERT INTO prodotti (id, nome, sigla, unita_misura) "
                 "VALUES (9, 'Impasto', 'IMP', 'kg')")
    conn.execute("INSERT INTO ricette (id, prodotto_id, famiglia_id, resa) "
                 "VALUES (50, 9, 1, '1 kg')")
    # COME LE SALVAVA LA VECCHIA UI (doppia conversione):
    # farina: scritta 500 g -> r.qta 0,5 kg -> server 0,5/1000 = 0,0005 kg
    # latte: scritta 1 kg -> 1,03 lt -> 1,03/1,03 = 1,0 lt (si annulla: GIUSTA)
    # zucchero: scritta 500 g su canonica g -> um null: mai toccata dal giro
    conn.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita, um_scritta) "
        "VALUES (50, 1, 0.0005, 'g'), (50, 2, 1.0, 'kg'), (50, 3, 500, NULL)"
    )
    conn.commit()
    conn.close()

    # PRIMO riavvio col codice nuovo: la farina torna 0,5 kg veri
    conn = db.inizializza(percorso)
    qta = {r["ingrediente_id"]: r["quantita"] for r in conn.execute(
        "SELECT ingrediente_id, quantita FROM ricette_righe WHERE ricetta_id = 50"
    ).fetchall()}
    assert qta[1] == pytest.approx(0.5)      # 500 g veri in canonica kg
    assert qta[2] == pytest.approx(1.0)      # ponte densità: già giusta, intatta
    assert qta[3] == pytest.approx(500)      # senza um_scritta: mai toccata
    conn.close()

    # SECONDO riavvio: il flag ferma tutto, anche se la riga ora è giusta
    conn = db.inizializza(percorso)
    qta = {r["ingrediente_id"]: r["quantita"] for r in conn.execute(
        "SELECT ingrediente_id, quantita FROM ricette_righe WHERE ricetta_id = 50"
    ).fetchall()}
    assert qta[1] == pytest.approx(0.5)
    assert qta[2] == pytest.approx(1.0)
    assert qta[3] == pytest.approx(500)
    conn.close()


def test_db_nuovo_marca_subito_anche_la_migrazione_ricette():
    """Un DB nato col codice nuovo marca subito la RIFIN 96d (zero righe):
    le righe scritte da qui in poi viaggiano già convertite una volta."""
    percorso = os.path.join(tempfile.mkdtemp(), "db-nuovo-96d.sqlite")
    conn = db.inizializza(percorso)
    flag = conn.execute(
        "SELECT valore FROM impostazioni WHERE chiave = 'rifin96d_doppio_giro_ricette'"
    ).fetchone()
    assert flag is not None and flag["valore"] == "fatto"
    conn.close()
