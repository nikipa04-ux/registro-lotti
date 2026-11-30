"""Anagrafiche: la casa dei dati che nascono qui.

Regole di design (fisse):
- i dati si chiedono DOVE nascono: la conservazione e la denominazione legale
  nascono con l'INGREDIENTE, i contatti con il FORNITORE, la famiglia con la
  RICETTA (master). In anagrafiche la famiglia NON si tocca.
- i prodotti di laboratorio NON dichiarano allergeni: li EREDITANO dalla
  ricetta (unione ricorsiva, calcolata qui, mai salvata).
- eliminazioni PROTETTE: un'anagrafica usata (arrivi, produzioni, ricetta)
  non si elimina: la tracciabilità non si riscrive.
"""

CONSERVAZIONI = ("Frigo", "Freezer", "Magazzino")

from . import um   # le 4 u.m. di sistema = le chiavi di conversione di um.py
from .um import densita_suggerita   # RIFIN 53: import diretto (dentro le
                                    # funzioni "um" è la u.m. dell'ingrediente)
UM_DI_SISTEMA = set(um.MASSA) | set(um.VOLUME)   # {'g', 'kg', 'ml', 'lt'}

# I 14 allergeni obbligatori da etichetta (Reg. UE 1169/2011, Allegato II):
# dati DI LEGGE, non demo. Ci sono sempre, in ogni database, anche in quelli
# nati col vecchio seed a 4 allergeni: garantisci_allergeni_di_legge li
# assicura a ogni avvio del server.
ALLERGENI_DI_LEGGE = [
    ("Cereali con glutine",
     "Grano, segale, orzo, avena, farro, kamut e ceppi ibridati, e derivati"),
    ("Crostacei", "Crostacei e prodotti a base di crostacei"),
    ("Uova", "Uova e prodotti a base di uova"),
    ("Pesce", "Pesce e prodotti a base di pesce"),
    ("Arachidi", "Arachidi e prodotti a base di arachidi"),
    ("Soia", "Soia e prodotti a base di soia"),
    ("Latte", "Latte e prodotti a base di latte"),
    ("Frutta a guscio",
     "Mandorle, nocciole, noci, noci pecan, noci del Brasile, pistacchi, "
     "noci macadamia, e derivati"),
    ("Sedano", "Sedano e prodotti a base di sedano"),
    ("Senape", "Senape e prodotti a base di senape"),
    ("Sesamo", "Semi di sesamo e prodotti a base di semi di sesamo"),
    ("Solfiti",
     "Solfiti e anidride solforosa in concentrazioni > 10 mg/kg o 10 mg/l"),
    ("Lupini", "Lupini e prodotti a base di lupini"),
    ("Molluschi", "Molluschi e prodotti a base di molluschi"),
]


