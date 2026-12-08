# Registro Lotti

Gestionale per piccole aziende della ristorazione: registro dei lotti in arrivo, scadenze, tracciabilità avanti e indietro (Reg. CE 852/2004), ricette e produzioni, magazzino, allergeni (Reg. UE 1169/2011) ed etichette ingredienti calcolate dal verbale di produzione.

App web locale: backend Python (FastAPI) + SQLite, interfaccia nel browser. Nessun cloud, nessun server: i dati restano nel negozio.

## Struttura del progetto

```
registro-lotti/
├── avvia.bat              # doppio clic: crea l'ambiente, installa, avvia
├── requirements.txt       # librerie Python del progetto
├── app/
│   ├── main.py            # server FastAPI: serve l'UI e le API
│   ├── db.py              # connessione SQLite + inizializzazione schema
│   ├── schema.sql         # schema del database v0.1
│   ├── seed.py            # dati di prova (scenario del pasticciere)
│   ├── api/               # ENDPOINT (ricevono richieste, chiamano la logica)
│   │   ├── anagrafiche.py #   fornitori, prodotti, famiglie, allergeni
│   │   ├── arrivi.py      #   lotti in ingresso: lista, dettaglio, registrazione
│   │   ├── produzioni.py  #   lotti interni, consumi, etichetta calcolata
│   │   ├── ricette.py     #   il master: crea e corregge le ricette
│   │   ├── impostazioni.py  #   dati dell'attività (produttore)
│   │   ├── magazzino.py   #   giacenze, scadenze
│   │   └── dashboard.py   #   quadro riassuntivo del giorno
│   ├── logic/             # LOGICA DI BUSINESS (funzioni pure, testabili)
│   │   ├── um.py          #   conversioni: solo g↔kg e ml↔lt, mai implicite
│   │   ├── fefo.py        #   proposta lotti che scadono prima
│   │   ├── lotti.py       #   generazione codice SIGLA-AAAAMMGG-NN
│   │   ├── arrivi.py      #   regole di registrazione di un arrivo
│   │   ├── magazzino.py   #   giacenze, consumo medio, coperture, scadenze: CALCOLATI
│   │   ├── produzioni.py  #   proposta FEFO e verbale della produzione
│   │   ├── ricette.py     #   il master: upsert ricetta, famiglia, righe
│   │   ├── etichetta.py   #   lista ingredienti calcolata dai consumi
│   │   ├── etichetta_pdf.py  # il PDF a griglia del foglio A4 (solo stdlib)
│   │   ├── impostazioni.py  #   dati del produttore (chi firma l'etichetta)
│   │   ├── magazzino.py   #   giacenze per marca, coperture, finestre di scadenza
│   │   ├── foodcost.py    #   costi: storico prezzi dagli arrivi
│   │   └── dashboard.py   #   scadenze imminenti e contatori
│   └── ui/                # interfaccia reale (dashboard + arrivi + produzioni)
├── data/                  # qui vive il DB (fuori da git)
├── docs/
│   ├── prototipo.html     # prototipo cliccabile della UI (riferimento)
│   ├── schema-db.md       # documentazione dello schema
│   └── mappa-progetto.md  # mappa del progetto: ER, flusso, regole
└── tests/                 # test della logica (pytest)
```

## Requisiti

- Python 3.10 o superiore (`python --version` da cmd per verificare)
- Git + GitHub Desktop

## Avvio (Windows)

Doppio clic su **`avvia.bat`**. Alla prima esecuzione crea l'ambiente virtuale, installa le librerie e avvia il server su http://127.0.0.1:8000 aprendo il browser. Le librerie si verificano a OGNI avvio: se mancano o sono vecchie (per esempio brother_ql con l'API pre-0.9, senza `BrotherQLRaster`) `pip` le installa/aggiorna da `requirements.txt` (RIFIN 95).

Avvio manuale equivalente:

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Nota importante: usare sempre `python -m uvicorn` e `python -m pytest`, mai i
comandi diretti (`uvicorn`, `pytest`). Pip crea in `.venv\Scripts` degli
eseguibili NON firmati digitalmente che Smart App Control / Device Guard può
bloccare ("è stato bloccato dai criteri di Device Guard"). Chiamando i moduli
tramite python.exe (firmato) il problema non si pone mai.

## Avvio (Linux)

```bash
bash avvia.sh
```

`avvia.sh` è la controparte Linux di `avvia.bat`: crea/riusa l'ambiente
virtuale `.venv`, installa/aggiorna le librerie quando mancano o sono
vecchie (stesso controllo di `avvia.bat`, RIFIN 95) e avvia il server su
http://127.0.0.1:8000 (stessi passi, sintassi bash invece dei `.bat`).
Avvio manuale equivalente:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Su Linux non esiste il problema degli eseguibili non firmati (Smart App
Control è di Windows), ma la convenzione resta: `python3 -m uvicorn` e
`python3 -m pytest`, mai i comandi diretti.

## Test

```cmd
.venv\Scripts\activate
python -m pytest
```

Comprende due guardie statiche: nessun modulo API può oscurare un
import (`test_api_static`) e l'interfaccia non può avere funzioni JS
definite ma mai usate né ID HTML dimenticati (`test_ui_static`).

## Dati di prova (seed)

Per vedere il gestionale vivo da subito, senza inserire nulla a mano:

```cmd
.venv\Scripts\activate
python -m app.seed
```

Carica lo scenario del pasticciere: 3 fornitori, 6 ingredienti (con allergeni,
e **tutti i 14 allergeni di legge** in tabella: il server li assicura a ogni
avvio anche sui database esistenti, `app/logic/anagrafiche.py` →
`ALLERGENI_DI_LEGGE` / `garantisci_allergeni_di_legge`, Reg. UE 1169/2011),
conservazione e denominazioni legali), le ricette di crema e bignè, 6 arrivi e
2 produzioni collegate dai consumi. Le date sono calcolate rispetto a oggi,
quindi la dashboard mostra subito scadenze vere (panna critica, latte in
scadenza, ecc.). Per ricaricare la demo da zero: `python -m app.seed --reset`.

## Interfaccia

Comportamenti comuni a tutte le sezioni:

- le finestre modali si chiudono con **Escape**, col bottone Annulla o
  clicando fuori (sullo sfondo scuro);
- le schede di dettaglio (anagrafiche, arrivi, produzioni) non si
  allungano all'infinito: il contenuto scrolla DENTRO la card
  (intestazione fissa, bottoni sempre visibili in fondo);
- le liste lunghe scrollano dentro la propria card.

### Dashboard

