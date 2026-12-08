"""Collaudo del modulo di stampa (RIFIN 84): template, adapter, config, API.

Le stampanti vere qui non servono e neanche le librerie: i test girano
SU QUALUNQUE PC (con o senza Pillow / fastapi / brother_ql) verificando
di volta in volta il comportamento GIUSTO per quell'ambiente: dove la
libreria c'è si collauda il risultato (PNG valido, larghezza nastro),
dove manca si collauda l'ERRORE CHIARO che l'utente deve vedere, mai
una traceback.

Nota sul runner di progetto (runner_mirror.py): non ha fastapi né gli
skip di pytest → qui niente tmp_path/monkeypatch/importorskip; i test
dell'API girano solo dove fastapi c'è, e il CABLAGGIO dell'API si
verifica comunque da fermo (lettura dei sorgenti), come fa da sempre
test_api_static.py.
"""
import importlib.util
import io
import sys
import tempfile
from pathlib import Path

import pytest

from app.stampa.adapters import (ADATTATORI, BrotherAdapter, DymoAdapter,
                                 ErroreStampante)
from app.stampa.config import leggi_stampanti, salva_font_stampante
from app.stampa.template import (EtichettaIngredienti, _altezza_px, _data_it,
                                 _font_mm, _senso)

PIL_PRESENTE = importlib.util.find_spec("PIL") is not None
FASTAPI_PRESENTE = importlib.util.find_spec("fastapi") is not None
BROTHER_QL_PRESENTE = importlib.util.find_spec("brother_ql") is not None

_RADICE = Path(__file__).resolve().parent.parent
CONFIG_ESEMPIO = _RADICE / "config" / "stampanti.example.toml"
STAMPA_DIR = _RADICE / "app" / "stampa"

if FASTAPI_PRESENTE:
    from fastapi import HTTPException

    import app.stampa.config as config_mod
    from app.stampa.api import EtichettaIn, FontIn, salva_font, stampa_etichetta


class _ImmagineFinta:
    """Basta un'immagine che sappia salvarsi: gli adapter qui si collaudano
    sugli errori, non sulla grafica."""
    width = 100
    height = 100

    def convert(self, modo):
        return self

    def save(self, percorso, formato, **kwargs):
        pass


def _etichetta(altezza_mm=None, font_titolo_mm=None,
               font_ingredienti_mm=None, font_footer_mm=None, senso=None):
    return EtichettaIn(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento", "Uova", "Zucchero", "Latte"],
        allergeni=["frumento", "latte"],
        codice_lotto="BIG-20261203-01",
        data_produzione="2026-12-03",
        data_scadenza="2026-12-10",
        conservazione="Frigo",
        altezza_mm=altezza_mm,   # RIFIN 85: lunghezza fissa o automatica
        font_titolo_mm=font_titolo_mm,             # RIFIN 86: font per parte
        font_ingredienti_mm=font_ingredienti_mm,
        font_footer_mm=font_footer_mm,
        senso=senso)                                # RIFIN 88: verso della scritta


def _usa_config(contenuto):
    """Punta il modulo su un config provvisorio e torna il vecchio
    percorso: PERCORSO_CONFIG è l'unico stato globale del modulo."""
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text(contenuto, encoding="utf-8")
    vecchio = config_mod.PERCORSO_CONFIG
    config_mod.PERCORSO_CONFIG = percorso
    return vecchio


# ---- config -------------------------------------------------------------


def test_config_example_ha_le_due_stampanti():
    stampanti = {s["nome"]: s for s in leggi_stampanti(CONFIG_ESEMPIO)}
    assert set(stampanti) == {"brother-ufficio", "dymo-banco"}
    brother = stampanti["brother-ufficio"]
    assert brother["marca"] == "brother"
    assert brother["modello"] == "QL-700"
    assert brother["canale"] == "auto"   # RIFIN 96: scoperta automatica
    assert brother["larghezza_mm"] == 62.0     # nastro DK-22205
    assert brother["px_per_mm"] == 11.25
    dymo = stampanti["dymo-banco"]
    assert dymo["marca"] == "dymo"
    assert dymo["coda"] == "DYMO LabelWriter 450"
    assert dymo["larghezza_mm"] == 57.0
    assert dymo["px_per_mm"] == 11.81          # 300 dpi


def test_config_mancente_lista_vuota_l_app_parte_lo_stesso():
    inesistente = Path(tempfile.mkdtemp()) / "stampanti.toml"
    assert leggi_stampanti(inesistente) == []


def test_parser_minimale_legge_il_nostro_toml():
    """Python senza tomllib (< 3.11) ha il parser di ripiego: le stesse
    sezioni e chiavi, i numeri arrivano come stringhe e si convertono."""
    from app.stampa.config import _toml_minimale
    dati = _toml_minimale(
        '[stampanti.p]\nmarca = "brother"\nlarghezza_mm = 62.0\n'
        "# un commento\npx_per_mm = 11.25\n")
    sezione = dati["stampanti"]["p"]
    assert sezione["marca"] == "brother"
    assert float(sezione["larghezza_mm"]) == 62.0


# ---- template (il disegno vero serve Pillow) ----------------------------


