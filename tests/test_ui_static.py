"""Guardia statica all'interfaccia: nessuna funzione JS morta, nessun controllo HTML senza JS.

Regola nata da un bug reale (17/11/2026): il bottone "Salva ricetta"
(nr-salva) aveva perso il listener, così salvaRicetta era definita ma
mai richiamata e dalla modale non si salvava niente. I test pytest non
vedono il JavaScript: qui si legge il sorgente con regex, niente browser.
"""
import re
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "app" / "ui"
JS = (UI / "app.js").read_text(encoding="utf-8")
HTML = (UI / "index.html").read_text(encoding="utf-8")


def test_nessuna_funzione_js_definita_ma_mai_usata():
    funzioni = re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", JS)
    morte = [
        nome for nome in funzioni
        if len(re.findall(r"\b" + re.escape(nome) + r"\b", JS)) < 2
    ]
    assert funzioni, "nessuna funzione trovata in app.js: lettura fallita?"
    assert not morte, "Funzioni JS mai richiamate: " + ", ".join(sorted(morte))


def test_nessun_id_html_dimenticato_dal_js():
    ids_html = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', HTML))
    # le sezioni si attivano per nome: mostraSezione costruisce "sez-" + nome
    ignorati = {i for i in ids_html if i.startswith("sez-")}
    orfani = sorted(i for i in ids_html - ignorati if i not in JS)
    assert not orfani, "ID presenti nell'HTML ma mai toccati dal JS: " + ", ".join(orfani)


def test_ingredienti_con_campo_di_ricerca_non_select_nativo():
    # RIFIN 71: gli ingredienti (righe di ricetta e aggiunte in produzione)
    # si scelgono col CAMPO DI RICERCA con tendina (filtro progressivo),
    # non col <select> nativo che salta alla prima lettera digitata
    assert "data-rsel" not in JS and "data-addsel" not in JS, \
        "select nativi residui: le righe devono usare il campo di ricerca"
    assert 'data-ring="' in JS and 'data-aring="' in JS, \
        "manca il campo di ricerca nelle righe"


def test_codice_mai_dentro_le_stringhe_dei_messaggi():
    # RIFIN 70 aveva incollato la concatenazione DENTRO la stringa
    # (apici misti: '...risponde" + motivoErrore(e) + "</div>'): il
    # browser mostrava il pezzo di codice al posto del messaggio.
    # La chiamata a motivoErrore deve stare FUORI dalle stringhe.
    assert '" + motivoErrore(e) + "' not in JS, (
        'concatenazione dentro la stringa: la UI mostrerebbe '
        "il codice invece del messaggio"
    )


def _maiuscole_non_dichiarate(js):
    """Scanner minimale: identificatori MAIUSCOLI usati ma non dichiarati.

    Nato da un bug reale (RIFIN 73): la costante X dei pulsanti ✕ era
    usata dalle righe non tracciate ma mai dichiarata, e "Il server non
    risponde (X is not defined)" lo mascherava. node --check non vede i
    riferimenti: qui si spoglia commenti/stringhe/regex e si controlla
    ogni nome maiuscolo contro le dichiarazioni const/let/var/function.
    """
    fuori, i, n = [], 0, len(js)
    while i < n:
        c = js[i]
        due = js[i:i + 2]
        if due == "//":
            i = js.find("\n", i)
            i = n if i == -1 else i
            continue
        if due == "/*":
            j = js.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if c in "'\"`":
            q, i = c, i + 1
            while i < n and js[i] != q:
                i += 2 if js[i] == "\\" else 1
            i += 1
            continue
        if c == "/":
            prima = fuori[-1] if fuori else ""
            if prima == "" or prima in "(,=:[!&|?{};<>+-*%~^\n":
                i += 1
                classe = False
                while i < n:
                    if js[i] == "\\":
                        i += 2
                        continue
                    if js[i] == "[":
                        classe = True
                    elif js[i] == "]":
                        classe = False
                    elif js[i] == "/" and not classe:
                        break
                    i += 1
                i += 1
                fuori.append(" ")
                continue
        fuori.append(c)
        i += 1
    pulito = "".join(fuori)
    pulito = re.sub(r"\.\s*[A-Za-z_$][\w$]*", " ", pulito)
    pulito = re.sub(r"\b([A-Za-z_$][\w$]*)\s*:", lambda m: " " * (m.end() - m.start() - 1), pulito)
    dichiarati = set()
    for m in re.finditer(r"\b(?:const|let|var)\b([^;]*)", pulito):
        for parte in m.group(1).split(","):
            dichiarati.update(re.findall(r"[A-Za-z_$][\w$]*", parte.split("=")[0]))
    for m in re.finditer(r"function\s+([A-Za-z_$][\w$]*)", pulito):
        dichiarati.add(m.group(1))
    builtins = {"JSON", "Math", "Date", "Object", "Number", "String", "Boolean",
                "Array", "Set", "Map", "Promise", "RegExp", "Error", "URL",
                "Infinity", "NaN", "Intl", "Symbol", "WeakMap", "globalThis",
                "console", "fetch", "document", "window"}
    usati = set(re.findall(r"\b[A-Z][A-Z0-9_]{0,30}\b", pulito))
    return sorted(usati - dichiarati - builtins)


