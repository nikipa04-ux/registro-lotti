import pytest

from app import db
from app.logic.arrivi import (
    ErroreArrivo, azzera_lotto, elimina_arrivo, modifica_arrivo,
    registra_arrivo, ripristina_lotto,
)


@pytest.fixture()
def conn():
    c = db.connessione(":memory:")
    with open(db.SCHEMA, encoding="utf-8") as f:
        c.executescript(f.read())
    c.execute("INSERT INTO fornitori (id, nome) VALUES (1, 'Caseificio Valle')")
    c.execute("INSERT INTO fornitori (id, nome) VALUES (2, 'Grossista')")
    c.execute("INSERT INTO famiglie (id, nome) VALUES (1, 'Creme')")
    c.execute(
        "INSERT INTO prodotti (id, nome, famiglia_id, marca, unita_misura) "
        "VALUES (1, 'Latte intero', NULL, 'Mucca Felice', 'lt')"
    )
    c.execute(
        "INSERT INTO prodotti (id, nome, famiglia_id, sigla) "
        "VALUES (2, 'Crema pasticcera', 1, 'CRP')"
    )
    c.commit()
    yield c
    c.close()


def arrivo(**extra):
    base = {
        "prodotto_id": 1,
        "fornitore_id": 1,
        "codice_lotto": "L2607A",
        "data_arrivo": "2026-11-16",
        "data_scadenza": "2026-11-23",
        "quantita": 10,
    }
    base.update(extra)
    return base


def test_arrivo_valido_immette_in_magazzino(conn):
    lotto = registra_arrivo(conn, arrivo())
    assert lotto["prodotto"] == "Latte intero"
    assert lotto["fornitore"] == "Caseificio Valle"
    assert lotto["um"] == "lt"
    assert lotto["quantita_residua"] == 10    # residua = quantita: il magazzino parte da qui
    assert lotto["marca"] == "Mucca Felice"   # default dall'anagrafica


def test_marca_del_lotto_vince_sul_default(conn):
    lotto = registra_arrivo(conn, arrivo(marca="Altri Marchi"))
    assert lotto["marca"] == "Altri Marchi"


def test_nota_della_consegna_ritornata_una_volta_salvata(conn):
    lotto = registra_arrivo(conn, arrivo(nota="  confezione da 5 kg, granulometria fine  "))
    assert lotto["nota"] == "confezione da 5 kg, granulometria fine"


def test_senza_nota_il_campo_resta_vuoto(conn):
    lotto = registra_arrivo(conn, arrivo())
    assert lotto["nota"] is None
    lotto_spoglia = registra_arrivo(conn, arrivo(codice_lotto="L2607B", nota="   "))
    assert lotto_spoglia["nota"] is None


def test_duplicato_respinto(conn):
    registra_arrivo(conn, arrivo())
    with pytest.raises(ErroreArrivo):
        registra_arrivo(conn, arrivo())               # stesso prodotto+lotto+fornitore
    # stesso lotto ma altro fornitore: valido
    lotto2 = registra_arrivo(conn, arrivo(fornitore_id=2))
    assert lotto2["fornitore"] == "Grossista"


def test_prodotto_di_laboratorio_non_arriva(conn):
    # "famiglia -> ricetta": un semilavorato nasce da una produzione, non da un arrivo
    with pytest.raises(ErroreArrivo, match="laboratorio"):
        registra_arrivo(conn, arrivo(prodotto_id=2))


def test_scadenza_prima_dell_arrivo_respinta(conn):
    with pytest.raises(ErroreArrivo, match="scadenza"):
        registra_arrivo(conn, arrivo(data_arrivo="2026-11-16", data_scadenza="2026-11-15"))


def test_quantita_nulla_o_negativa_respinta(conn):
    for q in (0, -3, None, "abc"):
        with pytest.raises(ErroreArrivo, match="quantità"):
            registra_arrivo(conn, arrivo(quantita=q))


