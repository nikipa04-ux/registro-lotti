"""Registrazione di un arrivo: le regole con cui un lotto entra in magazzino.

L'arrivo è l'UNICO punto in cui nasce un lotto in ingresso:
  - quantita_residua parte UGUALE a quantita (saranno i consumi delle
    produzioni a scaricarla: le giacenze non si scrivono mai a mano);
  - la marca nasce QUI, nel lotto consegnato, con default dall'anagrafica
    (regola di design: i dati vivono dove nascono);
  - il codice lotto è quello ESTERNO del fornitore, trascritto
    dall'etichetta della confezione.
"""
from datetime import date


class ErroreArrivo(ValueError):
    """Input respinto: il messaggio va mostrato all'utente così com'è."""


def _data_iso(testo, campo):
    """Accetta solo date ISO 'YYYY-MM-DD' vere."""
    try:
        return date.fromisoformat((testo or "").strip()).isoformat()
    except ValueError:
        raise ErroreArrivo(f"Data di {campo} non valida: serve il formato AAAA-MM-GG")


def _riga_arrivo(conn, arrivo_id):
    """La riga del lotto con nome prodotto, um e fornitore (forma comune a
    registra e modifica: la UI la mostra nel messaggio di conferma)."""
    riga = conn.execute(
        "SELECT li.*, p.nome AS prodotto, p.unita_misura AS um, f.nome AS fornitore "
        "FROM lotti_ingresso li "
        "JOIN prodotti p ON p.id = li.prodotto_id "
        "JOIN fornitori f ON f.id = li.fornitore_id "
        "WHERE li.id = ?",
        (arrivo_id,),
    ).fetchone()
    return dict(riga)


def _valida_arrivo(conn, dati, escludi_id=None):
    """Valida i dati di un arrivo, nuovo o in modifica (RIFIN 74): le regole
    sono le stesse; la modifica si porta dietro il suo id così il controllo
    dei duplicati non inciampa nella riga stessa.

    Ritorna il dict NORMALIZZATO: prodotto_id, fornitore_id, codice,
    data_arrivo, data_scadenza, quantita, marca, prezzo_unitario, iva, nota.
    RIFIN 82: dati può portare "totale" (quello della fattura, esente IVA)
    AL POSTO del prezzo unitario: il prezzo unitario si ricava dividendo.
    Solleva ErroreArrivo con messaggio pronto per l'utente se respinto.
    """
    prodotto_id = dati.get("prodotto_id")
    fornitore_id = dati.get("fornitore_id")
    if not prodotto_id or not fornitore_id:
        raise ErroreArrivo("Scegli sia l'ingrediente sia il fornitore")

    prodotto = conn.execute(
        "SELECT * FROM prodotti WHERE id = ?", (prodotto_id,)
    ).fetchone()
    if not prodotto:
        raise ErroreArrivo("Ingrediente inesistente")
    if prodotto["famiglia_id"] is not None:
        raise ErroreArrivo(
            f'"{prodotto["nome"]}" è un prodotto di laboratorio: nasce da una '
            "produzione, non da un arrivo"
        )
    fornitore = conn.execute(
        "SELECT * FROM fornitori WHERE id = ?", (fornitore_id,)
    ).fetchone()
    if not fornitore:
        raise ErroreArrivo("Fornitore inesistente")

    codice = (dati.get("codice_lotto") or "").strip()
    if not codice:
        raise ErroreArrivo("Codice lotto del fornitore obbligatorio")

    data_arrivo = _data_iso(dati.get("data_arrivo"), "arrivo")
    data_scadenza = _data_iso(dati.get("data_scadenza"), "scadenza")
    if data_scadenza < data_arrivo:
        raise ErroreArrivo("La data di scadenza non può precedere quella di arrivo")

    try:
        quantita = float(dati.get("quantita"))
    except (TypeError, ValueError):
        quantita = 0.0
    if quantita <= 0:
        raise ErroreArrivo("La quantità deve essere maggiore di zero")

    # RIFIN 82: in fattura si legge il TOTALE esente IVA: se arriva quello,
    # il prezzo unitario lo ricaviamo NOI dividendo per la quantità.
    # Il totale inserito non si tocca MAI: è lui la fonte di verità.
    prezzo_unitario = dati.get("prezzo_unitario")
    totale = dati.get("totale")
    if prezzo_unitario is not None and totale is not None:
        raise ErroreArrivo("Riempi solo uno dei due: prezzo unitario oppure totale")
    if totale is not None:
        if totale <= 0:
            raise ErroreArrivo("Il totale deve essere maggiore di zero")
        prezzo_unitario = totale / quantita

    duplicato = conn.execute(
        "SELECT COUNT(*) AS n FROM lotti_ingresso "
        "WHERE prodotto_id = ? AND codice_lotto = ? AND fornitore_id = ? "
        "AND id != ?",
        (prodotto_id, codice, fornitore_id, escludi_id or 0),
    ).fetchone()["n"]
    if duplicato:
        raise ErroreArrivo(
            f'Lotto "{codice}" già registrato per "{prodotto["nome"]}" '
            f'da {fornitore["nome"]}'
        )

    # La marca del lotto consegnato vince; se manca, quella abituale dell'anagrafica
    marca = (dati.get("marca") or "").strip() or prodotto["marca"]

    return {
        "prodotto_id": prodotto_id,
        "fornitore_id": fornitore_id,
        "codice": codice,
        "data_arrivo": data_arrivo,
        "data_scadenza": data_scadenza,
        "quantita": quantita,
        "marca": marca,
        "prezzo_unitario": prezzo_unitario,
        "iva": dati.get("iva"),
        "nota": (dati.get("nota") or "").strip() or None,
    }


