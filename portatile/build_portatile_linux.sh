#!/bin/sh
# =============================================================
# Registro Lotti - build pacchetto PORTATILE LINUX (variante B)
# Equivalente di build_portatile_senza_exe.bat per Linux (Fedora).
#
# Uso (dalla cartella del repo, qualunque sia la posizione):
#     sh portatile/build_portatile_linux.sh
#
# Opzione:
#     sh portatile/build_portatile_linux.sh --senza-pip
#         salta venv e installazione librerie (ricalcola solo
#         app/, wrapper, launcher, LEGGIMI; serve una build gia'
#         fatta con le librerie gia' dentro lib/site-packages).
#
# Produce: RegistroLottiLinux/  (copiabile ovunque)
#   RegistroLotti.sh          -> launcher (python3 di sistema)
#   Lancio/registro_lotti.py  -> wrapper pywebview
#   app/...                   -> codice dell'app
#   lib/site-packages/...     -> fastapi, uvicorn, pywebview
#   data/                     -> DB (nasce da solo al primo avvio,
#                                NON viene toccato dalle build)
#
# DIFFERENZE vs Windows: niente pythonnet (solo Windows) e niente
# Python embedded: si usa il python3 di sistema, che su Fedora ha
# gia' PyGObject (backend GTK di pywebview).
# =============================================================

set -eu

# ---------- radice del repo (lo script vive in portatile/) ----------
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

DEST="RegistroLottiLinux"
VENV=".venv-build-linux"
LIB="$DEST/lib/site-packages"

SENZA_PIP=0
if [ "${1:-}" = "--senza-pip" ]; then
    SENZA_PIP=1
fi

echo "== Registro Lotti - build portatile Linux =="

# ---------- preflight: python3 ----------
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERRORE: python3 non trovato."
    echo "Su Fedora: sudo dnf install python3"
    exit 1
fi
echo "-- Python di build: $(python3 --version 2>&1)"

# ---------- preflight: sorgenti del repo ----------
if [ ! -f "$ROOT/app/main.py" ]; then
    echo "ERRORE: app/main.py non trovato."
    echo "Lancia lo script dalla sua posizione nel repo (portatile/)."
    exit 1
fi
if [ ! -f "$ROOT/portatile/registro_lotti.py" ]; then
    echo "ERRORE: portatile/registro_lotti.py non trovato (wrapper mancante)."
    exit 1
fi

# ---------- venv di build + librerie ----------
if [ "$SENZA_PIP" -eq 1 ]; then
    echo "-- --senza-pip: salto venv e installazione librerie"
    if [ ! -d "$LIB" ]; then
        echo "ERRORE: $LIB non esiste: serve prima una build completa (senza --senza-pip)."
        exit 1
    fi
else
    # Fedora blocca pip di sistema (PEP 668): serve la venv.
    if [ ! -x "$VENV/bin/python" ]; then
        echo "-- creo venv di build: $VENV"
        python3 -m venv "$VENV"
    else
        echo "-- riuso venv di build: $VENV"
    fi
    PIP="$VENV/bin/python -m pip"

    echo "-- installo librerie in $LIB (rete richiesta)"
    # NIENTE pythonnet: e' solo-Windows. Su Linux pywebview usa GTK.
    $PIP install --target "$LIB" --upgrade fastapi uvicorn pywebview
fi

# ---------- cartella pacchetto: struttura ----------
# NB: NON si cancella mai $DEST intero: data/ (DB vero) deve sopravvivere.
echo "-- preparo la struttura di $DEST"
mkdir -p "$DEST/Lancio" "$LIB"

# ---------- app/ (fresca dal repo, senza __pycache__ ne' .pyc) ----------
echo "-- copio app/ (esclusi __pycache__ e .pyc)"
rm -rf "$DEST/app"
cp -r "$ROOT/app" "$DEST/app"
find "$DEST/app" -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
find "$DEST/app" -type f -name '*.pyc' -exec rm -f {} + 2>/dev/null || true

# ---------- wrapper ----------
echo "-- copio il wrapper in $DEST/Lancio/"
cp "$ROOT/portatile/registro_lotti.py" "$DEST/Lancio/registro_lotti.py"

# ---------- launcher RegistroLotti.sh ----------
echo "-- genero $DEST/RegistroLotti.sh"
cat > "$DEST/RegistroLotti.sh" << 'EOS'
#!/bin/sh
# Registro Lotti - launcher portatile Linux
# La cartella si puo' spostare ovunque: tutto e' relativo a questo file.
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# Le librerie vendate hanno la precedenza, poi la radice (import app).
export PYTHONPATH="$DIR/lib/site-packages:$DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 "$DIR/Lancio/registro_lotti.py" "$@"
EOS
chmod +x "$DEST/RegistroLotti.sh"

# ---------- LEGGIMI.txt ----------
echo "-- genero $DEST/LEGGIMI.txt"
cat > "$DEST/LEGGIMI.txt" << 'EOS'
REGISTRO LOTTI - PORTATILE LINUX
================================

AVVIO
  Da terminale, dentro questa cartella:
      ./RegistroLotti.sh
  (su GNOME il doppio clic sugli .sh spesso non fa nulla: usa il terminale)

PREREQUISITI (una volta sola, su Fedora)
  - python3 (gia' su Fedora)
  - backend GTK di pywebview:
        sudo dnf install python3-gobject webkit2gtk4.1
    (su Fedora Workstation di solito sono gia' presenti)

DOVE STANNO I DATI
  Il DB nasce da solo in  data/registro-lotti.db  al primo avvio.
  E' SEPARATO dal DB del repo e dal DB della portatile Windows.
  Fare un backup = copiare la cartella data/.

AGGIORNARE L'APP
  Rilancia dal repo:  sh portatile/build_portatile_linux.sh
  (i dati in data/ non si toccano; per una build veloce senza rete:
   sh portatile/build_portatile_linux.sh --senza-pip)

NON PARTE / FINESTRA VUOTA
  1. Lancia da terminale e leggi l'errore:  ./RegistroLotti.sh
  2. "cannot import name gi" o finestra non si apre:
     manca il backend GTK, vedi PREREQUISITI sopra.
  3. Per controllare le librerie vendute:
     PYTHONPATH=$PWD/lib/site-packages python3 -c "import fastapi, uvicorn, webview"
EOS

# ---------- smoke check (non fatale) ----------
echo "-- smoke check: import app.main con le librerie vendute"
if PYTHONPATH="$LIB:$ROOT" python3 -c "import app.main" 2>/dev/null; then
    echo "   OK"
else
    echo "   WARN: import app.main non riuscito (fallback?)"
    echo "   Non blocco la build: il test vero e' avviare RegistroLotti.sh."
    echo "   Verifica da terminale:"
    echo "     PYTHONPATH=$PWD/$LIB:$ROOT python3 -c 'import app.main'"
fi

echo ""
echo "== BUILD COMPLETATA: $ROOT/$DEST =="
echo "   Prova:  cd $DEST && ./RegistroLotti.sh"