def test_riferimenti_inesistenti_respinti(conn):
    with pytest.raises(ErroreArrivo, match="inesistente"):
        registra_arrivo(conn, arrivo(prodotto_id=99))
    with pytest.raises(ErroreArrivo, match="inesistente"):
        registra_arrivo(conn, arrivo(fornitore_id=99))


def test_codice_lotto_obbligatorio(conn):
    with pytest.raises(ErroreArrivo, match="obbligatorio"):
        registra_arrivo(conn, arrivo(codice_lotto="   "))


def test_nessuna_scrittura_parziale_su_errore(conn):
    # un arrivo respinto NON lascia righe nel database
    with pytest.raises(ErroreArrivo):
        registra_arrivo(conn, arrivo(quantita=0))
    n = conn.execute("SELECT COUNT(*) FROM lotti_ingresso").fetchone()[0]
    assert n == 0


# ---- elimina_arrivo (eliminazione protetta) ----

def test_elimina_arrivo_senza_consumi_rimuove_il_lotto(conn):
    lotto = registra_arrivo(conn, arrivo())
    elimina_arrivo(conn, lotto["id"])
    n = conn.execute("SELECT COUNT(*) FROM lotti_ingresso").fetchone()[0]
    assert n == 0


def test_elimina_arrivo_protetta_se_consumato(conn):
    from app.logic.produzioni import registra_produzione
    # una ricetta minima per consumare il latte del lotto
    conn.execute(
        "INSERT INTO ricette (id, prodotto_id, famiglia_id) VALUES (10, 1, 1)"
    )
    conn.execute(
        "INSERT INTO ricette_righe (ricetta_id, ingrediente_id, quantita) "
        "VALUES (10, 2, 1)"
    )
    conn.commit()
    lotto = registra_arrivo(conn, arrivo())
    registra_produzione(conn, {
        "prodotto_id": 1,
        "data_produzione": "2026-11-16",
        "data_scadenza": "2026-11-23",
        "qta_prodotta": 1,
        "consumi": [
            {"origine": "ingresso", "lotto_origine_id": lotto["id"], "quantita_usata": 2},
        ],
    })
    with pytest.raises(ErroreArrivo, match="protetta"):
        elimina_arrivo(conn, lotto["id"])
    n = conn.execute("SELECT COUNT(*) FROM lotti_ingresso").fetchone()[0]
    assert n == 1  # il lotto resta: la tracciabilità non si riscrive


# --------- azzeramento manuale della residua (RIFIN 38, es. il bar) ---------

def test_azzeramento_porta_residua_a_zero_e_scrive_la_data(conn):
    lotto = registra_arrivo(conn, arrivo())
    azzera_lotto(conn, lotto["id"], oggi="2026-11-18")
    riga = conn.execute(
        "SELECT quantita_residua, data_esaurimento FROM lotti_ingresso WHERE id = ?",
        (lotto["id"],),
    ).fetchone()
    assert riga["quantita_residua"] == 0
    assert riga["data_esaurimento"] == "2026-11-18"
    # il lotto NON si cancella: la tracciabilità resta
    n = conn.execute("SELECT COUNT(*) FROM lotti_ingresso").fetchone()[0]
    assert n == 1


def test_azzeramento_doppio_respinge(conn):
    lotto = registra_arrivo(conn, arrivo())
    azzera_lotto(conn, lotto["id"], oggi="2026-11-18")
    with pytest.raises(ErroreArrivo, match="già"):
        azzera_lotto(conn, lotto["id"], oggi="2026-11-18")


def test_azzeramento_lotto_inesistente_respinge(conn):
    with pytest.raises(ErroreArrivo):
        azzera_lotto(conn, 999, oggi="2026-11-18")


# ---- ripristino di un lotto azzerato a mano (RIFIN 39: era uno sbaglio) ----

