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
  stampante o dal corpo della stampa), default collaudato 2.8 / 2.0 / 1.9;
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


def _senso(valore):
    """Il senso della scritta sul nastro (RIFIN 88): 'normale' = le righe
    attraversano il nastro; 'ruotata' = la scritta gira di 90°, le righe
    corrono LUNGO la striscia e si impilano nella larghezza.
    RIFIN 92: 'ruotata-inversa' = la STESSA etichetta ruotata, ma nel
    verso opposto: serve quando il nastro esce montato al contrario e la
    scritta arriverebbe capovolta. Puro: i valori sporchi ricadono nel
    senso collaudato."""
    v = str(valore or "").strip().lower()
    if v in ("ruotata", "ruotato", "90"):
        return "ruotata"
    if v in ("ruotata-inversa", "ruotata_inversa", "inversa", "270", "-90"):
        return "ruotata-inversa"
    return "normale"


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
                 font_footer_mm=None, senso=None):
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
        self.font_titolo_mm = _font_mm(font_titolo_mm, 2.8)
        self.font_ingredienti_mm = _font_mm(font_ingredienti_mm, 2.0)
        self.font_footer_mm = _font_mm(font_footer_mm, 1.9)
        # RIFIN 88: senso della scritta ('normale' | 'ruotata'), dietro
        # richiesta di Nicolas: nastro continuo, la scritta può girare
        self.senso = _senso(senso)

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
        """Renderizza e ritorna l'immagine PIL in scala di grigi (nero su
        bianco: nastro termico). Il VERSO lo decide il template, non il
        programma di stampa: 'normale' = le righe attraversano il nastro
        e l'etichetta è lunga quanto il contenuto (o i mm chiesti);
        'ruotata' (RIFIN 88) = la scritta gira di 90°, le righe corrono
        lungo la striscia e si impilano nella larghezza del nastro."""
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise RuntimeError(
                "Libreria Pillow non installata: python -m pip install Pillow")

        larghezza = max(64, int(round(self.larghezza_mm * self.px_per_mm)))
        margine = max(8, int(round(2.2 * self.px_per_mm)))
        interlinea = max(2, int(round(0.45 * self.px_per_mm)))

        # RIFIN 92: i due versi della ruotata riesano lo stesso disegno,
        # cambia solo il giro finale della striscia (90° o 270°)
        if self.senso in ("ruotata", "ruotata-inversa"):
            return self._render_ruotata(Image, larghezza, margine, interlinea,
                                        inversa=self.senso == "ruotata-inversa")

        # nastro continuo: si disegna su una tela alta e si TAGLIA a fine
        # contenuto (due passate di misura sarebbero più lente e fragili)
        tela = Image.new("L", (larghezza, 6000), 255)
        d = ImageDraw.Draw(tela)
        y = self._disegna_contenuto(d, larghezza, margine, interlinea)

        # RIFIN 85: lunghezza del nastro. Automatica = fine contenuto;
        # fissa = i millimetri chiesti dall'utente (convalidati da
        # _altezza_px: troppo corta dà errore, MAI testo tagliato)
        return tela.crop((0, 0, larghezza,
                          _altezza_px(y + margine, self.altezza_mm,
                                      self.px_per_mm)))

    def _disegna_contenuto(self, d, larghezza, margine, interlinea,
                           separatori=True):
        """Tutto il testo dell'etichetta su una tela 'larghezza' px: il
        senso normale e quello ruotato riusano QUESTO, cambia solo la
        larghezza su cui le righe vanno a capo. Ritorna la y di fine."""
        testo_w = larghezza - 2 * margine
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

        # RIFIN 93: i separatori si possono saltare: servono alla
        # MISURA della riga di testo più lunga (loro riempiono tutta
        # la larghezza per costruzione, se entrassero nella misura la
        # striscia ruotata non si accorcerebbe mai)
        if separatori:
            d.line([(margine, y), (larghezza - margine, y)], fill=0, width=2)
        y += 2 * interlinea

        # ingredienti (senza quantità: regola del progetto)
        d.text((margine, y), "INGREDIENTI:", font=f_sezione, fill=0)
        y += _altezza_font(f_sezione) + interlinea
        if self.ingredienti:
            y = self._ingredienti_in_evidenza(
                d, margine, y, testo_w, f_corpo, f_grasso, interlinea)

        if separatori:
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
        return y

    def _misura_testo(self, Image, budget_px, margine, interlinea):
        """RIFIN 93: dove finisce (in px) la riga di TESTO più lunga
        disegnata in un budget_px di larghezza, SENZA i separatori:
        loro riempiono tutta la larghezza per costruzione e nella misura
        normale coprirebbero la fine del testo. Serve alla lunghezza
        AUTOMATICA del senso ruotato, perché la striscia esca lunga
        quanto il testo e non quanto il budget di a-capo."""
        from PIL import ImageDraw
        tela = Image.new("L", (budget_px, 6000), 255)
        d = ImageDraw.Draw(tela)
        self._disegna_contenuto(d, budget_px, margine, interlinea,
                                separatori=False)
        bbox = tela.point(lambda p: 255 - p).getbbox()
        return bbox[2] if bbox else 0

    def _render_ruotata(self, Image, nastro_px, margine, interlinea,
                        inversa=False):
        """RIFIN 88: la scritta girata di 90°. Si disegna l'etichetta su
        una tela VIRTUALE larga quanto la lunghezza delle righe, si
        MISURA dove finisce l'inchiostro e si gira: la larghezza del
        nastro riceve la pila delle righe, la striscia esce lunga quanto
        la riga più lunga. Il verso lo fa il template: l'anteprima è
        identica alla stampa, a prescindere dal programma che parla con
        la stampante.

        RIFIN 92: inversa=True gira la striscia dall'ALTO verso il basso
        invece che dal basso verso l'alto: la stessa etichetta letta
        nell'altro verso, per i nastri montati al contrario.

        RIFIN 89: con lunghezza AUTOMATICA la misura delle righe la trova
        il template DA SOLO: parte larga come il nastro e, se la pila non
        sta nella larghezza, allarga le righe e il testo va a capo da
        solo. L'utente non calcola niente: l'etichetta ruotata esce
        sempre, a meno che i font non stiano davvero nel nastro."""
        from PIL import ImageDraw

        def tela_e_inchiostro(budget_px):
            tela = Image.new("L", (budget_px, 6000), 255)
            d = ImageDraw.Draw(tela)
            self._disegna_contenuto(d, budget_px, margine, interlinea)
            return tela, tela.point(lambda p: 255 - p).getbbox()

        def striscia(tela, feed_px):
            return tela.crop((0, 0, feed_px, nastro_px)).transpose(
                Image.ROTATE_90 if inversa else Image.ROTATE_270)

        if self.altezza_mm is not None:
            # fisso: i millimetri chiesti, con gli stessi limiti della
            # RIFIN 85; se non ci sta la pila, l'errore spiega il rimedio
            budget_px = max(_altezza_px(0, self.altezza_mm, self.px_per_mm),
                            nastro_px)
            tela, bbox = tela_e_inchiostro(budget_px)
            if bbox is not None and bbox[3] + margine > nastro_px:
                servono = (bbox[3] + margine) / self.px_per_mm
                raise ValueError(
                    f"Il testo non sta nei {self.larghezza_mm:.0f} mm di "
                    f"larghezza del nastro: servono {servono:.0f} mm di "
                    "righe impilate. Riduci i font oppure allunga il nastro "
                    "(più lunghezza = righe più lunghe = meno righe "
                    "impilate)")
            return striscia(tela, budget_px)

        # automatico (RIFIN 89): le righe partono LARGHE COME IL NASTRO;
        # se la pila delle righe sfora la larghezza, le righe si allargano
        # del 30% e il testo va a capo da solo, finché tutto non sta
        budget_px = nastro_px
        while budget_px <= nastro_px * 8:     # ~mezzo metro di striscia
            tela, bbox = tela_e_inchiostro(budget_px)
            if bbox is None:                   # etichetta senza testo
                return striscia(tela, budget_px)
            if bbox[3] + margine <= nastro_px:
                # RIFIN 93: la striscia lunga quanto il TESTO, non quanto
                # il budget: il budget cresce a scatti del 30% e i
                # separatori riempiono tutta la larghezza, quindi
                # bbox[2] vale sempre budget-margine e l'etichetta uscire
                # più lunga del testo (nastro bianco dietro la riga più
                # corta). Si RI-MISURANO solo le righe di testo e il
                # budget si accorcia finché la pila continua a stare.
                fine, buona = budget_px, tela
                for _ in range(8):            # converge in poche passate
                    largo = self._misura_testo(
                        Image, fine, margine, interlinea) + margine
                    if largo >= fine:
                        break                 # il testo già riempie: ok
                    t2, b2 = tela_e_inchiostro(largo)
                    if b2 is None or b2[3] + margine > nastro_px:
                        break                 # più stretto = pila più alta
                    fine, buona = largo, t2
                return striscia(buona, fine)
            budget_px = int(budget_px * 1.3)
        raise ValueError(
            f"Il testo non sta nei {self.larghezza_mm:.0f} mm di larghezza "
            "del nastro nemmeno con righe lunghissime: riduci le grandezze "
            "dei font (o scrivi una lunghezza fissa e sceglila tu)")

    def png(self):
        """I byte del PNG (per l'anteprima della UI: POST ?anteprima=1)."""
        import io
        buf = io.BytesIO()
        self.render().save(buf, "PNG")
        return buf.getvalue()