def test_nessuna_costante_maiuscola_usata_ma_non_dichiarata():
    # RIFIN 73: "X is not defined" nei pulsanti ✕ delle righe non tracciate.
    # Questa guardia lo avrebbe preso PRIMA che arrivasse in produzione.
    mancanti = _maiuscole_non_dichiarate(JS)
    assert not mancanti, (
        "Costanti MAIUSCOLE usate ma mai dichiarate: " + ", ".join(mancanti)
    )


def test_modifica_arrivi_wired_nellui():
    """RIFIN 74: il dettaglio del lotto in ingresso ha il pulsante Modifica
    collegato alla modale precompilata, e il salvataggio distingue nuovo
    (POST) da modifica (PUT sull'id)."""
    assert 'id="arr-modifica"' in JS, "manca il pulsante Modifica nel dettaglio arrivo"
    assert "apriFormArrivo(l)" in JS, "il pulsante non apre la modale precompilata"
    assert 'id="na-titolo"' in HTML, "il titolo della modale deve essere dinamico"
    assert '"PUT"' in JS, "salvaArrivo non distingue la modifica (PUT)"


def test_cambio_qta_prodotta_riscala_le_righe_in_proporzione():
    """RIFIN 75: cambia la quantità prodotta e le righe della proposta
    (ricetta E aggiunte) si ricalcolano in proporzione alla resa della
    ricetta. Il wiring sta tutto in app.js: qui si controlla che non
    si stacchi."""
    assert "function riscalaRigheAllaQtaProdotta" in JS, \
        "manca la funzione di ricalcolo proporzionale"
    assert 'addEventListener("change", riscalaRigheAllaQtaProdotta)' in JS, \
        "np-qta non è collegato al ricalcolo proporzionale"
    assert "NP_QTA_BASE" in JS, \
        "manca la base del ricalcolo (la resa della ricetta, u.m. canonica)"


def test_modifica_produzioni_wired_nellui():
    """RIFIN 76: full edit del verbale. Dal dettaglio produzione il pulsante
    Modifica apre il form PRECOMPILATO dal verbale, e il salvataggio fa
    PUT sul vecchio lotto interno."""
    assert 'id="prod-modifica"' in JS, "manca il pulsante Modifica nel dettaglio produzione"
    assert "function apriFormProduzioneEdit" in JS, "manca la precompilazione del verbale"
    assert "apriFormProduzioneEdit(dati)" in JS, "il pulsante non apre il form precompilato"
    assert '"/api/produzioni/" + inEdit' in JS, "salvaProduzione non distingue la modifica (PUT)"
    assert "origine_raw" in JS, "la precompilazione deve leggere l'origine vera dei consumi"


def test_download_nella_portabile_wired():
    """RIFIN 77: nella finestra portabile (pywebview) i download NON
    funzionano da soli: niente barra dei download, cosi' <a href> del
    backup, location.href degli Excel e window.open dei PDF non facevano
    nulla. Ora la UI rileva il ponte nativo e passa da quello; il wrapper
    portatile espone scarica_file (dialogo di salvataggio + apertura del
    file per la stampa). Qui si controlla che il wiring non si stacchi."""
    assert "function scaricaFilePonte" in JS, \
        "manca il ponte JS per i download della portabile"
    assert "window.pywebview.api.scarica_file" in JS, \
        "il ponte vive sotto window.pywebview.api, non su window.pywebview"
    assert "function inPortabile()" in JS, \
        "manca il rilevamento della modalita' portabile"
    # i quattro punti di download devono passare dal ponte
    assert 'scaricaFilePonte("/api/impostazioni/backup"' in JS, \
        "il backup non usa il ponte nella portabile"
    assert "inPortabile()" in JS.split("function esportaExcel")[1].split("}")[0] or \
        "await scaricaFilePonte(url" in JS, \
        "gli export Excel non usano il ponte nella portabile"
    wrapper = (Path(__file__).resolve().parent.parent / "portatile" / "registro_lotti.py").read_text(encoding="utf-8")
    assert "def scarica_file" in wrapper, "il wrapper non espone scarica_file"
    assert "js_api=Ponte()" in wrapper, "la finestra non registra il ponte (js_api)"
    assert "SAVE_DIALOG" in wrapper, "salva con il dialogo nativo, non di nascosto"


