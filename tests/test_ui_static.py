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
