"""Food cost (RIFIN 66): lo storico prezzi NON si inserisce a mano.

Nasce dagli arrivi (le fatture): data, quantità e prezzo unitario.

In RICETTA l'ingrediente vale la MEDIA PONDERATA dei prezzi d'acquisto
sulle quantità comprate (una fattura da 100 kg pesa più di una da 1 kg);
i semilavorati di laboratorio valgono il costo della LORO ricetta
(ricorsione con cache). Chi non ha nemmeno un prezzo conta 0 e finisce
nella lista dei 'mancanti', così la vista dice cosa manca all'appello.

In PRODUZIONE il costo è REALE e nasce dal verbale (costo_lotto_interno):
ogni lotto in ingresso porta il prezzo della SUA fattera, un semilavorato
interno consumato vale il costo del SUO verbale diviso per la quantità
prodotta, i consumi non tracciati (sale, acqua) valgono 0.
"""


def media_costo_ingrediente(conn, prodotto_id):
    """Media PONDERATA del prezzo unitario sulle quantità delle fatture.

    Le fatture senza prezzo (o senza quantità) non contano. None se non
    c'è nemmeno un prezzo d'acquisto.
    """
    riga = conn.execute(
        "SELECT SUM(prezzo_unitario * quantita) AS num, SUM(quantita) AS den "
        "FROM lotti_ingresso "
        "WHERE prodotto_id = ? AND prezzo_unitario IS NOT NULL "
        "AND quantita IS NOT NULL AND quantita > 0",
        (prodotto_id,),
    ).fetchone()
    if not riga or not riga["den"]:
        return None
    return riga["num"] / riga["den"]


def resa_numerica(resa):
    """Il NUMERO dentro la resa testuale ('60 pz' -> 60)."""
    if not resa:
        return None
    try:
        return float(resa.split()[0].replace(",", "."))
    except (ValueError, IndexError):
        return None


def costo_ricetta(conn, ricetta_id, cache=None, mancanti=None):
    """Costo della dose base della ricetta, ricorsivo sui semilavorati.

    Ritorna il totale €. Gli ingredienti SENZA prezzo d'acquisto valgono
    0 e, se viene passato l'insieme 'mancanti', lì finiscono i loro nomi.
    """
    cache = {} if cache is None else cache
    if ricetta_id in cache:
        return cache[ricetta_id]
    tot = 0.0
    righe = conn.execute(
        "SELECT rr.ingrediente_id, rr.quantita, p.nome, p.non_tracciato "
        "FROM ricette_righe rr JOIN prodotti p ON p.id = rr.ingrediente_id "
        "WHERE rr.ricetta_id = ?",
        (ricetta_id,),
    ).fetchall()
    for r in righe:
        sub = conn.execute(
            "SELECT id, resa FROM ricette WHERE prodotto_id = ?",
            (r["ingrediente_id"],),
        ).fetchone()
        if sub:
            # Semilavorato di laboratorio: costo unitario = costo della
            # SUA dose diviso la resa numerica ('2 kg' -> 2)
            numero = resa_numerica(sub["resa"])
            if numero:
                tot += (costo_ricetta(conn, sub["id"], cache, mancanti)
                        / numero) * r["quantita"]
        else:
            prezzo = media_costo_ingrediente(conn, r["ingrediente_id"])
            if prezzo is None:
                # il NON TRACCIATO (sale, acqua) non ha prezzi PER
                # PROGETTO: vale 0 e NON è un "mancante"
                if mancanti is not None and not r["non_tracciato"]:
                    mancanti.add(r["nome"])
                continue
            tot += prezzo * r["quantita"]
    cache[ricetta_id] = tot
    return tot


def costo_lotto_interno(conn, lotto_interno_id, cache=None):
    """Costo REALE di un lotto interno: la somma dei consumi del verbale.

    Ogni lotto in ingresso vale il prezzo della SUA fattura; un lotto
    interno consumato vale il suo costo diviso per la quantità prodotta;
    i consumi non tracciati (sale, acqua) valgono 0.
    """
    cache = {} if cache is None else cache
    if lotto_interno_id in cache:
        return cache[lotto_interno_id]
    # guardia anti-cicli: un consumo circolare vale 0 invece di girare
    cache[lotto_interno_id] = 0.0
    tot = 0.0
    for c in conn.execute(
        "SELECT origine, lotto_origine_id, quantita_usata FROM consumi "
        "WHERE lotto_interno_id = ?",
        (lotto_interno_id,),
    ).fetchall():
        qta = c["quantita_usata"] or 0.0
        if c["origine"] == "ingresso":
            lotto = conn.execute(
                "SELECT prezzo_unitario FROM lotti_ingresso WHERE id = ?",
                (c["lotto_origine_id"],),
            ).fetchone()
            tot += ((lotto["prezzo_unitario"] or 0.0) if lotto else 0.0) * qta
        elif c["origine"] == "interno":
            figlio = conn.execute(
                "SELECT qta_prodotta FROM lotti_interni WHERE id = ?",
                (c["lotto_origine_id"],),
            ).fetchone()
            if figlio and figlio["qta_prodotta"]:
                tot += (costo_lotto_interno(conn, c["lotto_origine_id"], cache)
                        / figlio["qta_prodotta"]) * qta
        # origine 'non_tracciato': sale, acqua, lievito padre -> 0
    cache[lotto_interno_id] = tot
    return tot