def test_copia_ricetta_wired_nellui():
    """RIFIN 79: copia ricetta. Dal dettaglio il pulsante "Copia come
    nuova" apre il form PRECOMPILATO (righe, resa, procedimento, famiglia)
    ma con prodotto LIBERO e salvataggio come ricetta NUOVA: l'originale
    resta intatta. Qui si controlla che il wiring non si stacchi."""
    assert 'id="ric-copia"' in JS, "manca il pulsante Copia come nuova nel dettaglio ricetta"
    assert "apriFormRicetta(dati, true)" in JS, "il pulsante non apre il form in modalita' copia"
    assert "function apriFormRicetta(dati, copia)" in JS, "il form non conosce la modalita' copia"
    assert '"Copia di " + dati.prodotto.nome' in JS, "il nome di destinazione non e' precompilato"
    assert "RICETTA_IN_EDIT = null" in JS, "la copia deve salvare come NUOVA ricetta (nessun edit)"
    # typo storico (RIFIN 79): la funzione si chiama renderRigheRicette,
    # con la "e": renderRigheRicetta() e' un ReferenceError che lasciava
    # il form aperto con le righe NON disegnate
    assert "renderRigheRicetta(" not in JS, "renderRigheRicetta non esiste: e' renderRigheRicette"


def test_um_ingrediente_wired_nellui():
    """RIFIN 80: nella scheda ingrediente il campo u.m. non e' piu' testo
    libero: tendina col pool dell'anagrafica (poolUmCombo) e ➕ Crea se
    l'u.m. e' nuova (creata senza lasciare la scheda e selezionata)."""
    assert "anag-um-dd" in JS, "manca la tendina u.m. nella scheda ingrediente"
    assert "creaUmDaScheda" in JS, "manca la creazione rapida u.m. dalla scheda"
    assert "onCrea: creaUmDaScheda" in JS, "la tendina u.m. non offre il piu Crea"
    assert "poolUmCombo" in JS, "la tendina u.m. non usa il pool dell'anagrafica"
    assert "unita-misura\", {\n      method: \"POST\"" in JS or \
        '"/api/anagrafiche/unita-misura"' in JS, "la creazione u.m. non chiama l'API"


def test_analisi_costi_wired_nellui():
    """RIFIN 81: il dettaglio produzione mostra l'analisi costi PER
    INGREDIENTE (quantita', prezzo unitario reale, costo, incidenza %)
    calcolata dal backend. Qui si controlla che il wiring non si stacchi,
    UI e API insieme."""
    assert "dati.analisi_costi" in JS, "il dettaglio non legge il blocco analisi_costi"
    assert "Analisi costi per ingrediente" in JS, "manca la sezione analisi costi"
    assert "incidenza" in JS, "manca la colonna incidenza"
    assert "mancanti" in JS, "l'analisi non segnala gli ingredienti senza prezzo"
    api = (Path(__file__).resolve().parent.parent / "app" / "api" /
           "produzioni.py").read_text(encoding="utf-8")
    assert "analisi_costi" in api, "l'API del dettaglio non espone analisi_costi"