def test_ripristino_riporta_la_residua_fotografata_prima_dell_azzeramento(conn):
    lotto = registra_arrivo(conn, arrivo())
    # azzera la foto non parte da 10 ma dalla residua REALE (qui 4)
    conn.execute("UPDATE lotti_ingresso SET quantita_residua = 4 WHERE id = ?",
                 (lotto["id"],))
    conn.commit()
    azzera_lotto(conn, lotto["id"], oggi="2026-11-18")
    ripristina_lotto(conn, lotto["id"])
    riga = conn.execute(
        "SELECT quantita_residua, data_esaurimento, residua_pre_azzeramento "
        "FROM lotti_ingresso WHERE id = ?", (lotto["id"],),
    ).fetchone()
    assert riga["quantita_residua"] == 4        #NON 10: la foto era 4
    assert riga["data_esaurimento"] is None    # fuori da "Esauriti"
    assert riga["residua_pre_azzeramento"] is None  # la foto si consuma
    # e si può azzerare DI NUOVO: nasce una foto fresca
    azzera_lotto(conn, lotto["id"], oggi="2026-11-19")
    riga2 = conn.execute(
        "SELECT quantita_residua, residua_pre_azzeramento FROM lotti_ingresso WHERE id = ?",
        (lotto["id"],),
    ).fetchone()
    assert riga2["quantita_residua"] == 0
    assert riga2["residua_pre_azzeramento"] == 4


def test_ripristino_senza_foto_torna_alla_quantita_originale(conn):
    # lotti azzerati PRIMA della RIFIN 39: niente foto, si torna a quantita
    lotto = registra_arrivo(conn, arrivo())
    conn.execute(
        "UPDATE lotti_ingresso SET quantita_residua = 0, data_esaurimento = '2026-11-18' "
        "WHERE id = ?", (lotto["id"],),
    )
    conn.commit()
    ripristina_lotto(conn, lotto["id"])
    riga = conn.execute(
        "SELECT quantita_residua, data_esaurimento FROM lotti_ingresso WHERE id = ?",
        (lotto["id"],),
    ).fetchone()
    assert riga["quantita_residua"] == 10
    assert riga["data_esaurimento"] is None


def test_ripristino_lotto_mai_azzerato_respinge(conn):
    lotto = registra_arrivo(conn, arrivo())
    with pytest.raises(ErroreArrivo, match="non è stato azzerato"):
        ripristina_lotto(conn, lotto["id"])
    # anche il doppio ripristino è respinto: la foto si consuma al primo
    azzera_lotto(conn, lotto["id"], oggi="2026-11-18")
    ripristina_lotto(conn, lotto["id"])
    with pytest.raises(ErroreArrivo, match="non è stato azzerato"):
        ripristina_lotto(conn, lotto["id"])


def test_ripristino_lotto_inesistente_respinge(conn):
    with pytest.raises(ErroreArrivo):
        ripristina_lotto(conn, 999)


# ---- modifica_arrivo (RIFIN 74: anche i dati scritti ieri si correggono oggi) ----

def _consuma(conn, lotto_id, qta):
    """Un consumo veritiero del lotto: lotto interno + riga di verbale."""
    cur = conn.execute(
        "INSERT INTO lotti_interni "
        "(prodotto_id, qta_prodotta, codice_lotto, data_produzione, data_scadenza) "
        "VALUES (1, 10, 'CRP-20261116-01', '2026-11-16', '2026-11-23')"
    )
    conn.execute(
        "INSERT INTO consumi (lotto_interno_id, origine, lotto_origine_id, quantita_usata) "
        "VALUES (?, 'ingresso', ?, ?)",
        (cur.lastrowid, lotto_id, qta),
    )