def test_template_normalizza_i_dati_in_entrata():
    etichetta = EtichettaIngredienti(
        nome_prodotto="  Bignè alla crema  ",
        ingredienti=[" Farina di frumento ", "", "Latte"],
        allergeni=["  LATTE  ", "frumento"],
        codice_lotto=" BIG-20261203-01 ",
        conservazione="   ")
    assert etichetta.nome_prodotto == "Bignè alla crema"
    assert etichetta.ingredienti == ["Farina di frumento", "Latte"]
    assert etichetta.allergeni == {"latte", "frumento"}
    assert etichetta.codice_lotto == "BIG-20261203-01"
    assert etichetta.conservazione is None          # spazi = assenza
    assert etichetta.larghezza_mm == 62.0           # default: nastro Brother
    assert etichetta.px_per_mm == 11.25


def test_data_iso_in_data_italiana_per_il_footer():
    assert _data_it("2026-12-03") == "03/12/2026"
    assert _data_it(None) is None
    assert _data_it("sporca") == "sporca"   # meglio brutta che niente


# ---- lunghezza del nastro (RIFIN 85) -------------------------------------


def test_lunghezza_automatica_quanto_il_contenuto():
    """Senza altezza_mm il nastro è continuo: l'etichetta è lunga quanto
    serve il testo, il valore calcolato dal render passa tale e quale."""
    assert _altezza_px(410, None, 11.25) == 410


def test_lunghezza_fissa_convertita_in_pixel():
    """I millimetri chiesti dall'utente diventano pixel col passo della
    stampante (11.25 px/mm sulla Brother QL-700)."""
    assert _altezza_px(410, 120.0, 11.25) == 1350
    assert _altezza_px(410, 80.0, 11.81) == 945    # Dymo 300 dpi


def test_lunghezza_fissa_troppo_corta_dice_quanti_mm_servono():
    """Mai testo tagliato via: se il contenuto occupa 100 mm e l'utente
    chiede 50 mm, l'errore dice quanti ne servono davvero."""
    try:
        _altezza_px(1125, 50.0, 11.25)
    except ValueError as e:
        assert "non basta" in str(e) and "100" in str(e)
    else:
        raise AssertionError("troppo corta doveva dare ValueError")


def test_lunghezza_fuori_limiti_errore_chiaro():
    """Sotto i 20 mm non ci sta nemmeno il footer, sopra il metro è un
    typo nel campo: entrambi si fermano PRIMA di stampare nastro sprecato."""
    for sbagliata, parola in ((5.0, "corta"), (2000.0, "lunga")):
        try:
            _altezza_px(10, sbagliata, 11.25)
        except ValueError as e:
            assert parola in str(e)
        else:
            raise AssertionError("fuori limiti doveva dare ValueError")


def test_lunghezza_sporca_errore_chiaro():
    """Il campo è dell'utente: una parola al posto dei millimetri dà un
    messaggio che spiega come si compila, non una traceback."""
    try:
        _altezza_px(10, "cinquantaaa", 11.25)
    except ValueError as e:
        assert "Lunghezza non valida" in str(e)
    else:
        raise AssertionError("valore sporco doveva dare ValueError")


def test_template_accetta_la_lunghezza_chiesta():
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento"],
        allergeni=["frumento"],
        codice_lotto="BIG-20261203-01",
        altezza_mm=90.0)
    assert etichetta.altezza_mm == 90.0


def test_render_lunghezza_fissa_rispettata_o_errore_chiaro():
    """Con Pillow: l'immagine è ESATTAMENTE lunga quanto chiesto (e se il
    contenuto non ci sta, errore: mai etichette tagliate). Senza Pillow
    vale l'errore chiaro del test di render."""
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento", "Uova"],
        allergeni=["frumento"],
        codice_lotto="BIG-20261203-01",
        altezza_mm=120.0)
    if PIL_PRESENTE:
        assert etichetta.render().size[1] == 1350   # 120 mm × 11.25
        etichetta.altezza_mm = 20.0                  # troppo corta: errore
        with pytest.raises(ValueError, match="non basta"):
            etichetta.render()
    else:
        with pytest.raises(RuntimeError, match="Pillow"):
            etichetta.render()


# ---- grandezza dei font, separata per parte (RIFIN 86) -------------------


def test_font_mm_puro_valori_validi_e_sporchi():
    """_font_mm è il portiere dei font: numeri buoni passano, tutto il
    resto (niente, zero, negativi, parole) ripiega sul default così su
    un typo nel config resta un'etichetta leggibile."""
    assert _font_mm(2.5, 3.1) == 2.5
    assert _font_mm("4", 3.1) == 4.0        # il parser minimale dà stringhe
    assert _font_mm(None, 3.1) == 3.1
    assert _font_mm(0, 3.1) == 3.1
    assert _font_mm(-2.0, 3.1) == 3.1
    assert _font_mm("sporca", 3.1) == 3.1


def test_template_accetta_i_font_separati_per_parte():
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento"],
        allergeni=["frumento"],
        codice_lotto="BIG-20261203-01",
        font_titolo_mm=4.0, font_ingredienti_mm=2.5, font_footer_mm=2.2)
    assert etichetta.font_titolo_mm == 4.0
    assert etichetta.font_ingredienti_mm == 2.5
    assert etichetta.font_footer_mm == 2.2