def garantisci_allergeni_di_legge(conn):
    """Assicura a ogni avvio i 14 allergeni (Reg. UE 1169/2011): chi manca
    si aggiunge, chi c'è già resta con il suo id (i collegamenti
    prodotti_allergeni non si toccano); la descrizione legale si aggiorna."""
    for nome, descrizione in ALLERGENI_DI_LEGGE:
        gia = conn.execute(
            "SELECT id FROM allergeni WHERE nome = ?", (nome,)
        ).fetchone()
        if gia:
            conn.execute(
                "UPDATE allergeni SET descrizione = ? WHERE id = ?",
                (descrizione, gia["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO allergeni (nome, descrizione) VALUES (?, ?)",
                (nome, descrizione),
            )
    conn.commit()


class ErroreAnagrafica(ValueError):
    pass


def _tipo(conn, p):
    """'ingrediente' o 'prodotto': il discriminante dell'app.

    La famiglia la dà la ricetta; un prodotto di laboratorio appena creato
    (dalla modale ricette o dal form produzione) non ce l'ha ancora, ma NON ha
    conservazione né lotti in arrivo: è un 'prodotto' in attesa di ricetta.
    Un ingrediente ha sempre la conservazione (obbligatoria alla nascita).
    """
    if p["famiglia_id"] is not None:
        return "prodotto"
    if p["conservazione"] is not None:
        return "ingrediente"
    arrivato = conn.execute(
        "SELECT 1 FROM lotti_ingresso WHERE prodotto_id = ? LIMIT 1", (p["id"],)
    ).fetchone()
    return "ingrediente" if arrivato else "prodotto"


def _fantasma(conn, p):
    """Un CANDIDATO abbandonato: nato da un ➕ e mai completato (RIFIN 45).

    Nessuna famiglia, nessuna conservazione, nessun arrivo, nessuna
    produzione, nessuna ricetta: zero storia, niente da salvare (tanto
    vale sigla e u.m.: chi lo ricrea porta i valori freschi). Un nome
    così NON deve intrappolare nessuno: chi lo ricrea lo COMPLETA,
    riusando la stessa riga.
    """
    if p["famiglia_id"] is not None or p["conservazione"] is not None:
        return False
    for tabella in ("lotti_ingresso", "lotti_interni", "ricette"):
        if conn.execute(
            f"SELECT 1 FROM {tabella} WHERE prodotto_id = ? LIMIT 1", (p["id"],)
        ).fetchone():
            return False
    return True


def allergeni_prodotto(conn, prodotto_id):
    """Gli allergeni DICHIARATI di un ingrediente (m2m)."""
    return [
        dict(r) for r in conn.execute(
            "SELECT a.id, a.nome, a.descrizione FROM allergeni a "
            "JOIN prodotti_allergeni pa ON pa.allergene_id = a.id "
            "WHERE pa.prodotto_id = ? ORDER BY a.id", (prodotto_id,)
        ).fetchall()
    ]


def allergeni_da_ricetta(conn, prodotto_id, _visti=None):
    """Gli allergeni EREDITATI di un prodotto di laboratorio: unione ricorsiva
    degli ingredienti della sua ricetta (un semilavorato porta i suoi)."""
    if _visti is None:
        _visti = set()
    if prodotto_id in _visti:
        return []          # parascenico: una ricetta non può autocontenersi
    _visti.add(prodotto_id)
    nomi = set()
    for r in conn.execute(
        "SELECT ingrediente_id FROM ricette_righe rr "
        "JOIN ricette r ON r.id = rr.ricetta_id WHERE r.prodotto_id = ?",
        (prodotto_id,),
    ).fetchall():
        ing = conn.execute(
            "SELECT * FROM prodotti WHERE id = ?", (r["ingrediente_id"],)
        ).fetchone()
        if ing is None:
            continue
        if _tipo(conn, ing) == "prodotto":
            nomi.update(allergeni_da_ricetta(conn, ing["id"], _visti))
        else:
            for a in allergeni_prodotto(conn, ing["id"]):
                nomi.add(a["nome"])
    return sorted(nomi)


def _totali(r):
    """Totale e totale+IVA: CALCOLATI (nel DB solo prezzo e IVA)."""
    totale = (r["quantita"] or 0) * (r["prezzo_unitario"] or 0)
    return totale, totale * (1 + (r["iva"] or 0) / 100)


def _arrivi_recenti(conn, where, param):
    righe = []
    for r in conn.execute(
        "SELECT li.*, p.nome AS prodotto, p.unita_misura AS um "
        "FROM lotti_ingresso li JOIN prodotti p ON p.id = li.prodotto_id "
        "WHERE " + where + " ORDER BY li.data_arrivo DESC, li.id DESC LIMIT 20",
        param,
    ).fetchall():
        r = dict(r)
        r["totale"], r["totale_iva"] = _totali(r)
        righe.append(r)
    return righe


# ---- liste delle quattro card ----

def lista_ingredienti(conn, testo=""):
    """Card 🛒: ingredienti acquistati con allergeni dichiarati e n. arrivi."""
    q = (testo or "").strip().lower()
    righe = []
    for p in conn.execute(
        "SELECT p.*, f.nome AS famiglia FROM prodotti p "
        "LEFT JOIN famiglie f ON f.id = p.famiglia_id ORDER BY p.nome"
    ).fetchall():
        p = dict(p)
        if _tipo(conn, p) != "ingrediente":
            continue
        if q and q not in p["nome"].lower() and q not in (p["marca"] or "").lower():
            continue
        p["allergeni"] = allergeni_prodotto(conn, p["id"])
        p["n_arrivi"] = conn.execute(
            "SELECT COUNT(*) AS n FROM lotti_ingresso WHERE prodotto_id = ?",
            (p["id"],),
        ).fetchone()["n"]
        righe.append(p)
    return righe


def lista_prodotti(conn, testo="", famiglia_id=0):
    """Card 🥣: SOLO prodotti con ricetta (gerarchia stretta voluta da Nicolas:
    il prodotto esiste attraverso la sua ricetta, che è il master. Un prodotto
    nato dal ➕ ma rimasto senza ricetta NON si vede qui: lo si completa dalla
    sezione Ricette). Allergeni EREDITATI dalla ricetta: mai scritti a mano."""
    q = (testo or "").strip().lower()
    righe = []
    for p in conn.execute(
        "SELECT p.*, f.nome AS famiglia FROM prodotti p "
        "LEFT JOIN famiglie f ON f.id = p.famiglia_id ORDER BY p.nome"
    ).fetchall():
        p = dict(p)
        if _tipo(conn, p) != "prodotto":
            continue
        if not conn.execute(
            "SELECT 1 FROM ricette WHERE prodotto_id = ?", (p["id"],)
        ).fetchone():
            continue          # senza ricetta non è (ancora) un prodotto
        if famiglia_id and p["famiglia_id"] != famiglia_id:
            continue
        if q and q not in p["nome"].lower():
            continue
        p["allergeni"] = allergeni_da_ricetta(conn, p["id"])
        p["ha_ricetta"] = True
        p["n_produzioni"] = conn.execute(
            "SELECT COUNT(*) AS n FROM lotti_interni WHERE prodotto_id = ?",
            (p["id"],),
        ).fetchone()["n"]
        righe.append(p)
    return righe


def lista_anagrafica(conn, tipo=None):
    """Tutta la tabella prodotti per i POOL dell'interfaccia (RIFIN 46).

    Il filtro è il TIPO vero (_tipo: conservazione o arrivi = ingrediente,
    tutto il resto = prodotto), NON la famiglia grezza. Fino a RIFIN 45
    la lista "ingrediente" era solo un WHERE famiglia IS NULL: un prodotto
    di laboratorio nato dal ➕ e ancora senza ricetta (famiglia NULL finché
    non la salva) finiva TRA GLI INGREDIENTI nei raw e nelle tendine
    (il caso "Torta al cioccolato creata come prodotto"). Ora è dove deve
    stare: tra i PRODOTTI (raggiungibile dal combo "Prodotto" della
    Nuova ricetta, gruppo "Senza famiglia", per completarlo).

    tipo: None = tutto, "ingrediente" o "prodotto".
    """
    if tipo not in (None, "ingrediente", "prodotto"):
        raise ErroreAnagrafica("tipo: ingrediente oppure prodotto")
    out = []
    for r in conn.execute(
        "SELECT p.*, f.nome AS famiglia FROM prodotti p "
        "LEFT JOIN famiglie f ON f.id = p.famiglia_id ORDER BY p.nome"
    ).fetchall():
        p = dict(r)
        if tipo is None or _tipo(conn, p) == tipo:
            out.append(p)
    return out


def lista_candidati(conn):
    """I CANDIDATI: prodotti nati da un ➕ e mai completati (RIFIN 47).

    Zero famiglia, conservazione, arrivi, produzioni e ricette: la riga
    esiste e il nome è suo, ma nessuna card la mostra (gerarchia stretta:
    il prodotto esiste attraverso la sua ricetta). La riga in fondo alla
    card Prodotti li rende VISIBILI e gestibili: completarli (la ricetta
    li fa nascere per davvero) oppure eliminarli (l'eliminazione protetta
    li lascia andare: non hanno nulla da proteggere, e il nome si libera).
    """
    out = []
    for r in conn.execute(
        "SELECT p.*, f.nome AS famiglia FROM prodotti p "
        "LEFT JOIN famiglie f ON f.id = p.famiglia_id ORDER BY p.nome"
    ).fetchall():
        p = dict(r)
        if _tipo(conn, p) == "prodotto" and _fantasma(conn, p):
            out.append(p)
    return out


# ---- dettagli (le schede di modifica) ----

def dettaglio_prodotto(conn, prodotto_id):
    p = conn.execute("SELECT * FROM prodotti WHERE id = ?", (prodotto_id,)).fetchone()
    if not p:
        raise ErroreAnagrafica("Prodotto inesistente")
    p = dict(p)
    p["tipo"] = _tipo(conn, p)
    p["famiglia"] = conn.execute(
        "SELECT nome FROM famiglie WHERE id = ?", (p["famiglia_id"],)
    ).fetchone()["nome"] if p["famiglia_id"] else None
    if p["tipo"] == "ingrediente":
        p["allergeni"] = allergeni_prodotto(conn, p["id"])
        p["n_arrivi"] = conn.execute(
            "SELECT COUNT(*) AS n FROM lotti_ingresso WHERE prodotto_id = ?",
            (p["id"],),
        ).fetchone()["n"]
        p["arrivi"] = _arrivi_recenti(conn, "li.prodotto_id = ?", (p["id"],))
    else:
        p["allergeni"] = allergeni_da_ricetta(conn, p["id"])
        p["ha_ricetta"] = conn.execute(
            "SELECT id FROM ricette WHERE prodotto_id = ?", (p["id"],)
        ).fetchone() is not None
        p["n_produzioni"] = conn.execute(
            "SELECT COUNT(*) AS n FROM lotti_interni WHERE prodotto_id = ?",
            (p["id"],),
        ).fetchone()["n"]
        p["produzioni"] = [
            dict(r) for r in conn.execute(
                "SELECT li.id, li.codice_lotto, li.data_produzione, "
                "li.data_scadenza, li.qta_prodotta, "
                "COALESCE(li.um_prodotta, p2.unita_misura) AS um "
                "FROM lotti_interni li JOIN prodotti p2 ON p2.id = li.prodotto_id "
                "WHERE li.prodotto_id = ? ORDER BY li.data_produzione DESC, "
                "li.id DESC LIMIT 20", (p["id"],)
            ).fetchall()
        ]
    return p


def dettaglio_fornitore(conn, fornitore_id):
    f = conn.execute(
        "SELECT * FROM fornitori WHERE id = ?", (fornitore_id,)
    ).fetchone()
    if not f:
        raise ErroreAnagrafica("Fornitore inesistente")
    f = dict(f)
    f["arrivi"] = _arrivi_recenti(conn, "li.fornitore_id = ?", (fornitore_id,))
    f["n_arrivi"] = conn.execute(
        "SELECT COUNT(*) AS n FROM lotti_ingresso WHERE fornitore_id = ?",
        (fornitore_id,),
    ).fetchone()["n"]
    return f


# ---- creazione e modifica ----

def _valida_allergeni(conn, ids):
    ids = list(dict.fromkeys(int(i) for i in ids))     # unici, nell'ordine dato
    validi = {r["id"] for r in conn.execute("SELECT id FROM allergeni").fetchall()}
    for i in ids:
        if i not in validi:
            raise ErroreAnagrafica("Allergene sconosciuto")
    return ids


def _densita_valida(dati):
    """RIFIN 51: densità (g/ml) facoltativa, ma se c'è deve essere > 0
    (il ponte peso<->volume lo usa um.fattore_liquido)."""
    d = dati.get("densita")
    if d in (None, ""):
        return None
    if isinstance(d, str):
        d = d.strip().replace(",", ".")
    try:
        d = float(d)
    except (TypeError, ValueError):
        d = -1.0
    if d <= 0:
        raise ErroreAnagrafica(
            "Densità: numero maggiore di zero (es. 1,03 per il latte)"
        )
    return d


def crea_ingrediente(conn, dati, da_anagrafica=False):
    """Nasce l'INGREDIENTE: conservazione, denominazione legale (obbligatoria
    se richiesta dall'anagrafica), allergeni. La creazione rapida dalle combo
    di altre sezioni resta più lasca (si completa in Anagrafiche). Se la
    densità non arriva, la si eredita dalla tabella dei suggerimenti (RIFIN 53)."""
    nome = (dati.get("nome") or "").strip()
    if not nome:
        raise ErroreAnagrafica("Il nome dell'ingrediente è obbligatorio")
    conservazione = (dati.get("conservazione") or "").strip()
    if conservazione not in CONSERVAZIONI:
        raise ErroreAnagrafica("Conservazione: Frigo, Freezer o Magazzino")
    um = (dati.get("unita_misura") or "").strip()
    if not um:
        raise ErroreAnagrafica("Unità di misura obbligatoria (es. kg)")
    denominazione = (dati.get("denominazione_legale") or "").strip() or None
    if da_anagrafica and not denominazione:
        raise ErroreAnagrafica(
            "La denominazione legale è obbligatoria: finisce nell'etichetta "
            "dei prodotti finiti (es. farina 00 → Farina di grano tenero tipo 00)"
        )
    densita = _densita_valida(dati)
    if densita is None:
        # RIFIN 53: la densità si EREDITA da sé. Se l'utente non l'ha scritta,
        # la creazione la prende dalla TABELLA (le sue voci custom prima, il
        # catalogo poi): "Latte" e "Latte intero" prendono entrambi la loro
        # densità dalla stessa voce, da QUALSIASI form nascano (➕ rapido di
        # produzioni/ricette/arrivi o modale Anagrafiche). Solo alla CREAZIONE:
        # in salvataggio la scheda è maestra, tolta resta tolta.
        suggerita_ = densita_suggerita(conn, nome)
        densita = suggerita_[1] if suggerita_ else None
    allergeni = _valida_allergeni(conn, dati.get("allergeni") or [])
    gia = conn.execute(
        "SELECT * FROM prodotti WHERE LOWER(nome) = LOWER(?)", (nome,)
    ).fetchone()
    if gia and _fantasma(conn, gia):
        # RIFIN 45: nome di un CANDIDATO abbandonato (senza storia):
        # lo si completa riusando la stessa riga, il nome non si intrappola
        pid = gia["id"]
        conn.execute("DELETE FROM prodotti_allergeni WHERE prodotto_id = ?", (pid,))
        conn.execute(
            "UPDATE prodotti SET nome = ?, conservazione = ?, unita_misura = ?, "
            "sigla = ?, marca = ?, denominazione_legale = ?, densita = ?, "
            "semilavorato = ?, non_tracciato = ?, note = ? WHERE id = ?",
            (nome, conservazione, um,
             (dati.get("sigla") or "").strip().upper() or None,
             (dati.get("marca") or "").strip() or None,
             denominazione, densita, 1 if dati.get("semilavorato") else 0,
             1 if dati.get("non_tracciato") else 0,   # RIFIN 65
             (dati.get("note") or "").strip() or None, pid),
        )
    elif gia:
        # nome già preso da un'anagrafica VERA: il messaggio dice cos'è
        # e dove guardarla (la scheda esiste già, non si crea niente)
        ingrediente = _tipo(conn, gia) == "ingrediente"
        cosa = "ingrediente acquistato" if ingrediente else "prodotto di laboratorio"
        dove = "card Ingredienti" if ingrediente else "card Prodotti"
        raise ErroreAnagrafica(
            f"'{nome}' esiste già: è un {cosa} ({dove} di Anagrafiche)"
        )
    else:
        cur = conn.execute(
            "INSERT INTO prodotti (nome, famiglia_id, conservazione, unita_misura, "
            "sigla, marca, denominazione_legale, densita, semilavorato, "
            "non_tracciato, note) "
            "VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (nome, conservazione, um,
             (dati.get("sigla") or "").strip().upper() or None,
             (dati.get("marca") or "").strip() or None,
             denominazione, densita, 1 if dati.get("semilavorato") else 0,
             1 if dati.get("non_tracciato") else 0,   # RIFIN 65
             (dati.get("note") or "").strip() or None),
        )
        pid = cur.lastrowid
    for a in allergeni:
        conn.execute(
            "INSERT INTO prodotti_allergeni (prodotto_id, allergene_id) "
            "VALUES (?, ?)", (pid, a)
        )
    return dettaglio_prodotto(conn, pid)


def salva_prodotto(conn, dati):
    """Modifica di un'anagrafica prodotto. La FAMIGLIA NON si tocca qui:
    nasce dalla ricetta (master). I prodotti di laboratorio non dichiarano
    allergeni: li ereditano (rifiuto esplicito, così non passa in silenzio)."""
    pid = dati.get("id")
    p = conn.execute("SELECT * FROM prodotti WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise ErroreAnagrafica("Prodotto inesistente")
    tipo = _tipo(conn, p)
    nome = (dati.get("nome") or "").strip()
    if not nome:
        raise ErroreAnagrafica("Il nome è obbligatorio")
    um = (dati.get("unita_misura") or "").strip()
    sigla = (dati.get("sigla") or "").strip().upper() or None
    note = (dati.get("note") or "").strip() or None
    if tipo == "ingrediente":
        if not um:
            raise ErroreAnagrafica("Unità di misura obbligatoria (es. kg)")
        conservazione = (dati.get("conservazione") or "").strip()
        if conservazione not in CONSERVAZIONI:
            raise ErroreAnagrafica("Conservazione: Frigo, Freezer o Magazzino")
        denominazione = (dati.get("denominazione_legale") or "").strip()
        if not denominazione:
            raise ErroreAnagrafica(
                "La denominazione legale è obbligatoria: finisce nell'etichetta "
                "dei prodotti finiti"
            )
        marca = (dati.get("marca") or "").strip() or None
        densita = _densita_valida(dati)
        allergeni = _valida_allergeni(conn, dati.get("allergeni") or [])
        conn.execute(
            "UPDATE prodotti SET nome = ?, conservazione = ?, unita_misura = ?, "
            "sigla = ?, marca = ?, denominazione_legale = ?, densita = ?, "
            "semilavorato = ?, non_tracciato = ?, note = ? WHERE id = ?",
            (nome, conservazione, um, sigla, marca, denominazione, densita,
             1 if dati.get("semilavorato") else 0,
             1 if dati.get("non_tracciato") else 0,   # RIFIN 65
             note, pid),
        )
        conn.execute(
            "DELETE FROM prodotti_allergeni WHERE prodotto_id = ?", (pid,)
        )
        for a in allergeni:
            conn.execute(
                "INSERT INTO prodotti_allergeni (prodotto_id, allergene_id) "
                "VALUES (?, ?)", (pid, a)
            )
    else:
        if dati.get("allergeni"):
            raise ErroreAnagrafica(
                "I prodotti di laboratorio non dichiarano allergeni: "
                "li ereditano dalla ricetta"
            )
        # i dati del laboratorio non si scrivono qui (marca, conservazione,
        # denominazione restano quelli dell'ingrediente/ricetta).
        # L'u.m. del prodotto NON serve più: se non arriva resta quella
        # storica (non si buttano via i dati vecchi, si smette di chiederla).
        um = um or p["unita_misura"]
        conn.execute(
            "UPDATE prodotti SET nome = ?, unita_misura = ?, sigla = ?, note = ? "
            "WHERE id = ?",
            (nome, um, sigla, note, pid),
        )
    return dettaglio_prodotto(conn, pid)


def salva_fornitore(conn, dati):
    fid = dati.get("id")
    f = conn.execute("SELECT * FROM fornitori WHERE id = ?", (fid,)).fetchone()
    if not f:
        raise ErroreAnagrafica("Fornitore inesistente")
    nome = (dati.get("nome") or "").strip()
    if not nome:
        raise ErroreAnagrafica("La ragione sociale è obbligatoria")
    conn.execute(
        "UPDATE fornitori SET nome = ?, piva = ?, telefono = ?, email = ?, "
        "note = ? WHERE id = ?",
        (nome,
         (dati.get("piva") or "").strip() or None,
         (dati.get("telefono") or "").strip() or None,
         (dati.get("email") or "").strip() or None,
         (dati.get("note") or "").strip() or None,
         fid),
    )
    return dettaglio_fornitore(conn, fid)


def rinomina_famiglia(conn, famiglia_id, nome):
    """Rinomina inline: si PROPAGA ovunque perché tutto JOINa per id."""
    nome = (nome or "").strip()
    if not nome:
        raise ErroreAnagrafica("Il nome della famiglia è obbligatorio")
    f = conn.execute(
        "SELECT * FROM famiglie WHERE id = ?", (famiglia_id,)
    ).fetchone()
    if not f:
        raise ErroreAnagrafica("Famiglia inesistente")
    dup = conn.execute(
        "SELECT id FROM famiglie WHERE LOWER(nome) = LOWER(?) AND id != ?",
        (nome, famiglia_id),
    ).fetchone()
    if dup:
        raise ErroreAnagrafica("Esiste già una famiglia con questo nome")
    conn.execute("UPDATE famiglie SET nome = ? WHERE id = ?", (nome, famiglia_id))
    return {"id": famiglia_id, "nome": nome}


# ---- eliminazioni PROTETTE ----

def elimina_prodotto(conn, prodotto_id):
    """Un'anagrafica usata non si elimina: la tracciabilità non si riscrive."""
    p = conn.execute(
        "SELECT * FROM prodotti WHERE id = ?", (prodotto_id,)
    ).fetchone()
    if not p:
        raise ErroreAnagrafica("Prodotto inesistente")
    n_arrivi = conn.execute(
        "SELECT COUNT(*) AS n FROM lotti_ingresso WHERE prodotto_id = ?",
        (prodotto_id,),
    ).fetchone()["n"]
    if n_arrivi:
        raise ErroreAnagrafica(
            f"Eliminazione protetta: {n_arrivi} arrivi registrati con questo "
            "prodotto. La tracciabilità non si riscrive."
        )
    n_prod = conn.execute(
        "SELECT COUNT(*) AS n FROM lotti_interni WHERE prodotto_id = ?",
        (prodotto_id,),
    ).fetchone()["n"]
    if n_prod:
        raise ErroreAnagrafica(
            f"Eliminazione protetta: {n_prod} produzioni registrate con questo "
            "prodotto. La tracciabilità non si riscrive."
        )
    if conn.execute(
        "SELECT 1 FROM ricette WHERE prodotto_id = ?", (prodotto_id,)
    ).fetchone():
        raise ErroreAnagrafica(
            "Eliminazione protetta: il prodotto ha una ricetta (è il master). "
            "Elimina prima la ricetta, se non ha produzioni."
        )
    conn.execute(
        "DELETE FROM prodotti_allergeni WHERE prodotto_id = ?", (prodotto_id,)
    )
    conn.execute("DELETE FROM prodotti WHERE id = ?", (prodotto_id,))


def elimina_fornitore(conn, fornitore_id):
    n_arrivi = conn.execute(
        "SELECT COUNT(*) AS n FROM lotti_ingresso WHERE fornitore_id = ?",
        (fornitore_id,),
    ).fetchone()["n"]
    if n_arrivi:
        raise ErroreAnagrafica(
            f"Eliminazione protetta: {n_arrivi} arrivi registrati con questo "
            "fornitore. La tracciabilità non si riscrive."
        )
    f = conn.execute(
        "SELECT * FROM fornitori WHERE id = ?", (fornitore_id,)
    ).fetchone()
    if not f:
        raise ErroreAnagrafica("Fornitore inesistente")
    conn.execute("DELETE FROM fornitori WHERE id = ?", (fornitore_id,))


# ---- Unità di misura (RIFIN 34) ----
# La tabella alimenta gli elenchi di u.m. dell'app (produzione, e chi verrà
# dopo). Le 4 DI SISTEMA (g, kg, ml, lt) non si toccano: le conversioni di
# um.py le usano come chiavi. Le altre nascono dall'utente o dal seed
# automatico di db.inizializza (le u.m. già usate dai prodotti).

def lista_unita(conn):
    """Le u.m. dell'anagrafica, con quante ne usano i prodotti e il flag
    'sistema' (g/kg/ml/lt: protette, alimentano le conversioni)."""
    righe = [dict(r) for r in conn.execute(
        "SELECT u.id, u.nome, "
        "(SELECT COUNT(*) FROM prodotti p WHERE p.unita_misura = u.nome) "
        "AS n_prodotti FROM unita_misura u ORDER BY u.nome"
    ).fetchall()]
    for r in righe:
        r["sistema"] = r["nome"] in UM_DI_SISTEMA
    return righe


def crea_unita(conn, nome):
    nome = (nome or "").strip()
    if not nome:
        raise ErroreAnagrafica("Il nome dell'unità di misura è obbligatorio")
    if nome in UM_DI_SISTEMA:
        raise ErroreAnagrafica(f'"{nome}" esiste già: è un\'unità di sistema')
    dup = conn.execute(
        "SELECT id FROM unita_misura WHERE LOWER(nome) = LOWER(?)", (nome,)
    ).fetchone()
    if dup:
        raise ErroreAnagrafica("Esiste già un'unità di misura con questo nome")
    cur = conn.execute("INSERT INTO unita_misura (nome) VALUES (?)", (nome,))
    return {"id": cur.lastrowid, "nome": nome}


def rinomina_unita(conn, unita_id, nome):
    """Rinomina una u.m. LIBERA e la propaga ai prodotti che la usano.

    Le 4 di sistema si rifiutano (romperebbero le conversioni). I lotti
    prodotti NON si toccano: um_prodotta è lo snapshot storico del
    verbale, il lotto dice com'era quel giorno.
    """
    u = conn.execute(
        "SELECT * FROM unita_misura WHERE id = ?", (unita_id,)
    ).fetchone()
    if not u:
        raise ErroreAnagrafica("Unità di misura inesistente")
    nome = (nome or "").strip()
    if not nome:
        raise ErroreAnagrafica("Il nome dell'unità di misura è obbligatorio")
    if u["nome"] in UM_DI_SISTEMA:
        raise ErroreAnagrafica(
            f'"{u["nome"]}" è un\'unità di sistema: alimenta le conversioni, '
            "non si rinomina"
        )
    dup = conn.execute(
        "SELECT id FROM unita_misura WHERE LOWER(nome) = LOWER(?) AND id != ?",
        (nome, unita_id),
    ).fetchone()
    if dup:
        raise ErroreAnagrafica("Esiste già un'unità di misura con questo nome")
    vecchio = u["nome"]
    conn.execute("UPDATE unita_misura SET nome = ? WHERE id = ?",
                 (nome, unita_id))
    n = conn.execute(
        "UPDATE prodotti SET unita_misura = ? WHERE unita_misura = ?",
        (nome, vecchio),
    ).rowcount
    return {"id": unita_id, "nome": nome, "n_prodotti_aggiornati": n}


def elimina_unita(conn, unita_id):
    """Eliminazione PROTETTA: le 4 di sistema mai, le altre solo se nessun
    prodotto le usa (i lotti prodotti restano con lo snapshot storico)."""
    u = conn.execute(
        "SELECT * FROM unita_misura WHERE id = ?", (unita_id,)
    ).fetchone()
    if not u:
        raise ErroreAnagrafica("Unità di misura inesistente")
    if u["nome"] in UM_DI_SISTEMA:
        raise ErroreAnagrafica(
            f'"{u["nome"]}" è un\'unità di sistema: non si elimina'
        )
    usata = conn.execute(
        "SELECT COUNT(*) AS n FROM prodotti WHERE unita_misura = ?",
        (u["nome"],),
    ).fetchone()["n"]
    if usata:
        raise ErroreAnagrafica(
            f"In uso da {usata} prodotti: eliminazione bloccata"
        )
    conn.execute("DELETE FROM unita_misura WHERE id = ?", (unita_id,))


# ---- Densità tipiche personalizzate (RIFIN 52) ----

def lista_densita_custom(conn):
    """Le voci AGGIUNTE dall'utente: vincono sulle predefinite (um.py)."""
    return [dict(r) for r in conn.execute(
        "SELECT parola, densita FROM densita_custom ORDER BY parola")]


def aggiungi_densita_custom(conn, dati):
    """Aggiunge o CORREGGE una voce del catalogo densità. La parola si
    normalizza come la cerca il matcher (minuscolo, senza accenti):
    'Caffè' e 'CAFFE' sono la stessa voce. Ammesse più parole (come il
    predefinito "latte condensato")."""
    parola = um._normalizza(dati.get("parola") or "")
    if not parola:
        raise ErroreAnagrafica(
            "La parola è obbligatoria: una o più parole del nome "
            "dell'ingrediente (es. latte, pasta di nocciole)"
        )
    if len(parola) > 60:
        raise ErroreAnagrafica("La parola è troppo lunga (max 60 caratteri)")
    densita = _densita_valida(dati)
    gia = conn.execute(
        "SELECT parola FROM densita_custom WHERE parola = ?", (parola,)
    ).fetchone()
    if gia:
        conn.execute("UPDATE densita_custom SET densita = ? WHERE parola = ?",
                     (densita, parola))
    else:
        conn.execute("INSERT INTO densita_custom (parola, densita) "
                     "VALUES (?, ?)", (parola, densita))
    return {"parola": parola, "densita": densita}


def elimina_densita_custom(conn, parola):
    """Toglie una voce PERSONALE: se esisteva anche nel catalogo
    predefinito, quello torna a farsi vivo da solo."""
    conn.execute("DELETE FROM densita_custom WHERE parola = ?",
                 (um._normalizza(parola),))
    return True
