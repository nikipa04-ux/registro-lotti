-- ============================================================
--  Registro Lotti - schema del database v0.1
--  Derivato dal prototipo e da docs/schema-db.md.
--  SQLite: un solo file, backup = copia della cartella dati.
-- ============================================================

-- Anagrafica fornitori
CREATE TABLE IF NOT EXISTS fornitori (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    piva TEXT,
    telefono TEXT,
    email TEXT,
    note TEXT
);

-- Famiglie dei prodotti di laboratorio (es. 'Creme', 'Dolci finiti')
CREATE TABLE IF NOT EXISTS famiglie (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE
);

-- Unità di misura dell'anagrafica (nate col RIFIN 34). g/kg/ml/lt sono
-- DI SISTEMA: alimentano le conversioni di logic/um.py e l'API le protegge
-- da rinomina ed eliminazione. Le u.m. libere (pz, teglie, porzioni...)
-- si aggiungono e si rinominano qui; i prodotti che le usano seguono la
-- rinomina, i LOTTI PRODOTTI no (um_prodotta è lo snapshot storico del
-- verbale: non si ritocca mai). A ogni avvio db.inizializza() ripopola
-- la tabella con le u.m. di sistema + quelle già usate dai prodotti.
CREATE TABLE IF NOT EXISTS unita_misura (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE
);

-- I 14 allergeni obbligatori (Reg. UE 1169/2011)
CREATE TABLE IF NOT EXISTS allergeni (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE,
    descrizione TEXT
);

-- Anagrafica prodotti: copre ingredienti acquistati E prodotti di laboratorio.
-- Una sola tabella, due identità:
--   ingrediente acquistato  -> famiglia_id NULL (marca, conservazione, denominazione_legale)
--   prodotto di laboratorio -> famiglia_id NOT NULL (eredita allergeni e lista
--                              ingredienti dalla ricetta: niente campi scritti a mano)
CREATE TABLE IF NOT EXISTS prodotti (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    famiglia_id INTEGER REFERENCES famiglie(id),
    conservazione TEXT,              -- 'Frigo' | 'Freezer' | 'Magazzino' (solo ingredienti)
    unita_misura TEXT,              -- 'kg', 'lt', 'pz', 'uova'...
    sigla TEXT,                     -- per il codice lotto interno (es. CRP)
    marca TEXT,                     -- marca abituale (default per gli arrivi)
    denominazione_legale TEXT,      -- dicitura dell'etichetta d'acquisto, per l'etichetta
                                    -- dei prodotti finiti; obbligatoria per gli ingredienti
    densita REAL,                   -- g/ml, per gli ingredienti LIQUIDI (u.m. lt/ml):
                                    -- il ponte peso<->volume (RIFIN 51). Opzionale e
                                    -- SEMPRE dell'utente: l'app al massimo SUGGERISCE
                                    -- un valore tipico in base al nome alla creazione
    semilavorato INTEGER NOT NULL DEFAULT 0,  -- RIFIN 58: ingrediente acquistato che
                                    -- è un semilavorato (crema al pistacchio, creme
                                    -- di farcitura): SOLO dichiarativo, badge in
                                    -- Anagrafiche; in ricetta entra come TUTTI gli
                                    -- altri ingredienti (nessuna auto-casella)
    non_tracciato INTEGER NOT NULL DEFAULT 0,  -- RIFIN 65: si consuma SENZA lotto
                                    -- (sale, acqua, lievito padre): nel verbale non
                                    -- passa dalla FEFO, fuori da Magazzino/Scadenze;
                                    -- in etichetta HACCP va con la quantità usata
    note TEXT
);

-- Dichiarazione allergeni per INGREDIENTE (many-to-many).
-- I prodotti di laboratorio NON dichiarano: ereditano dalla ricetta.
CREATE TABLE IF NOT EXISTS prodotti_allergeni (
    prodotto_id INTEGER NOT NULL REFERENCES prodotti(id),
    allergene_id INTEGER NOT NULL REFERENCES allergeni(id),
    PRIMARY KEY (prodotto_id, allergene_id)
);