def test_template_font_assenti_o_assurdi_ripiega_nei_default():
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè", ingredienti=["Farina"], allergeni=[],
        codice_lotto="BIG-20261203-01",
        font_titolo_mm=None, font_ingredienti_mm=0, font_footer_mm="sporca")
    assert etichetta.font_titolo_mm == 2.8
    assert etichetta.font_ingredienti_mm == 2.0   # zero = default, non invisibile
    assert etichetta.font_footer_mm == 1.9


def test_config_example_dichiara_i_font_di_ogni_stampante():
    stampanti = {s["nome"]: s for s in leggi_stampanti(CONFIG_ESEMPIO)}
    for s in stampanti.values():
        assert s["font_titolo_mm"] == 2.8
        assert s["font_ingredienti_mm"] == 2.0
        assert s["font_footer_mm"] == 1.9


def test_config_senza_chiavi_font_riprende_i_default():
    """Il config di Nicolas nasce PRIMA di questa RIFIN: chi non ha le
    chiavi font stampa uguale a ieri (i default collaudati)."""
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text('[stampanti.brother-ufficio]\nmarca = "brother"\n',
                        encoding="utf-8")
    s = leggi_stampanti(percorso)[0]
    assert s["font_titolo_mm"] == 2.8
    assert s["font_ingredienti_mm"] == 2.0
    assert s["font_footer_mm"] == 1.9


def test_salva_font_aggiorna_le_chiavi_lasciando_il_resto():
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text(
        '# il mio commento da non perdere\n'
        '[stampanti.brother-ufficio]\n'
        'marca = "brother"\n'
        'font_titolo_mm = 3.1\n'
        'font_ingredienti_mm = 2.0\n'
        '\n[stampanti.dymo-banco]\nmarca = "dymo"\n',
        encoding="utf-8")
    ok = salva_font_stampante("brother-ufficio", 4.2, 2.8, 2.1,
                             percorso=percorso)
    assert ok
    testo = percorso.read_text(encoding="utf-8")
    assert "# il mio commento da non perdere" in testo, \
        "il salvataggio ha riscritto tutto il file: persi i commenti"
    assert '[stampanti.dymo-banco]' in testo            # l'altra sezione resta
    s = {x["nome"]: x for x in leggi_stampanti(percorso)}["brother-ufficio"]
    assert s["font_titolo_mm"] == 4.2                   # aggiornate in posto
    assert s["font_ingredienti_mm"] == 2.8
    assert s["font_footer_mm"] == 2.1                   # aggiunta al volo


def test_salva_font_aggiunge_le_chiavi_a_una_sezione_minimale():
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text('[stampanti.brother-ufficio]\nmarca = "brother"\n',
                        encoding="utf-8")
    assert salva_font_stampante("brother-ufficio", 3.5, 2.2, 2.0,
                                percorso=percorso)
    s = leggi_stampanti(percorso)[0]
    assert (s["font_titolo_mm"], s["font_ingredienti_mm"],
            s["font_footer_mm"]) == (3.5, 2.2, 2.0)


def test_salva_font_rifiuta_stampante_sconosciuta_o_file_mancante():
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text('[stampanti.brother-ufficio]\nmarca = "brother"\n',
                        encoding="utf-8")
    assert not salva_font_stampante("fantasma", 3.0, 2.0, 1.9,
                                    percorso=percorso)
    inesistente = Path(tempfile.mkdtemp()) / "altro.toml"
    assert not salva_font_stampante("brother-ufficio", 3.0, 2.0, 1.9,
                                    percorso=inesistente)


# ---- senso della scritta sul nastro (RIFIN 88) ----------------------------


def test_senso_puro_normale_o_ruotata():
    """_senso è il portiere del verso: 'normale' e 'ruotata' passano (con
    le maiuscole libere), tutto il resto ricade nel senso collaudato."""
    assert _senso("ruotata") == "ruotata"
    assert _senso("RUOTATA") == "ruotata"
    assert _senso("normale") == "normale"
    assert _senso(None) == "normale"
    assert _senso("") == "normale"
    assert _senso("di traverso") == "normale"   # valori inventati: no
    # RIFIN 92: il secondo verso della ruotata passa pure
    assert _senso("ruotata-inversa") == "ruotata-inversa"
    assert _senso("RUOTATA-INVERSA") == "ruotata-inversa"
    assert _senso("ruotata_inversa") == "ruotata-inversa"
    assert _senso("inversa") == "ruotata-inversa"
    assert _senso("270") == "ruotata-inversa"


def test_template_accetta_il_senso_della_scritta():
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè", ingredienti=["Farina"], allergeni=[],
        codice_lotto="BIG-20261203-01", senso="ruotata")
    assert etichetta.senso == "ruotata"
    # RIFIN 92: anche l'altro verso della ruotata
    gira = EtichettaIngredienti(
        nome_prodotto="Bignè", ingredienti=["Farina"], allergeni=[],
        codice_lotto="BIG-20261203-01", senso="ruotata-inversa")
    assert gira.senso == "ruotata-inversa"
    # un senso sporco non rompe: si stampa dritto come sempre
    sporca = EtichettaIngredienti(
        nome_prodotto="Bignè", ingredienti=["Farina"], allergeni=[],
        codice_lotto="BIG-20261203-01", senso="storto")
    assert sporca.senso == "normale"