def test_totale_arrivo_wired_nellui():
    """RIFIN 82: nel form arrivo Totale e Prezzo unitario sono CAMPI
    COLLEGATI (se ne riempi uno, l'altro si calcola). Il TOTALE esente IVA
    e' la fonte di verita' (il prezzo si ricava dividendo, non si tocca il
    totale) e l'IVA non entra piu' in NESSUN calcolo."""
    assert "na-totale" in JS, "manca il campo Totale nel form arrivo"
    assert "naPrezziCollegati" in JS, "manca il collegamento totale/prezzo unitario"
    assert "NA_ULTIMO_PREZZO" in JS, "il salvataggio non distingue il campo riempito a mano"
    assert "totale_iva" not in JS, "l'IVA non deve piu' comparire nei calcoli (RIFIN 82)"
    assert "na-totale" in HTML, "manca l'input Totale nella pagina arrivi"
    assert "totale: float | None = None" in \
        (Path(__file__).resolve().parent.parent / "app" / "api" /
         "arrivi.py").read_text(encoding="utf-8"), "l'API non accetta il totale"
    assert "Totale+IVA" not in \
        (Path(__file__).resolve().parent.parent / "app" / "api" /
         "esporta.py").read_text(encoding="utf-8"), "l'export Excel non deve usare l'IVA nei calcoli"


def test_stampa_etichetta_wired_nellui():
    """RIFIN 84: dal dettaglio produzione il pulsante Stampa etichetta
    apre il dialogo con i chip delle stampanti (GET /api/stampa/stampanti),
    l'anteprima PNG live (POST ?anteprima=1) e il bottone di stampa reale.
    Qui si controlla che il wiring non si stacchi, UI, API e router insieme."""
    assert 'id="prod-stampa"' in JS, "manca il pulsante Stampa nel dettaglio produzione"
    assert "overlay-stampa" in JS, "manca il dialogo di stampa nel JS"
    assert "/api/stampa/stampanti" in JS, "i chip non arrivano dall'API della stampa"
    assert "anteprima=1" in JS, "l'anteprima non passa dal POST con anteprima=1"
    assert "apriDialogoStampa(dati, l)" in JS, "il pulsante non apre il dialogo"
    assert "stampa-anteprima" in HTML, "manca il tag immagine dell'anteprima"
    assert 'id="overlay-stampa"' in HTML, "manca l'overlay della stampa"
    assert 'id="stampa-conferma"' in HTML, "manca il bottone Stampa"
    main = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
    assert "include_router(stampa.router)" in main, "il router della stampa non e' incluso"


def test_lunghezza_etichetta_wired_nellui():
    """RIFIN 85: la lunghezza del nastro si chiede dal dialogo di stampa
    (campo in mm, vuoto = automatica) e viaggia nel corpo come altezza_mm,
    con l'anteprima che si aggiorna mentre la cambi. Qui si controlla che
    il wiring non si stacchi, UI e API insieme."""
    assert 'id="stampa-lunghezza"' in HTML, "manca il campo lunghezza nel dialogo"
    assert "stampa-lunghezza" in JS, "il JS non legge il campo lunghezza"
    assert "altezza_mm" in JS, "la lunghezza non viaggia nel corpo della stampa"
    assert "function leggiLunghezzaStampa" in JS, "manca la lettura del campo lunghezza"
    assert "function corpoStampaCorrente" in JS, "il corpo della stampa non include la lunghezza"
    # la lunghezza che cambia deve RILANCIARE l'anteprima (con la pausa)
    assert 'setTimeout(aggiornaAnteprimaStampa' in JS, \
        "scrivere la lunghezza non rilancia l'anteprima"
    api = (Path(__file__).resolve().parent.parent / "app" / "stampa" / "api.py").read_text(encoding="utf-8")
    assert "altezza_mm: float | None = None" in api, "l'API non accetta la lunghezza"


def test_font_etichetta_wired_nellui():
    """RIFIN 86: la grandezza dei font si regola dal dialogo (titolo,
    ingredienti e footer separati), l'anteprima segue le prove e il
    bottone salva i PREDEFINITI della stampante nel config. Qui si
    controlla che il wiring non si stacchi, UI e API insieme."""
    for id_campo in ("stampa-font-titolo", "stampa-font-ingredienti",
                    "stampa-font-footer"):
        assert f'id="{id_campo}"' in HTML, f"manca il campo {id_campo} nel dialogo"
        assert id_campo in JS, f"il JS non tocca il campo {id_campo}"
    assert "function leggiFontStampa" in JS, "manca la lettura dei tre font"
    assert "function applicaFontDellaStampa" in JS, \
        "i campi non partono dai predefiniti della stampante scelta"
    assert "function salvaFontPredefiniti" in JS, "manca il salvataggio dei predefiniti"
    assert 'id="stampa-font-salva"' in HTML, "manca il bottone salva predefiniti"
    assert "/font" in JS, "il salvataggio non chiama il PUT del config"
    assert "font_titolo_mm" in JS, "i font non viaggiano nel corpo della stampa"
    api = (Path(__file__).resolve().parent.parent / "app" / "stampa" / "api.py").read_text(encoding="utf-8")
    assert '"/stampanti/{nome}/font"' in api, "manca l'endpoint PUT dei font"