def test_modifica_arrivo_corregge_tutti_i_campi(conn):
    lotto = registra_arrivo(conn, arrivo())
    riga = modifica_arrivo(conn, lotto["id"], arrivo(
        fornitore_id=2, codice_lotto="L9999Z", data_arrivo="2026-11-17",
        data_scadenza="2026-11-30", quantita=12, marca="Altri Marchi",
        prezzo_unitario=1.5, iva=10, nota="confezione da 6 kg"))
    assert riga["codice_lotto"] == "L9999Z"
    assert riga["fornitore"] == "Grossista"
    assert riga["marca"] == "Altri Marchi"
    assert riga["data_arrivo"] == "2026-11-17"
    assert riga["data_scadenza"] == "2026-11-30"
    assert riga["quantita"] == 12
    assert riga["quantita_residua"] == 12   # senza consumi la residua segue
    assert riga["prezzo_unitario"] == 1.5
    assert riga["iva"] == 10
    assert riga["nota"] == "confezione da 6 kg"


def test_modifica_senza_consumi_la_residua_segue_la_quantita(conn):
    lotto = registra_arrivo(conn, arrivo())
    riga = modifica_arrivo(conn, lotto["id"], arrivo(quantita=3))
    assert riga["quantita"] == 3
    assert riga["quantita_residua"] == 3


def test_modifica_con_consumi_ricalcola_la_residua(conn):
    lotto = registra_arrivo(conn, arrivo())
    _consuma(conn, lotto["id"], 4)
    riga = modifica_arrivo(conn, lotto["id"], arrivo(quantita=8))
    assert riga["quantita_residua"] == 4      # 8 corretti - 4 già consumati


def test_modifica_quantita_sotto_il_consumo_respinta(conn):
    lotto = registra_arrivo(conn, arrivo())
    _consuma(conn, lotto["id"], 4)
    with pytest.raises(ErroreArrivo, match="sotto i 4"):
        modifica_arrivo(conn, lotto["id"], arrivo(quantita=3))


def test_modifica_duplicato_respinto_ma_il_puo_risalvare_il_suo_codice(conn):
    a = registra_arrivo(conn, arrivo())
    b = registra_arrivo(conn, arrivo(codice_lotto="L2607B"))
    # il codice di un ALTRO lotto non si può prendere
    with pytest.raises(ErroreArrivo, match="già registrato"):
        modifica_arrivo(conn, b["id"], arrivo(codice_lotto="L2607A"))
    # ma il proprio codice può restare senza accusa di duplicato
    riga = modifica_arrivo(conn, b["id"], arrivo(codice_lotto="L2607B", nota="ok"))
    assert riga["id"] == b["id"]
    assert riga["nota"] == "ok"


def test_modifica_lotto_azzerato_congela_la_quantita_ma_non_gli_altri_campi(conn):
    lotto = registra_arrivo(conn, arrivo())
    azzera_lotto(conn, lotto["id"], oggi="2026-11-18")
    # la quantità no: la residua congelata e la sua foto rimarrebbero indietro
    with pytest.raises(ErroreArrivo, match="azzerato"):
        modifica_arrivo(conn, lotto["id"], arrivo(quantita=20))
    # gli altri campi sì: la residua resta congelata a zero con la sua foto
    riga = modifica_arrivo(conn, lotto["id"],
                           arrivo(codice_lotto="L2607A-v2", nota="finito anche nei cappuccini"))
    assert riga["quantita_residua"] == 0
    assert riga["quantita"] == 10
    assert riga["codice_lotto"] == "L2607A-v2"


def test_modifica_cambio_ingrediente_con_consumi_consentito(conn):
    # scelta di progetto (Nicolas, RIFIN 74): massima editabilità, anche
    # se il lotto è già in un verbale l'errore di ingrediente si corregge
    conn.execute(
        "INSERT INTO prodotti (id, nome, famiglia_id, unita_misura) "
        "VALUES (3, 'Latte scremato', NULL, 'lt')"
    )
    lotto = registra_arrivo(conn, arrivo())
    _consuma(conn, lotto["id"], 4)
    riga = modifica_arrivo(conn, lotto["id"], arrivo(prodotto_id=3))
    assert riga["prodotto"] == "Latte scremato"
    assert riga["quantita_residua"] == 6      # 10 - 4 consumati


