"""Connessione al database SQLite.

Regola architetturale: la UI non tocca MAI il DB direttamente, passa sempre
dalla logica. Ogni richiesta apre la propria connessione (v0.1 monoutente:
nessun pool necessario), il file vive in data/ (fuori da git).
"""
import sqlite3
from pathlib import Path

from .logic import um

BASE = Path(__file__).resolve().parent.parent
DB_PATH = BASE / "data" / "registro-lotti.db"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"


def connessione(db_path=None):
    """Apre una connessione con foreign keys attive e righe dizionario."""
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def garantisci_colonna(conn, tabella, colonna, definizione):
    """Migrazione idempotente dei DB esistenti: aggiunge la colonna se manca.

    Il CREATE TABLE IF NOT EXISTS non tocca le tabelle già presenti, quindi
    le colonne nate dopo la prima versione si aggiungono qui, a ogni start.
    """
    colonne = [r["name"] for r in conn.execute(f"PRAGMA table_info({tabella})")]
    if colonna not in colonne:
        conn.execute(f"ALTER TABLE {tabella} ADD COLUMN {colonna} {definizione}")


def inizializza(db_path=None):
    """Crea il DB e lo schema se non esistono. Idempotente.

    Migra anche i DB creati prima di ogni nuova colonna: l'app si aggiorna
    da sola al riavvio, senza perdere i dati registrati.
    """
    percorso = Path(db_path or DB_PATH)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    conn = connessione(percorso)
    with open(SCHEMA, encoding="utf-8") as f:
        conn.executescript(f.read())
    _migra_consumi(conn)
    garantisci_colonna(conn, "lotti_interni", "ricetta_modificata",
                       "INTEGER NOT NULL DEFAULT 0")
    garantisci_colonna(conn, "lotti_interni", "um_prodotta", "TEXT")
    garantisci_colonna(conn, "lotti_ingresso", "data_esaurimento", "TEXT")
    garantisci_colonna(conn, "lotti_ingresso", "residua_pre_azzeramento", "REAL")
    garantisci_colonna(conn, "lotti_ingresso", "nota", "TEXT")
    garantisci_colonna(conn, "prodotti", "densita", "REAL")
    garantisci_colonna(conn, "prodotti", "semilaborato",
                       "INTEGER NOT NULL DEFAULT 0")   # RIFIN 58: ingrediente semilavorato
    garantisci_colonna(conn, "prodotti", "non_tracciato",
                       "INTEGER NOT NULL DEFAULT 0")   # RIFIN 65: si consuma senza lotto
    garantisci_colonna(conn, "ricette_righe", "um_scritta", "TEXT")
    garantisci_colonna(conn, "ricette_righe", "facoltativa",
                       "INTEGER NOT NULL DEFAULT 0")   # RIFIN 56: righe semilavorato facoltative
    _migra_prezzi_storici_rifin83(conn)
    _migra_ricette_doppio_giro_rifin96d(conn)
    popola_unita_misura(conn)
    conn.commit()
    return conn


def _migra_consumi(conn):
    """RIFIN 65: la tabella consumi di un DB già in uso nasceva con il
    CHECK (origine IN ('ingresso','interno')) e lotto_origine_id NOT NULL:
    SQLite non può allargare un CHECK, quindi la tabella si RICREA e le
    righe esistenti si copiano una per una (l'origine 'non_tracciato' e
    la colonna prodotto_id servono ai consumi senza lotto: sale, acqua).
    Idempotente: se prodotto_id c'è già, non fa nulla.
    """
    colonne = [r["name"] for r in conn.execute("PRAGMA table_info(consumi)")]
    if not colonne or "prodotto_id" in colonne:
        return
    conn.executescript("""
        CREATE TABLE consumi_rif65 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lotto_interno_id INTEGER NOT NULL REFERENCES lotti_interni(id),
            origine TEXT NOT NULL CHECK (origine IN ('ingresso', 'interno', 'non_tracciato')),
            lotto_origine_id INTEGER,
            prodotto_id INTEGER REFERENCES prodotti(id),
            quantita_usata REAL,
            UNIQUE (lotto_interno_id, origine, lotto_origine_id)
        );
        INSERT INTO consumi_rif65 (id, lotto_interno_id, origine,
                                   lotto_origine_id, quantita_usata)
            SELECT id, lotto_interno_id, origine, lotto_origine_id,
                   quantita_usata FROM consumi;
        DROP TABLE consumi;
        ALTER TABLE consumi_rif65 RENAME TO consumi;
    """)


