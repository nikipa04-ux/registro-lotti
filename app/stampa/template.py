"""Template parametrico dell'etichetta ingredienti (Pillow).

L'etichetta nasce dal VERBALE DI PRODUZIONE: i dati arrivano già calcolati
dal modulo produzioni (fusione per ingrediente, ordine decrescente di
quantità, allergeni ereditati) e qui si DISEGNA soltanto. Regole di
progetto (ferme, RIFIN 84):
- le QUANTITÀ degli ingredienti NON si mostrano (Reg. UE 1169/2011:
  l'etichetta ingredienti non dichiara le quantità d'uso);
- gli ALLERGENI vanno in MAIUSCOLO e in GRASSETTO;
- il LOTTO (SIGLA-AAAAMMGG-NN) sta nel footer, in grassetto;
- lunghezza: AUTOMATICA di default (l'etichetta è lunga quanto serve il
  testo, nastro continuo) ma l'utente può CHIEDERE una lunghezza fissa in
  mm (altezza_mm): troppo corta per il contenuto = errore chiaro, mai
  testo tagliato via (RIFIN 85);
- grandezza dei font SEPARATA per parte e configurabile (RIFIN 86):
  titolo, ingredienti e footer hanno i LORO millimetri (dal config della
  stampante o dal corpo della stampa), default collaudato 3.1 / 2.0 / 1.9;
- larghezza in pixel = larghezza_mm * px_per_mm (Brother QL-700 11.25 px/mm,
  Dymo LabelWriter 450 a 300 dpi 11.81 px/mm: il valore arriva dal config
  della stampante, non è cablato qui).
"""
from __future__ import annotations

from datetime import date


# Limiti di senso della lunghezza fissa (DK-22205 continuo: si può fare
# lunga quanto si vuole, MA sotto i 20 mm non ci sta nemmeno il footer e
# sopra il metro è un nastro sprecato: un typo nel campo non si stampa)
LUNGHEZZA_MIN_MM = 20.0
LUNGHEZZA_MAX_MM = 1000.0


