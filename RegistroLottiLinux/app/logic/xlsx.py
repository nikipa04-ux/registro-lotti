"""Esportazione Excel (.xlsx) SENZA dipendenze nuove (RIFIN 61).

Un file .xlsx è in realtà un archivio ZIP di documenti XML: lo generiamo
direttamente con la libreria standard (zipfile), così il software resta
installabile anche senza internet e senza pip install di librerie
aggiuntive (stessa filosofia dell'app: tutto locale).

Struttura minima riconosciuta da Excel, LibreOffice e Google Sheets:
  [Content_Types].xml          i tipi di contenuto del pacchetto
  _rels/.rels                  il punto d'ingresso (workbook)
  xl/workbook.xml              l'elenco dei fogli
  xl/_rels/workbook.xml.rels   i pezzi del workbook (foglio, stili)
  xl/styles.xml                i due stili: normale e intestazione in grassetto
  xl/worksheets/sheet1.xml     i dati: stringhe INLINE (niente sharedStrings)

Le STRINGHE viaggiano inline (<c t="inlineStr"><is><t>…</t></is></c>):
più semplice di sharedStrings e ugualmente valido. I NUMERI restano
numeri (<v>), così Excel li somma e ordina davvero. Il vuoto (None)
lascia la cella vuota.
"""
import re
import zipfile
from datetime import date

_XML_ESC = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;"}


def _esc(testo):
    """Il testo sicuro per l'XML (& < > " ' gestiti)."""
    return "".join(_XML_ESC.get(c, c) for c in str(testo))


def _colonna_lettera(indice):
    """0 -> A, 1 -> B, ... 26 -> AA (colonne Excel)."""
    lettere = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        lettere = chr(ord("A") + resto) + lettere
    return lettere


def _nome_foglio(nome):
    """I nomi dei fogli hanno vincoli Excel: niente : \\ / ? * [ ],
    massimo 31 caratteri. Caratteri vietati via, spazi normalizzati."""
    pulito = re.sub(r"[:\\/?*\[\]]", " ", nome or "").strip() or "Foglio"
    return " ".join(pulito.split())[:31]


def nome_file(cosa):
    """Il nome del file scaricato: 'arrivi-2026-11-29.xlsx'."""
    return f"{cosa}-{date.today().isoformat()}.xlsx"


def _celle(riga_num, valori, grassetto=False):
    """Le celle di una riga: stringhe inline, numeri come numeri, vuoto = None."""
    stile = ' s="1"' if grassetto else ""
    out = [f'<row r="{riga_num}">']
    for col, valore in enumerate(valori):
        rif = f"{_colonna_lettera(col)}{riga_num}"
        if valore is None or valore == "":
            continue    # cella assente: Excel la mostra vuota
        if isinstance(valore, bool):
            valore = "SÌ" if valore else ""
        if isinstance(valore, (int, float)):
            n = f"{valore:.10g}"    # 1.5 -> 1.5, 0.1+0.2 senza coda di rumore
            out.append(f'<c r="{rif}"{stile}><v>{n}</v></c>')
        else:
            out.append(
                f'<c r="{rif}"{stile} t="inlineStr"><is><t xml:space="preserve">'
                f"{_esc(valore)}</t></is></c>"
            )
    out.append("</row>")
    return "".join(out)


def genera_xlsx(foglio, intestazioni, righe, larghezze=None):
    """Un foglio .xlsx con l'intestazione in grassetto.

    foglio:     nome del foglio (ripulito dai caratteri vietati da Excel)
    intestazioni: lista di stringhe, la riga 1 in grassetto
    righe:      lista di liste: None = cella vuota, numeri come numeri
    larghezze:  lista opzionale di larghezze colonna (numeri Excel)
    Ritorna i BYTES del file .xlsx pronti da scaricare.
    """
    colonne = _colonne_xml(larghezze, len(intestazioni))
    foglio = _nome_foglio(foglio)

    dati = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
            colonne, "<sheetData>"]
    dati.append(_celle(1, intestazioni, grassetto=True))
    for i, riga in enumerate(righe, start=2):
        dati.append(_celle(i, riga))
    dati.append("</sheetData></worksheet>")
    sheet_xml = "".join(dati)

    import io
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"))
        z.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"))
        z.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="' + _esc(foglio) + '" sheetId="1" r:id="rId1"/>'
            "</sheets></workbook>"))
        z.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
            "</Relationships>"))
        z.writestr("xl/styles.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
            "</cellXfs></styleSheet>"))
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return out.getvalue()


def _colonne_xml(larghezze, n_colonne):
    """Il blocco <cols>: larghezze esplicite per non leggere colonne strette."""
    if not larghezze:
        return ""
    pezzi = ['<cols>']
    for col, larghezza in enumerate(larghezze, start=1):
        if larghezza:
            pezzi.append(
                f'<col min="{col}" max="{col}" width="{larghezza}" customWidth="1"/>'
            )
    pezzi.append("</cols>")
    return "".join(pezzi)
