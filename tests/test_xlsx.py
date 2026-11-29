import io
import zipfile
import xml.etree.ElementTree as ET
from datetime import date

from app.logic.xlsx import _nome_foglio, genera_xlsx, nome_file

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _apri(dati):
    """Il file .xlsx come archivio aperto e il foglio parsato."""
    z = zipfile.ZipFile(io.BytesIO(dati))
    foglio = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    return z, foglio


def _celle_di_riga(foglio, n):
    riga = [r for r in foglio.iter(f"{NS}row") if r.get("r") == str(n)][0]
    out = []
    for c in riga.iter(f"{NS}c"):
        if c.get("t") == "inlineStr":
            out.append((c.find(f"{NS}is/{NS}t").text, c.get("s")))
        else:
            out.append((c.find(f"{NS}v").text, c.get("s")))
    return out


def test_xlsx_struttura_minima_valida():
    dati = genera_xlsx("Arrivi", ["A", "B"], [[1, 2]])
    assert dati[:2] == b"PK"          # è uno ZIP vero
    z, _ = _apri(dati)
    assert set(z.namelist()) == {
        "[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels", "xl/styles.xml", "xl/worksheets/sheet1.xml",
    }
    # il foglio si chiama come chiesto e il workbook lo punta
    assert 'name="Arrivi"' in z.read("xl/workbook.xml").decode()


def test_xlsx_intestazione_in_grassetto_e_valori_tipizzati():
    dati = genera_xlsx("Foglio", ["Nome", "Q.tà", "Nota"],
                       [["Farina", 12.5, None], ["Latte", 3, "x"]])
    _, foglio = _apri(dati)
    # intestazione: stile 1 (grassetto) su OGNI cella scritta
    assert [(v, s) for v, s in _celle_di_riga(foglio, 1)] == \
        [("Nome", "1"), ("Q.tà", "1"), ("Nota", "1")]
    # i numeri restano NUMERI (Excel li somma), None lascia la cella vuota
    riga2 = _celle_di_riga(foglio, 2)
    assert riga2 == [("Farina", None), ("12.5", None)]
    riga3 = _celle_di_riga(foglio, 3)
    assert riga3 == [("Latte", None), ("3", None), ("x", None)]


def test_xlsx_testi_con_caratteri_xml_e_vuoti():
    dati = genera_xlsx("F", ["T"], [["RENO X & <special> \"pippo\" 'pluto'"], [""]])
    _, foglio = _apri(dati)
    valori = [c.find(f"{NS}is/{NS}t").text for c in foglio.iter(f"{NS}c")
              if c.get("t") == "inlineStr"]
    # l'intestazione T + il testo con i caratteri XML; la riga vuota
    # (stringa "") non produce celle
    assert valori == ["T", "RENO X & <special> \"pippo\" 'pluto'"]


def test_xlsx_nome_foglio_ripulito_e_troncato():
    assert _nome_foglio("Arrivi: magazzino [2026]") == "Arrivi magazzino 2026"
    assert _nome_foglio("") == "Foglio"
    assert len(_nome_foglio("x" * 100)) == 31


def test_xlsx_nome_file_con_la_data():
    assert nome_file("arrivi") == f"arrivi-{date.today().isoformat()}.xlsx"


def test_xlsx_larghezze_colonna():
    dati = genera_xlsx("F", ["A", "B"], [[1, 2]], larghezze=[20, 0])
    z, _ = _apri(dati)
    xml = z.read("xl/worksheets/sheet1.xml").decode()
    assert '<col min="1" max="1" width="20" customWidth="1"/>' in xml
    assert '<col min="2"' not in xml      # larghezza 0 = nessun vincolo
