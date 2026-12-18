"""Nombre del punto y exportación a CSV (QGIS) y KMZ (Google Earth) en las pestañas 2 y 3."""
import csv
import io
import time
import xml.etree.ElementTree as ET
import zipfile

import openpyxl
import pytest

from coordenadas.core.servicio import interpretar_pegado_utm as ip
from coordenadas.io.exportar import Punto, escribir_csv_qgis, escribir_kmz, kml, resumen_husos

NS = {"k": "http://www.opengis.net/kml/2.2"}


def _p(nombre="P1", fila=1, norte=6318027.4, este=337287.2, huso=19, lat=-33.45, lon=-70.66, datum="SIRGAS"):
    return Punto(nombre, fila, norte, este, huso, lat, lon, datum)


# --------------------------------------------------------------------------- pegado con nombre
def test_pegado_sin_nombre_sigue_igual():
    f = ip("6318400\t337470\t19\tPSAD56")[0]
    assert (f.nombre, f.norte, f.este, f.huso, f.datum) == ("", "6318400", "337470", "19", "PSAD56")


def test_pegado_con_nombre_por_tabulador():
    f = ip("Pozo 1\t6318400\t337470\t19\tPSAD56")[0]
    assert (f.nombre, f.norte, f.este, f.huso, f.datum) == ("Pozo 1", "6318400", "337470", "19", "PSAD56")


def test_pegado_nombre_numerico_y_nombre_vacio():
    a, b = ip("101\t6318400\t337470\t19\tWGS84\n\t6318400\t337470\t19\tWGS84")
    assert (a.nombre, a.norte, a.datum) == ("101", "6318400", "WGS84")
    assert (b.nombre, b.norte, b.datum) == ("", "6318400", "WGS84")


def test_pegado_nombre_con_punto_y_coma_y_datum_con_espacio():
    f = ip("Predio A;6318400;337470;19;WGS 84")[0]
    assert (f.nombre, f.norte, f.huso, f.datum) == ("Predio A", "6318400", "19", "WGS 84")


def test_pegado_con_espacios_nombre_solo_si_no_parece_numero():
    a = ip("P-01 6318400 337470 19 PSAD56")[0]
    assert (a.nombre, a.norte, a.este, a.datum) == ("P-01", "6318400", "337470", "PSAD56")
    b = ip("6318400 337470 19 WGS 84")[0]  # 5 palabras, pero el primer campo es un número: sin nombre
    assert (b.nombre, b.norte, b.datum) == ("", "6318400", "WGS 84")


def test_pegado_con_celda_vacia_sobrante_al_final():
    for linea in ("6318400\t337470\t19\tPSAD56\t", "6318400;337470;19;PSAD56;"):
        f = ip(linea)[0]
        assert (f.nombre, f.norte, f.este, f.huso, f.datum) == ("", "6318400", "337470", "19", "PSAD56")
    f = ip("\t6318400\t337470\t19\t")[0]  # nombre vacío y datum vacío
    assert (f.nombre, f.norte, f.datum) == ("", "6318400", "")
    f = ip("Pozo\t6318400\t337470\t19\tPSAD56\t")[0]
    assert (f.nombre, f.norte, f.datum) == ("Pozo", "6318400", "PSAD56")


def test_pegado_norte_con_unidades_o_separadores_no_es_nombre():
    for norte in ("6318400m", "6.318.400,5", "6 318 400", "+6318400"):
        assert ip(f"{norte}\t337470\t19\tPSAD56")[0].nombre == "", norte
    assert ip("6318400m 337470 19 PSAD56")[0].norte == "6318400m"


def test_pegado_omite_encabezado_con_nombre():
    filas = ip("Nombre\tNorte\tEste\tHuso\tDatum\nP1\t6318400\t337470\t19\tPSAD56")
    assert len(filas) == 1 and filas[0].nombre == "P1"


# --------------------------------------------------------------------------- escritura
def test_csv_qgis_contenido_y_codificacion(tmp_path):
    ruta = tmp_path / "p.csv"
    escribir_csv_qgis(ruta, [_p("Pozo ñandú, N°1"), _p("", 2, 6318400.0, 337470.0, 18)], decimales=0)
    crudo = ruta.read_bytes()
    assert crudo.startswith(b"\xef\xbb\xbf")
    filas = list(csv.reader(io.StringIO(crudo.decode("utf-8-sig"))))
    assert filas[0] == ["Nombre", "Norte", "Este", "Datum", "Huso"]
    assert filas[1] == ["Pozo ñandú, N°1", "6318027", "337287", "WGS84", "19"]
    assert filas[2] == ["", "6318400", "337470", "WGS84", "18"]


def test_csv_qgis_decimales_con_punto(tmp_path):
    ruta = tmp_path / "p.csv"
    escribir_csv_qgis(ruta, [_p()], decimales=2)
    assert list(csv.reader(io.StringIO(ruta.read_text("utf-8-sig"))))[1][1:3] == ["6318027.40", "337287.20"]