def test_config_legge_il_senso_con_i_riepieghi():
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text(
        '[stampanti.a]\nmarca = "brother"\nsenso = "ruotata"\n'
        '[stampanti.b]\nmarca = "brother"\nsenso = "Normale"\n'
        '[stampanti.c]\nmarca = "brother"\nsenso = "inventato"\n'
        '[stampanti.d]\nmarca = "brother"\n'
        '[stampanti.e]\nmarca = "brother"\nsenso = "ruotata-inversa"\n',
        encoding="utf-8")
    sensi = {s["nome"]: s["senso"] for s in leggi_stampanti(percorso)}
    assert sensi["a"] == "ruotata"
    assert sensi["b"] == "normale"
    assert sensi["c"] == "normale"    # sporco = il senso collaudato
    assert sensi["d"] == "normale"   # assente = il senso collaudato
    assert sensi["e"] == "ruotata-inversa"   # RIFIN 92: l'altro verso


def test_config_example_dichiara_il_senso_normale():
    stampanti = {s["nome"]: s for s in leggi_stampanti(CONFIG_ESEMPIO)}
    for s in stampanti.values():
        assert s["senso"] == "normale"


def test_salva_font_scrive_anche_il_senso_quando_chiesto():
    percorso = Path(tempfile.mkdtemp()) / "stampanti.toml"
    percorso.write_text('[stampanti.brother-ufficio]\nmarca = "brother"\n',
                        encoding="utf-8")
    # senza senso: la chiave NON compare (non toccata)
    assert salva_font_stampante("brother-ufficio", 3.0, 2.0, 1.9,
                                percorso=percorso)
    assert "senso" not in percorso.read_text(encoding="utf-8")
    # col senso: viene scritto e si rilegge (quoted, mica nudo)
    assert salva_font_stampante("brother-ufficio", 3.0, 2.0, 1.9,
                                percorso=percorso, senso="ruotata")
    testo = percorso.read_text(encoding="utf-8")
    assert 'senso = "ruotata"' in testo
    assert leggi_stampanti(percorso)[0]["senso"] == "ruotata"
    # RIFIN 92: anche l'altro verso si salva e si rilegge
    assert salva_font_stampante("brother-ufficio", 3.0, 2.0, 1.9,
                                percorso=percorso, senso="inversa")
    testo = percorso.read_text(encoding="utf-8")
    assert 'senso = "ruotata-inversa"' in testo
    assert leggi_stampanti(percorso)[0]["senso"] == "ruotata-inversa"
    # un senso sporco salvato ricade in normale, come in lettura
    assert salva_font_stampante("brother-ufficio", 3.0, 2.0, 1.9,
                                percorso=percorso, senso="storto")
    assert leggi_stampanti(percorso)[0]["senso"] == "normale"


def test_ruotata_automatica_il_testo_va_a_capo_da_solo():
    """RIFIN 89: nel senso ruotato con lunghezza automatica la misura
    delle righe la trova il template DA SOLO (parte dal nastro e allarga
    finché la pila delle righe non sta nella larghezza): l'utente non
    calcola niente. Qui si controlla che la ricerca non si stacchi."""
    sorgente = (STAMPA_DIR / "template.py").read_text(encoding="utf-8")
    assert "RIFIN 89" in sorgente, \
        "manca il ritrovamento automatico della lunghezza delle righe"
    assert "while budget_px <= nastro_px" in sorgente, \
        "manca il ciclo che allarga le righe finché il testo non sta"
    assert "vada a capo da solo" in sorgente or "va a capo da solo" in sorgente, \
        "manca la regola: il testo va a capo da solo"


def test_lunghezza_automatica_ruotata_segue_il_testo():
    """RIFIN 93: la lunghezza AUTOMATICA del senso ruotato segue la riga
    di TESTO più lunga, non il budget di a-capo. Il budget cresce a
    scatti del 30% e i separatori riempiono tutta la larghezza: per
    misurare solo il testo serve disegnarlo SENZA separatori. Qui si
    collauda il cablaggio (il render vero gira con Pillow sul PC)."""
    import inspect
    firma = inspect.signature(EtichettaIngredienti._disegna_contenuto)
    assert "separatori" in firma.parameters, \
        "manca il interruttore dei separatori nella misura del testo"
    assert firma.parameters["separatori"].default is True
    sorgente = inspect.getsource(EtichettaIngredienti)
    assert "_misura_testo" in sorgente, \
        "manca la misura del testo senza separatori (RIFIN 93)"
    assert sorgente.count("if separatori:") == 2, \
        "i due separatori devono obbedire all'interruttore"


