#!/bin/sh
# Registro Lotti - launcher portatile Linux
# La cartella si puo' spostare ovunque: tutto e' relativo a questo file.
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# Le librerie vendate hanno la precedenza, poi la radice (import app).
export PYTHONPATH="$DIR/lib/site-packages:$DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 "$DIR/Lancio/registro_lotti.py" "$@"