def registra_arrivo(conn, dati):
    """Valida e registra un lotto in ingresso, immettendolo in magazzino.

    dati: dict con prodotto_id, fornitore_id, codice_lotto, data_arrivo,
          data_scadenza (ISO), quantita; facoltativi marca, prezzo_unitario,
          totale (RIFIN 82: quello della fattura, il prezzo si ricava
          dividendo per la quantità), iva, nota (descrittiva di QUESTA
          consegna, RIFIN 55).
    Ritorna il dict della riga inserita (con nome prodotto, um e fornitore).
    Solleva ErroreArrivo con messaggio pronto per l'utente se l'input è respinto.
    """
    v = _valida_arrivo(conn, dati)
    cur = conn.execute(
        "INSERT INTO lotti_ingresso "
        "(prodotto_id, fornitore_id, marca, codice_lotto, data_arrivo, "
        " data_scadenza, quantita, quantita_residua, prezzo_unitario, iva, nota) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (v["prodotto_id"], v["fornitore_id"], v["marca"], v["codice"],
         v["data_arrivo"], v["data_scadenza"], v["quantita"], v["quantita"],
         v["prezzo_unitario"], v["iva"], v["nota"]),
    )
    return _riga_arrivo(conn, cur.lastrowid)


def modifica_arrivo(conn, arrivo_id, dati):
    """MODIFICA un lotto in ingresso già registrato (RIFIN 74): anche i dati
    scritti ieri si correggono oggi, senza rifare l'arrivo da capo.

    Le regole della registrazione restano tutte (_valida_arrivo, con
    escludi_id: il codice può restare il suo senza farsi accusare di
    duplicato). La scelta di progetto è la massima editabilità: anche
    l'ingrediente si cambia se il lotto è già in un verbale. Le uniche
    difese sono sulle parti che il magazzino ha già scaricato:
      - la residua NON si scrive: si RICALCOLA come quantità meno i
        consumi già nei verbali; se la quantità scende sotto il consumo
        fatto, l'input è respinto (la residua non va sotto zero);
      - un lotto AZZERATO a mano tiene la quantità congelata (residua a
        zero e la sua foto rimarrebbero indietro): prima ripristina, poi
        correggi la quantità; gli altri campi si toccano subito.
    """
    lotto = conn.execute(
        "SELECT * FROM lotti_ingresso WHERE id = ?", (arrivo_id,)
    ).fetchone()
    if not lotto:
        raise ErroreArrivo("Lotto in arrivo inesistente")

    v = _valida_arrivo(conn, dati, escludi_id=arrivo_id)

    consumati = conn.execute(
        "SELECT COALESCE(SUM(quantita_usata), 0) AS n FROM consumi "
        "WHERE origine = 'ingresso' AND lotto_origine_id = ?",
        (arrivo_id,),
    ).fetchone()["n"]
    if v["quantita"] < consumati:
        raise ErroreArrivo(
            f'Quantità {v["quantita"]} sotto i {consumati} già consumati in '
            "produzione: la residua non può andare sotto zero"
        )

    azzerato = lotto["data_esaurimento"] is not None
    if azzerato and v["quantita"] != lotto["quantita"]:
        raise ErroreArrivo(
            "Lotto azzerato a mano: prima Ripristina la residua, poi correggi "
            "la quantità (la residua congelata e la sua foto rimarrebbero "
            "indietro)"
        )
    # lotto azzerato: la residua resta congelata a zero con la sua foto;
    # altrimenti la residua è la quantità corretta meno i consumi veri
    residua = lotto["quantita_residua"] if azzerato else v["quantita"] - consumati

    conn.execute(
        "UPDATE lotti_ingresso SET prodotto_id = ?, fornitore_id = ?, "
        "marca = ?, codice_lotto = ?, data_arrivo = ?, data_scadenza = ?, "
        "quantita = ?, quantita_residua = ?, prezzo_unitario = ?, iva = ?, "
        "nota = ? WHERE id = ?",
        (v["prodotto_id"], v["fornitore_id"], v["marca"], v["codice"],
         v["data_arrivo"], v["data_scadenza"], v["quantita"], residua,
         v["prezzo_unitario"], v["iva"], v["nota"], arrivo_id),
    )
    return _riga_arrivo(conn, arrivo_id)


