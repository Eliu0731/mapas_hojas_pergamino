"""Catálogo de hojas 1:50 000 de RD (Biblioteca PCL, UT Austin; serie E733) -> marco, código y hoja geológica del SGN para cada una."""
import os, json, math
import numpy as np
AQUI = os.path.dirname(os.path.abspath(__file__))


def _cat():
    return json.load(open(os.path.join(AQUI, "catalogo.json"), encoding="utf-8"))


def _geo():
    return json.load(open(os.path.join(AQUI, "geo_sgn50.json"), encoding="utf-8"))


def listado():
    """Etiquetas «Nombre · código» de todas las hojas, ordenadas por nombre (para menús)."""
    return sorted(f"{h['nombre']} · {h['hoja']}" for h in _cat())


def bbox_hoja(pdf):
    """Marco geográfico (lon0, lat0, lon1, lat1) de la hoja, a partir del neatline y los puntos de registro del GeoPDF (múltiplos de 5′)."""
    import georef_hoja as g
    from pyproj import Transformer, CRS
    d, p, reg, nl = g.leer_lgi(pdf)
    A, *_ = np.linalg.lstsq(np.c_[reg[:, 0], reg[:, 1], np.ones(len(reg))], reg[:, 2:4], rcond=None)
    E = np.c_[nl[:, 0], nl[:, 1], np.ones(len(nl))] @ A
    dat = g.datum_hoja(pdf)
    crs = CRS.from_epsg(32619) if dat in ("WGE", "NAR") else CRS.from_proj4("+proj=utm +zone=19 +ellps=clrk66 +towgs84=-3,142,183 +units=m +no_defs")
    lo, la = Transformer.from_crs(crs, 4326, always_xy=True).transform(E[:, 0], E[:, 1])
    r = lambda v: round(v * 12) / 12.0
    b = (r(min(lo)), r(min(la)), r(max(lo)), r(max(la)))
    if not (0.20 < b[2] - b[0] < 0.30 and 0.13 < b[3] - b[1] < 0.21 and -73 < b[0] < -68 and 17 < b[1] < 20.5):
        raise RuntimeError(f"Marco de la hoja fuera de lo esperado {b}: indica bbox=(lon0, lat0, lon1, lat1) a mano.")
    return b


def resolver(consulta, trabajo="trabajo_hoja"):
    """Busca la hoja por nombre o código («Polo», «Polo · 5970 III», «6073 II»), baja su GeoPDF y devuelve
    dict(nombre, codigo, bbox, pdf, url, geo=(código-con-guion, nombre-SGN) o None)."""
    import catalogo_utexas as cu
    q = consulta.split(" · ")[-1] if " · " in consulta and consulta.split(" · ")[-1][:1].isdigit() else consulta
    h = cu.buscar(q, _cat())
    pdf = cu.descargar(h, os.path.join(trabajo, "hojas"))
    cod = h["hoja"]; gn = _geo().get(cod)
    return dict(nombre=h["nombre"], codigo=cod, bbox=bbox_hoja(pdf), pdf=pdf, url=h["url"], geo=((cod.replace(" ", "-"), gn) if gn else None))
