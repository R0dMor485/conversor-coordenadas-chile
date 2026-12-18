"""Exportación de puntos convertidos: CSV para QGIS y KMZ para Google Earth (sin interfaz).

El CSV lleva ``Nombre, Norte, Este, Datum, Huso`` (UTM del datum de salida, el huso de cada punto). El KMZ lleva solo
el nombre y la posición de cada punto: el KML exige longitud y latitud en WGS84, así que solo se escribe con datum de
salida WGS84 (Google Earth lo muestra en UTM si así está configurado).
Siempre se usa "." como separador decimal y "," como delimitador, sea cual sea el ajuste de la interfaz.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from ..core import formato as F
from ..core.constantes import obtener_datum
from ..core.conversion import Resultado
from .csv_io import FormatoCsv, escribir_csv

ENCABEZADOS_CSV = ["Nombre", "Norte", "Este", "Datum", "Huso"]
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


@dataclass(frozen=True, slots=True)
class Punto:
    nombre: str  # texto del usuario; si viene vacío se usa el número de fila
    fila: int  # número de fila (1-based) en la lista o en la hoja
    norte: float
    este: float
    huso: int
    lat: float  # grados con signo (negativa al sur), datum de salida
    lon: float
    datum: str  # clave del datum de salida ("SIRGAS", "PSAD56", "SAD69")

    @property
    def etiqueta(self) -> str:
        return self.nombre.strip() or str(self.fila)


def punto_desde_resultado(nombre, fila: int, r: Resultado) -> Punto:
    return Punto(("" if nombre is None else str(nombre)).strip(), fila, r.norte, r.este, r.zona, r.lat, r.lon,
                 r.datum_salida)


def nombre_datum(clave: str) -> str:
    return "WGS84" if obtener_datum(clave).clave == "SIRGAS" else obtener_datum(clave).clave


def husos(puntos: list[Punto]) -> list[int]:
    return sorted({p.huso for p in puntos})


def _unico_datum(puntos: list[Punto]) -> str:
    datums = {p.datum for p in puntos}
    if len(datums) != 1:
        raise ValueError("Los puntos tienen datums de salida distintos.")
    return datums.pop()


def escribir_csv_qgis(ruta: str | Path, puntos: list[Punto], decimales: int = 0) -> None:
    """CSV UTF-8 (con BOM), delimitador ",", punto decimal: Nombre, Norte, Este, Datum, Huso."""
    if not puntos:
        raise ValueError("No hay puntos para exportar.")
    dat = nombre_datum(_unico_datum(puntos))
    filas: list[list] = [ENCABEZADOS_CSV]
    for p in puntos:
        filas.append([p.nombre.strip(), F.numero(p.norte, decimales), F.numero(p.este, decimales), dat, str(p.huso)])
    escribir_csv(ruta, filas, FormatoCsv("utf-8-sig", ","))


def kml(puntos: list[Punto], titulo: str = "Puntos") -> str:
    """Documento KML con un marcador por punto: solo nombre y posición (lon,lat,0), sin estilos propios."""
    def txt(s: str) -> str:
        return escape(_CONTROL.sub("", s))

    lineas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<kml xmlns="http://www.opengis.net/kml/2.2">', "<Document>", f"<name>{txt(titulo)}</name>"]
    for p in puntos:
        lineas.append(f"<Placemark><name>{txt(p.etiqueta)}</name>"
                      f"<Point><coordinates>{p.lon:.8f},{p.lat:.8f},0</coordinates></Point></Placemark>")
    lineas += ["</Document>", "</kml>", ""]
    return "\n".join(lineas)


def escribir_kmz(ruta: str | Path, puntos: list[Punto]) -> None:
    """KMZ (zip con doc.kml). Exige datum de salida WGS84."""
    if not puntos:
        raise ValueError("No hay puntos para exportar.")
    if obtener_datum(_unico_datum(puntos)).clave != "SIRGAS":
        raise ValueError("El KMZ solo se puede crear con datum de salida WGS84.")
    ruta = Path(ruta)
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml(puntos, ruta.stem).encode("utf-8"))


def resumen_husos(puntos: list[Punto]) -> str | None:
    """Aviso si los puntos mezclan husos (una capa de QGIS tiene un solo sistema de coordenadas)."""
    hs = husos(puntos)
    if len(hs) <= 1:
        return None
    lista = " y ".join(str(h) for h in hs) if len(hs) == 2 else ", ".join(str(h) for h in hs)
    return f"Los puntos están en husos distintos ({lista}): en QGIS cada huso necesita su propia capa."