La prima schermata reale: stesso design del prototipo
(`docs/prototipo.html`), ma i dati arrivano da `/api/dashboard` invece che da
array finti. Stat cards, scadenze entro 7 giorni con badge colore, pulsante
rapido per il nuovo arrivo.

### Arrivi

La sezione con cui si registra tutto ciò che entra:

- **Filtri a cascata** come nel prototipo: una casella di ricerca (prodotto,
  marca, lotto o fornitore) + select fornitore + select ingrediente +
  finestra di scadenza (≤3 giorni / ≤7 giorni / scaduti) +
  **filtro per data di arrivo dal/al** (RIFIN 97c: due input data, estremi
  inclusi, si combinano con tutti gli altri filtri; se il dal viene dopo
  l'al il server risponde 422 con un messaggio chiaro) + contatore
  "N di M arrivi"
- **⬇ Excel** (RIFIN 61): esporta la tabella CON i filtri attivi
  (vedi "Esportazione Excel"; anche l'intervallo di date RIFIN 97c vale
  per l'Excel)
- **Tabella** come la demo: prodotto, marca in badge (del lotto, con default
  dall'anagrafica), lotto, fornitore, arrivo, scadenza colorata, quantità,
  prezzo unitario e totale (CALCOLATI dal server; l'IVA è solo informativa)
- **RIFIN 82/83, prezzo della fattura**: nel form si scrive il TOTALE
  esente IVA e il prezzo unitario si calcola da solo (dividendo per la
  quantità; anche viceversa: i due campi sono collegati). L'IVA non entra
  in nessun calcolo. Gli arrivi registrati PRIMA della RIFIN 82 hanno il
  totale nel campo prezzo: al primo riavvio la migrazione li converte
  da sola (una volta sola, flag in impostazioni).
- **Dettaglio lotto**: clic su una riga → dati del lotto, costi e
  tracciabilità avanti ("usato in": quali produzioni l'hanno consumato),
  più bottone "🗑 Elimina" con conferma; il contenuto scrolla DENTRO la
  card (intestazione fissa, azioni sempre visibili)
- **Nuovo arrivo** (modale): ingrediente e fornitore sono combobox con
  typeahead (tendina raggruppata per conservazione 🧊); se il nome cercato
  non esiste compare "➕ Crea..." che apre la creazione rapida: l'ingrediente
  nasce lì (conservazione, u.m., sigla, marca, denominazione legale e
  allergeni a chip, già selezionabili; RIFIN 53: anche la DENSITÀ g/ml
  suggerita dal nome come nella modale grande, e se resta vuota il
  backend la eredita da solo dalla tabella Densità tipiche) e resta
  selezionato. Date, quantità, prezzo e IVA facoltativi. C'è anche la
  **nota di prodotto** (facoltativa, RIFIN 55): descrive QUESTA consegna
  (es. "RENO X", "confezione da 5 kg, granulometria fine, consegna in
  ritardo"), diversa dalle note dell'ingrediente in anagrafica; compare nel
  dettaglio del lotto in Arrivi e in Magazzino, NON nell'etichetta PDF, e
  la barra di ricerca degli arrivi la setta insieme a prodotto, marca,
  lotto e fornitore.

Le regole di registrazione vivono nel server (`app/logic/arrivi.py`):
residua = quantità in partenza, un prodotto di laboratorio non può "arrivare"
(nasce da una produzione), la scadenza non può precedere l'arrivo, lotto
duplicato per lo stesso fornitore respinto, la nota consegna si salva
ripulita degli spazi (vuota = nessuna nota). Il form mostra i messaggi
d'errore del server così come sono.

**Eliminazione PROTETTA** (`DELETE /api/arrivi/{arrivo_id}`): un lotto già
consumato in un verbale di produzione non si elimina (la tracciabilità non
si riscrive: il messaggio dice di annullare invece quella produzione);
senza consumi l'arrivo si elimina dal bottone 🗑 nel dettaglio.

**Regola dei menu a cascata**: in OGNI combobox il bottone "➕ Crea..." è
sempre l'ULTIMA riga della tendina; la creazione rapida non fa mai cambiare
schermata e il nome cercato arriva già precompilato (modificabile).

### Scadenze

Il registro HACCP vero: chi scade prima viene prima. Tutto calcolato
dai lotti registrati, ordinato per urgenza, ingredienti e prodotti
separati (`app/logic/magazzino.py`).

- **Selettore finestra**: default **7 giorni**, con 3 / 30 / tutte; il
  filtro "Scaduti" mostra SOLO i lotti già scaduti ma ancora in casa
  (vanno buttati, non nascosti tra chi scade domani)
- **⬇ Excel** (RIFIN 61): esporta la tabella con la finestra attiva
  (vedi "Esportazione Excel")
- **🛒 Ingredienti in scadenza**: lotti in ingresso con giacenza, con
  marca (del lotto o dell'anagrafica), fornitore, quantità in casa e
  badge colore: rosso ≤ 3 giorni, ambra ≤ 7, "scaduto" grigio
- **🥣 Prodotti in scadenza**: lotto interno, quantità prodotta
  (nello u.m. di chi ha registrato la produzione) e stessa scala di
  colori
- Due ricerche indipendenti (nome, marca, lotto, fornitore); righe
  cliccabili: aprono il dettaglio del lotto nella sezione di origine
- I lotti esauriti non interessano più la scadenza: chi è già consumato
  non può far male

### Magazzino

Il magazzino NON si scrive: si LEGGE. Le giacenze sono arrivi meno
consumi (il verbale delle produzioni scarica i lotti) e qui non si
inserisce nulla a mano: due card, entrambe calcolate dalle
registrazioni vere (`app/logic/magazzino.py`).
- **⬇ Excel** (RIFIN 61): esporta la giacenza corrente
  (vedi "Esportazione Excel")

- **🛒 Da ordinare**: gli ingredienti la cui COPERTURA (giacenza /
  consumo medio del giorno) scende sotto i **7 giorni**; primo in
  lista chi è già a zero col consumo storico alle spalle. Badge
  rosso sotto i **3 giorni**, ambra fino a 7
- **📦 Giacenze e rifornimenti**: per ogni ingrediente in giacenza:
  giacenza totale, consumo medio/giorno calcolato su TUTTO lo
  storico (dal primo arrivo), copertura in giorni, numero di arrivi
  con cadenza media, ultimo arrivo e prossimo rifornimento ATTESO
  (ultimo + cadenza). Con più marche dello stesso ingrediente in
  casa, le righe figlie mostrano la giacenza di ciascuna: l'unica
  cosa che cambia è la marca del lotto, l'anagrafica resta una
- **Chip di filtro** per conservazione (con conteggio dei lotti,
  anche "Da sistemare" per chi non ce l'ha): valgono per ENTRAMBE
  le card
- **Cerca prodotto, marca o lotto (RIFIN 97)**: la casella di ricerca in
  cima filtra le TRE card insieme ai chip di conservazione, sui dati
  già in casa (nessun rifetch mentre scrivi)
- **Slot compatti che scrollano dentro (RIFIN 97)**: le tre card del
  magazzino non allungano più la pagina: ognuna è alta al massimo
  ~420px e scorre DENTRO, con l'intestazione della tabella sempre
  ferma in cima allo slot
- **Clic su una riga → scheda "Lotti in giacenza"** (RIFIN 97: apre
  SEMPRE sotto le card, niente più pannello laterale schiacciato):
  mostra i lotti che compongono quella giacenza:
  raggruppati per marca (quella cliccata in cima), in ordine FEFO,
  con fornitore, data di ARRIVO, residuo su arrivato, badge scadenza
  e costo d'acquisto (€/u.m. + IVA). Sulla riga figlia il clic porta
  la sua marca in cima al pannello. Un secondo clic, sul SINGOLO
  lotto, apre la scheda completa di tracciabilità (stessa del
  dettaglio di Arrivi: costi totali e "Usato in" produzioni), col
  tasto ◀ per tornare alla lista
- **🗃 Esauriti**: i lotti CHIUSI, senza giacenza, che restano leggibili
  per la tracciabilità. Due vite, marcate in colonna "Come": ⚙
  **produzioni** (la residua è finita nei verbali: "esaurito il" = data
  del verbale più recente) o **0 azzerato** (chiuso a mano). L'unico
  caso in cui nel magazzino si SCRIVE: il bottone **"0 Azzera residua"**
  porta la residua a 0 senza cancellare nulla: è per i consumi fuori
  produzione, il caso classico è il latte usato anche al bar per i
  cappuccini. Da RIFIN 97b sta DIRETTAMENTE sulla riga di ogni lotto nel
  pannello "Lotti in giacenza" (un clic, oltre che nella scheda del
  lotto), e sulle righe azzerate di "Esauriti" c'è il bottone **"↩"** che
  ripristina la residua FOTOGRAFATA prima dell'azzeramento (i lotti
  chiusi dalle produzioni non si ripristinano: si corregge il verbale). Un lotto
  azzerato esce dalle giacenze e dalle scadenze, ma resta qui con la
  sua data di chiusura. L'azzeramento nasce con una FOTO della residua
  com'era prima: se era uno sbaglio, il bottone **"↩ Ripristina residua"**
  nella scheda del lotto riporta tutto come prima (il lotto esce da
  "Esauriti" e rientra in giacenza); per i lotti azzerati prima di
  questa versione la residua torna alla quantità originale d'arrivo
- Senza consumi non c'è copertura (non si sa quanto duri): resta
  "—" e non finisce in Da ordinare

### Produzioni

La sezione in cui nascono i lotti interni (semilavorati e dolci finiti).
La produzione è SLAVE della ricetta MASTER: la proposta parte dalle righe
della ricetta, l'operatore al massimo corregge.
- **⬇ Excel** (RIFIN 61): esporta la tabella con la ricerca attiva
  (vedi "Esportazione Excel")
- **Righe non tracciate** (RIFIN 65): sale, acqua, lievito padre si
  consumano SENZA lotto: la riga non propone lotti e non ha
  "Assegna lotti", la quantità che scrivi è il consumo del verbale;
  escluderla col ✕ vale come per ogni riga obbligatoria («ricetta
  modificata» se manca); nel dettaglio del lotto interno il consumo
  non tracciato compare senza codice lotto ("non tracciato"), e
  l'etichetta HACCP lo dichiara con la quantità usata
- **💶 Food cost (reale)** (RIFIN 66): nel dettaglio del lotto
  interno, il costo VERO del verbale, lotto per lotto col prezzo della
  SUA fattura (non una media); un semilavorato interno consumato vale
  il costo del SUO verbale diviso la quantità prodotta; i non
  tracciati valgono 0; anche il costo per unità prodotta
  (totale / quantità prodotta)

- **Ricetta modificata**: se il verbale usa un insieme di ingredienti DIVERSO
  dalla ricetta master (uno aggiunto o una riga obbligatoria esclusa; le
  quantità corrette non contano), il form lo dice subito e il lotto interno
  resta marcato «✏️ ricetta modificata» in lista e dettaglio (snapshot al
  verbale: la ricetta può cambiare dopo, il lotto dice com'è andata quel
  giorno). **RIFIN 56**: le righe SEMILAVORATO FACOLTATIVE (es. crema al
  pistacchio nelle brioches a ricetta unica) NON contano qui:
  usarle o escluderle con il solito ✕ è previsto, il verbale resta pulito
- **Ricerca** per prodotto o lotto interno + contatore; tabella demo:
  prodotto + famiglia in badge, lotto mono, data produzione, scadenza
  colorata, "N lotti usati"
- **Dettaglio**: clic su una riga → dati del lotto, tracciabilità INDIETRO
  ("deriva da": i lotti consumati con le quantità) e AVANTI ("usato in"),
  etichetta ingredienti CALCOLATA dal verbale (denominazioni in ordine di
  peso, senza quantità; ingredienti COMPOSTI, RIFIN 44: se la
  denominazione legale contiene le parti separate da virgola, es.
  cioccolato = "zucchero, pasta di cacao, burro di cacao", il backend la
  splitta in UNA RIGA PER PARTE appiattita con le altre, i doppioni
  eliminati senza badare a maiuscole) + "Contiene (allergeni):"
  dichiarazione degli allergeni
  + bottone "🏷 Etichetta PDF": il foglio A4 con la GRIGLIA di etichette
  pronte da stampare e tagliare (2 colonne x 4 righe = 8 per foglio, oltre
  si aggiunge la pagina; parametro `?copie=N`, default 8). Il PDF nasce
  dalla SOLA libreria standard Python: nessuna dipendenza nuova, font
  Helvetica/Courier di base con accenti italiani (à è ì ò ù é). Ogni
  etichetta accompagna il prodotto: nome, lotto interno, prodotto il /
  scade il, ingredienti calcolati, allergeni in neretto (tutto nero) se
  presenti; in cima la RAGIONE SOCIALE dell'attività e in fondo il
  recapito (indirizzo · P.IVA), se compilati nella sezione Produttore
  (Reg. UE 1169/2011: l'etichetta dichiara chi ha prodotto e dove).
  + bottone "🗑 Elimina" (annulla il verbale e ripristina le giacenze);
  il contenuto scrolla DENTRO la card (intestazione fissa, azioni sempre
  visibili)
- **Nuova produzione** (modale a passi 1-2-3):
  1. prodotto da produrre (solo prodotti di laboratorio CON ricetta) →
     carica la proposta. Il combobox segue la regola del ➕: si può CREARE
     il prodotto al volo (u.m. + sigla) senza chiudere il form; se poi manca
     la ricetta, il warning offre "➕ Crea la ricetta di X ora": la modale
     ricetta si apre SOPRA il form produzione e al salvataggio si torna
     alla proposta FEFO, già pronta da salvare
  2. la proposta FEFO: una riga per ingrediente di ricetta con i chip dei
     lotti proposti (stesso ordine FEFO del server, quantità modificabile,
     u.m. della riga cambiabile dentro lo stesso gruppo (g<->kg, ml<->lt):
     il numero si riconverte da solo, il verbale resta in u.m. canonica,
     riga escludibile ✕/↩), righe aggiungibili fuori ricetta (ingredienti
     acquistati e prodotti di laboratorio), alert rosso se manca merce;
     il bottone **⚖ Assegna lotti** per riga apre un pannello dove l'operatore
     decide a mano quanto prendere da ogni lotto (somma = quantità della
     riga, giacenze rispettate): la realtà del laboratorio non è mai FEFO
     perfetta. I chip scelti a mano sono marcati "a mano", e "↩ Riallinea
     a FEFO" torna alla proposta automatica. Se il lotto realmente usato
     non è ancora registrato, il ➕ in fondo al pannello lo crea al volo:
     nasce un VERO arrivo (fornitore, quantità, scadenza; arrivo di oggi,
     marca e prezzi si completano in Arrivi), entra nella riga e la FEFO
     copre il resto: la tracciabilità resta intatta, il verbale scarica
     un lotto che esiste davvero
  3. date e quantità prodotta (default = resa della ricetta; il numero è
     compatto e accanto c'è la tendina **u.m. a cascata** con tutte le
     u.m. dell'app, divise per tipo ⚖/🧪/🥣: stesso tipo g↔kg, ml↔lt si
     riconverte da solo e si salva in u.m. canonica; tipo diverso, es. 6
     teglie di un prodotto in pz, nessun calcolo automatico e il lotto
     registra la quantità nell'u.m. scelta, che resta visibile in
     dettaglio, scheda prodotto ed etichetta PDF. Il ➕ in fondo crea
     al volo una u.m. nuova in Anagrafiche senza chiudere il form).
     **RIFIN 50**: perché la tendina compaia, il prodotto deve avere una
     sua u.m. canonica, e a scriverla è la RESA della ricetta, come per
     la famiglia: "5 kg" assegna kg al prodotto appena nato dal ➕
     (solo se kg esiste in Anagrafiche ⚖; resa muta o u.m. ignota non
     tocca nulla). È un suggerimento: in Produzioni lo cambi liberamente,
     e alla prossima ricetta salvata la resa vince di nuovo → salva
  4. le righe della proposta mostrano la dose COME SCRITTA in ricetta
     (`um_scritta`, RIFIN 51): la riga "500 g" di latte resta 500 g
     anche se il latte vive in litri, con la sua tendina u.m. e il ponte
     peso↔volume già caricato (la densità viaggia con la riga): lo
     scarico del lotto resta in u.m. canonica, sempre e comunque

Al salvataggio il server RIVALIDA tutto (`app/logic/produzioni.py`):
giacenze sufficienti, consumi non vuoti (il verbale), niente lotto ripetuto,
scadenza non prima della produzione, scarico della `quantita_residua` dei
lotti in ingresso (le giacenze non si scrivono mai a mano), famiglia
SNAPSHOT dalla ricetta, codice `SIGLA-AAAAMMGG-NN`.

**RIFIN 54 (audit "produzioni fantasma")**: anche i SEMILAVORATI hanno la
loro residua: la disponibilità di un lotto interno è quanto è stato
prodotto MENO quanto le altre produzioni ne hanno già consumato, il
verbale rifiuta "Giacenza insufficiente" come per gli arrivi, la FEFO
propone solo la parte avanzata e il Magazzino mostra il residuo reale
(non tutta la qta prodotta). ANNULLARE una produzione rimette a posto
tutto da solo: residua degli arrivi ripristinata, semilavorato
restituito, consumi via col verbale; se il lotto d'arrivo era stato
AZZERATO a mano, il rientro va nella pila dell'azzeramento (il lotto
resta chiuso: se anche l'azzeramento era uno sbaglio, il RIPRISTINO del
lotto se ne occupa). E il progressivo del codice lotto guarda il MAX
delle code: produrre, annullare, riprodurre non scontra più i codici
lo stesso giorno.

**Nessun tag "semilavorato"**: è una famiglia a etichettare la riga. Ogni
ingrediente di ricetta mostra il badge della sua FAMIGLIA (quella della
sua ricetta, dove la famiglia nasce per regola di design); le famiglie
sono libere: l'utente ne crea quante vuole (`POST /api/anagrafiche/famiglie`)
e il badge cambia di conseguenza.

**Eliminazione PROTETTA** (`DELETE /api/produzioni/{lotto_id}`): un lotto
interno già consumato da altre produzioni non si elimina; se nessuno lo
usa, il bottone 🗑 nel dettaglio annulla il verbale e RIPRISTINA le
giacenze dei lotti in ingresso consumati (le giacenze si scrivono solo in
registrazione, quindi si ripristinano solo qui).

v0.1: i lotti interni consumati (prodotti di laboratorio) non tracciano
la residua: la loro disponibilità è la quantità prodotta. La scelta
manuale dei lotti ("⚖ Assegna lotti", ex backlog) c'è: il server
rivalida comunque giacenze e quantità al salvataggio.

### Ricette

Il MASTER delle produzioni, anticipato rispetto alla tabella di marcia per
colmare il buco "prodotto senza ricetta": senza ricetta non si produce, e
la ricetta ora si crea e si corregge dall'interfaccia.
- **⬇ Excel** (RIFIN 61): esporta la lista con la ricerca attiva
  (vedi "Esportazione Excel")
- **Lista che non allunga la pagina** (RIFIN 87): la tabella delle
  ricette scrolla DENTRO la sua card (intestazione fissa): il dettaglio
  della ricetta cliccata apre accanto alla finestra, non in fondo alla
  pagina, e anche il dettaglio scorre dentro la sua card

- **Lista**: ricerca per prodotto + contatore (prodotto + famiglia in
  badge, resa, numero ingredienti, presenza del procedimento), riga
  cliccabile → dettaglio con righe complete (con badge famiglia
  dell'ingrediente), resa, sigla del lotto e procedimento
- **💶 Food cost (stima)** (RIFIN 66): nel dettaglio, il costo della
  dose base con i prezzi MEDI delle fatture: per ogni ingrediente media
  PONDERATA sulle quantità acquistate (una fattura da 100 kg pesa più
  di una da 1 kg); i semilavorati di laboratorio valgono il costo della
  LORO ricetta (ricorsione); chi è tracciato e non ha nemmeno un prezzo
  conta 0 ed è elencato sotto la voce ("senza prezzo d'acquisto");
  anche il costo a unità di resa (es. €/pz). I non tracciati (sale,
  acqua) valgono 0 e non sono "mancanti": non avranno mai un prezzo
- **RIFIN 56/63, semilavorati facoltativi**: una riga della ricetta può
  essere FACOLTATIVA (crema al pistacchio delle brioches, che hanno UNA
  ricetta e il semilavorato che varia). RIFIN 63: la casella NON si spunta
  più dall'editor di ricetta (il semilavorato si dichiara in ANAGRAFICA,
  RIFIN 58); le righe già facoltative RESTANO tali e si vedono dal badge
  ambra di sola lettura. Dal
  dettaglio e nel form produzione porta il badge "semilavorato": alla
  produzione lo usi o lo escludi col ✕ come tutte le altre righe, ma senza
  marcare il verbale «ricetta modificata»; nel libro ricette PDF compare
  come le altre righe con scritta "(facoltativa)" e le parti della
  denominazione legale sotto; l'etichetta HACCP si calcola sempre dai
  consumi veri del verbale, quindi il lotto dichiara SOLO i semilavorati
  davvero usati
- **Nuova ricetta** (modale): prodotto = combobox typeahead su tutta
  l'anagrafica esistente in quel momento (nessun suggerimento automatico
  e nessuna lista speciale: se non c'è, lo si crea con "➕ Crea", nome +
  sigla; se quello scelto ha già una ricetta la modale si apre in
  modifica); famiglia = combobox con tendina
  delle esistenti e creazione rapida "➕ Crea" (la famiglia nasce qui:
  l'utente ne crea quante ne vuole e la ritrova subito nella card
  Anagrafiche → Famiglie); resa divisa in due campi, quantità (numero) + unità
  di misura (es. "60" + "pz"; in banca dati resta il testo combinato
  "60 pz", pronto per il futuro calcolatore dinamico). **RIFIN 50**:
  l'unità della resa, se esiste in Anagrafiche ⚖ u.m., scrive/aggiorna
  l'u.m. CANONICA del prodotto (il cammino dell'etichetta: senza di
  essa la tendina u.m. di Produzioni non può comparire),
  procedimento
  facoltativo, righe ingrediente+quantità (ingredienti acquistati e
  prodotti di laboratorio, come le aggiunte delle produzioni).
  **RIFIN 51**: ogni riga ha la sua tendina u.m. e il PONTE
  peso↔volume: un ingrediente registrato in lt ma pesato in grammi
  (il latte si pesa, si sa) accetta la dose in g/kg se ha una DENSITÀ
  dichiarata in anagrafica (500 g di latte a 1,03 → 0,485 lt scaricati);
  senza densità il ponte è chiuso e il server risponde "non ammette
  la u.m. ...": nessuna conversione implicita, la dose resta sempre
  lì come l'ha scritta il pasticciere (`um_scritta`) mentre in banca
  dati la quantità è CANONICA nell'u.m. dell'ingrediente
- **Modifica**: stessa modale prefilled; le righe RIMPIAZZANO le vecchie
  (la ricetta è il master), le produzioni passate restano con il loro
  snapshot
- **Eliminazione PROTETTA**: rifiutata se il prodotto ha produzioni
  registrate (`DELETE /api/ricette/{prodotto_id}`); senza produzioni la
  ricetta si elimina e il prodotto perde la famiglia
- **🖨 PDF libro ricette**: accanto a "Nuova ricetta", scarica il
  manuale HACCP di carta di tutte le ricette (`GET /api/ricette/libro.pdf`,
  solo libreria standard): per ogni prodotto (alfabetico) famiglia,
  resa, ingredienti con quantità, "Contiene:" con gli ALLERGENI
  CALCOLATI (l'ingrediente acquistato dichiara i suoi; il semilavorato
  EREDITA in ricorsione dalla sua ricetta: la crema porta latte e uova
  nel bignè); la dose di ogni riga è quella SCRITTA in ricetta
  (RIFIN 51: la riga "500 g" di un latte in litri stampa 500 g, la
  grammatura resta quella del quaderno); il PROCEDIMENTO resta
  nell'app, fuori dal PDF. Gli
  ingredienti COMPOSTI (RIFIN 44: denominazione legale con le parti
  separate da virgola) mostrano sotto la riga le loro PARTI appiattite
  senza dose, deduplicate dentro la scheda (una parte uguale a un
  ingrediente già in ricetta non si ripete). In cima,
  come nell'etichetta: il NOME DEL NEGOZIO in neretto (sezione
  Produttore), indirizzo e P.IVA, e la data di stampa. Le pagine
  arrivano da sole: la ricetta che non entra nel foglio rimanda intera
  alla pagina dopo

Regole nel server (`app/logic/ricette.py`): righe non vuote con quantità
maggiori di zero, niente ingrediente ripetuto, ingrediente inesistente
respinto, prodotto con lotti in arrivo respinto ("è un ingrediente
acquistato"), famiglia obbligatoria (id esistente o nome nuovo, riusata
se esiste già senza badare a maiuscole), e SYNC: `prodotti.famiglia_id`
rispecchia la famiglia della ricetta così combo e filtri la vedono subito.
Se un prodotto resta senza ricetta, il messaggio della produzione dice di
crearla qui.

### Anagrafiche

La casa dei dati che nascono una volta sola (regola di design: i dati si
chiedono dove nascono, non dove si usano): conservazione e denominazione
legale con l'ingrediente, contatti con il fornitore, famiglia con la
ricetta (qui NON si tocca, al massimo la si apre).
- **⬇ Excel** (RIFIN 61): bottone dedicato in ogni card (ingredienti,
  prodotti, fornitori) che esporta la lista con la ricerca attiva, e per
  i prodotti anche il filtro famiglia (vedi "Esportazione Excel")

- **Quattro card impilate**, ognuna con contatore, ricerca dedicata e
  lista scrollabile internamente:
  - **🛒 Ingredienti**: nome, marca abituale, conservazione, allergeni
    (⚠ max 2 + "+n"), u.m., sigla, n. arrivi; la ricerca copre nome e
    marca
  - **🥣 Prodotti**: SOLO prodotti con ricetta (gerarchia stretta: il
    prodotto esiste attraverso la sua ricetta, che è il master). Bottone
    **➕ Nuovo**: la modale crea l'anagrafica (nome, sigla) e apre
    SUBITO la ricetta; salvando, il prodotto compare in card. Famiglia in
    badge, allergeni EREDITATI dalla ricetta (calcolati, mai scritti a
    mano), sigla, n. produzioni; filtro per famiglia (badge
    cliccabile, rimovibile con ✕); **RIFIN 47**: in fondo alla card la
    riga "⏳ N in attesa di ricetta" lista i CANDIDATI nati dal ➕ e mai
    completati, con ✏ Completa (apre subito la modale ricetta: da
    candidato a prodotto) e 🗑 Elimina (quella protetta: se nel frattempo
    ha preso storia, il server rifiuta e spiega)
  - **🚚 Fornitori**: nome + P.IVA, n. arrivi
  - **🏷 Famiglie**: creazione inline, **rinomina inline ✏️ che si
    propaga ovunque** (tutto JOINa per id), conteggio prodotti cliccabile
    (filtra la card Prodotti), eliminazione solo se non usata
  - **⚖️ Unità di misura**: l'elenco che alimenta i selettori dell'app
    (produzione e chi verrà). Creazione inline, **rinomina inline ✏️ che
    si propaga ai prodotti che la usano** (i lotti già prodotti restano
    con l'u.m. storica del verbale: lo snapshot non si riscrive),
    eliminazione solo se non usata. g, kg, ml e lt sono badge "⚙ di
    sistema": alimentano le conversioni e non si toccano. La tendina
    della quantità prodotta (Produzioni) pesa da qui, in unione con le
    u.m. ancora in uso sui prodotti (nei form il campo u.m. resta testo
    libero: una u.m. digitata funziona anche senza creare la voce). A
    ogni avvio il seed ripopola la tabella con le u.m. di sistema +
    quelle già usate.
- **Scheda di dettaglio** (clic su una riga): sui monitor larghi
  (≥ 1400px) si apre come **pannello laterale ancorato accanto alle
  card**, sul lato destro dello schermo, sempre visibile mentre si
  scorrono le liste; su schermi
  stretti si apre sotto le card. In entrambi i casi il contenuto scrolla
  DENTRO la scheda (max-height, intestazione fissa) e le azioni
  Salva/Elimina restano sempre visibili in fondo:
  - *ingrediente*: nome, denominazione legale* (per l'etichetta dei
    prodotti finiti), marca abituale (default degli arrivi),
    conservazione*, i 14 allergeni come chips on/off (Reg. UE 1169/2011),
    u.m., sigla, densità in g/ml facoltativa (RIFIN 51: serve al ponte
    peso↔volume delle ricette, es. 1,03 per il latte), note + arrivi
    recenti cliccabili (saltano al dettaglio del lotto, sezione Arrivi)
  - *prodotto di laboratorio*: nome, sigla, note; famiglia e
    allergeni READ-ONLY ereditati dalla ricetta ("se cambia la ricetta,
    cambiano qui") + bottoni **✏️ Modifica la ricetta / ➕ Crea la
    ricetta** (la modale ricetta si apre sopra la scheda e al salvataggio
    si torna qui, aggiornata) + produzioni recenti cliccabili
  - *fornitore*: ragione sociale, P.IVA, telefono, email, note + arrivi
    recenti
- **+ Nuovo** per ingrediente, fornitore e prodotto di laboratorio
  (modale; per le famiglie riga inline). La denominazione legale è
  suggerita già precompilata dal nome. **RIFIN 58**: casella
  **Semilavorato** (es. crema al pistacchio comprata): SOLO dichiarativa,
  badge ambra nella tabella Ingredienti e nella scheda; in ricetta
  l'ingrediente entra come TUTTI gli altri (nessuna casella auto-spuntata,
  la facoltativa riga per riga resta manuale). **RIFIN 65**: casella
  **Non tracciato** (sale, acqua, lievito padre): l'ingrediente entra in
  ricetta come tutti gli altri, ma nel verbale si consuma SENZA lotto
  (niente FEFO, niente "Assegna lotti", niente giacenze da scaricare):
  badge grigio in tabella e scheda, fuori da Magazzino e Scadenze,
  nell'etichetta HACCP con la quantità usata. **RIFIN 51**: anche la
  DENSITÀ è
  suggerita per nome (latte 1,03, panna 1,00, olio 0,92, miele 1,40,
  alcool 0,79, jamaica bianco 0,948, succo di arancia 1,045, succo di
  limone 1,03, latte di mandorla 1,03, ...: il backend guarda le parole
  del nome, vince la più lunga; endpoint `GET /api/anagrafiche/densita-suggerita?nome=`, il
  campo resta libero e modificabile: la densità è dell'utente, non del
  catalogo) e la si ritrova anche nella scheda ingrediente.
  **RIFIN 53**: il collegamento è ancora più cortese: se alla creazione la
  densità non si scrive (da questa modale, dal ➕ rapido di Arrivi o da
  qualsiasi API), il backend la prende DA SOLO dalla tabella: "Latte" e
  "Latte intero" nascono entrambi con la densità della voce della
  tabella, il ponte g/kg della produzione funziona subito. Solo alla
  CREAZIONE, però: nel salvataggio la scheda è maestra e una densità
  tolta resta tolta.
  **RIFIN 52**: il catalogo stesso è PERSONALIZZABILE col bottone
  **💧 Densità tipiche** in card Ingredienti: la modale mostra le
  predefinite (badge "catalogo", non si eliminano) e le voci tue
  (✕), e aggiungerne una è parola + densità (ammette più parole:
  "latte di riso" → 1,04). Le voci tue VINCONO sulle predefinite
  (stessa parola = il tuo valore; aggiungere "caffe" a 0,98 batte il
  predefinito 1,00), si sovrascrivono ripetendole e, tolte, il
  predefinito torna a farsi vivo da solo (tabella `densita_custom`,
  API `GET/POST/DELETE /api/anagrafiche/densita-custom`). Il prodotto di laboratorio nasce
  con la sua ricetta: la modale crea l'anagrafica e apre subito il form
  ricetta. **Un nome non resta mai intrappolato (RIFIN 45)**: se la
  modale ricetta si annulla SUBITO DOPO un ➕, il candidato appena nato
  (che non ha ancora ricetta, arrivi né produzioni) viene ELIMINATO al
  volo; se resta un candidato orfano comunque (browser chiuso, ecc.),
  la prossima creazione con lo stesso nome lo completa riusando la sua
  riga, e un nome occupato da un'anagrafica vera viene rifiutato con un
  messaggio che dice COS'È e in QUALE card trovarlo. Anche il ➕ del form
  Produzioni è coperto (RIFIN 48): abbandonato il form produzione senza
  aver scritto la ricetta, il candidato appena nato se ne va con
  l'annulla (se la ricetta l'hai salvata, no: è diventato vero). Anche
  la lista grezza `GET /prodotti` (che alimenta le tendine) classifica
  per TIPO vero e non per famiglia (RIFIN 46): un candidato senza
  ricetta NON finisce più tra gli ingredienti, nemmeno nei raw.
  Il ➕ del form Produzioni ora porta SUBITO alla ricetta (RIFIN 49):
  creato il prodotto, si apre da sé la modale ricetta puntata su di lui
  (lo hai creato per produrlo, e senza ricetta non si produce: resa +
  righe → salva → si torna al form con la proposta FEFO pronta);
  annullando la modale resta la proposta col suo "➕ Crea la ricetta di
  X ora", che ora compare anche per i candidati appena nati: la
  proposta (`proponi_produzione`) distingue l'ingrediente VERO
  (conservazione o arrivi: "è un ingrediente acquistato") dal prodotto
  di laboratorio in attesa di ricetta ("non ha ancora una ricetta").
- **Eliminazioni PROTETTE** (`app/logic/anagrafiche.py`): ingrediente con
  arrivi rifiutato, prodotto con arrivi/produzioni/ricetta rifiutato,
  fornitore con arrivi rifiutato. La tracciabilità non si riscrive.
- Endpoint: GET `/api/anagrafiche/ingredienti`, `/prodotti-lab`,
  `/prodotti/{id}`, `/fornitori/{id}`, PUT prodotti/fornitori/famiglie
  (rinomina), DELETE prodotti/fornitori, POST `/ingredienti` (dal modulo,
  con denominazione obbligatoria).

### Esportazione Excel (RIFIN 61)

Ogni sezione ha un bottone **⬇ Excel** che scarica la tabella come file
`.xlsx` VERO, apribile in Excel/LibreOffice, senza installare nulla:
il server lo genera da solo (zip + XML, zero dipendenze extra:
`app/logic/xlsx.py`).

- **La tabella come la vedi**: l'export riprende i filtri ATTIVI della
  sezione (ricerca, fornitore, ingrediente, finestra di scadenza,
  famiglia…), quindi scarichi esattamente quello che hai davanti
- **Nome file con la data**: `arrivi-2026-11-29.xlsx` e via dicendo
- **Tipi rispettati**: i numeri restano numeri (si possono fare somme),
  il testo resta testo (nessuna data trasformata in numero di giorni),
  le intestazioni sono in grassetto, le colonne già dimensionate
- Tabelle esportabili: Arrivi, Scadenze, Magazzino, Produzioni,
  Ricette, Ingredienti, Prodotti, Fornitori (le tre anagrafiche con il
  loro bottone dedicato in card)
- **Ricette complete** (RIFIN 64): l'export di Ricette è una riga per
  INGREDIENTE con la colonna Ricetta ripetuta (in Excel si filtra per
  ricetta o per ingrediente): ricetta, famiglia, resa, ingrediente,
  quantità come la scrivi in ricetta ('500 g', numero VERO nel file),
  riga facoltativa e procedimento in fondo
- Endpoint: GET `/api/esporta/arrivi|scadenze|magazzino|produzioni|`
  `ricette|ingredienti|prodotti|fornitori` (stessi parametri di filtro
  delle rispettive liste)

### Produttore

La pagina dei dati dell'attività che produce: **ragione sociale**,
**indirizzo** e **P.IVA** finiscono sull'etichetta PDF (in cima e in
fondo alla cella). Il produttore è UNO: niente anagrafica a più righe,
una tabella `impostazioni` chiave/valore che crescerà con le esigenze
(logo e altro più avanti).

- **Card "La mia attività"**: ragione sociale + indirizzo + P.IVA
  (facoltativi), salvataggio immediato (`PUT /api/impostazioni`,
  GET per leggerli)
- **Card "💾 Backup del database"** (RIFIN 59): bottone che scarica una
  copia COMPLETA e COERENTE del registro (`GET /api/impostazioni/backup`,
  nome `registro-lotti-backup-AAAA-MM-GG.db`): l'endpoint usa l'API di
  backup di SQLite, quindi la copia è valida anche a server acceso.
  Da mettere su chiavetta o cloud; per ripristinarla: chiudi il server,
  sostituisci il file in `data/` (tieni una copia del vecchio), riavvia
- **Anteprima dal vivo dell'etichetta**: una cella uguale a quella che
  esce dal PDF (bordo tratteggiato = guida di taglio, monocromatica);
  mentre scrivi ragione sociale, indirizzo e P.IVA si aggiornano al
  loro posto; il resto del contenuto è d'esempio
- Se i dati non sono compilati, l'etichetta esce senza le righe del
  produttore: niente di obbligatorio
- Endpoint: GET/PUT `/api/impostazioni`

### Stampa etichette (RIFIN 84)

Dal dettaglio produzione il bottone **🖨️ Stampa etichetta** apre un
dialogo con l'**anteprima PNG dal vivo** e la stampa diretta su due
marche di stampanti a nastro: **Brother QL-700** (nastro DK-22205,
62 mm continuo, via `brother_ql`) e **Dymo LabelWriter 450** (coda di
stampa di Windows con i driver DYMO; su Linux PDF via `lp -d <coda>`).

- **Configura le stampanti**: copia `config/stampanti.example.toml` come
  `config/stampanti.toml` e sistema i nomi reali (coda Dymo, larghezza
  nastro in mm; la Brother di solito NON va toccata: il canale `auto`
  la trova da solo su Windows e Linux). Senza il file l'app parte
  uguale, il dialogo dice che non c'è nessuna stampante
- **Anteprima senza stampante fisica**: il PNG nasce dal server con la
  larghezza del nastro della stampante scelta (chip): basta Pillow,
  nessuna stampante collegata per vederla
- **Lunghezza del nastro (RIFIN 85)**: il DK-22205 è continuo, l'etichetta
  si può fare lunga quanto vuoi. Il campo "Lunghezza nastro (mm)" del
  dialogo: vuoto = automatica (quanto serve il testo), un numero = fissa
  a quei millimetri. Se il testo non ci sta, il server risponde 400
  dicendo quanti mm servono: MAI etichette col testo tagliato
- **Grandezza dei font (RIFIN 86)**: titolo, ingredienti e footer hanno
  i LORO millimetri, ognuno per conto suo nel dialogo. I valori partono
  dai predefiniti della stampante scelta; il bottone "💾 Salva come
  predefiniti" li scrive in `config/stampanti.toml` (solo le tre chiavi,
  commenti e altre sezioni restano com'erano) e restano anche dopo il
  riavvio. Chi non li dichiara nel config stampa coi default collaudati
  (2.8 / 2.0 / 1.9 mm)
- **Testo editabile (RIFIN 90)**: il dialogo di stampa non riguarda solo
  nastro e font: il testo dell'etichetta si EDITA. I campi si
  precompilano dal verbale (prodotto, denominazioni legali già fuse,
  allergeni ereditati, lotto, date) ma si possono correggere al volo:
  un ingrediente per riga, allergeni separati da virgola, e l'anteprima
  segue ogni modifica. Quello che vedi è quello che stampa
- **Senso della scritta (RIFIN 88/89)**: "Normale" = le righe attraversano
  il nastro (come è sempre stato); "Ruotata" = la scritta gira di 90°, le
  righe corrono LUNGO la striscia e si impilano nella larghezza del
  nastro (come il dorso di un libro). Con lunghezza automatica il testo
  va a capo DA SOLO (RIFIN 89): le righe partono larghe come il nastro e
  si allargano finché la pila non sta nella larghezza, l'utente non
  calcola niente. Il verso lo decide il template, non il programma di
  stampa: l'anteprima è identica alla stampa. Anche il senso si salva
  nei predefiniti (`senso = "normale" | "ruotata" | "ruotata-inversa"`
  nel config). **Ruotata inversa (RIFIN 92)**: la stessa etichetta ruotata
  di 90° ma nell'altro verso, per quando il nastro esce montato al
  contrario e la scritta arriverebbe capovolta: se con "ruotata" la
  leggi dal basso verso l'alto, con "ruotata inversa" la leggi dall'alto
  verso il basso (e viceversa)
- **Lunghezza automatica = lunghezza del testo (RIFIN 93)**: col campo
  lunghezza vuoto l'etichetta esce lunga QUANTO BASTA il testo, senza
  nastro bianco dietro. Nel senso normale si taglia già a fine testo;
  nel senso ruotato il budget di a-capo cresce a scatti del 30% e i
  separatori riempiono tutta la larghezza, quindi ora la striscia si
  accorcia sulla riga di TESTO più lunga (misurata senza separatori) e
  la pila delle righe viene ricontrollata a ogni accorciamento: mai
  etichette tagliate, mai nastro sprecato
- **Numero di copie (RIFIN 94)**: il campo "Copie" nel dialogo dice
  quante etichette uscire con una stampa (da 1 a 50). L'anteprima resta
  una: le copie contano quando si preme Stampa e viaggiano nell'URL
  (`?copie=N`). La Brother le manda come N etichette dello STESSO
  lavoro: la lama della QL-700 taglia a ogni etichetta (il protocollo
  raster attiva il taglio per ciascuna, `add_cut_every(1)`), quindi il
  rullo esce già tagliato in N strisce. La Dymo su Windows fa N pagine
  dello stesso documento e su Linux le dice a CUPS (`lp -n N`). Un
  numero assurdo non stampa mai 0 etichette: 0 o negativi diventano 1,
  oltre 50 l'API rifiuta col messaggio giusto
- **brother_ql 0.9.x e canali veri (RIFIN 95)**: l'adapter usa l'API
  di PyPI (`BrotherQLRaster` + `convert(qlr, ...)`). Un canale
  inventato viene rifiutato subito con la lista dei backend validi,
  prima di toccare la stampante
- **Canale "auto", Windows e Linux uguali (RIFIN 96)**: la Brother si
  SCOPRE da sola a ogni stampa (`brother_ql.helpers.discover`): su
  Windows via libusb/pyusb, su Linux prima il modulo usblp
  (`/dev/usb/lp0`) e se manca libusb. Passare il disco da Windows a
  Linux non richiede più di riscrivere `stampanti.toml`; chi vuole
  può ancora fissare il canale esplicito (`usb://0x04f9:0x209b`,
  `/dev/usb/lp0`, `tcp://indirizzo`)
- **L'etichetta è quella del verbale**: ingredienti già fusi in ordine di
  quantità (senza quantità, Reg. UE 1169/2011), allergeni ereditati in
  MAIUSCOLO, footer con LOTTO, date PROD./SCAD. e conservazione
- **Modulo isolato** (`app/stampa/`): template (Pillow), un adapter per
  marca, config e API separate; una terza marca in futuro tocca solo
  `adapters.py` e il config
- Dipendenze: `python -m pip install brother_ql Pillow` (su Windows
  anche `python -m pip install pywin32` per la Dymo)
- Endpoint: GET `/api/stampa/stampanti`; POST `/api/stampa?stampante=`
  `<nome>&anteprima=1` per il PNG, senza `anteprima` per la stampa reale
  (503 col messaggio leggibile se la stampante non risponde)

## Pubblicazione su GitHub (GitHub Desktop)

1. Estrai questa cartella in `C:\Users\<utente>\Documents\GitHub\registro-lotti`
2. GitHub Desktop → **File → Add local repository** → scegli la cartella
3. Ti dirà che non è un repository Git: conferma con **Create repository**
4. Premi **Publish repository**: nome `registro-lotti`, account GitHub, lascia spuntato **Keep this code private**

## Flusso di lavoro Git

Una branch per feature, commit liberi sulla branch, squash prima del merge su `main`:

1. **New Branch** in GitHub Desktop prima di iniziare una feature (es. `feature/arrivi`)
2. Lavora e fai commit liberamente sulla branch
3. Quando la feature è finita: squash dei commit in uno solo e merge su `main`
4. Push su GitHub dopo il merge

Una branch non è una cartella separata: è un'etichetta che punta a uno stato della storia. Il codice non si duplica.

## Regole di progetto (ereditate dal prototipo)

1. **I dati si chiedono dove nascono**: conservazione → anagrafica ingrediente; marca → arrivo; famiglia → ricetta.
2. **Ricetta master / produzione slave**: la produzione snapshotta ciò che è successo davvero, non riscrive la ricetta.
3. **Eliminazioni protette**: si cancella solo ciò che nessuno referenzia.
4. **Tutto si calcola dalle registrazioni**: giacenze, food cost, allergeni, etichetta ingredienti. I consumi sono il verbale.
5. **Nessuna conversione implicita** fra unità di misura di tipi diversi: g↔kg e ml↔lt sì, teglie ≠ kg.

## Roadmap

- v0.1: anagrafiche, arrivi, produzioni con tracciabilità ricorsiva, magazzino, scadenze, etichetta calcolata
- v0.2: shelf-life automatiche, dosi riscalate, "può contenere tracce", stampa etichette QR, export CSV