def test_kmz_ida_y_vuelta(tmp_path):
    ruta = tmp_path / "puntos.kmz"
    escribir_kmz(ruta, [_p("Pozo & <1> ñ", lat=-33.4569, lon=-70.6483), _p("", 2, lat=-23.65, lon=-70.4)])
    with zipfile.ZipFile(ruta) as z:
        assert z.namelist() == ["doc.kml"]
        raiz = ET.fromstring(z.read("doc.kml"))
    marcas = raiz.findall(".//k:Placemark", NS)
    assert [m.find("k:name", NS).text for m in marcas] == ["Pozo & <1> ñ", "2"]  # sin nombre: número de fila
    lon, lat, alt = marcas[0].find(".//k:coordinates", NS).text.split(",")  # lon,lat,alt
    assert (float(lon), float(lat), float(alt)) == (-70.6483, -33.4569, 0.0)
    assert all(len(list(m)) == 2 for m in marcas)  # solo nombre y posición


def test_kmz_exige_wgs84_y_puntos(tmp_path):
    with pytest.raises(ValueError):
        escribir_kmz(tmp_path / "a.kmz", [_p(datum="PSAD56")])
    with pytest.raises(ValueError):
        escribir_kmz(tmp_path / "a.kmz", [])
    with pytest.raises(ValueError):
        escribir_csv_qgis(tmp_path / "a.csv", [])


def test_kml_descarta_caracteres_de_control():
    ET.fromstring(kml([_p("a\x00b\x0bc")]).encode("utf-8"))


def test_aviso_husos_mezclados():
    assert resumen_husos([_p(huso=19), _p(huso=19)]) is None
    assert "18 y 19" in resumen_husos([_p(huso=19), _p(huso=18)])


# --------------------------------------------------------------------------- pestaña 2
def _t2(app, texto):
    t = app.tabs[1]
    t.limpiar()
    t.panel.v_datum.set("WGS84 / SIRGAS")
    t.panel._cambio()
    t.tree.focus("0")
    t.pegar(texto)
    return t


def test_t2_columna_nombre_primero_y_pegado(app):
    t = _t2(app, "Pozo 1\t6318400\t337470\t19\tPSAD56\n6318400\t337470\t19\tPSAD56\n")
    assert t.tree.cget("columns")[:3] == ("n", "nombre", "norte")
    assert t.tree.heading("nombre", "text") == "Nombre"
    assert [f.nombre for f in t.filas[:2]] == ["Pozo 1", ""]
    assert t.filas[0].res.nivel == "ok" and t.filas[1].res.nivel == "ok"
    assert str(t.tree.item("0", "values")[1]) == "Pozo 1"
    t.tree.selection_set("0")
    t.borrar_seleccion()
    assert t.filas[0].nombre == "" and t.filas[0].vacia()


def test_t2_nombre_solo_no_es_fila_con_datos(app):
    t = app.tabs[1]
    t.limpiar()
    t.filas[0].nombre = "Solo nombre"
    assert t.filas[0].vacia()
    t.convertir_todo()
    assert t.filas[0].res is None


def test_t2_exportar_csv_y_kmz(app, tmp_path):
    t = _t2(app, "Pozo 1\t6318400\t337470\t19\tPSAD56\n\t6318400\t337470\t19\tPSAD56\nX\tabc\t1\t19\tPSAD56\n")
    csv_ = tmp_path / "salida.csv"
    t.exportar_csv(str(csv_))
    filas = list(csv.reader(io.StringIO(csv_.read_text("utf-8-sig"))))
    assert filas[0] == ["Nombre", "Norte", "Este", "Datum", "Huso"]
    assert filas[1] == ["Pozo 1", "6318027", "337287", "WGS84", "19"]
    assert filas[2][0] == "" and len(filas) == 3  # la fila con error se omite
    kmz = tmp_path / "salida.kmz"
    t.exportar_kmz(str(kmz))
    with zipfile.ZipFile(kmz) as z:
        raiz = ET.fromstring(z.read("doc.kml"))
    assert [m.find("k:name", NS).text for m in raiz.findall(".//k:Placemark", NS)] == ["Pozo 1", "2"]


def test_t2_exportar_sin_resultados_no_crea_archivo(app, tmp_path):
    t = app.tabs[1]
    t.limpiar()
    t.exportar_csv(str(tmp_path / "x.csv"))
    assert not (tmp_path / "x.csv").exists()


def test_t2_kmz_requiere_datum_de_salida_wgs84(app, tmp_path):
    t = _t2(app, "P\t6318400\t337470\t19\tWGS84\n")
    t.panel.v_datum.set("PSAD56")
    t.panel._cambio()
    t.exportar_kmz(str(tmp_path / "x.kmz"))
    assert not (tmp_path / "x.kmz").exists()
    t.exportar_csv(str(tmp_path / "x.csv"))  # el CSV sí: indica el datum de salida
    assert list(csv.reader(io.StringIO((tmp_path / "x.csv").read_text("utf-8-sig"))))[1][3] == "PSAD56"


