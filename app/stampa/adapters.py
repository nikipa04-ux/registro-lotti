"""Adapter di stampa: UNO per marca, il modulo resta isolato.

Il registro non sa come si parla con una Brother o con una Dymo: manda
un'immagine all'adapter giusto e riceve un report (o un ErroreStampante
con un messaggio già pronto per l'utente). Aggiungere una terza marca =
nuova classe qui + sezione in config/stampanti.toml: zero modifiche
altrove. Se un giorno servisse stampare da più PC, il modulo si estrae
tale e quale come servizio separato.

Le librerie di stampa (brother_ql, pywin32) si importano SOLO dentro
stampa(): l'app parte, l'anteprima funziona e i test girano anche dove le
stampanti non ci sono; l'errore chiaro arriva quando serve davvero.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile


class ErroreStampante(Exception):
    """La stampante non ha stampato: il messaggio è già pronto per
    l'utente (il motivo tecnico sta tra parentesi, chi lo capisce lo usa)."""


class BrotherAdapter:
    """Brother QL-700 (nastro DK-22205, 62 mm continuo) via brother_ql.

    Il canale è il formato backend://identificativo della libreria:
    su Windows col driver ufficiale è 'printer://Brother QL-700'.
    """

    def __init__(self, modello="QL-700", nastro="62",
                 canale="printer://Brother QL-700"):
        self.modello = modello or "QL-700"
        self.nastro = nastro or "62"
        self.canale = canale or "printer://Brother QL-700"

    def stampa(self, img):
        # fix noto: brother_ql usa Image.ANTIALIAS, rimosso da Pillow 10
        # (alias silenzioso, prima di qualunque chiamata alla libreria)
        try:
            from PIL import Image
            if not hasattr(Image, "ANTIALIAS"):
                Image.ANTIALIAS = Image.LANCZOS
        except ImportError:
            pass   # lo dice meglio l'import qui sotto
        try:
            from brother_ql.conversion import convert
            from brother_ql.backends.helpers import send
        except ImportError:
            raise ErroreStampante(
                "Libreria brother_ql non installata "
                "(python -m pip install brother_ql)")

        if "://" in self.canale:
            backend, _, identificativo = self.canale.partition("://")
        else:
            backend, identificativo = "pyusb", self.canale
        try:
            istruzioni = convert(model=self.modello, label=self.nastro,
                                 images=[img], rotate="auto")
            send(data=istruzioni, printer_identifier=identificativo,
                 backend_identifier=backend)
        except ErroreStampante:
            raise
        except Exception as e:
            raise ErroreStampante(
                f"La Brother {self.modello} non risponde ({e}): controlla "
                "che sia accesa, collegata e che il nastro DK sia inserito")
        return {"ok": True, "marca": "brother", "modello": self.modello,
                "nastro": self.nastro, "canale": self.canale}


class DymoAdapter:
    """Dymo LabelWriter 450 (~57 mm): due strade, una per sistema.

    - Windows: la coda di stampa col driver DYMO (pywin32, disegno GDI
      dell'immagine direttamente sulla stampante);
    - Linux: la stessa coda via CUPS (PDF fatto con Pillow + comando lp).
    """

    def __init__(self, coda, px_per_mm=11.81):
        self.coda = coda or ""
        self.px_per_mm = float(px_per_mm or 11.81)

    def stampa(self, img):
        if sys.platform == "win32":
            return self._stampa_windows(img)
        return self._stampa_linux(img)

    def _stampa_windows(self, img):
        try:
            import win32ui
            import win32print
            from PIL import ImageWin
        except ImportError:
            raise ErroreStampante(
                "Libreria pywin32 non installata "
                "(python -m pip install pywin32)")
        try:
            dc = win32ui.CreateDC()
            dc.CreatePrinterDC(self.coda)
            dc.StartDoc("Registro Lotti - etichetta ingredienti")
            dc.StartPage()
            ImageWin.Dib(img.convert("RGB")).draw(
                dc.GetHandleOutput(), (0, 0, img.width, img.height))
            dc.EndPage()
            dc.EndDoc()
        except ErroreStampante:
            raise
        except Exception as e:
            raise ErroreStampante(
                f'La coda "{self.coda}" non ha stampato ({e}): controlla il '
                "driver DYMO e che la LabelWriter sia accesa")
        return {"ok": True, "marca": "dymo", "coda": self.coda,
                "piattaforma": "windows"}

    def _stampa_linux(self, img):
        # PDF alla densità GIUSTA per il nastro (px_per_mm → dpi), poi lp
        fd, percorso = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            img.save(percorso, "PDF",
                     resolution=int(round(self.px_per_mm * 25.4)))
            esito = subprocess.run(
                ["lp", "-d", self.coda, percorso],
                capture_output=True, timeout=60)
        except OSError as e:
            raise ErroreStampante(
                f'Comando "lp" non disponibile per la coda "{self.coda}" '
                f"({e}): su Linux la Dymo stampa via CUPS")
        except Exception as e:
            raise ErroreStampante(
                f'La coda "{self.coda}" non ha stampato ({e})')
        finally:
            try:
                os.unlink(percorso)
            except OSError:
                pass
        if esito.returncode != 0:
            dettaglio = (esito.stderr or b"").decode(errors="replace").strip()
            raise ErroreStampante(
                f'La coda "{self.coda}" non ha accettato il lavoro'
                + (f" ({dettaglio})" if dettaglio else
                   ": controlla che CUPS la conosca"))
        return {"ok": True, "marca": "dymo", "coda": self.coda,
                "piattaforma": "linux"}


# il registro degli adattatori è l'unico punto da toccare per una marca nuova
ADATTATORI = {"brother": BrotherAdapter, "dymo": DymoAdapter}