def test_render_ruotata_gira_la_scritta_o_errore_chiaro():
    """Con Pillow: nel senso ruotato l'immagine esce LARGA come il nastro
    (la pila delle righe sta nei 62 mm) e LUNGA quanto chiesto (o la riga
    più lunga in automatico). Se le righe non stanno nella larghezza del
    nastro, errore che spiega il rimedio: mai etichette tagliate."""
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento", "Uova"],
        allergeni=["frumento"],
        codice_lotto="BIG-20261203-01",
        altezza_mm=120.0, senso="ruotata")
    if PIL_PRESENTE:
        nastro_px = int(round(62.0 * 11.25))
        img = etichetta.render()
        assert img.size[0] == nastro_px        # largo COME IL NASTRO
        assert img.size[1] == 1350             # lungo quanto chiesto
        # automatico: la striscia è lunga la riga più lunga, non il budget
        auto = EtichettaIngredienti(
            nome_prodotto="Bignè", ingredienti=["Farina"],
            allergeni=[], codice_lotto="BIG-1", senso="ruotata").render()
        assert auto.size[0] == nastro_px
        assert auto.size[1] < 2 * nastro_px    # tagliata all'inchiostro
        # RIFIN 93: lunga come la riga di TESTO più lunga (i separatori
        # non contano: riempiono tutto il budget), niente nastro bianco
        assert auto.size[1] < nastro_px
        # RIFIN 89: colpo pieno e font grandi: il testo va a capo DA SOLO,
        # le righe si allargano finché la pila non sta nella larghezza:
        # prima quest'etichetta dava ERRORE, ora esce e basta
        piena = EtichettaIngredienti(
            nome_prodotto="Bignè",
            ingredienti=["Farina di frumento tipo 00"] * 12,
            allergeni=[], codice_lotto="BIG-1",
            font_titolo_mm=6.0, font_ingredienti_mm=6.0,
            font_footer_mm=6.0, senso="ruotata")
        img_piena = piena.render()
        assert img_piena.size[0] == nastro_px     # larga come il nastro
        assert img_piena.size[1] > nastro_px     # righe allargate a dovere
        # impossibile DAVVERO: troppi ingredienti e font enormi, nemmeno
        # con righe lunghissime la pila sta nei 62 mm: errore chiaro
        gonfia = EtichettaIngredienti(
            nome_prodotto="Bignè",
            ingredienti=["Farina di frumento tipo 00"] * 60,
            allergeni=[], codice_lotto="BIG-1",
            font_titolo_mm=8.0, font_ingredienti_mm=8.0,
            font_footer_mm=8.0, senso="ruotata")
        with pytest.raises(ValueError, match="non sta"):
            gonfia.render()
    else:
        with pytest.raises(RuntimeError, match="Pillow"):
            etichetta.render()


def test_allergeni_in_evidenza_anche_dentro_i_nomi():
    """La regola del progetto: l'allergene si evidenzia pure DENTRO un nome
    più lungo ('frumento' → 'FARINA DI FRUMENTO') e le quantità NON si
    mostrano: nei segmenti ci sono solo nomi e virgole."""
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento", "Uova", "Zucchero", "Latte"],
        allergeni=["frumento", "latte"],
        codice_lotto="BIG-20261203-01")
    segmenti = etichetta.segmenti_ingredienti()
    assert ("FARINA", True) in segmenti     # l'ingrediente che CONTIENE
    assert ("FRUMENTO", True) in segmenti  # l'allergene va in maiuscolo
    assert ("Uova", False) in segmenti      # chi non è allergene resta com'è
    assert ("Zucchero", False) in segmenti
    assert ("LATTE", True) in segmenti
    assert segmenti.count((",", False)) == 3   # separatori, niente quantità


def test_render_png_valido_o_errore_chiaro():
    """Con Pillow: un PNG VERO largo come il nastro. Senza: l'errore dice
    COME si risolve (python -m pip install Pillow), non una traceback."""
    etichetta = EtichettaIngredienti(
        nome_prodotto="Bignè alla crema",
        ingredienti=["Farina di frumento", "Uova"],
        allergeni=["frumento"],
        codice_lotto="BIG-20261203-01",
        data_produzione="2026-12-03", data_scadenza="2026-12-10")
    if PIL_PRESENTE:
        png = etichetta.png()
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert etichetta.render().size[0] == int(round(62.0 * 11.25))
    else:
        with pytest.raises(RuntimeError, match="Pillow"):
            etichetta.render()


# ---- adapter ------------------------------------------------------------


def test_le_marche_registrate_sono_due():
    assert set(ADATTATORI) == {"brother", "dymo"}


def test_brother_da_sempre_errore_chiaro():
    """Senza brother_ql l'errore dice come installarla; con la libreria
    (e l'immagine finta) non si stampa niente comunque: ErroreStampante."""
    try:
        BrotherAdapter().stampa(_ImmagineFinta())
    except ErroreStampante as e:
        if not BROTHER_QL_PRESENTE:
            assert "brother_ql" in str(e)
    else:
        raise AssertionError("senza stampante collegata doveva dare ErroreStampante")


def test_brother_canale_inventato_rifiutato_subito():
    """RIFIN 95: i backend di brother_ql sono solo pyusb / linux_kernel /
    network. Il vecchio 'printer://Brother QL-700' non esiste: si rifiuta
    PRIMA di toccare la stampante, con la lista dei validi. Serve la
    libreria per arrivarci: dove manca, l'errore d'installazione lo copre
    l'altro test."""
    if not BROTHER_QL_PRESENTE:
        return
    with pytest.raises(ErroreStampante, match="ackend"):
        BrotherAdapter(canale="printer://Brother QL-700").stampa(
            _ImmagineFinta())


def test_brother_canale_auto_di_default():
    """RIFIN 96: il canale di default è "auto" (scoperta automatica,
    uguale su Windows e Linux): senza toccare stampanti.toml si passa da
    un sistema all'altro."""
    assert BrotherAdapter().canale == "auto"
    assert BrotherAdapter(canale="").canale == "auto"