-- Lotti in ingresso (eventi di arrivo)
CREATE TABLE IF NOT EXISTS lotti_ingresso (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prodotto_id INTEGER NOT NULL REFERENCES prodotti(id),
    fornitore_id INTEGER NOT NULL REFERENCES fornitori(id),
    marca TEXT,                     -- marca del LOTTO consegnato (default da prodotti.marca)
    codice_lotto TEXT NOT NULL,     -- lotto esterno del fornitore
    data_arrivo TEXT NOT NULL,      -- ISO 8601: 'YYYY-MM-DD'
    data_scadenza TEXT NOT NULL,
    quantita REAL,
    quantita_residua REAL,          -- giacenza del lotto, scaricata dai consumi
    data_esaurimento TEXT,           -- RIFIN 38: azzerato a mano (es. consumi esterni
                                     -- come il bar): il lotto resta per la tracciabilità
    residua_pre_azzeramento REAL,    -- RIFIN 39: foto della residua al momento
                                     -- dell'azzeramento: serve al ripristino
    prezzo_unitario REAL,           -- costo d'acquisto per u.m. (lo storico prezzi nasce qui)
    iva REAL,                       -- aliquota %: i totali sono CALCOLATI, non memorizzati
    nota TEXT,                      -- RIFIN 55: nota descrittiva di QUESTA consegna
                                     -- (confezione, granulometria, provenienza...):
                                     -- il prodotto ha le sue note in anagrafica,
                                     -- questa racconta il lotto davanti agli occhi
    UNIQUE (prodotto_id, codice_lotto, fornitore_id)
);

-- Lotti interni (eventi di produzione)
CREATE TABLE IF NOT EXISTS lotti_interni (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prodotto_id INTEGER NOT NULL REFERENCES prodotti(id),
    famiglia_id INTEGER REFERENCES famiglie(id),  -- SNAPSHOT della famiglia di questa
                                                   -- produzione (può differire dalla ricetta)
    qta_prodotta REAL,              -- fondamentale per l'etichetta calcolata: attribuzione
                                     -- esatta degli ingredienti dei lotti interni consumati
    um_prodotta TEXT,               -- SNAPSHOT: u.m. con cui l'operatore ha MISURATO la
                                     -- quantità prodotta (es. 'teglie' per un prodotto in pz:
                                     -- tipi diversi non si convertono, il lotto dice la
                                     -- verità). NULL = u.m. canonica del prodotto
    codice_lotto TEXT NOT NULL UNIQUE,  -- auto-generato: SIGLA-AAAAMMGG-NN
    data_produzione TEXT NOT NULL,
    data_scadenza TEXT NOT NULL,
    -- SNAPSHOT al verbale: 1 se gli ingredienti USATI differiscono
    -- dalla ricetta master (aggiunti o esclusi; le quantità corrette
    -- non contano)
    ricetta_modificata INTEGER NOT NULL DEFAULT 0
);

-- Consumo: quale lotto è stato usato in quale produzione.
-- 'origine' distingue un lotto in ingresso da un lotto interno (ricorsività:
-- la crema pasticcera consuma lotti in ingresso, il bignè consuma la crema).
-- I consumi sono IL VERBALE: giacenze, food cost, allergeni ed etichetta
-- si calcolano da qui, non si scrivono a mano.
CREATE TABLE IF NOT EXISTS consumi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lotto_interno_id INTEGER NOT NULL REFERENCES lotti_interni(id),
    origine TEXT NOT NULL CHECK (origine IN ('ingresso', 'interno', 'non_tracciato')),
    lotto_origine_id INTEGER,       -- il lotto consumato; NULL se non_tracciato
    prodotto_id INTEGER REFERENCES prodotti(id),  -- RIFIN 65: chi è stato
                                    -- consumato SENZA lotto (solo origine
                                    -- 'non_tracciato': sale, acqua, lievito padre)
    quantita_usata REAL,
    UNIQUE (lotto_interno_id, origine, lotto_origine_id)
);