def _migra_prezzi_storici_rifin83(conn):
    """RIFIN 83: rettifica UNA TANTUM i prezzi degli arrivi storici.

    Fino alla RIFIN 82 il form degli arrivi aveva un solo campo
    ("Prezzo unitario") dove in pratica si scriveva il TOTALE esente IVA
    della fattura: l'app lo trattava come prezzo al kg e lo MOLTIPLICAVA
    per la quantità. Dalla RIFIN 82 il totale è un campo a parte e il
    prezzo unitario si ricava DIVIDENDO: qui i prezzi GIÀ salvati (tutti
    totali, confermato da Nicolas) si convertono allo stesso modo:
    prezzo_unitario = prezzo_unitario / quantità.

    Il flag nella tabella impostazioni garantisce che la divisione non
    si ripeta mai più (i dati scritti dopo l'aggiornamento hanno già il
    prezzo al kg vero e non si toccano).
    """
    gia_fatto = conn.execute(
        "SELECT valore FROM impostazioni "
        "WHERE chiave = 'rifin83_prezzi_storici'"
    ).fetchone()
    if gia_fatto:
        return
    conn.execute(
        "UPDATE lotti_ingresso "
        "SET prezzo_unitario = prezzo_unitario / quantita "
        "WHERE prezzo_unitario IS NOT NULL AND quantita > 0"
    )
    conn.execute(
        "INSERT INTO impostazioni (chiave, valore) "
        "VALUES ('rifin83_prezzi_storici', 'fatto')"
    )


def _migra_ricette_doppio_giro_rifin96d(conn):
    """RIFIN 96d: rettifica UNA TANTUM le righe di ricetta scritte in
    un'u.m. diversa dalla canonica MA dello STESSO gruppo (g su kg,
    ml su lt).

    Fino alla RIFIN 96d il form spediva al server la quantità GIÀ
    canonica insieme alla u.m. scritta, e il server la riconverteva
    daccapo (500 g di farina su un ingrediente in kg si salvavano
    0,0005 kg: mezzo grammo). Le righe col ponte della densità (kg su
    lt e simmetrici) si salvavano GIUSTE per coincidenza aritmetica
    (i due fattori si annullano) e NON si toccano: qui si riconduce
    solo lo stesso gruppo, dove l'errore era esattamente il fattore.

    Il flag nella tabella impostazioni (come la RIFIN 83) garantisce
    che non si ripeta mai più: le righe scritte dopo l'aggiornamento
    viaggiano già convertite una volta sola.
    """
    gia_fatto = conn.execute(
        "SELECT valore FROM impostazioni "
        "WHERE chiave = 'rifin96d_doppio_giro_ricette'"
    ).fetchone()
    if gia_fatto:
        return
    righe = conn.execute(
        "SELECT rr.id, rr.um_scritta, p.unita_misura AS um "
        "FROM ricette_righe rr "
        "JOIN prodotti p ON p.id = rr.ingrediente_id "
        "WHERE rr.um_scritta IS NOT NULL"
    ).fetchall()
    for r in righe:
        # salvata = scritta * f * f (f = fattore scritta->canonica):
        # la vera è scritta * f, cioè salvata * l'inverso di f
        f_inv = um.fattore(r["um"], r["um_scritta"])
        if f_inv is None or f_inv == 1.0:
            continue   # ponte densità (già giuste) o u.m. non convertibile
        conn.execute(
            "UPDATE ricette_righe SET quantita = quantita * ? WHERE id = ?",
            (f_inv, r["id"]),
        )
    conn.execute(
        "INSERT INTO impostazioni (chiave, valore) "
        "VALUES ('rifin96d_doppio_giro_ricette', 'fatto')"
    )


def popola_unita_misura(conn):
    """Anagrafica delle u.m. (RIFIN 34): seed AUTOPOPOLANTE, a ogni avvio.

    Le 4 di sistema + le u.m. già usate dai prodotti. Idempotente:
    INSERT OR IGNORE non tocca mai le u.m. aggiunte o rinominate
    dall'utente (e i DB nati prima ci arrivano da soli).
    """
    for um in ("g", "kg", "ml", "lt"):
        conn.execute("INSERT OR IGNORE INTO unita_misura (nome) VALUES (?)", (um,))
    for r in conn.execute(
        "SELECT DISTINCT unita_misura FROM prodotti "
        "WHERE unita_misura IS NOT NULL AND TRIM(unita_misura) != ''"
    ).fetchall():
        conn.execute("INSERT OR IGNORE INTO unita_misura (nome) VALUES (?)",
                     (r["unita_misura"].strip(),))
