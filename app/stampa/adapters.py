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
    """Brother QL-700 (nastro DK-22205, 62 mm continuo) via brother_ql 0.9.x.

    RIFIN 96: il canale di default è "auto" e funziona uguale su
    Windows e Linux: la stampante collegata si SCOPRE da sola al momento
    della stampa (su Windows via libusb/pyusb, su Linux prima il modulo
    usblp e se non c'è libusb). Chi vuole può ancora scrivere il canale
    esplicito in config/stampanti.toml: usb://0x04f9:0x209b,
    /dev/usb/lp0, tcp://indirizzo.
    """

    def __init__(self, modello="QL-700", nastro="62", canale="auto"):
        self.modello = modello or "QL-700"
        self.nastro = nastro or "62"
        self.canale = canale or "auto"

    def _scopri_canale(self, backend_validi):
        """RIFIN 96: trova la QL collegata e dice come parlarle. Su
        Windows pyusb (libusb); su Linux prima usblp (/dev/usb/lpX) e,
        se non c'è, libusb. Ritorna (backend, identificativo) pronti
        per send(); se non trova niente, l'errore spiega cos'è mancato.
        """
        from brother_ql.backends.helpers import discover
        prove = (["pyusb"] if sys.platform == "win32"
                 else ["linux_kernel", "pyusb"])
        ultima = "nessun tentativo"
        for backend in prove:
            if backend not in backend_validi:
                continue
            try:
                trovate = discover(backend)
            except Exception as e:      # libusb assente, permesi, usblp non caricato
                ultima = f"{backend}: {e}"
                continue
            if trovate:
                identificativo = trovate[0]
                if isinstance(identificativo, dict):
                    identificativo = identificativo.get("identifier", "")
                return backend, identificativo
            ultima = f"{backend}: nessuna stampante"
        raise ErroreStampante(
            "Nessuna stampante Brother trovata (" + ultima +
            "). Collega la QL-700 e accendila: su Windows il canale "
            "automatico vuole libusb (Zadig), su Linux il modulo usblp "
            "oppure libusb")

    def stampa(self, img, copie=1):
        # RIFIN 94: quante etichette uscire (il portiere è l'API, qui si
        # difende lo stesso: un numero assurdo diventa 1)
        copie = int(copie or 1)
        if copie < 1:
            copie = 1
        # fix noto: brother_ql usa Image.ANTIALIAS, rimosso da Pillow 10
        # (alias silenzioso, prima di qualunque chiamata alla libreria)
        try:
            from PIL import Image
            if not hasattr(Image, "ANTIALIAS"):
                Image.ANTIALIAS = Image.LANCZOS
        except ImportError:
            pass   # lo dice meglio l'import qui sotto
        try:
            from brother_ql import BrotherQLRaster
            from brother_ql.backends import available_backends
            from brother_ql.backends.helpers import send
            from brother_ql.conversion import convert
        except ImportError:
            raise ErroreStampante(
                "Libreria brother_ql non installata "
                "(python -m pip install brother_ql)")

        # RIFIN 95/96: il canale. "auto" = lo scopre da sola (uguale su
        # Windows e Linux); altrimenti lo esplicita il config
        canale = (self.canale or "auto").strip()
        if canale in ("", "auto"):
            backend, identificativo = self._scopri_canale(available_backends)
        elif canale.startswith("pyusb://"):
            backend, identificativo = "pyusb", canale[len("pyusb://"):]
        elif canale.startswith("network://"):
            backend, identificativo = "network", canale[len("network://"):]
        elif canale.startswith("linux_kernel://"):
            backend, identificativo = ("linux_kernel",
                                       canale[len("linux_kernel://"):])
        elif canale.startswith("usb://") or canale.startswith("0x"):
            backend, identificativo = "pyusb", canale
        elif canale.startswith("tcp://"):
            backend, identificativo = "network", canale
        elif canale.startswith("/dev/") or canale.startswith("lp"):
            backend, identificativo = "linux_kernel", canale
        else:
            raise ErroreStampante(
                f'Canale Brother non capito: "{canale}". Scrivi "auto" '
                '(la scopre da sola) oppure "usb://0x04f9:0x209b" '
                '(Windows), "/dev/usb/lp0" (Linux), "tcp://indirizzo" '
                "(di rete)")
        if backend not in available_backends:
            raise ErroreStampante(
                f'Backend Brother "{backend}" sconosciuto (i validi: '
                + ", ".join(available_backends) +
                '): sistema "canale" in config/stampanti.toml')
        # il backend del kernel vuole l'identificativo col prefisso
        # file:// (brother_ql: file:///dev/usb/lp0)
        if backend == "linux_kernel" and \
                not identificativo.startswith("file://"):
            identificativo = "file://" + identificativo
        try:
            # RIFIN 94/95: le COPIE sono N etichette nello STESSO lavoro:
            # il protocollo raster attiva la LAMA a ogni etichetta
            # (add_cut_every(1) dentro il loop di convert), quindi il
            # rullo esce già tagliato: una striscia per copia
            qlr = BrotherQLRaster(self.modello)
            convert(qlr, [img] * copie, self.nastro, rotate="auto")
            send(qlr.data, printer_identifier=identificativo,
                 backend_identifier=backend)
        except ErroreStampante:
            raise
        except Exception as e:
            raise ErroreStampante(
                f"La Brother {self.modello} non risponde ({e}): controlla "
                "che sia accesa, collegata e che il nastro DK sia inserito")
        return {"ok": True, "marca": "brother", "modello": self.modello,
                "nastro": self.nastro, "canale": self.canale,
                "copie": copie}


class DymoAdapter:
    """Dymo LabelWriter 450 (~57 mm): due strade, una per sistema.

    - Windows: la coda di stampa col driver DYMO (pywin32, disegno GDI
      dell'immagine direttamente sulla stampante);
    - Linux: la stessa coda via CUPS (PDF fatto con Pillow + comando lp).
    """

    def __init__(self, coda, px_per_mm=11.81):
        self.coda = coda or ""
        self.px_per_mm = float(px_per_mm or 11.81)
        self._copie = 1   # RIFIN 94: le decide stampa()

    def stampa(self, img, copie=1):
        # RIFIN 94: quante etichette uscire (difesa interna come in Brother)
        copie = int(copie or 1)
        if copie < 1:
            copie = 1
        self._copie = copie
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
            # RIFIN 94: N copie = N pagine identiche, UNA volta sola aperta
            for _ in range(self._copie):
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
                "piattaforma": "windows", "copie": self._copie}

    def _stampa_linux(self, img):
        # PDF alla densità GIUSTA per il nastro (px_per_mm → dpi), poi lp
        fd, percorso = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            img.save(percorso, "PDF",
                     resolution=int(round(self.px_per_mm * 25.4)))
            esito = subprocess.run(
                ["lp", "-d", self.coda, "-n", str(self._copie), percorso],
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
                "piattaforma": "linux", "copie": self._copie}


# il registro degli adattatori è l'unico punto da toccare per una marca nuova
ADATTATORI = {"brother": BrotherAdapter, "dymo": DymoAdapter}