def test_brother_scoperta_auto_cablaggio_rifin96():
    """RIFIN 96: il canale "auto" SCOPRE la stampante collegata con
    brother_ql.helpers.discover, provando i backend nell'ordine giusto
    per il sistema (Windows: solo pyusb; Linux: prima usblp poi libusb).
    Le librerie mancano qui: si controlla il cablaggio del sorgente, come
    per le copie (RIFIN 94)."""
    import inspect
    import app.stampa.adapters as modulo
    adapter = modulo.BrotherAdapter
    sorgente_classe = inspect.getsource(adapter)
    assert "def _scopri_canale" in sorgente_classe
    sorgente = inspect.getsource(adapter._scopri_canale)
    assert "discover(" in sorgente
    # ordine delle prove per piattaforma: win32 solo libusb, linux prima usblp
    assert 'if sys.platform == "win32"' in sorgente
    assert '["linux_kernel", "pyusb"]' in sorgente
    # il backend del kernel vuole l'identificativo col prefisso file://
    sorgente_stampa = inspect.getsource(adapter.stampa)
    assert '"file://" + identificativo' in sorgente_stampa
    # discover() ritorna dict con "identifier": lo si spella, non passarlo
    # alla cieca
    assert 'identificativo.get("identifier"' in sorgente


def test_api_fallback_canale_auto_rifin96():
    """RIFIN 96: anche senza stampanti.toml (config assente) l'API non
    fabbrica più il canale "printer://..." ma lascia "auto" all'adapter:
    il fallback nel sorgente lo dimostra."""
    if not FASTAPI_PRESENTE:
        return
    import inspect
    import app.stampa.api as api_mod
    assert 'canale=cfg["canale"] or "auto"' in inspect.getsource(api_mod)


def test_dymo_su_linux_coda_irraggiungibile_errore_chiaro():
    if sys.platform == "win32":
        return   # su Windows la Dymo passa da pywin32: qui stamperebbe VERO
    with pytest.raises(ErroreStampante):
        DymoAdapter(coda="DYMO LabelWriter 450").stampa(_ImmagineFinta())


def test_copie_arrivano_agli_adapter_rifin94():
    """RIFIN 94: il numero di copie attraversa il registro e arriva agli
    adapter. La Dymo Linux la manda a CUPS come '-n N' (comando lp
    catturato sostituendo subprocess.run A MANO: il runner di progetto
    non ha monkeypatch); la Brother la passa a brother_ql come copies=N
    e su Windows le copie sono le PAGINE del documento: cablaggio nel
    sorgente, perché le librerie mancano qui."""
    import inspect
    import app.stampa.adapters as modulo
    sorgente = inspect.getsource(modulo.BrotherAdapter.stampa)
    # RIFIN 95: API 0.9.x di PyPI: il modello va al RASTER, non a convert.
    # Le copie sono N etichette nello STESSO lavoro: la lama della QL-700
    # taglia a ogni etichetta (add_cut_every(1) nel loop di convert)
    assert "BrotherQLRaster(self.modello)" in sorgente, \
        "il modello non va all'oggetto raster di brother_ql"
    assert "convert(qlr" in sorgente, "chiamata a convert non in API 0.9.x"
    assert "[img] * copie" in sorgente, \
        "le copie non sono N etichette dello stesso lavoro"
    sorgente_win = inspect.getsource(modulo.DymoAdapter._stampa_windows)
    assert "range(self._copie)" in sorgente_win, \
        "su Windows le copie non sono le pagine del documento"
    if sys.platform == "win32":
        return   # il comando lp è roba da Linux/CUPS
    visti = []
    originale = modulo.subprocess.run

    class _Esito:
        returncode = 0
        stderr = b""

    def finto_run(comando, **kw):
        visti.append(list(comando))
        return _Esito()

    modulo.subprocess.run = finto_run
    try:
        report = DymoAdapter(coda="DYMO LabelWriter 450").stampa(
            _ImmagineFinta(), copie=3)
        report_zero = DymoAdapter(coda="DYMO LabelWriter 450").stampa(
            _ImmagineFinta(), copie=0)
    finally:
        modulo.subprocess.run = originale
    assert visti[0][visti[0].index("-n") + 1] == "3"
    assert report["copie"] == 3
    # un numero assurdo non rompe: si difende l'adapter, diventa 1
    assert report_zero["copie"] == 1
    assert visti[1][visti[1].index("-n") + 1] == "1"


def test_stampa_rifiuta_le_copie_assurde():
    """RIFIN 94: l'API è il portiere delle copie: 0, negative o oltre
    50 non passano, col messaggio che nomina il campo giusto. E lo fa
    PRIMA di toccare stampanti o disegni."""
    if not FASTAPI_PRESENTE:
        return
    for brutte in (0, -3, 51, 999):
        with pytest.raises(HTTPException) as errore:
            stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                             copie=brutte, dati=_etichetta())
        assert errore.value.status_code == 400
        assert "cop" in str(errore.value.detail).lower()


# ---- cablaggio dell'API (da fermo, come test_api_static.py) --------------