def elimina_arrivo(conn, arrivo_id):
    """Eliminazione PROTETTA di un lotto in ingresso (errore di registrazione).

    Rifiutata se il lotto è già nel verbale di una produzione (consumi):
    la tracciabilità non si riscrive. Senza consumi il lotto si elimina.
    """
    lotto = conn.execute(
        "SELECT * FROM lotti_ingresso WHERE id = ?", (arrivo_id,)
    ).fetchone()
    if not lotto:
        raise ErroreArrivo("Lotto in arrivo inesistente")
    usato = conn.execute(
        "SELECT COUNT(*) AS n FROM consumi "
        "WHERE origine = 'ingresso' AND lotto_origine_id = ?",
        (arrivo_id,),
    ).fetchone()["n"]
    if usato:
        raise ErroreArrivo(
            "Eliminazione protetta: il lotto è già consumato in "
            f"{usato} produzione/i (è nel verbale). "
            "Correggi piuttosto annullando quella produzione."
        )
    conn.execute("DELETE FROM lotti_ingresso WHERE id = ?", (arrivo_id,))


def azzera_lotto(conn, arrivo_id, oggi=None):
    """Azzeramento MANUALE della residua di un lotto in ingresso (RIFIN 38).

    Deroga controllata alla regola "il magazzino si legge": l'ingrediente
    è uscito dal circuito del registro con un consumo NON di produzione
    (il classico: il latte finito anche al bar per i cappuccini). La
    residua va a 0 ma il lotto NON si cancella: resta per la tracciabilità,
    con la data di chiusura scritta qui. La residua che c'era PRIMA si
    fotografa in residua_pre_azzeramento (RIFIN 39): serve al ripristino
    se l'azzeramento era stato uno sbaglio.
    """
    lotto = conn.execute(
        "SELECT codice_lotto, quantita_residua FROM lotti_ingresso WHERE id = ?",
        (arrivo_id,),
    ).fetchone()
    if not lotto:
        raise ErroreArrivo("Lotto in arrivo inesistente")
    if not lotto["quantita_residua"]:
        raise ErroreArrivo("Il lotto è già a zero: niente da azzerare.")
    if oggi is None:
        oggi = date.today()
    if isinstance(oggi, str):
        oggi = date.fromisoformat(oggi)
    # nel SET gli expression leggono i valori VECCHI: la foto parte dalla
    # residua com'era prima di questo UPDATE, tutto in una sola scrittura
    conn.execute(
        "UPDATE lotti_ingresso SET residua_pre_azzeramento = quantita_residua, "
        "quantita_residua = 0, data_esaurimento = ? WHERE id = ?",
        (oggi.isoformat(), arrivo_id),
    )


def ripristina_lotto(conn, arrivo_id):
    """RIPRISTINO di un lotto azzerato a mano (RIFIN 39): eri stato tu.

    Annulla l'azzeramento riportando la residua com'era prima (la foto in
    residua_pre_azzeramento); se la foto manca (lotti azzerati prima
    della RIFIN 39) si torna alla quantità originale d'arrivo. La data di esaurimento si pulisce: il
    lotto esce da "Esauriti" e rientra in giacenza.

    Rifiutato se il lotto NON è stato azzerato a mano: un lotto chiuso
    dai consumi delle produzioni si corregge annullando quella produzione
    (la tracciabilità non si riscrive).
    """
    lotto = conn.execute(
        "SELECT codice_lotto, quantita, data_esaurimento, residua_pre_azzeramento "
        "FROM lotti_ingresso WHERE id = ?",
        (arrivo_id,),
    ).fetchone()
    if not lotto:
        raise ErroreArrivo("Lotto in arrivo inesistente")
    if lotto["data_esaurimento"] is None:
        raise ErroreArrivo(
            "Questo lotto non è stato azzerato a mano: niente da ripristinare."
        )
    residua = lotto["residua_pre_azzeramento"]
    if residua is None:
        residua = lotto["quantita"] or 0
    conn.execute(
        "UPDATE lotti_ingresso SET quantita_residua = ?, data_esaurimento = NULL, "
        "residua_pre_azzeramento = NULL WHERE id = ?",
        (residua, arrivo_id),
    )


def valida_date_arrivo(dal, al):
    """RIFIN 97c: la ricerca degli arrivi PER DATA (intervallo sulla data
    di arrivo, dal/al inclusi). Vuoto = nessun limite. Le date devono
    essere ISO (aaaa-mm-gg) e il DAL non può venire dopo l'AL: qui nasce
    l'errore già pronto per l'utente, l'API lo gira in 422."""
    dal = (dal or "").strip()
    al = (al or "").strip()
    for campo, testo in (("dal", dal), ("al", al)):
        if testo:
            try:
                date.fromisoformat(testo)
            except ValueError:
                raise ErroreArrivo(
                    f'Data "{testo}" non valida nel filtro {campo}: '
                    "usare aaaa-mm-gg"
                )
    if dal and al and dal > al:
        raise ErroreArrivo(
            "Il dal viene dopo l'al: invertire le due date del filtro"
        )
    return dal, al
