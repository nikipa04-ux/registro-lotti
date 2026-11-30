# Registro Lotti - Versione portatile LINUX (variante B)

Equivalente Linux del pacchetto Windows `RegistroLotti\`: una **cartella** da copiare dove vuoi, senza installare nulla nel sistema (a parte i prerequisiti sotto). Non ci sono exe (concetto inesistente qui) e nessun software nuovo firmato da installare.

## Come si costruisce

Dal terminale, nella cartella del repo:

```sh
sh portatile/build_portatile_linux.sh
```

Lo script:

1. crea (o riusa) la venv di build `.venv-build-linux` (su Fedora il pip di sistema è bloccato da PEP 668, la venv è obbligatoria);
2. installa `fastapi`, `uvicorn` e `pywebview` dentro `RegistroLottiLinux/lib/site-packages/` (le librerie sono **dentro** la cartella: il PC di destinazione non esegue mai pip);
3. copia `app/` fresca dal repo (senza `__pycache__`);
4. copia il wrapper `portatile/registro_lotti.py` in `RegistroLottiLinux/Lancio/`;
5. genera il launcher `RegistroLotti.sh` e `LEGGIMI.txt`;
6. smoke check finale (`import app.main`, non blocca la build se fallisce).

Build veloce senza rete (ricalcola solo app/, wrapper, launcher):

```sh
sh portatile/build_portatile_linux.sh --senza-pip
```

## Differenze vs la versione Windows

| | Windows (`RegistroLotti\`) | Linux (`RegistroLottiLinux/`) |
|---|---|---|
| Python | embedded 3.13 dentro la cartella | `python3` di sistema |
| Finestra | pywebview via pythonnet (.NET) | pywebview via GTK (PyGObject) |
| `pythonnet` | sì | **no**, non esiste su Linux |
| Launcher | `RegistroLotti.bat` (pythonw.exe) | `RegistroLotti.sh` |
| Controllo app intelligenti | non disturbato (niente exe) | non esiste su Linux |

Nota sulla portabilità tra PC: il pacchetto gira su Linux con un Python 3 ragionevolmente aggiornato (le librerie di supporto usano wheel abi3). Su Fedora funziona così com'è.

## Prerequisiti (una volta sola, su Fedora)

La finestra nativa di pywebview su Linux usa il backend GTK, che dipende da pacchetti di sistema:

```sh
sudo dnf install python3-gobject webkit2gtk4.1
```

Su Fedora Workstation di solito sono già presenti. `python3` è già incluso.

## Uso

```sh
cd RegistroLottiLinux
./RegistroLotti.sh
```

Su GNOME il doppio clic sugli `.sh` spesso non fa nulla: usa il terminale.

Il DB nasce da solo in `RegistroLottiLinux/data/registro-lotti.db` al primo avvio, ed è **separato** dal DB del repo e da quello della portatile Windows. Fare un backup = copiare la cartella `data/`.

## Aggiornare l'app

Rilancia la build dal repo (`sh portatile/build_portatile_linux.sh`): la cartella `data/` non viene mai toccata. Per aggiornare in fretta senza rete, `--senza-pip`.

## Diagnostica

- **Non parte / finestra vuota**: lancia da terminale e leggi l'errore (`./RegistroLotti.sh`).
- **`cannot import name gi` o la finestra non si apre**: manca il backend GTK, vedi i prerequisiti.
- **Controllo librerie vendute**:
  `PYTHONPATH=$PWD/lib/site-packages python3 -c "import fastapi, uvicorn, webview"`
- **Il wrapper non apre il dialogo degli errori su Linux**: il dialogo `ctypes` del wrapper Windows potrebbe non esistere qui; nel dubbio lancia sempre da terminale, dove gli errori si vedono comunque.

## Da fare sul PC di Nicolas

1. `sh portatile/build_portatile_linux.sh` (2-3 minuti la prima volta, serve la rete);
2. `cd RegistroLottiLinux && ./RegistroLotti.sh` per la prima prova;
3. commit suggerito: "Portatile Linux: build_portatile_linux.sh (variante B, pywebview GTK)".