def test_lista_ricette_scrolla_dentro_la_sua_card():
    """RIFIN 87: la lista delle ricette NON allunga la pagina: scrolla
    dentro la sua card con l'intestazione fissa, così il dettaglio della
    ricetta cliccata apre accanto e non in fondo alla pagina. Il dettaglio
    scorre dentro la card come tutte le altre schede. Qui si controlla
    che le regole non si stacchino dal CSS."""
    css = (UI / "style.css").read_text(encoding="utf-8")
    assert "#tabella-ricette" in css and "max-height: 55vh" in css, \
        "la lista delle ricette non scrolla dentro la sua card"
    assert "#tabella-ricette th" in css and "sticky" in css, \
        "l'intestazione della lista non resta fissa mentre scorri"
    assert "#dettaglio-ricetta-testo" in css and "70vh" in css, \
        "il dettaglio ricetta non scrolla dentro la sua card"


def test_senso_stampa_wired_nellui():
    """RIFIN 88: il senso della scritta si sceglie dal dialogo (normale o
    ruotata di 90 gradi), l'anteprima segue e il valore viaggia col
    corpo della stampa e coi predefiniti della stampante. Qui si
    controlla che il wiring non si stacchi, UI e API insieme."""
    assert 'id="stampa-senso"' in HTML, "manca il selettore del senso nel dialogo"
    assert 'value="ruotata"' in HTML, "manca l'opzione ruotata nel selettore"
    assert 'value="ruotata-inversa"' in HTML, \
        "RIFIN 92: manca l'opzione ruotata-inversa nel selettore"
    assert 'senso: $("stampa-senso").value' in JS, \
        "il senso scelto non viaggia nel corpo della stampa"
    assert "applicaFontDellaStampa(STAMPA_LISTA" in JS or \
        "cfg.senso" in JS, "il senso non parte dai predefiniti della stampante"
    assert 'addEventListener("change", aggiornaAnteprimaStampa)' in JS, \
        "cambiare il senso non rilancia l'anteprima"
    api = (Path(__file__).resolve().parent.parent / "app" / "stampa" / "api.py").read_text(encoding="utf-8")
    assert "senso: str | None = None" in api, "l'API non accetta il senso"


def test_copie_stampa_wired_nellui():
    """RIFIN 94: il numero di copie si sceglie nel dialogo e viaggia
    nell'URL della stampa (?copie=N): l'anteprima resta una, le copie
    contano quando si preme Stampa. UI, JS e API insieme."""
    assert 'id="stampa-copie"' in HTML, "manca il campo copie nel dialogo"
    assert 'min="1" max="50"' in HTML, "manca il limite del campo copie"
    assert "leggiCopieStampa" in JS, "manca la lettura del campo copie"
    assert '"&copie=" + encodeURIComponent(copie)' in JS, \
        "le copie non viaggiano nell'URL della stampa"
    assert '$("stampa-copie").value = 1' in JS, \
        "aprendo il dialogo le copie non ripartono da 1"
    api = (Path(__file__).resolve().parent.parent / "app" / "stampa" / "api.py").read_text(encoding="utf-8")
    assert "copie: int = Query(1)" in api, "l'API non accetta le copie"
    assert "copie=copie" in api, "l'API non passa le copie all'adapter"


def test_testo_etichetta_editabile_wired_nellui():
    """RIFIN 90: il dialogo di stampa non riguarda solo nastro e font:
    il TESTO si edita (prodotto, ingredienti, allergeni, lotto, date,
    conservazione), precompilato dal verbale, con l'anteprima che segue
    le correzioni. Qui si controlla che il wiring non si stacchi."""
    for id_campo in ("stampa-nome", "stampa-ingredienti", "stampa-allergeni",
                     "stampa-lotto", "stampa-data-prod", "stampa-data-scad",
                     "stampa-conservazione"):
        assert f'id="{id_campo}"' in HTML, f"manca il campo {id_campo} nel dialogo"
        assert id_campo in JS, f"il JS non tocca il campo {id_campo}"
    assert "function leggiTestoStampa" in JS, \
        "il corpo della stampa non nasce dai campi del dialogo"
    assert 'join("\\n")' in JS, \
        "gli ingredienti non si precompilano uno per riga"
    assert "leggiTestoStampa()" in JS, \
        "anteprima e stampa non partono dal testo editato"