def test_api_di_stampa_cablata_come_da_spec():
    api = (STAMPA_DIR / "api.py").read_text(encoding="utf-8")
    assert 'prefix="/api/stampa"' in api, "il router non è su /api/stampa"
    assert '"/stampanti"' in api, "manca GET stampanti"
    assert "anteprima" in api, "manca il parametro anteprima"
    assert "image/png" in api, "l'anteprima non risponde col PNG"
    assert "503" in api, "la stampa reale non riporta l'errore 503"
    assert "ADATTATORI" in api, "l'endpoint non sceglie l'adapter dal registro"
    assert "larghezza_mm=cfg[\"larghezza_mm\"]" in api, \
        "l'etichetta non usa il nastro della stampante scelta"
    # RIFIN 85: la lunghezza del nastro è dell'utente (automatica o mm)
    assert "altezza_mm: float | None = None" in api, \
        "manca la lunghezza fissa nel corpo della stampa"
    assert "altezza_mm=dati.altezza_mm" in api, \
        "la lunghezza chiesta non arriva al template"
    assert "400" in api, \
        "la lunghezza che non va bene deve rispondere 400 col messaggio"
    # RIFIN 86: i font separati per parte, con salvataggio nel config
    assert "font_titolo_mm: float | None = None" in api, \
        "manca la grandezza del titolo nel corpo della stampa"
    assert "font_titolo_mm=dati.font_titolo_mm or cfg" in api, \
        "il font del corpo non vince sui predefiniti della stampante"
    assert '"/stampanti/{nome}/font"' in api, \
        "manca il PUT che salva i predefiniti nel config"
    assert "salva_font_stampante" in api, \
        "il PUT non scrive nel config delle stampanti"
    # RIFIN 88: il senso della scritta viaggia col corpo e coi predefiniti
    assert "senso: str | None = None" in api, \
        "manca il senso della scritta nel corpo della stampa"
    assert "senso=dati.senso or cfg" in api, \
        "il senso del corpo non vince sul predefinito della stampante"
    assert '"normale", "ruotata"' in api, \
        "il PUT non convalida il senso contro i due valori possibili"
    main = (_RADICE / "app" / "main.py").read_text(encoding="utf-8")
    assert "include_router(stampa.router)" in main, \
        "il router di stampa non è registrato in main.py"


# ---- API (dove c'è fastapi) ---------------------------------------------


def test_anteprima_di_stampante_sconosciuta_404():
    if not FASTAPI_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        with pytest.raises(HTTPException) as errore:
            stampa_etichetta(stampante="fantasma", anteprima=1,
                             dati=_etichetta())
        assert errore.value.status_code == 404
        assert "sconosciuta" in str(errore.value.detail)
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_anteprima_png_valido_o_503_chiaro():
    if not FASTAPI_PRESENTE:
        return
    vecchio = _usa_config(CONFIG_ESEMPIO.read_text(encoding="utf-8"))
    try:
        if PIL_PRESENTE:
            risposta = stampa_etichetta(stampante="brother-ufficio",
                                        anteprima=1, dati=_etichetta())
            assert risposta.media_type == "image/png"
            assert risposta.content[:8] == b"\x89PNG\r\n\x1a\n"
        else:
            # senza Pillow l'anteprima non disegna: 503 col rimedio
            with pytest.raises(HTTPException) as errore:
                stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                                 dati=_etichetta())
            assert errore.value.status_code == 503
            assert "Pillow" in str(errore.value.detail)
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_anteprima_dymo_renderizza_sul_suo_nastro():
    if not FASTAPI_PRESENTE or not PIL_PRESENTE:
        return   # i rami senza Pillow/fastapi li coprono gli altri test
    from PIL import Image
    vecchio = _usa_config(CONFIG_ESEMPIO.read_text(encoding="utf-8"))
    try:
        risposta = stampa_etichetta(stampante="dymo-banco", anteprima=1,
                                    dati=_etichetta())
        larghezza = Image.open(io.BytesIO(risposta.content)).size[0]
        assert larghezza == int(round(57.0 * 11.81))   # nastro Dymo
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_stampa_reale_marca_sconosciuta_503():
    if not FASTAPI_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.fantasma]\nmarca = "zebra"\n'
                          'larghezza_mm = 62.0\npx_per_mm = 11.25\n')
    try:
        with pytest.raises(HTTPException) as errore:
            stampa_etichetta(stampante="fantasma", anteprima=0,
                             dati=_etichetta())
        assert errore.value.status_code == 503
        # con Pillow si arriva alla marca; senza si ferma prima a Pillow
        atteso = "non supportata" if PIL_PRESENTE else "Pillow"
        assert atteso in str(errore.value.detail)
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_stampa_reale_senza_brother_ql_da_503_chiaro():
    if not FASTAPI_PRESENTE or not PIL_PRESENTE or BROTHER_QL_PRESENTE:
        return   # senza Pillow/fastapi si ferma prima; con la libreria stamperebbe VERO
    vecchio = _usa_config(CONFIG_ESEMPIO.read_text(encoding="utf-8"))
    try:
        with pytest.raises(HTTPException) as errore:
            stampa_etichetta(stampante="brother-ufficio", anteprima=0,
                             dati=_etichetta())
        assert errore.value.status_code == 503
        assert "brother_ql" in str(errore.value.detail)
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_lunghezza_troppo_corta_anteprima_400():
    """RIFIN 85: nel dialogo si può chiedere una lunghezza; se non ci sta
    il testo il server risponde 400 col messaggio che dice quanti mm
    servono, così la UI lo mostra senza inventarsi niente."""
    if not FASTAPI_PRESENTE or not PIL_PRESENTE:
        return   # senza Pillow si ferma prima (503): il 400 si vede dopo l'installazione
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        with pytest.raises(HTTPException) as errore:
            stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                             dati=_etichetta(altezza_mm=20.0))
        assert errore.value.status_code == 400
        assert "mm" in str(errore.value.detail)
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_lunghezza_fissa_anteprima_png_corto_o_lungo():
    """Con la lunghezza GIUSTA l'anteprima esce sempre: il PNG alto
    esattamente quanto chiesto (nastro continuo DK-22205)."""
    if not FASTAPI_PRESENTE or not PIL_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        risposta = stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                                   dati=_etichetta(altezza_mm=120.0))
        corpo = _png_altezza(risposta.body)
        assert corpo == 1350   # 120 mm × 11.25 px/mm: lungo come chiesto
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def _png_altezza(png):
    """L'altezza in pixel di un PNG dai byte dell'header (IHDR)."""
    import struct
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])[1]