def test_modifica_arrivo_inesistente_respinto(conn):
    with pytest.raises(ErroreArrivo, match="inesistente"):
        modifica_arrivo(conn, 999, arrivo())


def test_modifica_valida_come_la_registrazione(conn):
    lotto = registra_arrivo(conn, arrivo())
    with pytest.raises(ErroreArrivo, match="scadenza"):
        modifica_arrivo(conn, lotto["id"], arrivo(data_scadenza="2026-11-15"))
    with pytest.raises(ErroreArrivo, match="laboratorio"):
        modifica_arrivo(conn, lotto["id"], arrivo(prodotto_id=2))
    with pytest.raises(ErroreArrivo, match="inesistente"):
        modifica_arrivo(conn, lotto["id"], arrivo(fornitore_id=99))
    # nessuna scrittura parziale: il lotto è rimasto com'era
    riga = conn.execute("SELECT * FROM lotti_ingresso WHERE id = ?",
                        (lotto["id"],)).fetchone()
    assert riga["codice_lotto"] == "L2607A"
    assert riga["quantita"] == 10


# ---- RIFIN 82: il TOTALE esente IVA della fattura: il prezzo si ricava ----

def test_totale_della_consegna_calcola_il_prezzo_unitario(conn):
    lotto = registra_arrivo(conn, arrivo(quantita=12, totale=45.0))
    assert lotto["prezzo_unitario"] == pytest.approx(3.75)   # 45 / 12


def test_totale_e_prezzo_insieme_respinti(conn):
    with pytest.raises(ErroreArrivo, match="solo uno dei due"):
        registra_arrivo(conn, arrivo(totale=45.0, prezzo_unitario=3.0))


def test_totale_zero_respinto(conn):
    with pytest.raises(ErroreArrivo, match="maggiore di zero"):
        registra_arrivo(conn, arrivo(totale=0))


def test_modifica_con_totale_ricalcola_il_prezzo(conn):
    lotto = registra_arrivo(conn, arrivo(quantita=10, prezzo_unitario=2.0))
    riga = modifica_arrivo(conn, lotto["id"], arrivo(quantita=10, totale=30.0))
    assert riga["prezzo_unitario"] == pytest.approx(3.0)   # 30 / 10


# ---- RIFIN 97c: ricerca degli arrivi PER DATA DI ARRIVO (dal/al) ----

def test_valida_date_arrivo_vuote_o_valide():
    from app.logic.arrivi import valida_date_arrivo
    assert valida_date_arrivo("", "") == ("", "")
    assert valida_date_arrivo(None, None) == ("", "")
    assert valida_date_arrivo(" 2026-11-10 ", "2026-11-20") == \
        ("2026-11-10", "2026-11-20")            # solo il dal, spazi via
    assert valida_date_arrivo("2026-11-10", "") == ("2026-11-10", "")


def test_valida_date_arrivo_formato_sbagliato_respinto():
    import pytest
    from app.logic.arrivi import valida_date_arrivo, ErroreArrivo
    with pytest.raises(ErroreArrivo, match="aaaa-mm-gg"):
        valida_date_arrivo("10/11/2026", "")
    with pytest.raises(ErroreArrivo, match="aaaa-mm-gg"):
        valida_date_arrivo("", "domani")


def test_valida_date_arrivo_dal_dopo_al_respinto():
    import pytest
    from app.logic.arrivi import valida_date_arrivo, ErroreArrivo
    with pytest.raises(ErroreArrivo, match="invertire"):
        valida_date_arrivo("2026-11-21", "2026-11-20")
    # stesso giorno: intervallo di UN giorno, legale (estremi inclusi)
    assert valida_date_arrivo("2026-11-20", "2026-11-20") == \
        ("2026-11-20", "2026-11-20")