def test_dosi_ricetta_come_scritte_e_toggle_g_kg_wired_nellui():
    """RIFIN 96c: il dettaglio ricetta mostra le dosi COME LE HAI SCRITTE
    (dose_qta + dose_um, RIFIN 51: l'acqua scritta in kg non torna più
    fuori in lt) e il toggle g/kg riconduce le righe di peso all'unità
    scelta. Il wiring si controlla ai DUE capi: la logica deve calcolare
    la dose e la UI deve usarla, non la quantità canonica."""
    logica = (Path(__file__).resolve().parent.parent / "app" / "logic" / "ricette.py").read_text(encoding="utf-8")
    assert 'r["dose_qta"]' in logica and 'r["dose_um"]' in logica, \
        "dettaglio_ricetta non calcola la dose come scritta"
    assert "RICETTA_UM_VISUAL" in JS, "manca la modalità di vista delle dosi"
    assert "doseRigaRicetta" in JS, "la UI non legge dose_qta/dose_um"
    assert "fattoreRiga(r.um, RICETTA_UM_VISUAL, r.densita)" in JS, \
        "il toggle g/kg non converte via um/densità"
    for id_toggle in ("ric-um-scritta", "ric-um-g", "ric-um-kg"):
        assert id_toggle in JS, "manca il bottone " + id_toggle + " nel dettaglio"
    # la riga del dettaglio NON mostra più la quantità canonica col suo um:
    # il vecchio rendering ('</span><b>' + quantita + um) è sostituito dalla dose
    assert "</span><b>\" + fmt(r.quantita) + \" \" + esc(r.um || \"\") + \"</b></div>" not in JS, \
        "il dettaglio ricetta mostra ancora la quantità canonica, non la dose scritta"


def test_salva_ricetta_spedisce_la_dose_come_scritta_rifin96d():
    """RIFIN 96d: il payload della ricetta manda la quantità nella u.m.
    SCRITTA ('500' + 'g'), non quella canonica già convertita: il backend
    riconverte una volta sola (prima la riconvertiva due e i 500 g di una
    farina in kg si salvavano mezzo grammo)."""
    assert "quantita: f ? r.qta / f : r.qta" in JS, \
        "la dose non viene riportata nella u.m. scelta prima del salvataggio"
    assert "um: f ? r.umSel : null" in JS, \
        "la u.m. viaggia solo quando è davvero convertibile"
    # il vecchio giro (quantità canonica + um scritta insieme) è sparito
    assert "quantita: r.qta,\n          // RIFIN 51" not in JS


def test_magazzino_ricerca_e_slot_wired_nellui():
    """RIFIN 97: il magazzino ha la sua casella di ricerca (prodotto, marca,
    lotto: filtra le TRE card insieme ai chip, senza rifetch), le tre card
    sono SLOT compatti che scrollano DENTRO, e la scheda di dettaglio apre
    SOTTO le card: il pannello laterale fisso per il magazzino è tolto."""
    assert 'id="cerca-magazzino"' in HTML, "manca la casella di ricerca nel magazzino"
    assert "MAG_TESTO" in JS, "manca la ricerca libera del magazzino"
    assert '$("cerca-magazzino").addEventListener("input"' in JS, \
        "digitare non rifiltra le card"
    # la ricerca entra in TUTTE e TRE le card
    assert "magCoincide(s.nome)" in JS                 # Da ordinare
    assert "magCoincide(r.prodotto, r.marca, r.codice_lotto)" in JS   # Esauriti
    assert "magCoincide(g.s.nome, ...g.marche.map" in JS   # Giacenze
    # la scheda apre SOTTO: il vecchio guard del pannello laterale è via
    assert 'getComputedStyle($("dettaglio-magazzino"))' not in JS, \
        "la scheda del magazzino ha ancora il guard del pannello laterale"
    css = (UI / "style.css").read_text(encoding="utf-8")
    i = css.find("@media (min-width: 1400px)")
    blocco = css[i:] if i >= 0 else ""
    assert "#dettaglio-magazzino" not in blocco, \
        "la scheda del magazzino è ancora nel pannello laterale fisso"
    # le tre card sono slot a scroll interno
    assert "#mag-da-ordinare, #tabella-magazzino, #mag-esauriti" in css, \
        "le tre card del magazzino non sono slot"
    assert "max-height: min(420px, 60vh); overflow: auto;" in css, \
        "gli slot del magazzino non scrollano dentro"
    assert "#mag-esauriti thead th" in css, \
        "l'intestazione delle tabelle non resta ferma dentro lo slot"