-- Ricetta master: una per prodotto di laboratorio
CREATE TABLE IF NOT EXISTS ricette (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prodotto_id INTEGER NOT NULL UNIQUE REFERENCES prodotti(id),
    famiglia_id INTEGER REFERENCES famiglie(id),  -- la famiglia nasce QUI (master)
    resa TEXT,                      -- es. '5 kg', '60 pz' (testo: lo capisce la logica)
    procedimento TEXT,              -- i passi della ricetta
    note TEXT
);

-- Righe di ricetta: ingredienti con quantità per dose completa.
-- ingrediente_id può puntare a un ingrediente acquistato O a un semilavorato
-- (ricorsività: la crema è "ingrediente" dei bignè).
CREATE TABLE IF NOT EXISTS ricette_righe (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ricetta_id INTEGER NOT NULL REFERENCES ricette(id) ON DELETE CASCADE,
    ingrediente_id INTEGER NOT NULL REFERENCES prodotti(id),
    quantita REAL NOT NULL,         -- SEMPRE in u.m. CANONICA dell'ingrediente
    um_scritta TEXT,                -- come l'utente HA SCRITTO la dose ('g': 500 g di
                                    -- latte restano 0,485 lt canonici ma il libro ricette
                                    -- e le tendine mostrano i grammi). NULL = canonica
    facoltativa INTEGER NOT NULL DEFAULT 0,  -- RIFIN 56: riga SEMILAVORATO FACOLTATIVO (crema al
                                    -- pistacchio nelle brioches): si usa SOLO nelle
                                    -- produzioni che la prevedono; escluderla dal
                                    -- verbale NON marca «ricetta modificata»
    UNIQUE (ricetta_id, ingrediente_id)
);

-- Allegati (DDT, certificati, foto): opzionali, il DB salva solo il percorso.
-- Per i documenti solo cartacei: riferimento_cartaceo (collocazione fisica).
CREATE TABLE IF NOT EXISTS allegati (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome_file TEXT NOT NULL,
    percorso_relativo TEXT NOT NULL,   -- dentro la cartella dati dell'app
    origine TEXT NOT NULL CHECK (origine IN ('ingresso', 'interno')),
    lotto_id INTEGER NOT NULL,
    caricato_il TEXT NOT NULL,
    riferimento_cartaceo TEXT
);

-- ============================================================
--  Indici per le query di tracciabilità
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_lotti_ingresso_scadenza ON lotti_ingresso(data_scadenza);
CREATE INDEX IF NOT EXISTS idx_lotti_interni_scadenza ON lotti_interni(data_scadenza);
CREATE INDEX IF NOT EXISTS idx_consumi_interno ON consumi(lotto_interno_id);
CREATE INDEX IF NOT EXISTS idx_consumi_origine ON consumi(origine, lotto_origine_id);

-- ============================================================
--  Impostazioni: i dati dell'ATTIVITÀ che produce (chi firma le etichette)
-- ============================================================
-- Chiavi note: 'produttore_ragione_sociale', 'produttore_indirizzo'. Il
-- produttore è UNO (la pasticceria), ma la tabella generica resta aperta
-- per ciò che verrà (copie di default, formato etichetta...).
CREATE TABLE IF NOT EXISTS impostazioni (
    chiave TEXT PRIMARY KEY,
    valore TEXT
);

-- ============================================================
--  Densità tipiche PERSONALIZZATE (RIFIN 52)
-- ============================================================
-- Il catalogo che suggerisce la densità quando nasce un ingrediente
-- vive nel codice (app/logic/um.py, DENSITA_TIPICHE: acqua, latte,
-- olio...). Qui vivono le voci AGGIUNTE o CORRETTE dall'utente: alla
-- creazione di un ingrediente queste VINCONO sulle predefinite (stesso
-- matcher: parola intera, la più lunga vince, senza accenti).
-- Il suggerimento resta un suggerimento: la densità vera è sempre
-- quella scritta nella scheda dell'ingrediente (legata all'id).
CREATE TABLE IF NOT EXISTS densita_custom (
    parola TEXT PRIMARY KEY,  -- normalizzata: minuscolo, senza accenti, spazi singoli
    densita REAL NOT NULL     -- g/ml, sempre > 0
);