def test_salva_font_endpoint_200_400_404():
    """RIFIN 86: il PUT dei predefiniti scrive il config (che si rilegge
    con i valori nuovi), rifiuta le misure assurde (400) e le stampanti
    sconosciute (404)."""
    if not FASTAPI_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        risposta = salva_font(nome="brother-ufficio",
                              font=FontIn(font_titolo_mm=4.0,
                                         font_ingredienti_mm=2.4,
                                         font_footer_mm=2.1))
        assert risposta["salvato"] == "brother-ufficio"
        s = leggi_stampanti()[0]
        assert (s["font_titolo_mm"], s["font_ingredienti_mm"],
                s["font_footer_mm"]) == (4.0, 2.4, 2.1)
        try:
            salva_font(nome="brother-ufficio",
                       font=FontIn(font_titolo_mm=12.0,
                                   font_ingredienti_mm=2.0,
                                   font_footer_mm=1.9))
        except HTTPException as e:
            assert e.status_code == 400 and "font" in str(e.detail)
        else:
            raise AssertionError("12 mm dovevano dare 400")
        try:
            salva_font(nome="fantasma",
                       font=FontIn(font_titolo_mm=3.0,
                                   font_ingredienti_mm=2.0,
                                   font_footer_mm=1.9))
        except HTTPException as e:
            assert e.status_code == 404 and "sconosciuta" in str(e.detail)
        else:
            raise AssertionError("la stampante fantasma doveva dare 404")
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_anteprima_con_font_personalizzati_rende_png():
    """I font del corpo vincono sui predefiniti: l'anteprima segue le
    prove dell'utente PRIMA che lui salvi (poi restano nel config)."""
    if not FASTAPI_PRESENTE or not PIL_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        dati = _etichetta(font_titolo_mm=5.0, font_ingredienti_mm=3.0,
                          font_footer_mm=2.5)
        risposta = stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                                   dati=dati)
        assert risposta.media_type == "image/png"
        # un corpo a 3 mm rende più ALTO del default a 2 mm
        base = _png_altezza(stampa_etichetta(
            stampante="brother-ufficio", anteprima=1, dati=_etichetta()).body)
        assert _png_altezza(risposta.body) > base
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_salva_font_endpoint_con_il_senso():
    """RIFIN 88: il PUT salva anche il verso della scritta (e lo rilegge
    dal config); un senso inventato risponde 400."""
    if not FASTAPI_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        risposta = salva_font(nome="brother-ufficio",
                              font=FontIn(font_titolo_mm=3.1,
                                          font_ingredienti_mm=2.0,
                                          font_footer_mm=1.9,
                                          senso="ruotata"))
        assert risposta["senso"] == "ruotata"
        assert leggi_stampanti()[0]["senso"] == "ruotata"
        try:
            salva_font(nome="brother-ufficio",
                       font=FontIn(font_titolo_mm=3.0,
                                   font_ingredienti_mm=2.0,
                                   font_footer_mm=1.9,
                                   senso="storto"))
        except HTTPException as e:
            assert e.status_code == 400 and "Senso" in str(e.detail)
        else:
            raise AssertionError("il senso inventato doveva dare 400")
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def test_anteprima_ruotata_rende_il_nastro_girato():
    """RIFIN 88: l'anteprima nel senso ruotato esce larga come il nastro
    e con la scritta girata: quello che vedi è quello che stampa."""
    if not FASTAPI_PRESENTE or not PIL_PRESENTE:
        return
    vecchio = _usa_config('[stampanti.brother-ufficio]\nmarca = "brother"\n')
    try:
        risposta = stampa_etichetta(stampante="brother-ufficio", anteprima=1,
                                   dati=_etichetta(altezza_mm=120.0,
                                                   senso="ruotata"))
        assert risposta.media_type == "image/png"
        assert _png_larghezza(risposta.body) == int(round(62.0 * 11.25))
        assert _png_altezza(risposta.body) == 1350
    finally:
        config_mod.PERCORSO_CONFIG = vecchio


def _png_larghezza(png):
    """La larghezza in pixel di un PNG dai byte dell'header (IHDR)."""
    import struct
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])[0]