def test_magazzino_azzera_e_ripristina_diretti_dalle_righe_rifin97b():
    """RIFIN 97b: l'azzeramento della residua e il ripristino si fanno
    anche DIRETTAMENTE dalle righe (prima solo nella scheda del lotto,
    a tre clic di profondità): bottone "0" su ogni lotto del pannello
    "Lotti in giacenza", "↩" sulle righe AZZERATE di "Esauriti". I lotti
    chiusi dalle produzioni restano non ripristinabili."""
    # bottone 0 su ogni riga lotto del pannello (e la mappa per la conferma)
    assert "data-azzera='" in JS, "manca il bottone di azzeramento sulla riga"
    assert "MAG_LOTTI_RIGA[l.id] = { ...l, um }" in JS, \
        "la conferma non ha i dati della riga (codice, residua, u.m.)"
    assert '$("dettaglio-magazzino-testo").addEventListener("click", async e =>' in JS
    assert 'closest("button[data-azzera]")' in JS, \
        "il clic sul bottone 0 non azzera"
    # bottone ↩ solo sulle righe AZZERATE di Esauriti
    assert "data-ripristina=\"" in JS, \
        "manca il bottone di ripristino sulla riga di Esauriti"
    assert "r.come === \"azzerato\"" in JS, \
        "il ripristino di riga è offerto anche ai lotti chiusi dalle produzioni"
    assert 'closest("button[data-ripristina]")' in JS
    # la conferma del ripristino dice QUANTO torna (foto pre-azzeramento)
    assert "l.residua_pre_azzeramento != null" in JS
    # il refresh dopo l'operazione è quello giusto (sezioni da ricalcolare)
    assert "function aggiornaDopoAzzeramento()" in JS and \
        "aggiornaDopoAzzeramento();" in JS


def test_arrivi_ricerca_per_data_arrivo_rifin97c():
    """RIFIN 97c: negli Arrivi si può restringere la lista (e l'Excel)
    a un intervallo di DATE DI ARRIVO, estremi inclusi. Due input data
    dal/al accanto agli altri filtri; il server valida e rifiuta dal > al
    con un messaggio chiaro (422)."""
    from pathlib import Path
    html = (UI / "index.html").read_text()
    api_arrivi = Path("app/api/arrivi.py").read_text()
    api_esporta = Path("app/api/esporta.py").read_text()

    # i due input data nella barra dei filtri degli Arrivi
    assert 'id="fil-dal"' in html and 'type="date"' in html, \
        "manca l'input data \"dal\" nella barra degli Arrivi"
    assert 'id="fil-al"' in html, "manca l'input data \"al\""

    # il frontend li manda all'API e reagisce al cambio (insieme agli
    # altri filtri, non alla digitazione)
    assert 'dal: $("fil-dal").value' in JS and 'al: $("fil-al").value' in JS
    assert '"fil-dal", "fil-al"' in JS, \
        "i due input data non fanno ricaricare la lista"
    # il messaggio del server (422) arriva all'utente, non un generico HTTP
    assert 'await risposta.json();' in JS or ".json()" in JS
    # l'Excel esporta con lo stesso filtro attivo
    assert '"&dal=" + encodeURIComponent($("fil-dal").value)' in JS and \
        '"&al=" + encodeURIComponent($("fil-al").value)' in JS

    # il backend filtra su li.data_arrivo e valida le date
    assert "valida_date_arrivo" in api_arrivi and \
        "from ..logic.arrivi import" in api_arrivi
    assert "li.data_arrivo >= ?" in api_arrivi and \
        "li.data_arrivo <= ?" in api_arrivi
    assert "HTTPException(422, str(e))" in api_arrivi
    # l'export passa dal/al alla stessa query degli arrivi
    assert "_arrivi_api(testo, fornitore_id, prodotto_id, finestra," \
        in api_esporta and "dal, al)[\"righe\"]" in api_esporta, \
        "l'Excel non riceve il filtro per data"