def test_t2_huso_forzado_en_ajustes_va_al_csv(app, tmp_path):
    app.aplicar_ajustes(zona_salida=18)
    t = _t2(app, "P\t6318400\t337470\t19\tPSAD56\n")
    t.exportar_csv(str(tmp_path / "x.csv"))
    assert list(csv.reader(io.StringIO((tmp_path / "x.csv").read_text("utf-8-sig"))))[1][4] == "18"


# --------------------------------------------------------------------------- pestaña 3
def _esperar(app, tab, limite=60):
    t0 = time.time()
    while tab.hilo is not None and (tab.hilo.is_alive() or str(tab.b_convertir.cget("state")) == "disabled"):
        app.raiz.update()
        time.sleep(0.02)
        assert time.time() - t0 < limite


def _libro(ruta):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Puntos"
    ws.append(["Predio", "Datum", "Norte", "Este", "Huso"])
    ws.append(["Lote ñ 1", "PSAD56", 6318400, 337470, 19])
    ws.append(["", "PSAD56", 6318400, 337470, 19])
    ws.append(["Malo", "PSAD56", "x", 1, 19])
    wb.save(ruta)


def _convertir_t3(app, tmp_path):
    ruta = tmp_path / "libro.xlsx"
    _libro(ruta)
    t = app.tabs[2]
    assert t.abrir(str(ruta))
    t.panel.v_datum.set("WGS84 / SIRGAS")
    assert t.iniciar(confirmar=False)
    _esperar(app, t)
    return t


def test_t3_selector_de_nombre_preseleccionado_y_exportar(app, tmp_path):
    t = app.tabs[2]
    ruta = tmp_path / "libro.xlsx"
    _libro(ruta)
    assert t.abrir(str(ruta))
    assert str(t.v_col["nombre"].get()).endswith("Predio")
    assert str(t.b_csv.cget("state")) == "disabled" and str(t.b_kmz.cget("state")) == "disabled"
    t = _convertir_t3(app, tmp_path)
    assert str(t.b_csv.cget("state")) == "normal" and str(t.b_kmz.cget("state")) == "normal"
    csv_, kmz = tmp_path / "e.csv", tmp_path / "e.kmz"
    assert t.exportar_csv(str(csv_)) and t.exportar_kmz(str(kmz))
    filas = list(csv.reader(io.StringIO(csv_.read_text("utf-8-sig"))))
    assert filas[1] == ["Lote ñ 1", "6318027", "337287", "WGS84", "19"]
    assert filas[2][0] == "" and len(filas) == 3
    with zipfile.ZipFile(kmz) as z:
        nombres = [m.find("k:name", NS).text for m in ET.fromstring(z.read("doc.kml")).findall(".//k:Placemark", NS)]
    assert nombres == ["Lote ñ 1", "3"]  # sin nombre: número de fila de la hoja


def test_t3_sin_columna_de_nombre_y_exportacion_obsoleta(app, tmp_path):
    t = _convertir_t3(app, tmp_path)
    t.v_col["nombre"].set("—")
    assert str(t.b_csv.cget("state")) == "disabled"  # cambiar las columnas invalida la última conversión
    assert not t.exportar_csv(str(tmp_path / "x.csv")) and not (tmp_path / "x.csv").exists()
    assert t.iniciar(confirmar=False)
    _esperar(app, t)
    assert t.exportar_csv(str(tmp_path / "x.csv"))
    assert list(csv.reader(io.StringIO((tmp_path / "x.csv").read_text("utf-8-sig"))))[1][0] == ""


def test_t3_wgs84_a_wgs84_y_kmz(app, tmp_path):
    ruta = tmp_path / "wgs.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Nombre", "Norte", "Este", "Huso"])
    ws.append(["Pozo A", 6297607, 346643, 19])
    wb.save(ruta)
    t = app.tabs[2]
    assert t.abrir(str(ruta))
    t.v_datum_in.set("WGS84 / SIRGAS")
    t.panel.v_datum.set("WGS84 / SIRGAS")
    assert t.panel.datum == "SIRGAS"
    assert t.iniciar(confirmar=False)
    _esperar(app, t)
    assert t.exportar_kmz(str(tmp_path / "w.kmz")) and t.exportar_csv(str(tmp_path / "w.csv"))
    fila = list(csv.reader(io.StringIO((tmp_path / "w.csv").read_text("utf-8-sig"))))[1]
    assert fila == ["Pozo A", "6297607", "346643", "WGS84", "19"]  # sin cambio de datum: los mismos valores
    with zipfile.ZipFile(tmp_path / "w.kmz") as z:
        m = ET.fromstring(z.read("doc.kml")).find(".//k:Placemark", NS)
    lon, lat, _ = (float(x) for x in m.find(".//k:coordinates", NS).text.split(","))
    assert m.find("k:name", NS).text == "Pozo A" and -71 < lon < -70 and -34 < lat < -33


def test_t3_nombre_no_puede_repetir_columna(app, tmp_path):
    t = app.tabs[2]
    ruta = tmp_path / "libro.xlsx"
    _libro(ruta)
    t.abrir(str(ruta))
    t.v_col["nombre"].set(t.v_col["norte"].get())
    with pytest.raises(ValueError):
        t.config_proceso()