# Font di sistema: Windows in ufficio (Arial), Linux di sviluppo (DejaVu,
# Liberation come ripiego). Chi non c'è si salta senza drammi; l'ultimo
# ripiego è il font bitmap di Pillow (brutto ma non rompe mai).
_FONT_GRASSI = [
    "C:\\Windows\\Fonts\\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_FONT_NORMALI = [
    "C:\\Windows\\Fonts\\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def _data_it(iso):
    """'2026-12-03' → '03/12/2026' per il footer (le ISO restano ISO se
    arrivano sporche: meglio stamparle brutte che niente)."""
    if not iso:
        return None
    try:
        return date.fromisoformat(str(iso)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(iso)


def _altezza_font(font):
    """L'altezza in px del font, qualunque font sia (il font bitmap di
    ripiego non ha l'attributo 'size' dei TrueType)."""
    return getattr(font, "size", 10)


def _font_mm(valore, default):
    """La grandezza di un font in mm (RIFIN 86). Puro: stringhe sporche,
    zero o negativi dal config tornano il default collaudato, così su un
    typo resta un'etichetta leggibile e non un font grande zero."""
    try:
        mm = float(valore)
    except (TypeError, ValueError):
        return default
    return mm if mm > 0 else default


def _altezza_px(altezza_necessaria_px, altezza_mm, px_per_mm):
    """La lunghezza del nastro in px. Puro (niente Pillow): i test lo
    collaudano da solo.

    - altezza_mm None  → lunghezza AUTOMATICA: quanto serve il contenuto;
    - altezza_mm float → lunghezza FISSA richiesta dall'utente (RIFIN 85):
      se non ci sta il testo l'errore dice quanti mm servono, NON si taglia.
    """
    if altezza_mm is None:
        return altezza_necessaria_px
    try:
        mm = float(altezza_mm)
    except (TypeError, ValueError):
        raise ValueError(
            "Lunghezza non valida: scrivi un numero di millimetri "
            "(o lascia vuoto per la lunghezza automatica)")
    if mm < LUNGHEZZA_MIN_MM:
        raise ValueError(
            f"L'etichetta è troppo corta: minimo {LUNGHEZZA_MIN_MM:.0f} mm "
            "di nastro (DK-22205 continuo)")
    if mm > LUNGHEZZA_MAX_MM:
        raise ValueError(
            f"L'etichetta è troppo lunga: massimo {LUNGHEZZA_MAX_MM:.0f} mm "
            "(controlla il campo lunghezza)")
    px = int(round(mm * px_per_mm))
    if px < altezza_necessaria_px:
        servono = altezza_necessaria_px / px_per_mm
        raise ValueError(
            f"L'etichetta da {mm:.0f} mm non basta per il testo: servono "
            f"almeno {servono:.0f} mm (o lascia vuoto per la lunghezza "
            "automatica)")
    return px


class EtichettaIngredienti:
    """L'etichetta ingredienti da stampare sul nastro continuo.

    I nomi degli allergeni arrivano GIA' ereditati dal verbale (allergeni
    dell'ingrediente + quelli delle sue ricette): l'etichetta mette in
    evidenza l'ingrediente che CONTIENE un allergene (es. LATTE,
    FARINA DI FRUMENTO). Chi fusiona il verbale decide i nomi, qui si
    evidenzia.
    """

    def __init__(self, nome_prodotto, ingredienti, allergeni, codice_lotto,
                 data_produzione=None, data_scadenza=None, conservazione=None,
                 larghezza_mm=62.0, px_per_mm=11.25, altezza_mm=None,
                 font_titolo_mm=None, font_ingredienti_mm=None,
                 font_footer_mm=None):
        self.nome_prodotto = (nome_prodotto or "").strip()
        self.ingredienti = [i.strip() for i in (ingredienti or []) if i and i.strip()]
        self.allergeni = {a.strip().lower()
                          for a in (allergeni or []) if a and a.strip()}
        self.codice_lotto = (codice_lotto or "").strip()
        self.data_produzione = data_produzione
        self.data_scadenza = data_scadenza
        self.conservazione = (conservazione or "").strip() or None
        self.larghezza_mm = float(larghezza_mm or 62.0)
        self.px_per_mm = float(px_per_mm or 11.25)
        # RIFIN 85: lunghezza FISSA del nastro in mm (None = automatica,
        # quanto serve il testo). Il controllo sta in _altezza_px
        self.altezza_mm = altezza_mm
        # RIFIN 86: grandezza dei font in mm, SEPARATA per parte. Un
        # valore mancante o assurdo (0, negativo) ricade nel default
        # collaudato del nastro da 62 mm: mai testo invisibile
        self.font_titolo_mm = _font_mm(font_titolo_mm, 3.1)
        self.font_ingredienti_mm = _font_mm(font_ingredienti_mm, 2.0)
        self.font_footer_mm = _font_mm(font_footer_mm, 1.9)

    # ---- font -----------------------------------------------------------

    def _font(self, altezza_mm, grassetto=False):
        """Font TrueType a dimensione 'altezza_mm' millimetri, con ripieghi
        di sistema: l'etichetta resta leggibile su ogni PC."""
        from PIL import ImageFont
        dim = max(8, int(round(altezza_mm * self.px_per_mm)))
        for percorso in (_FONT_GRASSI if grassetto else _FONT_NORMALI):
            try:
                return ImageFont.truetype(percorso, dim)
            except Exception:
                continue
        return ImageFont.load_default()

    # ---- testo ----------------------------------------------------------

    def _righe(self, disegno, testo, font, larghezza):
        """Spezza 'testo' in righe che stanno in 'larghezza' px."""
        righe, corrente = [], ""
        for parola in testo.split():
            prova = (corrente + " " + parola).strip()
            if not corrente or disegno.textlength(prova, font=font) <= larghezza:
                corrente = prova
            else:
                righe.append(corrente)
                corrente = parola
        if corrente:
            righe.append(corrente)
        return righe

    def segmenti_ingredienti(self):
        """Le parole del paragrafo ingredienti con la loro evidenza:
        (parola, grassetto). Puro, senza disegno: i test lo collaudano
        senza Pillow. L'allergene si evidenzia anche DENTRO un nome più
        lungo ('frumento' è l'allergene, 'Farina di frumento'
        l'ingrediente) e le quantità NON compaiono: regola del progetto.
        """
        segmenti = []
        for i, ing in enumerate(self.ingredienti):
            grasso = any(a in ing.lower() for a in self.allergeni)
            for parola in (ing.upper() if grasso else ing).split():
                segmenti.append((parola, grasso))
            if i < len(self.ingredienti) - 1:
                segmenti.append((",", False))
        return segmenti

    def _ingredienti_in_evidenza(self, disegno, x, y, larghezza,
                                 font, font_grasso, interlinea):
        """Il paragrafo ingredienti: nomi regolari, allergeni in MAIUSCOLO
        GRASSETTO, separati da virgole, a capo quando serve.
        Ritorna la y sotto l'ultima riga."""
        spazio = disegno.textlength(" ", font=font)
        x_cursor = x
        for parola, grasso in self.segmenti_ingredienti():
            f = font_grasso if grasso else font
            w = disegno.textlength(parola, font=f)
            if x_cursor > x and x_cursor + w > x + larghezza:
                y += _altezza_font(f) + interlinea
                x_cursor = x
            disegno.text((x_cursor, y), parola, font=f, fill=0)
            x_cursor += w + spazio
        return y + _altezza_font(font) + interlinea

    # ---- disegno --------------------------------------------------------

    def render(self):
        """Renderizza e ritorna l'immagine PIL in scala di grigi: il nastro
        è termico (nero su bianco), l'altezza è quanto serve il contenuto."""
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise RuntimeError(
                "Libreria Pillow non installata: python -m pip install Pillow")

        larghezza = max(64, int(round(self.larghezza_mm * self.px_per_mm)))
        margine = max(8, int(round(2.2 * self.px_per_mm)))
        interlinea = max(2, int(round(0.45 * self.px_per_mm)))
        testo_w = larghezza - 2 * margine

        # nastro continuo: si disegna su una tela alta e si TAGLIA a fine
        # contenuto (due passate di misura sarebbero più lente e fragili)
        tela = Image.new("L", (larghezza, 6000), 255)
        d = ImageDraw.Draw(tela)
        y = margine

        # RIFIN 86: le grandezze arrivano dall'istanza (config della
        # stampante o corpo della stampa); le parti derivate (il titolo
        # della sezione e la riga della conservazione) scalano in
        # proporzione ai loro capoccia
        f_titolo = self._font(self.font_titolo_mm, grassetto=True)
        f_sezione = self._font(self.font_ingredienti_mm * 1.1, grassetto=True)
        f_corpo = self._font(self.font_ingredienti_mm)
        f_grasso = self._font(self.font_ingredienti_mm, grassetto=True)
        f_footer = self._font(self.font_footer_mm, grassetto=True)
        f_footer_reg = self._font(self.font_footer_mm * 0.9)

        # titolo: nome del prodotto in grassetto
        if self.nome_prodotto:
            for riga in self._righe(d, self.nome_prodotto.upper(),
                                    f_titolo, testo_w):
                d.text((margine, y), riga, font=f_titolo, fill=0)
                y += _altezza_font(f_titolo) + interlinea
            y += interlinea

        d.line([(margine, y), (larghezza - margine, y)], fill=0, width=2)
        y += 2 * interlinea

        # ingredienti (senza quantità: regola del progetto)
        d.text((margine, y), "INGREDIENTI:", font=f_sezione, fill=0)
        y += _altezza_font(f_sezione) + interlinea
        if self.ingredienti:
            y = self._ingredienti_in_evidenza(
                d, margine, y, testo_w, f_corpo, f_grasso, interlinea)

        d.line([(margine, y), (larghezza - margine, y)], fill=0, width=2)
        y += 2 * interlinea

        # footer: LOTTO (SIGLA-AAAAMMGG-NN) in grassetto, poi date e
        # conservazione: il lotto serve alla tracciabilità, non si lesina
        if self.codice_lotto:
            d.text((margine, y), "LOTTO " + self.codice_lotto,
                   font=f_footer, fill=0)
            y += _altezza_font(f_footer) + interlinea
        riga_date = " · ".join(
            p for p in (("PROD. " + _data_it(self.data_produzione))
                        if self.data_produzione else "",
                       ("SCAD. " + _data_it(self.data_scadenza))
                        if self.data_scadenza else "") if p)
        if riga_date:
            d.text((margine, y), riga_date, font=f_footer, fill=0)
            y += _altezza_font(f_footer) + interlinea
        if self.conservazione:
            d.text((margine, y), "Conservazione: " + self.conservazione,
                   font=f_footer_reg, fill=0)
            y += _altezza_font(f_footer_reg) + interlinea

        # RIFIN 85: lunghezza del nastro. Automatica = fine contenuto;
        # fissa = i millimetri chiesti dall'utente (convalidati da
        # _altezza_px: troppo corta dà errore, MAI testo tagliato)
        return tela.crop((0, 0, larghezza,
                          _altezza_px(y + margine, self.altezza_mm,
                                      self.px_per_mm)))

    def png(self):
        """I byte del PNG (per l'anteprima della UI: POST ?anteprima=1)."""
        import io
        buf = io.BytesIO()
        self.render().save(buf, "PNG")
        return buf.getvalue()
