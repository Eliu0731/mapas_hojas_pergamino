"""Hoja topográfica 1:50 000 en estilo «pergamino»: la hoja completa como una losa de papel con relieve (DEM de 15 m), agua y ríos,
y TODOS los nombres de la zona (poblados, parajes, cumbres con cota, sierras, arroyos, sabanas…) colocados sin solaparse.

    from mapa_hoja import generar_hoja, HOJAS
    generar_hoja("Polo", dem15="/content/drive/MyDrive/.../GEM15_DTM_15m_RD.tif")

Los nombres salen de GeoNames (DO.txt) y OpenStreetMap (Overpass). Si no hay DEM de 15 m usa Copernicus de 30 m.
"""
import math, os, csv, io, json, zipfile, time
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi
from pyproj import Transformer
import mapa_cobertura as mc
import mapa_hipso as mh
from mapa_pergamino import _f, _texto, _papel, _relieve, _geonames

# código de hoja, límites (lon0, lat0, lon1, lat1) del marco, subtítulo
HOJAS = {
    "Polo": dict(codigo="5970 III", bbox=(-71.5, 18.0, -71.25, 18.16667), sub="Barahona · República Dominicana", geo=("5970-III", "Polo"),
                 url="https://maps.lib.utexas.edu/maps/topo/dominican_republic/polo-dominican_republic-50k-5970iii-1989.pdf"),
}
OVERPASS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
INK = (36, 32, 22)
AZUL = (44, 88, 142)


# ------------------------------------------------------------------ DEM de 15 m
def _abrir_dem(ruta, trabajo):
    """Abre un DEM local o una URL (COG remoto por /vsicurl/; si falla, lo baja al disco de trabajo)."""
    import rasterio
    if not str(ruta).startswith("http"): return rasterio.open(ruta)
    try: return rasterio.open("/vsicurl/" + ruta)
    except Exception as e:
        print("  lectura remota no disponible (", repr(e)[:70], "): se baja la celda")
        import gem15
        return rasterio.open(gem15.descargar(ruta, os.path.join(trabajo, "gem15")))


def recortar_dem(ruta, bbox, trabajo, res=15.0, margen_m=1500.0):
    """Recorta el DEM al marco de la hoja + margen y lo guarda en UTM 19N a `res` m. `ruta` es un archivo, una URL (COG), una lista
    de ellos o «gem15» (DTM de Google, celdas del bucket público). Devuelve la ruta del recorte."""
    import rasterio
    from rasterio.warp import reproject, Resampling
    from rasterio.transform import from_origin
    os.makedirs(trabajo, exist_ok=True); salida = os.path.join(trabajo, f"dem_{int(res)}m_recorte.tif"); sin_datos = salida.replace(".tif", "_sin_datos.tif")
    if os.path.exists(salida) and os.path.exists(sin_datos): return salida      # (sin la máscara del mar, se rehace una vez)
    if ruta == "gem15":
        import gem15; ruta = gem15.fuentes(bbox); print("DEM: GEM-15 (Google) ·", ", ".join(u.split("/gem-15/")[1] for u in ruta))
    rutas = ruta if isinstance(ruta, (list, tuple)) else [ruta]
    T = Transformer.from_crs(4326, mc.EPSG, always_xy=True)
    pts = [T.transform(x, y) for x in (bbox[0], bbox[2]) for y in (bbox[1], bbox[3])]
    x0 = math.floor((min(p[0] for p in pts) - margen_m) / res) * res; x1 = math.ceil((max(p[0] for p in pts) + margen_m) / res) * res
    y0 = math.floor((min(p[1] for p in pts) - margen_m) / res) * res; y1 = math.ceil((max(p[1] for p in pts) + margen_m) / res) * res
    w, h = int((x1 - x0) / res), int((y1 - y0) / res); tf = from_origin(x0, y1, res, res)
    z = np.full((h, w), np.nan, np.float32)
    for r_ in rutas:
        zi = np.full((h, w), np.nan, np.float32)
        with _abrir_dem(r_, trabajo) as s:
            print(f"DEM: {os.path.basename(str(r_))} · {s.crs} · {abs(s.res[0]):g}×{abs(s.res[1]):g} · nodata={s.nodata}")
            reproject(rasterio.band(s, 1), zi, dst_transform=tf, dst_crs=f"EPSG:{mc.EPSG}", resampling=Resampling.cubic,
                      src_nodata=(np.nan if s.nodata is None else s.nodata), dst_nodata=np.nan)
        z = np.where(np.isnan(z), zi, z)
    z[(z < -200) | (z > 4000)] = np.nan
    if np.isnan(z).all(): raise SystemExit("El DEM no cubre la hoja (todo nodata). Revisa la ruta o el sistema de coordenadas.")
    with rasterio.open(sin_datos, "w", driver="GTiff", width=w, height=h, count=1, dtype="uint8", crs=f"EPSG:{mc.EPSG}", transform=tf, compress="deflate") as d:
        d.write(np.isnan(z).astype(np.uint8), 1)                                  # celdas sin datos (el mar): para no poner poblados en el agua
    if np.isnan(z).any(): z = z[tuple(ndi.distance_transform_edt(np.isnan(z), return_distances=False, return_indices=True))]
    print(f"  recorte {w}×{h} a {res:g} m · cota {np.nanmin(z):.0f}–{np.nanmax(z):.0f} m")
    with rasterio.open(salida, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32", crs=f"EPSG:{mc.EPSG}", transform=tf, compress="deflate") as d:
        d.write(z, 1)
    return salida


# ------------------------------------------------------------------ nombres
def _norm(t):
    import unicodedata
    t = "".join(ch for ch in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(ch) != "Mn")
    for p in ("rio ", "arroyo ", "canada ", "loma ", "alto de ", "alto "): t = t[len(p):] if t.startswith(p) else t
    return " ".join(t.replace("-", " ").split())


def _tipo_rio(t):
    """Palabra de tipo de un curso de agua (río, arroyo, cañada, caño…), o '' si el nombre no la lleva."""
    import unicodedata
    p = "".join(ch for ch in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(ch) != "Mn").split()
    return p[0] if p and p[0] in ("rio", "arroyo", "canada", "cano", "riachuelo", "quebrada", "canal") else ""


def _bonito(s):
    s = " ".join(s.split())
    if s.islower() or s.isupper():
        s = " ".join(p.lower() if (i and p.lower() in ("de", "del", "la", "las", "los", "el", "y", "en")) else p[:1].upper() + p[1:].lower() for i, p in enumerate(s.split()))
    return s


def _osm(bbox, cache):
    if os.path.exists(cache): return json.load(open(cache, encoding="utf-8"))
    import httpx
    bb = f"{bbox[1]:.5f},{bbox[0]:.5f},{bbox[3]:.5f},{bbox[2]:.5f}"
    q = ('[out:json][timeout:120];(way["waterway"]["name"](%s);node["place"]["name"](%s);'
         'node["natural"~"^(peak|saddle|spring|valley|cave_entrance|hill)$"]["name"](%s);way["natural"~"^(ridge|valley|water)$"]["name"](%s);'
         'way["place"]["name"](%s););out geom tags;' % ((bb,) * 5))
    for url in OVERPASS:
        try:
            r = httpx.post(url, data={"data": q}, timeout=240, headers={"User-Agent": "mapas-hoja/1.0"}); r.raise_for_status(); d = r.json()
            if "elements" in d: json.dump(d, open(cache, "w", encoding="utf-8")); return d
        except Exception as e: print(f"  (Overpass {url.split('/')[2]}: {type(e).__name__})")
    print("  sin OpenStreetMap: solo nombres de GeoNames"); return {"elements": []}


_RUIDO = ("trailhead", "parking", "estacionamiento", "mirador de", "senda")
_FC_CUMBRE = {"MT", "PK", "HLL", "HLLS", "KNLL", "MND", "BLDR", "SPUR"}
_FC_SIERRA = {"MTS", "RDGE", "UPLD", "PLAT", "MESA", "ESCT"}
_FC_RELIEVE = {"SLP", "CLF", "DPR", "VAL", "PASS", "SDL", "CNYN", "GRGE", "CAVE", "CRTR", "FLTS", "BNCH", "DPRS"}
_FC_RIO = {"STM", "STMI", "STMM", "STMX", "CNL", "WAD", "RVN", "STMH", "FLLS", "RPDS"}
_FC_AGUA = {"LK", "LKS", "LKI", "RSV", "POOL", "SPNG", "WLL", "PND", "DAM", "BAY", "MRSH", "SWMP", "RSVT", "LGN", "CHN"}


_FAMILIA = {"ciudad": "poblado", "pueblo": "poblado", "paraje": "poblado", "rio": "agua", "agua": "agua", "cumbre": "relieve", "relieve": "relieve", "sierra": "relieve", "sabana": "sabana"}


def reunir_nombres(bbox, trabajo, T4):
    """Une GeoNames + OSM, quita duplicados (mismo nombre a <2,5 km) y devuelve dicts: nombre, x, y (UTM), clase, pop, alt."""
    lo0, la0, lo1, la1 = bbox; items = []
    for r in _geonames(trabajo):
        try: lo, la = float(r[5]), float(r[4])
        except ValueError: continue
        if not (lo0 <= lo <= lo1 and la0 <= la <= la1): continue
        nom, fc, fcode = r[1].strip(), r[6], r[7]
        if not nom or "(" in nom or nom.lower().startswith(_RUIDO): continue
        pop = int(r[14] or 0); cl = None
        if fc == "P": cl = "ciudad" if (fcode.startswith("PPLA") or fcode == "PPLC" or pop >= 1500) else "pueblo"
        elif fc == "A": cl = {"ADM4": "pueblo", "ADM5": "paraje"}.get(fcode)
        elif fc == "L": cl = "paraje" if fcode in ("LCTY", "AREA", "GRAZ", "FLD") else None
        elif fc == "V": cl = "sabana"
        elif fc == "T":
            cl = "cumbre" if fcode in _FC_CUMBRE else "sierra" if fcode in _FC_SIERRA else "relieve" if fcode in _FC_RELIEVE else None
        elif fc == "H": cl = "rio" if fcode in _FC_RIO else "agua" if fcode in _FC_AGUA else None
        elif fc == "S" and fcode in ("DAM", "MN", "MNQR", "RSRT"): cl = "agua" if fcode == "DAM" else "paraje"
        if cl: items.append(dict(nombre=_bonito(nom), lon=lo, lat=la, clase=cl, pop=pop, fuente="GeoNames"))
    d = _osm(bbox, os.path.join(trabajo, "osm_nombres.json"))
    for e in d.get("elements", []):
        t = e.get("tags", {}); nom = (t.get("name") or "").strip()
        if not nom or nom.lower().startswith(_RUIDO) or "(" in nom: continue
        trazo = None
        if e["type"] == "node": lo, la = e["lon"], e["lat"]
        else:                                                                     # una vía larga (p. ej. un río que cruza la hoja) cuenta por su parte dentro del marco,
            g = e.get("geometry") or []                                           # no por su punto medio, que puede caer fuera (así se perdía el Yuna en Bonao)
            pts = [(q["lon"], q["lat"]) for q in g]
            den = [p for p in pts if lo0 <= p[0] <= lo1 and la0 <= p[1] <= la1]
            if not den: continue
            lo, la = den[len(den) // 2]
            if len(pts) > 1: trazo = _recortar_trazo(pts, bbox)
        if not (lo0 <= lo <= lo1 and la0 <= la <= la1): continue
        pl, na, ww = t.get("place"), t.get("natural"), t.get("waterway")
        cl = ("pueblo" if pl in ("town", "city") else "paraje" if pl else "cumbre" if na in ("peak", "hill") else "relieve" if na in ("saddle", "valley", "ridge", "cave_entrance")
              else "agua" if na in ("water", "spring") else "rio" if ww else None)
        if cl == "pueblo" and e["type"] == "node" and pl == "town": cl = "pueblo"
        if cl: items.append(dict(nombre=_bonito(nom), lon=lo, lat=la, clase=cl, pop=0, fuente="OSM", trazo=trazo))
    items = _corregir_nombres(items, bbox)
    # duplicados: GeoNames manda; OSM solo suma lo que falta
    fin = []
    for it in items:
        x, y = T4.transform(it["lon"], it["lat"]); it["x"], it["y"] = x, y; k = _norm(it["nombre"])
        fam = _FAMILIA.get(it["clase"])                                           # un arroyo no es el pueblo que lleva su nombre (Arroyo Constanza / Constanza)
        tp = _tipo_rio(it["nombre"])                                              # Río Juma y Arroyo Juma son dos cursos distintos: no se funden
        dup = next((o for o in fin if _norm(o["nombre"]) == k and _FAMILIA.get(o["clase"]) == fam and
                    not (tp and _tipo_rio(o["nombre"]) and tp != _tipo_rio(o["nombre"])) and
                    (math.hypot(o["x"] - x, o["y"] - y) < 2500 or (it["clase"] == "rio" and o["clase"] == "rio" and _tocan(o.get("trazo"), it.get("trazo"))))), None)
        if dup:
            if it["pop"] > dup["pop"]: dup["pop"] = it["pop"]
            if it["clase"] == "ciudad": dup["clase"] = "ciudad"
            if it.get("trazo") and dup["clase"] == "rio":                         # tramos del mismo río (OSM lo parte en varias vías): un solo trazo
                dup["trazo"] = (dup.get("trazo") or []) + it["trazo"]
                if dup.get("fuente") == "GeoNames": dup["lon"], dup["lat"], dup["x"], dup["y"] = it["lon"], it["lat"], x, y
            continue
        fin.append(it)
    return fin


def _corregir_nombres(items, bbox, radio_km=3.0):
    """Correcciones de la autora (correcciones_nombres.json): cambia el nombre que traen GeoNames u OSM («Monte Mogote» -> «Loma Novillero»)
    y lo pone en su cima. Solo toca los nombres de la lista que estén a menos de `radio_km` del punto corregido; si ninguno llega, lo añade.
    `cota` (opcional) fija la altura; si no, se toma del relieve (DEM)."""
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "correcciones_nombres.json")
    if not os.path.exists(f): return items
    try: cs = json.load(open(f, encoding="utf-8"))
    except Exception as e: print("  correcciones_nombres.json ilegible:", repr(e)[:80]); return items
    import unicodedata
    lo0, la0, lo1, la1 = bbox; km = lambda a, b, c, d: math.hypot((a - c) * 111.32 * math.cos(math.radians(b)), (b - d) * 110.57)
    exacto = lambda t: " ".join("".join(ch for ch in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(ch) != "Mn").replace("-", " ").split())
    for c in cs:
        lo, la, nuevo = float(c["lon"]), float(c["lat"]), c["a"]; viejos = {exacto(n) for n in c.get("de", [])} | {exacto(nuevo)}
        fam = _FAMILIA.get(c.get("clase", "cumbre"))                              # el paraje «Novillero» no es la «Loma Novillero»
        hit = [it for it in items if exacto(it["nombre"]) in viejos and _FAMILIA.get(it["clase"]) == fam and km(it["lon"], it["lat"], lo, la) < radio_km]
        if not hit and not (lo0 <= lo <= lo1 and la0 <= la <= la1): continue
        if hit: items = [it for it in items if it not in hit[1:]]                # una sola etiqueta por cima
        it = hit[0] if hit else dict(pop=0, fuente="corrección"); items += [] if hit else [it]
        it.update(nombre=nuevo, lon=lo, lat=la, clase=c.get("clase", "cumbre"), trazo=None, pop=max(it.get("pop", 0), 1))
        if c.get("cota") is not None: it["cota"] = float(c["cota"])
        print(f"  nombre corregido: {nuevo}")
    return items


def _mascara_mar(z0, cs, agua_lc=None, dentro_m=150.0, sin_datos=None, X0=None, Y1=None):
    """Mar y lagos grandes, a más de `dentro_m` de la orilla. Viene de las celdas sin datos del DEM (el mar; el recorte las rellena con
    la costa más cercana) y del agua de la cobertura si la hay. Sin esa máscara, se buscan las manchas del todo planas."""
    z = np.asarray(z0, np.float64); it = lambda m: max(1, int(round(m / cs))); fl = None
    if sin_datos and os.path.exists(sin_datos):
        try:
            import rasterio
            from rasterio.warp import reproject, Resampling
            from rasterio.transform import from_origin
            fl = np.zeros(z.shape, np.uint8)
            with rasterio.open(sin_datos) as s:
                reproject(rasterio.band(s, 1), fl, dst_transform=from_origin(X0, Y1, cs, cs), dst_crs=f"EPSG:{mc.EPSG}", resampling=Resampling.nearest)
            fl = fl > 0
        except Exception as e: print("  sin máscara del mar:", repr(e)[:80]); fl = None
    if fl is None:
        rng = ndi.maximum_filter(z, 3) - ndi.minimum_filter(z, 3)
        fl = ndi.binary_opening(ndi.binary_closing(rng < 1e-4, iterations=it(90)), iterations=it(45))
    if agua_lc is not None and agua_lc.shape == z.shape: fl = fl | ndi.binary_opening(agua_lc, iterations=it(45))
    lab, n = ndi.label(fl)
    if not n: return np.zeros(z.shape, bool)
    sz = ndi.sum(fl, lab, range(1, n + 1)) * cs * cs / 1e6
    m = ndi.binary_fill_holes(np.isin(lab, 1 + np.flatnonzero(sz > 0.5)))
    return ndi.binary_erosion(m, iterations=it(dentro_m))


def _recortar_trazo(pts, bbox, margen=0.01):
    """Puntos de la línea dentro del marco (con un pequeño margen), con los vértices densificados para no perder tramos rectos."""
    lo0, la0, lo1, la1 = bbox; out = []
    for (a, b), (c, d) in zip(pts[:-1], pts[1:]):
        n = max(1, int(math.hypot(c - a, d - b) / 0.0005))                      # un punto cada ~50 m
        for i in range(n):
            x, y = a + (c - a) * i / n, b + (d - b) * i / n
            if lo0 - margen <= x <= lo1 + margen and la0 - margen <= y <= la1 + margen: out.append((x, y))
    if lo0 - margen <= pts[-1][0] <= lo1 + margen and la0 - margen <= pts[-1][1] <= la1 + margen: out.append(pts[-1])
    return out or pts


def _tocan(t1, t2, tol=0.003):
    """¿Se tocan dos trazos (lon, lat)? (~300 m)"""
    if not t1 or not t2: return False
    a = np.asarray(t1, np.float64); b = np.asarray(t2, np.float64)
    for q in (b[0], b[-1]):
        if np.min(np.hypot(a[:, 0] - q[0], a[:, 1] - q[1])) < tol: return True
    for q in (a[0], a[-1]):
        if np.min(np.hypot(b[:, 0] - q[0], b[:, 1] - q[1])) < tol: return True
    return False


# ------------------------------------------------------------------ dibujo
def _bloque(lineas):
    """Varias líneas (texto, fuente, tracking) en una sola máscara L alineada a la izquierda."""
    caps = [mh._capa_texto(t, fo, tr, 0) for t, fo, tr in lineas]
    w = max(c.width for c in caps); h = sum(int(c.height * 0.80) for c in caps) + int(0.25 * caps[0].height)
    out = Image.new("L", (w, h), 0); y = 0
    for c in caps: out.paste(c, (0, y), c); y += int(c.height * 0.80)
    return out


def _sombra(Pu, exag):
    """Sombreado multidireccional (mismo que el relieve pergamino), valores ~[-0.5, 0.5]."""
    z = Pu["zs"]; cs = Pu["cs"]
    gy, gx = np.gradient(z * exag, cs); slope = np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy)
    hs = lambda az, alt: np.sin(np.radians(alt)) * np.cos(slope) + np.cos(np.radians(alt)) * np.sin(slope) * np.cos(np.radians(az) - asp)
    ps = ((315, 34, .52), (255, 40, .20), (20, 44, .16), (0, 70, .12))
    return sum(w * hs(a, e) for a, e, w in ps) - sum(w * math.sin(math.radians(e)) for a, e, w in ps)


def _textura(pdf, url, trabajo, X0, Y1, cs_u, Wu, Hu):
    """Hoja impresa (GeoPDF) georreferenciada y remuestreada a la rejilla ampliada. Devuelve RGB float32 y alfa 0-1."""
    import rasterio
    from rasterio.warp import reproject, Resampling
    from rasterio.transform import from_origin
    tif = os.path.join(trabajo, "hoja_utm.tif")
    if not os.path.exists(tif):
        if not pdf:
            import httpx
            pdf = os.path.join(trabajo, "hoja.pdf")
            if not os.path.exists(pdf):
                print("  bajando la hoja impresa…"); r = httpx.get(url, timeout=300, follow_redirects=True); r.raise_for_status(); open(pdf, "wb").write(r.content)
        import georef_hoja
        georef_hoja.georef(pdf, tif, dpi=300, res=5.0)
    out = np.zeros((4, Hu, Wu), np.uint8)
    with rasterio.open(tif) as s:
        for b in range(4):
            reproject(rasterio.band(s, b + 1), out[b], dst_transform=from_origin(X0, Y1, cs_u, cs_u), dst_crs=f"EPSG:{mc.EPSG}", resampling=Resampling.cubic)
    return out[:3].transpose(1, 2, 0).astype(np.float32), out[3].astype(np.float32) / 255.0


def _geologia(g, X0, Y1, cs_u, Wu, Hu):
    """Colores de las unidades geológicas (hoja SGN 1:50 000) en la rejilla ampliada: RGB float32 y clases uint8 (0 = sin dato)."""
    import geologia_hoja as gh
    cls = np.zeros((Hu, Wu), np.uint8); E = X0 + (np.arange(Wu) + 0.5) * cs_u
    for i0 in range(0, Hu, 400):
        i1 = min(Hu, i0 + 400); N = (Y1 - (np.arange(i0, i1) + 0.5) * cs_u)[:, None]
        cls[i0:i1] = gh.clases_en_malla(g, np.broadcast_to(E[None, :], (i1 - i0, Wu)), np.broadcast_to(N, (i1 - i0, Wu)))
    pal = np.array([(0, 0, 0)] + list(g["colores"]), np.float32)
    return pal[cls], cls


def _leyenda_geo(g, ancho_col, fo, line_h, ncol):
    """Reparte las unidades de la leyenda en `ncol` columnas. Devuelve [(color, [lineas])] por columna."""
    grupos = []
    for k, u in enumerate(g["unidades"]):
        ls = []
        for n in u["unidades"]:
            txt = f"{n}  {u['textos'][n]}"; pal = txt.split(" "); cur = ""; primera = True
            for p in pal:
                t = (cur + " " + p).strip()
                if fo.getlength(t) > ancho_col - (0 if primera else 16) and cur: ls.append((cur, primera)); cur = p; primera = False
                else: cur = t
            ls.append((cur, primera))
        grupos.append((g["colores"][k], ls))
    total = sum(len(ls) for _, ls in grupos); objetivo = math.ceil(total / ncol); cols = [[]]; n = 0
    for gr in grupos:
        if n >= objetivo and len(cols) < ncol: cols.append([]); n = 0
        cols[-1].append(gr); n += len(gr[1])
    return cols


def _curvas(Pu, inter, indice, u):
    """Curvas de nivel antialias: devuelve (finas, maestras) como alfa 0-1 sobre la rejilla ampliada."""
    cs_u = Pu["cs"]; z = ndi.gaussian_filter(Pu["z0"], max(1.5, 25.0 / cs_u))
    gy, gx = np.gradient(z, cs_u); g = np.maximum(np.hypot(gx, gy), 0.03); sp = inter / g / cs_u              # separación entre curvas en px
    a = z / inter; d_px = np.abs(a - np.round(a)) * sp
    ai = z / (inter * indice); di_px = np.abs(ai - np.round(ai)) * sp * indice
    fino = np.clip(0.30 * u + 0.5 - d_px, 0, 1) * np.clip((sp - 2.2 * u) / (2.5 * u), 0, 1)
    grueso = np.clip(0.75 * u + 0.5 - di_px, 0, 1) * np.clip((sp * indice - 3.0 * u) / (3.0 * u), 0, 1)
    return fino.astype(np.float32), grueso.astype(np.float32), z



# ------------------------------------------------------------------ etiquetas
# Rótulos de sierras, firmes y cuchillas: (fuente, tamaño base, espaciado, mayúsculas)
ESTILOS_SIERRAS = {"espaciado": ("Gelasio-Italic.ttf", 21.0, 0.30, True),     # el de siempre: mayúsculas cursivas muy espaciadas
                   "fino": ("Poppins-Regular.ttf", 20.0, 0.24, True),            # mayúsculas finas, más discretas
                   "cursiva": ("Gelasio-Italic.ttf", 20.0, 0.08, False)}       # cursiva normal, como un río grande
TAM_SIERRAS = {"pequeño": 0.55, "mediano": 0.75, "grande": 1.0}


def _tam_sierras(t):
    if t in (None, False, "no", 0): return 0.0                                     # sin rótulos de sierras
    if isinstance(t, (int, float)): return float(t)
    if t not in TAM_SIERRAS: raise ValueError(f"tam_sierras {t!r}: usa {list(TAM_SIERRAS)} o un número")
    return TAM_SIERRAS[t]


GRUPOS_ETIQUETAS = {"poblados": ("ciudad", "pueblo"), "parajes": ("paraje",), "picos": ("cumbre",), "sierras": ("sierra", "relieve"),
                    "rios": ("rio",), "agua": ("agua",), "sabanas": ("sabana",)}


class _GrafoRios:
    """Red de ríos dibujada (segmento celda -> celda aguas abajo) como grafo, para rotular un río siguiendo su curso."""
    def __init__(s, segs, a_px):
        from scipy.spatial import cKDTree
        r0, c0, r1, c1, acc = segs; s.id = {}; pts = []; s.down = {}; s.up = {}; s.acc = {}
        def nid(r, c):
            k = (float(r), float(c)); i = s.id.get(k)
            if i is None: i = s.id[k] = len(pts); pts.append(a_px(r, c))
            return i
        for a, b, c, d, ac in zip(r0, c0, r1, c1, acc):
            i = nid(a, b); j = nid(c, d); s.down[i] = j; s.up.setdefault(j, []).append(i); s.acc[i] = float(ac)
        s.px = np.array(pts, np.float64); s.kd = cKDTree(s.px)

    def cerca(s, x, y, radio):
        d, i = s.kd.query((x, y)); return int(i) if d <= radio else None

    def cadena(s, k, confluencia=True, guia=None):
        """Cauce que pasa por el nodo k: aguas arriba por el afluente de mayor área; aguas abajo hasta la desembocadura o,
        con confluencia=True, hasta donde entra en un río mayor (allí el nombre ya no es suyo).
        guia (bool por nodo, cerca del trazo OSM del río): aguas arriba sigue la rama que va por su trazo aunque no sea la de
        mayor área. El DEM de la hoja corta la cuenca alta de un río grande (el Yuna en Bonao) y un afluente (el Yuboa) puede
        parecer mayor; sin esto el río principal subía por el afluente y su propio tramo quedaba libre para otro nombre."""
        aba = []; cur = k; vis = {k}
        while cur in s.down and len(aba) < 20000:
            nxt = s.down[cur]
            if nxt in vis: break
            if confluencia and any(q != cur and s.acc.get(q, 0.0) > s.acc.get(cur, 0.0) for q in s.up.get(nxt, ())): break
            cur = nxt; vis.add(cur); aba.append(cur)
        arr = []; cur = k
        while s.up.get(cur) and len(arr) < 20000:
            ops = s.up[cur]
            if guia is not None and len(ops) > 1:                              # en la bifurcación: la rama que sigue el trazo (mirando ~60 nodos arriba)
                dist, tol = guia; med = {q: s._media_arriba(q, dist) for q in ops}; q_ = min(med, key=med.get)
                if med[q_] <= tol: ops = [q_]
            cur = max(ops, key=lambda q: s.acc.get(q, 0.0))
            if cur in vis: break
            vis.add(cur); arr.append(cur)
        return arr[::-1] + [k] + aba, len(arr)

    def _media_arriba(s, q, dist, n=60):
        """Distancia media al trazo de los n nodos aguas arriba de q (por el afluente mayor)."""
        ds = [dist[q]]; cur = q
        while s.up.get(cur) and len(ds) < n:
            cur = max(s.up[cur], key=lambda z: s.acc.get(z, 0.0)); ds.append(dist[cur])
        return float(np.mean(ds))

    def curva(s, k, sigma_px, confluencia=True, guia=None):
        """Curva suave del cauce, remuestreada a 1 px: (xs, ys, posición de k, ids de nodos, posición de cada nodo)."""
        from scipy.ndimage import gaussian_filter1d
        ids, ik = s.cadena(k, confluencia, guia); P = s.px[ids]
        if len(P) < 2: return None
        d = np.hypot(*np.diff(P, axis=0).T); step = max(float(d.mean()), 1e-6); sg = max(1.0, sigma_px / step)
        xs = gaussian_filter1d(P[:, 0], sg, mode="nearest"); ys = gaussian_filter1d(P[:, 1], sg, mode="nearest")
        d = np.hypot(np.diff(xs), np.diff(ys)); sa = np.concatenate([[0.0], np.cumsum(d)])
        g = np.arange(0.0, sa[-1], 1.0)
        if len(g) < 3: return None
        return np.interp(g, sa, xs), np.interp(g, sa, ys), int(sa[ik]), ids, sa


def _avance(txt, fo, tracking):
    tmp = ImageDraw.Draw(Image.new("L", (10, 10))); tr = tracking * fo.size
    return [tmp.textlength(ch, font=fo) for ch in txt], tr


def _texto_curvo(txt, fo, tracking, xs, ys, lift, max_giro=118.0, max_paso=30.0):
    """Máscara 'L' con txt colocado letra a letra sobre la polilínea (xs, ys; paso de 1 px), apoyado sobre la línea.
    Devuelve (máscara, x0, y0) o None si la curva es demasiado cerrada para leerse."""
    adv, tr = _avance(txt, fo, tracking); n = len(xs); S = int(fo.size * 1.7) + 6; d = max(3.0, 0.55 * fo.size)
    pos = []; ang = []; s_ = 0.0
    for ch, a in zip(txt, adv):
        sc = s_ + a / 2; s_ += a + tr
        i0, i1 = int(max(0, sc - d)), int(min(n - 1, sc + d))
        if i1 - i0 < 2: return None
        tx, ty = xs[i1] - xs[i0], ys[i1] - ys[i0]; nn = math.hypot(tx, ty)
        if nn < 1e-6: return None
        tx, ty = tx / nn, ty / nn; i = int(min(n - 1, max(0, round(sc))))
        pos.append((xs[i] + ty * lift, ys[i] - tx * lift)); ang.append(math.degrees(math.atan2(-ty, tx)))
    if len(ang) > 1:
        da = np.diff(np.unwrap(np.radians(ang))); da = np.degrees(da)
        if np.abs(da).max() > max_paso or abs(da.sum()) > max_giro: return None
    gl = []; x0 = y0 = 1e9; x1 = y1 = -1e9
    for ch, (px, py), a in zip(txt, pos, ang):
        x0 = min(x0, px - S / 2); y0 = min(y0, py - S / 2); x1 = max(x1, px + S / 2); y1 = max(y1, py + S / 2)
    x0 = int(math.floor(x0)); y0 = int(math.floor(y0)); lay = Image.new("L", (int(x1 - x0) + 2, int(y1 - y0) + 2), 0)
    for ch, (px, py), a in zip(txt, pos, ang):
        if ch.strip() == "": continue
        g = Image.new("L", (S, S), 0); ImageDraw.Draw(g).text((S / 2, S / 2), ch, font=fo, fill=255, anchor="mm")
        g = g.rotate(a, resample=Image.BICUBIC); lay.paste(255, (int(round(px - S / 2 - x0)), int(round(py - S / 2 - y0))), g)
    return lay, x0, y0


def _items_rios_propios(lineas, P, epsg, junta_m=300.0):
    """Rótulos de ríos desde la capa propia: un ítem por río con nombre (sin «Canal», «Cauce abandonado»…), uno por cada
    tramo separado si el mismo nombre aparece en dos cauces distintos de la hoja (dos «Arroyo Hondo»). Lleva el trazo
    (lon, lat) para que el rótulo vaya justo sobre su línea, y su área mayor para ordenar y para el tamaño de letra."""
    from pyproj import Transformer
    from shapely.geometry import LineString
    inv = Transformer.from_crs(epsg, 4326, always_xy=True); X0, Y1, cs = P["X0"], P["Y1"], P["cs"]
    por_nombre = {}
    for ln in lineas:
        if ln["generico"] or ln["abandonado"] or len(ln["xs"]) < 2: continue
        por_nombre.setdefault(ln["nombre"], []).append(ln)
    its = []
    for nom, ls in por_nombre.items():
        geo = [LineString(np.c_[l["xs"], l["ys"]]) for l in ls]; grupo = list(range(len(ls)))
        def raiz(i):
            while grupo[i] != i: grupo[i] = grupo[grupo[i]]; i = grupo[i]
            return i
        for i in range(len(ls)):
            for j in range(i + 1, len(ls)):
                if geo[i].distance(geo[j]) * cs <= junta_m: grupo[raiz(i)] = raiz(j)
        comp = {}
        for i in range(len(ls)): comp.setdefault(raiz(i), []).append(i)
        for ids in comp.values():
            xs = np.concatenate([ls[i]["xs"] for i in ids]); ys = np.concatenate([ls[i]["ys"] for i in ids])
            X = X0 + xs * cs; Y = Y1 - ys * cs; lo, la = inv.transform(X, Y)
            k = max(1, len(X) // 2000); tr = list(zip(lo[::k], la[::k])); m_ = len(X) // 2
            its.append(dict(nombre=nom, lon=float(lo[m_]), lat=float(la[m_]), x=float(X[m_]), y=float(Y[m_]), clase="rio", pop=0,
                            fuente="capa propia", trazo=tr, _acc_propio=float(max(ls[i]["area"].max() for i in ids))))
    return its


def generar_hoja(nombre, bbox=None, codigo=None, subtitulo=None, dem15=None, salida=None, trabajo="trabajo_hoja", ancho=6000, exageracion=1.6,
                 umbral_rios_km2=1.5, nombres=True, anio_lc=2024, credito_dem=None, mostrar=True,
                 curvas=None, indice=5, textura=False, pdf=None, mezcla_color=0.18, geologia=False, pdf_geologia=None, geomorfologia=False, pdf_geomorfologia=None, calidad_jpg=95, etiquetas=None,
                 estilo_relieve="pergamino", progreso=None, estilo_sierras="espaciado", tam_sierras="mediano", rios=None, campo_nombre_rios="NOMBRE", credito_rios=None, **ajustes_relieve):
    _P = progreso or (lambda f, t="": None)                                     # progreso(fraccion 0-1, texto): para la barra del panel
    if estilo_sierras not in ESTILOS_SIERRAS: raise ValueError(f"estilo_sierras {estilo_sierras!r}: usa {list(ESTILOS_SIERRAS)}")
    _tam_sierras(tam_sierras)
    h0 = HOJAS.get(nombre, {})
    if not h0 and not bbox:                                                      # cualquier hoja del catálogo de la Biblioteca PCL (UT Austin)
        import hojas
        r = hojas.resolver(nombre, trabajo); nombre = r["nombre"]; pdf = pdf or r["pdf"]
        h0 = dict(codigo=r["codigo"], bbox=r["bbox"], sub="República Dominicana", url=r["url"], geo=r["geo"])
        print(f"Hoja {nombre} ({r['codigo']}): marco {tuple(round(v, 4) for v in r['bbox'])}")
    url = h0.get("url"); bbox = bbox or h0.get("bbox"); codigo = codigo or h0.get("codigo", ""); subtitulo = subtitulo if subtitulo is not None else h0.get("sub", "República Dominicana")
    if not bbox: raise SystemExit("Indica bbox=(lon0, lat0, lon1, lat1) del marco de la hoja")
    slug = "".join(c if c.isalnum() else "_" for c in nombre.lower()); trabajo = os.path.join(trabajo, slug); os.makedirs(trabajo, exist_ok=True); salida = salida or f"hoja_{slug}.jpg"
    _P(0.04, "Preparando el marco de la hoja…"); agua_lc = None
    # ---- marco como «provincia» (archivo vectorial con el rectángulo de la hoja) ----
    import geopandas as gpd
    from shapely.geometry import Polygon
    lo0, la0, lo1, la1 = bbox; N = 40
    ring = ([(lo0 + (lo1 - lo0) * i / N, la0) for i in range(N)] + [(lo1, la0 + (la1 - la0) * i / N) for i in range(N)]
            + [(lo1 - (lo1 - lo0) * i / N, la1) for i in range(N)] + [(lo0, la1 - (la1 - la0) * i / N) for i in range(N)])
    gpkg = os.path.join(trabajo, f"marco_{slug}.gpkg")
    gpd.GeoDataFrame({"TOPONIMIA": [nombre]}, geometry=[Polygon(ring)], crs=4326).to_file(gpkg, driver="GPKG")
    lim = dict(archivo=gpkg, campo="TOPONIMIA")
    dem = None
    if credito_dem is None: credito_dem = "GEM-15 DTM 15 m © Google (CC BY 4.0)" if dem15 == "gem15" else ("DTM 15 m" if dem15 else "Copernicus GLO-30")
    if dem15:
        dem = recortar_dem(dem15, bbox, trabajo)
    else: print("AVISO: sin DEM de 15 m; se usa Copernicus de 30 m")
    _P(0.08, "Leyendo el relieve (DEM)…")
    P = mh._preparar(nombre, trabajo, dem, lim); w2, h2, cs, X0, Y1 = P["w2"], P["h2"], P["cs"], P["X0"], P["Y1"]
    T4 = Transformer.from_crs(4326, mc.EPSG, always_xy=True)
    # esquinas del marco en la rejilla y giro para que el marco quede recto (convergencia de meridianos)
    cor = {k: T4.transform(*v) for k, v in dict(TL=(lo0, la1), TR=(lo1, la1), BR=(lo1, la0), BL=(lo0, la0)).items()}
    # ---- tamaño de salida ----
    m = int(0.06 * ancho); Ws = ancho - 2 * m
    wm = math.hypot(cor["TR"][0] - cor["TL"][0], cor["TR"][1] - cor["TL"][1]); f = Ws / (wm / cs)          # factor de ampliación de la rejilla
    u = ancho / 1800.0
    print(f"{nombre}: marco {wm/1000:.1f} km · rejilla {w2}×{h2} a {cs:g} m · ampliación ×{f:.2f}")
    _P(0.22, "Sombreando el relieve…")
    # ---- relieve ampliado (spline cúbico) ----
    zo = lambda a: ndi.zoom(a.astype(np.float32), f, order=3, mode="nearest")
    Pu = dict(P, z0=zo(P["z0"]), zs=zo(P["zs"]), cs=cs / f)
    import estilos_relieve as er                                                  # pergamino, eduard, eduard_gris, suizo, ocre (+ luz ambiental)
    print(f"  relieve estilo «{estilo_relieve}»"); col = er.relieve_estilo(Pu, estilo_relieve, exageracion, P_nativo=P, **ajustes_relieve)
    Hu, Wu = col.shape[:2]; su = f
    _P(0.4, "Agua, capa temática y curvas…")
    zc_suave = None
    geo = None
    if geologia and geomorfologia: raise SystemExit("Elige una sola capa temática: geologia=True o geomorfologia=True")
    if geologia or geomorfologia:                                                 # unidades de la hoja geológica (1:50 000) o geomorfológica (1:100 000) del SGN sobre el relieve
        if geologia:
            import geologia_hoja as gh
            gc = h0.get("geo")
            if not pdf_geologia:
                if not gc: raise SystemExit("No encontré la hoja geológica 1:50 000 del SGN para esta hoja (no figura o con otro nombre de archivo): pasa pdf_geologia= con el PDF de sgn.gob.do")
                pdf_geologia = gh.descargar(gc[0], gc[1], os.path.join(trabajo, "datos_sgn50"))
            print("  leyendo la hoja geológica…"); geo = gh.leer_hoja(pdf_geologia, px_por_pt=4.5)
        else:
            import geomorfologia_hoja as gm
            if not pdf_geomorfologia:
                if not gm.cuadrante(codigo): raise SystemExit(f"El SGN no publica hoja geomorfológica 1:100 000 para «{codigo}»: pasa pdf_geomorfologia= con el PDF de sgn.gob.do")
                pdf_geomorfologia = gm.descargar(codigo, None, os.path.join(trabajo, "datos_sgn100"))
            cg = gm.cuadrante(codigo); print(f"  leyendo la hoja geomorfológica 1:100 000 {cg[0] if cg else ''}…"); geo = gm.leer_hoja(pdf_geomorfologia, px_por_pt=2.1)
        gcol, gcls = _geologia(geo, X0, Y1, cs / f, Wu, Hu)
        if geomorfologia:                                                         # el cuadrante cubre 4 hojas: la leyenda solo lleva lo que se ve en esta
            pres = [i for i in np.unique(gcls) if i > 0]
            geo = dict(geo, unidades=[geo["unidades"][i - 1] for i in pres], colores=[geo["colores"][i - 1] for i in pres])
        d = _sombra(Pu, exageracion); gcol = gcol * (np.array([240, 233, 210], np.float32) / 255.0)
        base = np.clip(gcol * (1 + 0.62 * d)[..., None], 0, 255); base = base * (1 - mezcla_color) + col * mezcla_color
        con = np.zeros((Hu, Wu), np.float32)
        con[1:] += (gcls[1:] != gcls[:-1]); con[:, 1:] += (gcls[:, 1:] != gcls[:, :-1]); con = np.clip(con, 0, 1)
        con = np.clip(ndi.gaussian_filter(con, 0.55 * u) * 2.2, 0, 1) * 0.55 * (gcls > 0)
        capa_t = base * (1 - con[..., None]) + np.array([84, 60, 34], np.float32) * con[..., None]
        if geomorfologia:                                                         # donde la hoja no tiene formación superficial (roca, mar) se ve el relieve pergamino
            al = ndi.gaussian_filter((gcls > 0).astype(np.float32), 0.7 * u)[..., None]
            col = col * (1 - al) + capa_t * al; del al
        else: col = capa_t
        del gcol, base, d, con, gcls, capa_t
    elif textura:                                                                 # la hoja impresa sobre el relieve (ya trae agua, ríos y curvas)
        tex, ta = _textura(pdf, url, trabajo, X0, Y1, cs / f, Wu, Hu)
        d = _sombra(Pu, exageracion); tex = tex * (np.array([235, 227, 199], np.float32) / 255.0)
        base = np.clip(tex * (1 + 0.62 * d)[..., None], 0, 255); base = base * (1 - mezcla_color) + col * mezcla_color
        col = base * ta[..., None] + col * (1 - ta[..., None]); del tex, base, d
    else:
        try:
            agua_lc = None
            D = mc.cargar_datos(nombre, trabajo, anio_lc, dem, (), sin_lc=False); K = int(round(cs / 10))
            lcw = (D["lc"][::K, ::K][:h2, :w2] == 1).astype(np.float32); agua_lc = lcw > 0.5
            lcw = np.asarray(Image.fromarray(lcw).resize((Wu, Hu), Image.BILINEAR)); lcw = ndi.gaussian_filter(lcw, 0.8 * f / 2)
            col = col * (1 - 0.92 * lcw[..., None]) + np.array([156, 186, 214], np.float32) * 0.92 * lcw[..., None]
        except Exception as e: print("sin cobertura de agua:", repr(e)[:90])
        if curvas:
            fino, grueso, zc_suave = _curvas(Pu, curvas, indice, u)
            halo = ndi.gaussian_filter(np.maximum(fino * 0.6, grueso), 1.1 * u); halo = np.clip(halo * 1.4, 0, 1) * 0.30           # velo claro bajo las líneas: se leen también en sombra
            col = col * (1 - halo[..., None]) + np.array([244, 232, 196], np.float32) * halo[..., None]
            col = col * (1 - 0.60 * fino[..., None]) + np.array([108, 72, 36], np.float32) * 0.60 * fino[..., None]
            col = col * (1 - 0.88 * grueso[..., None]) + np.array([78, 50, 24], np.float32) * 0.88 * grueso[..., None]
            del fino, grueso, halo
    _P(0.5, "Trazando los ríos…")
    capa = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)); dr0 = ImageDraw.Draw(capa); segs = None; lineas_propias = None
    if rios:                                                                       # capa propia de ríos (p. ej. Geoside): se dibuja tal cual y da los nombres
        import mapa_rios as mr
        lineas_propias = mr.red_capa(P, rios, campo_nombre_rios)
        r0, c0, r1, c1, acc = [], [], [], [], []
        for ln in lineas_propias:
            xs, ys, a = ln["xs"], ln["ys"], ln["area"]
            if ln["abandonado"]: wds = np.full(len(a), max(1.0, 0.75 * u * 0.62)); tinta = (150, 178, 204)
            elif ln["canal"]: wds = np.full(len(a), max(1.0, 0.9 * u * 0.62)); tinta = (118, 154, 190)
            else: wds = np.maximum(1.0, (0.55 + 0.95 * np.log10(np.maximum(a / umbral_rios_km2, 1.0))) * u * 0.62); tinta = (118, 154, 190)
            if not textura:
                wi = np.round(wds).astype(int); q0 = 0                                 # tramos de igual ancho como una sola polilínea con uniones redondas
                for q in range(1, len(xs)):
                    if q == len(xs) - 1 or wi[q] != wi[q0]:
                        dr0.line([(xs[t] * su, ys[t] * su) for t in range(q0, q + 1)], fill=tinta, width=int(wi[q0]), joint="curve"); q0 = q
            if not (ln["abandonado"] or ln["canal"]):                               # la red para rotular: sin canales ni cauces abandonados
                r0 += list(ys[:-1]); c0 += list(xs[:-1]); r1 += list(ys[1:]); c1 += list(xs[1:]); acc += list(a[:-1])
        if r0: segs = tuple(np.asarray(v, np.float64) for v in (r0, c0, r1, c1, acc))
        print(f"  ríos de tu capa: {len(lineas_propias)} líneas · {sum(1 for l in lineas_propias if not l['generico'])} con nombre"
              + (" (no se dibujan: la hoja impresa ya los trae)" if textura else ""))
    else:
      try:
        import mapa_rios as mr
        r0, c0, r1, c1, acc, T = mr._red_flujo(P, umbral_rios_km2); segs = (r0, c0, r1, c1, acc)
        for a0, b0, a1, b1, ac in zip(r0, c0, r1, c1, acc):
            if textura: continue
            wd = max(1.0, (0.55 + 0.95 * math.log10(max(ac / T, 1.0))) * u * 0.62)
            dr0.line([(b0 * su, a0 * su), (b1 * su, a1 * su)], fill=(118, 154, 190), width=int(round(wd)))
        print(f"  {len(r0)} tramos de río" + (" (no se dibujan: la hoja impresa ya los trae)" if textura else ""))
      except Exception as e: print("sin ríos:", repr(e)[:90])
    _P(0.62, "Girando y recortando al marco…")
    # ---- giro y recorte al marco ----
    gp = lambda x, y: (((x - X0) / cs) * su, ((Y1 - y) / cs) * su)                  # UTM -> píxel de la imagen ampliada
    a_tl, a_tr = gp(*cor["TL"]), gp(*cor["TR"]); ang = math.degrees(math.atan2(-(a_tr[1] - a_tl[1]), a_tr[0] - a_tl[0])); theta = -ang
    capa = capa.rotate(theta, resample=Image.BICUBIC, expand=True, fillcolor=(235, 227, 199)); Wr, Hr = capa.size
    c0x, c0y = Wu / 2, Hu / 2; ct, st = math.cos(math.radians(theta)), math.sin(math.radians(theta))
    rot = lambda a, b: (Wr / 2 + (a - c0x) * ct + (b - c0y) * st, Hr / 2 - (a - c0x) * st + (b - c0y) * ct)
    q = {k: rot(*gp(*v)) for k, v in cor.items()}
    L = int(math.ceil(max(q["TL"][0], q["BL"][0]))) + 1; R = int(math.floor(min(q["TR"][0], q["BR"][0]))) - 1
    Tt = int(math.ceil(max(q["TL"][1], q["TR"][1]))) + 1; B = int(math.floor(min(q["BL"][1], q["BR"][1]))) - 1
    capa = capa.crop((L, Tt, R, B)); kk = Ws / capa.width
    capa = capa.resize((Ws, int(round(capa.height * kk))), Image.LANCZOS); sw, sh = capa.size; su_e = su * kk; print(f"  giro {theta:.2f}° · losa {sw}×{sh}")
    to_px = lambda x, y: tuple(np.add(rot(*gp(x, y)), (-L, -Tt)) * kk)               # UTM -> píxel de la losa
    _P(0.68, "Armando la hoja…")
    # ---- lienzo ----
    mt = int(0.07 * ancho); band = int(0.135 * ancho); ox, oy = m, mt
    leg = None
    if geo:
        fo_l = _f("Poppins-Light.ttf", 9.4 * u); ncol = 3; line_h = 15.5 * u; gap = 26 * u; cw = (sw - gap * (ncol - 1)) / ncol
        leg = _leyenda_geo(geo, cw - 26 * u, fo_l, line_h, ncol); leg_h = int(58 * u + line_h * max(sum(len(l) for _, l in c) for c in leg) + 14 * u * len(leg[0]) * 0)
        band += leg_h
    H = mt + sh + band
    pap, rng = _papel(H, ancho)
    A = np.zeros((H, ancho), np.float32); A[oy:oy + sh, ox:ox + sw] = 1.0
    dsp = lambda a, dx, dy: np.roll(np.roll(a, dy, 0), dx, 1)
    s1 = ndi.gaussian_filter(dsp(A, int(-0.010 * ancho), int(0.009 * ancho)), 0.010 * ancho); s2 = ndi.gaussian_filter(dsp(A, int(-0.0025 * ancho), int(0.0025 * ancho)), 0.002 * ancho)
    mk = np.clip(0.60 * s1 + 0.50 * s2, 0, 0.80)[..., None]
    img = pap * (1 - mk * (1 - np.array([78, 64, 36], np.float32) / 255.0)); del pap, A, s1, s2, mk
    img[oy:oy + sh, ox:ox + sw] = np.asarray(capa, np.float32); del capa
    img += rng.normal(0, 2.2, (H, ancho, 1)).astype(np.float32); img = np.clip(img, 0, 255)
    im = Image.fromarray(img.astype(np.uint8)); del img
    dr = ImageDraw.Draw(im, "RGBA")
    P2 = lambda x, y: tuple(np.add(to_px(x, y), (ox, oy)))                           # UTM -> píxel del lienzo
    lum = lambda x, y, r=int(0.012 * ancho): float(np.asarray(im.crop((int(x - r), int(y - r), int(x + r), int(y + r))).convert("L"), np.float32).mean())
    # ---- marco, graticula ----
    dr.rectangle([ox - 1, oy - 1, ox + sw, oy + sh], outline=INK, width=max(2, int(1.6 * u)))
    TLL = Transformer.from_crs(4326, mc.EPSG, always_xy=True); paso = 1 / 12.0
    fo_t = _f("Poppins-Light.ttf", 8.6 * u)
    def dms(v, eje):
        s = "WE"[v > 0] if eje == "lon" else "SN"[v > 0]; v = abs(v); g = int(v + 1e-9); mn = int(round((v - g) * 60)) if abs(v - g) > 1e-9 else 0
        if mn == 60: g += 1; mn = 0
        return f"{g}°{mn:02d}' {s}"
    for k in range(int(math.ceil(lo0 / paso - 1e-6)), int(math.floor(lo1 / paso + 1e-6)) + 1):
        lo = k * paso; xt, yt = P2(*TLL.transform(lo, la1)); xb, yb = P2(*TLL.transform(lo, la0))
        for xx, yy, sg in ((xt, yt, -1), (xb, yb, 1)):
            dr.line([(xx, yy), (xx, yy + sg * -8 * u)] if False else [(xx, yy), (xx, yy + sg * 9 * u)], fill=INK, width=max(1, int(1.3 * u)))
        _texto(dr, (xt, yt - 24 * u), dms(lo, "lon"), fo_t, INK, tracking=0.05, anchor="c"); _texto(dr, (xb, yb + 14 * u), dms(lo, "lon"), fo_t, INK, tracking=0.05, anchor="c")
    for k in range(int(math.ceil(la0 / paso - 1e-6)), int(math.floor(la1 / paso + 1e-6)) + 1):
        la = k * paso; xl, yl = P2(*TLL.transform(lo0, la)); xr, yr = P2(*TLL.transform(lo1, la))
        dr.line([(xl, yl), (xl + 9 * u, yl)], fill=INK, width=max(1, int(1.3 * u))); dr.line([(xr, yr), (xr - 9 * u, yr)], fill=INK, width=max(1, int(1.3 * u)))
        _texto(dr, (xl - 12 * u, yl - 6 * u), dms(la, "lat"), fo_t, INK, tracking=0.05, anchor="r"); _texto(dr, (xr + 12 * u, yr - 6 * u), dms(la, "lat"), fo_t, INK, tracking=0.05)
    _P(0.72, "Descargando y colocando los nombres…")
    # ---- nombres ----
    colocados = []; omitidos = []; borde = []
    if nombres or curvas:
        occ = np.zeros((H, ancho), bool); lim_x0, lim_x1, lim_y0, lim_y1 = ox + 4 * u, ox + sw - 4 * u, oy + 4 * u, oy + sh - 4 * u
        def probar(mask, x0, y0, marg):
            a = np.pad(np.asarray(mask) > 40, marg); x0 = int(x0) - marg; y0 = int(y0) - marg; h, w = a.shape
            if x0 < lim_x0 or y0 < lim_y0 or x0 + w > lim_x1 or y0 + h > lim_y1: return None
            if marg: a = ndi.binary_dilation(a, iterations=marg)
            if (occ[y0:y0 + h, x0:x0 + w] & a).any(): return None
            return a, x0, y0
        def fijar(res):
            a, x0, y0 = res; occ[y0:y0 + a.shape[0], x0:x0 + a.shape[1]] |= a
        def pintar(mask, x, y, tc, hl, hw):
            x = int(x); y = int(y)
            if hw > 0:
                hm = mask.filter(ImageFilter.MaxFilter(2 * hw + 1)).point(lambda v: int(v * 0.42)); im.paste(Image.new("RGB", mask.size, hl), (x, y), hm)
            im.paste(Image.new("RGB", mask.size, tc), (x, y), mask)
        def tintas(cx, cy, azul=False):
            osc = lum(cx, cy) < 108
            if azul: return ((205, 228, 246), (14, 30, 52)) if osc else (AZUL, (250, 246, 228))
            return ((252, 250, 240), (20, 20, 14)) if osc else ((26, 26, 20), (250, 245, 225))
        hw = max(1, int(1.0 * u)); mrg = max(2, int(3.0 * u))
        orden = {"ciudad": 0, "sierra": 1, "pueblo": 2, "cumbre": 3, "rio": 4, "agua": 5, "paraje": 6, "relieve": 7, "sabana": 8}
        its = sorted(reunir_nombres(bbox, trabajo, T4), key=lambda it: (orden[it["clase"]], -it["pop"], it["nombre"])) if nombres else []
        if etiquetas is not None:                                                  # solo los grupos pedidos: poblados, parajes, picos, sierras, rios, agua, sabanas
            gs = [etiquetas] if isinstance(etiquetas, str) else list(etiquetas); mal = [g for g in gs if g not in GRUPOS_ETIQUETAS]
            if mal: raise ValueError(f"etiquetas desconocidas {mal}; usa {list(GRUPOS_ETIQUETAS)}")
            ok_cl = {c for g in gs for c in GRUPOS_ETIQUETAS[g]}; its = [it for it in its if it["clase"] in ok_cl]
        if not _tam_sierras(tam_sierras): its = [it for it in its if it["clase"] != "sierra"]
        if lineas_propias is not None:                                             # con capa propia, los ríos y sus nombres son los de la capa (no GeoNames ni OSM)
            quiere_rios = etiquetas is None or "rios" in ([etiquetas] if isinstance(etiquetas, str) else list(etiquetas))
            its = [it for it in its if it["clase"] != "rio"] + (_items_rios_propios(lineas_propias, P, mc.EPSG) if nombres and quiere_rios else [])
        grafo = None
        if segs is not None and len(segs[0]):
            try: grafo = _GrafoRios(segs, lambda r, c: P2(X0 + c * cs, Y1 - r * cs))
            except Exception as e: print("  sin rotulado curvo de ríos:", repr(e)[:80])
        acc_max = 1.0; usados = {}; mpx = wm / Ws; ocupados = set()                               # nombre -> nodos del río ya rotulado; nodos de cualquier río ya rotulado; m por píxel
        def _pts_trazo(it):
            pts = [P2(*T4.transform(lo, la)) for lo, la in it["trazo"]]
            return np.array([q for q in pts if ox < q[0] < ox + sw and oy < q[1] < oy + sh] or pts, np.float64)
        def _nodo_rio(it, cx, cy):                                                 # nodo de la red dibujada más cercano al río (a su trazo OSM si lo hay)
            if it.get("trazo"):
                pts = _pts_trazo(it); d, i = grafo.kd.query(pts); ok_ = np.flatnonzero(d <= 600.0 / mpx)
                if not len(ok_): return None
                aj = _ajeno(it["nombre"])
                lib = [j for j in ok_ if int(i[j]) not in ocupados and not aj[int(i[j])]]   # mejor un tramo que no sea ya de otro río (rotulado o con trazo OSM)
                mid = (len(pts) - 1) / 2; j = min(lib or list(ok_), key=lambda j: abs(j - mid)); return int(i[j])
            c = _candidatos(cx, cy, _ajeno(it["nombre"])); return c[0] if c else None
        def _candidatos(cx, cy, ajeno=None):                                                   # punto de GeoNames (aproximado, a menudo en la desembocadura): nodos libres a <1 km,
            d, i = grafo.kd.query((cx, cy), k=min(600, len(grafo.px)), distance_upper_bound=1000.0 / mpx)    # el cauce más grande y cercano primero
            sc = {}
            for dd, q in zip(np.atleast_1d(d), np.atleast_1d(i)):
                if not np.isfinite(dd) or int(q) in ocupados: continue               # un arroyo no se rotula sobre el cauce de un río mayor ya rotulado
                if ajeno is not None and ajeno[int(q)]: continue                     # ni sobre el trazo OSM de otro río (Yuboa sobre el Yuna en Bonao)
                sc[int(q)] = grafo.acc.get(int(q), 0.0) * math.exp(-dd * mpx / 400.0)
            orden_ = sorted(sc, key=sc.get, reverse=True); out = []; vis = set()
            for q in orden_:                                                       # uno por cauce: descarta nodos de la cadena de uno ya elegido
                if q in vis: continue
                out.append(q); vis.update(grafo.cadena(q)[0])
                if len(out) >= 4: break
            return out
        tol_trazo = max((60.0 if lineas_propias is not None else 400.0) / mpx, 2.0 if lineas_propias is not None else 4.0)   # la capa propia es el cauce dibujado: tolerancia corta
        def _guia(it):                                                             # (distancia de cada nodo de la red al trazo OSM del río, tolerancia); None sin trazo
            if not it.get("trazo"): return None
            if "_dist" not in it:
                from scipy.spatial import cKDTree
                it["_dist"], _ = cKDTree(_pts_trazo(it)).query(grafo.px)
            return it["_dist"], tol_trazo
        cache_ajeno = {}
        def _ajeno(nom):                                                           # nodos que van por el trazo OSM de otro río con nombre: no son de este
            k_ = _norm(nom)
            if k_ not in cache_ajeno:
                m = np.zeros(len(grafo.px), bool)
                for o in its:
                    if o["clase"] == "rio" and o.get("trazo") and _norm(o["nombre"]) != k_: m |= _guia(o)[0] <= tol_trazo
                cache_ajeno[k_] = m
            return cache_ajeno[k_]
        def _tramo(it, ids, k):
            """Índices [lo, hi] de la cadena que son de este río: cerca de su trazo OSM, o (sin trazo) toda la cadena,
            que ya termina donde el arroyo entra en un río mayor."""
            ik = ids.index(k)
            if not it.get("trazo"): return 0, len(ids) - 1
            from scipy.spatial import cKDTree
            dist, tol = _guia(it); ok_ = dist[ids] <= tol
            lo = hi = ik; hueco = 0
            for j in range(ik - 1, -1, -1):
                hueco = 0 if ok_[j] else hueco + 1
                if hueco > 25: break
                if ok_[j]: lo = j
            hueco = 0
            for j in range(ik + 1, len(ids)):
                hueco = 0 if ok_[j] else hueco + 1
                if hueco > 25: break
                if ok_[j]: hi = j
            return lo, hi
        def rio_curvo(nom, cx, cy, it):                                            # None = ya rotulado; True/False = colocado o no
            if grafo is None: return False
            ks = [_nodo_rio(it, cx, cy)] if it.get("trazo") else _candidatos(cx, cy, _ajeno(nom))
            ks = [k for k in ks if k is not None]
            if not ks: return False
            if any(k in usados.get(nom, ()) for k in ks): return None
            for k in ks:
                r_ = _rotular_rio(nom, it, k)
                if r_: return r_
            return False
        def _rotular_rio(nom, it, k):
            for esc in (1.0, 0.85, 0.7, 0.55):
                rel = min(1.0, it.get("_acc", 0.0) / acc_max)                     # el río principal de la hoja, algo más grande
                fo = _f("Gelasio-Italic.ttf", 10.4 * u * esc * (1 + 0.28 * rel ** 0.5)); adv, tr = _avance(nom, fo, 0.06); tw = int(sum(adv) + tr * (len(nom) - 1)) + 2
                cv = grafo.curva(k, 0.6 * fo.size, confluencia=not it.get("trazo"), guia=_guia(it))   # con trazo OSM manda el trazo; sin él, el arroyo acaba en la confluencia
                if cv is None: continue
                xs, ys, sc, ids, sn = cv; lo, hi = _tramo(it, ids, k)
                s_lo, s_hi = int(sn[lo]), min(int(sn[hi]), len(xs) - 1)              # la etiqueta solo va sobre el tramo de este río
                if s_hi - s_lo < tw + 4: continue
                for f_ in (0, .2, -.2, .4, -.4, .65, -.65, 1.0, -1.0, 1.5, -1.5, 2.2, -2.2, 3.0, -3.0, 4.0, -4.0):
                    s0 = int(min(max(sc - tw / 2 + f_ * tw, s_lo), s_hi - tw))
                    sx, sy = xs[s0:s0 + tw], ys[s0:s0 + tw]
                    if sx[-1] < sx[0]: sx, sy = sx[::-1], sy[::-1]
                    r = _texto_curvo(nom, fo, 0.06, sx, sy, 0.32 * fo.size + 1.6 * u)
                    if r is None: continue
                    lay, x0, y0 = r; rt = probar(lay, x0, y0, mrg)
                    if rt is None: continue
                    fijar(rt); tc, hl = tintas(float(sx[len(sx) // 2]), float(sy[len(sy) // 2]), True); pintar(lay, x0, y0, tc, hl, hw)
                    suyo = ids[lo:hi + 1]; usados.setdefault(nom, set()).update(suyo); ocupados.update(suyo); return True
            return False
        if grafo is not None:                                                      # ríos de mayor a menor (los trazos de OSM primero): el principal elige sitio antes que sus afluentes
            for it in its:
                if it["clase"] != "rio" or "_acc_propio" in it:
                    if "_acc_propio" in it: it["_acc"] = it["_acc_propio"]
                    continue
                if it.get("trazo"):
                    d, i = grafo.kd.query(_pts_trazo(it)); ok_ = i[d <= 600.0 / mpx]
                    it["_acc"] = max((grafo.acc.get(int(q), 0.0) for q in ok_), default=0.0)
                else:
                    k_ = _nodo_rio(it, *P2(it["x"], it["y"])); it["_acc"] = grafo.acc.get(k_, 0.0) if k_ is not None else 0.0
            acc_max = max([it.get("_acc", 0.0) for it in its] + [1.0])
            its.sort(key=lambda it: (orden[it["clase"]], 0 if (it["clase"] == "rio" and it.get("trazo")) else 1, -it.get("_acc", 0.0), -it["pop"], it["nombre"]))
        gz = ndi.gaussian_filter(P["z0"], 3.0); gy, gx = np.gradient(gz, cs)
        def grad_en(x, y, sig=None):
            j, i = int((x - X0) / cs), int((Y1 - y) / cs)
            if not (0 <= i < h2 and 0 <= j < w2): return 0.0, 0.0
            return float(gx[i, j]), float(gy[i, j])
        def ang_flujo(x, y):                                                       # dirección del arroyo: la del tramo de red más cercano o la pendiente
            if segs is not None and len(segs[0]):
                r0, c0, r1, c1, acc = segs; j, i = (x - X0) / cs, (Y1 - y) / cs
                d = np.hypot((c0 + c1) / 2 - j, (r0 + r1) / 2 - i); k = int(np.argmin(d))
                if d[k] * cs < 700:
                    dx, dy = (c1[k] - c0[k]), -(r1[k] - r0[k])
                    ux, uy = to_px(x + dx * cs * 0.01, y + dy * cs * 0.01); vx, vy = to_px(x, y)
                    return math.degrees(math.atan2(-(uy - vy), ux - vx))
            gxx, gyy = grad_en(x, y); ux, uy = to_px(x - gxx * 100, y - gyy * 100); vx, vy = to_px(x, y)
            return math.degrees(math.atan2(-(uy - vy), ux - vx))
        def ang_curva(x, y):                                                       # a lo largo de las curvas de nivel (sierras)
            gxx, gyy = grad_en(x, y); ux, uy = to_px(x - gyy * 100, y + gxx * 100); vx, vy = to_px(x, y)
            return math.degrees(math.atan2(-(uy - vy), ux - vx))
        def plana(a):
            a = (a + 180) % 360 - 180
            return a - 180 if a > 90 else a + 180 if a < -90 else a
        mar = _mascara_mar(P["z0"], cs, agua_lc, sin_datos=(dem.replace(".tif", "_sin_datos.tif") if isinstance(dem, str) else None), X0=X0, Y1=Y1)                                  # poblados y parajes cuyo punto cae en el mar (o en un lago) no llevan punto negro:
        en_mar = []                                                               # en el agua solo van los nombres azules (Bahía de Ocoa)
        for it in its:
            cl, nom = it["clase"], it["nombre"]; cx, cy = P2(it["x"], it["y"]); ok = False
            if cl in ("ciudad", "pueblo", "paraje"):
                j_, i_ = int((it["x"] - X0) / cs), int((Y1 - it["y"]) / cs)
                if 0 <= i_ < mar.shape[0] and 0 <= j_ < mar.shape[1] and mar[i_, j_]: en_mar.append(nom); omitidos.append(nom); continue
            if cl != "cumbre":                                                      # puntos sobre el borde del marco (centroides): se meten un poco
                ins = (60 if cl == "sierra" else 16) * u; cx = min(max(cx, ox + ins), ox + sw - ins); cy = min(max(cy, oy + ins), oy + sh - ins)
            if not (ox < cx < ox + sw and oy < cy < oy + sh): omitidos.append(nom); borde.append(nom); continue
            if cl in ("ciudad", "pueblo", "paraje"):
              for esc in (1.0, 0.85, 0.7):
                if ok: break
                mrg_ = mrg if esc > 0.8 else max(1, mrg // 2)
                fo = _f("Poppins-Medium.ttf" if cl != "paraje" else "Poppins-Regular.ttf", {"ciudad": 15.5, "pueblo": 11.2, "paraje": 8.8}[cl] * u * esc)
                rd = {"ciudad": 4.4, "pueblo": 3.2, "paraje": 2.3}[cl] * u; txt = nom.upper() if cl != "paraje" else nom
                lay = mh._capa_texto(txt, fo, 0.05 if cl != "paraje" else 0.02, 0); tw, th = lay.size; ty0 = 0.55 * fo.size; g = rd + 3 * u
                opciones = [(cx + g, cy - ty0), (cx - g - tw, cy - ty0), (cx - tw / 2, cy - rd - th + 0.05 * th), (cx - tw / 2, cy + rd + 1 * u),
                            (cx + 0.3 * g, cy - rd - th * 0.95), (cx - tw - 0.3 * g, cy - rd - th * 0.95), (cx + 0.3 * g, cy + rd), (cx - tw - 0.3 * g, cy + rd),
                            (cx + 2.2 * g, cy - ty0), (cx - 2.2 * g - tw, cy - ty0), (cx - tw / 2, cy - rd - 1.6 * th), (cx - tw / 2, cy + rd + 0.7 * th),
                            (cx + g, cy - ty0 - th * 0.9), (cx + g, cy - ty0 + th * 0.9), (cx - g - tw, cy - ty0 - th * 0.9), (cx - g - tw, cy - ty0 + th * 0.9)]
                dot = Image.new("L", (int(2 * rd) + 2, int(2 * rd) + 2), 0); ImageDraw.Draw(dot).ellipse([0, 0, 2 * rd, 2 * rd], fill=255)
                for tx, ty in opciones:
                    rt = probar(lay, tx, ty, mrg_)
                    if rt is None: continue
                    rd_ = probar(dot, cx - rd - 1, cy - rd - 1, mrg_)
                    if rd_ is None: continue
                    fijar(rt); fijar(rd_); ok = True
                    tc, hl = tintas(cx, cy); pintar(lay, tx, ty, tc, hl, hw)
                    dr.ellipse([cx - rd, cy - rd, cx + rd, cy + rd], fill=(250, 248, 238), outline=(40, 40, 30), width=max(1, int(1.1 * u)))
                    break
            elif cl == "cumbre":
                j, i = int(round((it["x"] - X0) / cs)), int(round((Y1 - it["y"]) / cs)); r_ = max(2, int(round(250 / cs)))
                if 0 <= i < h2 and 0 <= j < w2:                                   # ajusta a la cota máxima cercana
                    i0, j0 = max(i - r_, 0), max(j - r_, 0); sub = P["z0"][i0:i + r_ + 1, j0:j + r_ + 1]; ii, jj = np.unravel_index(int(np.argmax(sub)), sub.shape)
                    cota = float(it.get("cota") or sub[ii, jj]); cx, cy = P2(X0 + (j0 + jj + .5) * cs, Y1 - (i0 + ii + .5) * cs)
                else: continue
                tr_ = 5.2 * u
                tri = Image.new("L", (int(2 * tr_) + 2, int(2 * tr_) + 2), 0); ImageDraw.Draw(tri).polygon([(tr_, 0), (2 * tr_, 1.7 * tr_), (0, 1.7 * tr_)], fill=255)
                for esc in (1.0, 0.85, 0.7):
                    if ok: break
                    fo = _f("Gelasio-Italic.ttf", 11.2 * u * esc); fa = _f("Poppins-Light.ttf", 8.4 * u * esc)
                    lay = _bloque([(nom, fo, 0.03), (f"{cota:,.0f} m".replace(",", " "), fa, 0.04)]); tw, th = lay.size; g = tr_ + 3 * u
                    for tx, ty in [(cx + g, cy - 0.45 * fo.size), (cx - g - tw, cy - 0.45 * fo.size), (cx - tw / 2, cy - tr_ - th - 1 * u), (cx - tw / 2, cy + 1.2 * tr_),
                                   (cx + g, cy - th), (cx + g, cy), (cx - g - tw, cy - th), (cx - g - tw, cy), (cx + 2.2 * g, cy - 0.45 * fo.size), (cx - 2.2 * g - tw, cy - 0.45 * fo.size)]:
                        rt = probar(lay, tx, ty, mrg); rs = probar(tri, cx - tr_, cy - tr_, mrg)
                        if rt is None or rs is None: continue
                        fijar(rt); fijar(rs); ok = True; tc, hl = tintas(cx, cy); pintar(lay, tx, ty, tc, hl, hw)
                        dr.polygon([(cx, cy - tr_), (cx + tr_, cy + 0.85 * tr_), (cx - tr_, cy + 0.85 * tr_)], fill=(250, 248, 238), outline=(30, 30, 24)); break
            elif cl in ("rio", "agua", "relieve", "sierra", "sabana"):
                est = {"rio": (10.4, 0.06), "agua": (10.6, 0.10), "relieve": (10.2, 0.05), "sierra": (21.0, 0.30), "sabana": (10.0, 0.22)}[cl]
                fuente = "Gelasio-Italic.ttf"
                if cl == "sierra":                                                  # sierras, firmes y cuchillas: estilo y tamaño a escoger, sin pasar de ~30 % del ancho
                    fuente, t0, trk, mayus = ESTILOS_SIERRAS[estilo_sierras]; est = (t0 * _tam_sierras(tam_sierras), trk)
                    txt = nom.upper() if mayus else nom
                    adv_, tr_ = _avance(txt, _f(fuente, est[0] * u), est[1]); larg = sum(adv_) + tr_ * (len(txt) - 1)
                    if larg > 0.30 * sw: est = (est[0] * 0.30 * sw / larg, est[1])
                else: txt = nom
                if cl == "rio":                                                    # sobre el curso del río, en curva
                    rc = rio_curvo(nom, cx, cy, it)
                    if rc is None: continue
                    if not rc: omitidos.append(nom); continue                      # sin tramo dibujado donde rotularlo: mejor no ponerlo que ponerlo suelto
                    ok = True
                if cl == "rio": a0 = plana(ang_flujo(it["x"], it["y"]))
                elif cl == "sierra": a0 = plana(ang_curva(it["x"], it["y"]))
                else: a0 = 0.0
                azul = cl in ("rio", "agua"); tc, hl = tintas(cx, cy, azul)
                if cl == "sierra": tc, hl = ((60, 46, 28), (250, 244, 222)) if lum(cx, cy) >= 108 else ((250, 244, 222), (30, 22, 10))
                if cl == "sabana": tc, hl = ((70, 78, 40), (250, 245, 225)) if lum(cx, cy) >= 108 else ((240, 240, 205), (24, 26, 12))
                fo = _f(fuente, est[0] * u); nx, ny = -math.sin(math.radians(a0)), -math.cos(math.radians(a0))
                for esc in (1.0, 0.85, 0.7, 0.55):
                    if ok: break
                    fo = _f(fuente, est[0] * u * esc); lay = mh._capa_texto(txt, fo, est[1], a0); tw, th = lay.size
                    offs = [0] if cl in ("sierra", "sabana") else [0, 1, -1, 2, -2]
                    cand = [(dl * 0.55 * lay.width * (1 if abs(a0) < 80 else 0.6), dn) for dn in offs for dl in (0, 0.4, -0.4, 0.8, -0.8)] if cl in ("rio", "agua", "relieve") else \
                           [(dl * 0.9 * lay.width, dn * lay.height) for dn in (0, 1.2, -1.2, 2.4, -2.4) for dl in (0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5)]
                    for dl, dn in cand:
                        ux, uy = math.cos(math.radians(a0)), -math.sin(math.radians(a0)); sep = dn * (th * 0.55 + 2 * u)
                        px_, py_ = cx + ux * dl + nx * sep - tw / 2, cy + uy * dl + ny * sep - th / 2
                        rt = probar(lay, px_, py_, mrg)
                        if rt is None: continue
                        fijar(rt); pintar(lay, px_, py_, tc, hl, hw); ok = True; break
                    if ok: break
            if ok: colocados.append((nom, cl, it["fuente"], round(it["lon"], 5), round(it["lat"], 5)))
            else: omitidos.append(nom)
        if curvas and zc_suave is not None:                                       # cotas sobre las curvas maestras, donde quepan
            niv = curvas * indice; zs_ = ndi.gaussian_filter(P["z0"], 2.0); gi, gj = np.gradient(zs_, cs); gg = np.hypot(gi, gj); rng_c = np.random.default_rng(3); nlab = 0
            celda = max(40, int(1500 / cs)); fo_c = _f("Poppins-Regular.ttf", 7.6 * u)
            for ci in range(0, h2, celda):
                for cj in range(0, w2, celda):
                    sub = zs_[ci:ci + celda, cj:cj + celda]; gsub = gg[ci:ci + celda, cj:cj + celda]
                    if sub.size == 0: continue
                    for lev in range(int(math.ceil(sub.min() / niv)), int(math.floor(sub.max() / niv)) + 1):
                        cand = np.argwhere((np.abs(sub - lev * niv) < 0.5 * np.maximum(gsub, 1e-3) * cs) & (gsub > 0.06) & (gsub * cs < niv / 2.2))
                        if not len(cand): continue
                        for k in rng_c.permutation(len(cand))[:6]:
                            ii, jj = cand[k]; xx = X0 + (cj + jj + .5) * cs; yy = Y1 - (ci + ii + .5) * cs; px_c, py_c = P2(xx, yy)
                            if not (lim_x0 + 20 * u < px_c < lim_x1 - 20 * u and lim_y0 + 20 * u < py_c < lim_y1 - 20 * u): continue
                            lay = mh._capa_texto(f"{lev * niv:.0f}", fo_c, 0.04, plana(ang_curva(xx, yy)))
                            rt = probar(lay, px_c - lay.width / 2, py_c - lay.height / 2, max(2, mrg))
                            if rt is None: continue
                            fijar(rt); tc, hl = ((70, 44, 22), (248, 236, 205)) if lum(px_c, py_c) >= 100 else ((250, 238, 200), (40, 24, 10))
                            pintar(lay, px_c - lay.width / 2, py_c - lay.height / 2, tc, hl, max(1, int(1.2 * u))); nlab += 1; break
            print(f"  {nlab} cotas en curvas maestras")
        if nombres and en_mar: print(f"  en el mar (sin punto negro): {', '.join(en_mar)}")
        if nombres: print(f"  nombres: {len(colocados)} colocados, {len(omitidos)} sin colocar ({len(borde)} fuera del marco)" + (f" ({', '.join(omitidos[:8])}{'…' if len(omitidos) > 8 else ''})" if omitidos else ""))
        if nombres:
          with open(os.path.splitext(salida)[0] + "_nombres.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh); w.writerow(["nombre", "clase", "fuente", "lon", "lat", "colocado"])
            for r in colocados: w.writerow([*r, 1])
            for n in omitidos: w.writerow([n, "", "", "", "", 0])
    _P(0.92, "Cartela y créditos…")
    # ---- cartela inferior ----
    by0 = oy + sh + int(0.045 * ancho); ink = INK
    _texto(dr, (ox, by0), "HOJA TOPOGRÁFICA" + (f" {codigo}" if codigo else ""), _f("Poppins-Regular.ttf", 12 * u), ink, tracking=0.55)
    fo = _f("Poppins-Medium.ttf", 44 * u); _texto(dr, (ox, by0 + 22 * u), nombre.upper(), fo, ink, tracking=0.28)
    _texto(dr, (ox, by0 + 22 * u + fo.size * 1.35), f"{subtitulo} · Escala 1:50 000", _f("Poppins-Light.ttf", 11.5 * u), ink, tracking=0.08)
    km = 5; Lk = km * 1000 / cs * su_e; bx0 = ox + sw / 2 - Lk / 2; yb = by0 + 40 * u
    for k in range(0, 5):
        xa = bx0 + Lk * k / 4; xb = bx0 + Lk * (k + 1) / 4
        if k < 4: dr.rectangle([xa, yb, xb, yb + 6 * u], fill=ink if k % 2 == 0 else (245, 240, 222), outline=ink, width=max(1, int(1 * u)))
    for k in range(0, 5, 2 if False else 1):
        xx = bx0 + Lk * k / 4
        if k in (0, 2, 4): _texto(dr, (xx, yb + 12 * u), f"{km * k / 4:g}" + (" km" if k == 4 else ""), _f("Poppins-Light.ttf", 9.5 * u), ink, anchor="c")
    if leg:
        ly = by0 + 112 * u
        dr.line([(ox, ly - 14 * u), (ox + sw, ly - 14 * u)], fill=(150, 134, 96), width=max(1, int(1 * u)))
        _texto(dr, (ox, ly), ("LEYENDA GEOMORFOLÓGICA" if geomorfologia else "LEYENDA GEOLÓGICA"), _f("Poppins-Regular.ttf", 11.5 * u), ink, tracking=0.45)
        _texto(dr, (ox + sw, ly + 2 * u), ("formaciones superficiales de la hoja geomorfológica 1:100 000 del SGN (solo las que aparecen en esta hoja)" if geomorfologia else "unidades de la hoja geológica 1:50 000 del SGN, de más joven (arriba) a más antigua"), _f("Poppins-Light.ttf", 9.2 * u), (96, 86, 62), tracking=0.04, anchor="r")
        ly += 28 * u
        for ci, cgr in enumerate(leg):
            x0c = ox + ci * (cw + gap); yy = ly
            for color, ls in cgr:
                hh = line_h * len(ls)
                dr.rectangle([x0c, yy + 2 * u, x0c + 17 * u, yy + hh - 2 * u], fill=tuple(int(c * np.array([240, 233, 210][k]) / 255) for k, c in enumerate(color)), outline=(84, 60, 34), width=max(1, int(0.9 * u)))
                for j, (t, prim) in enumerate(ls):
                    _texto(dr, (x0c + 26 * u + (0 if prim else 16 * u), yy + j * line_h), t, fo_l, ink, tracking=0.02)
                yy += hh + 3 * u
    xr = ox + sw
    _texto(dr, (xr, by0), f"Relieve: {credito_dem}" + ("" if (textura or geologia or geomorfologia) else f" · Cobertura: Esri {anio_lc}") + (f" · Curvas cada {curvas} m" if curvas else ""), _f("Poppins-Light.ttf", 9.2 * u), (96, 86, 62), tracking=0.05, anchor="r")
    lin2 = (f"Geología: SGN, hoja 1:50 000 {h0.get('geo', ('',))[0] if h0.get('geo') else ''} (IGME-BRGM-INYPSA, 2007-2010) · Nombres: GeoNames y OSM" if geologia else f"Geomorfología: SGN, hoja 1:100 000 {(__import__('geomorfologia_hoja').cuadrante(codigo) or ('',''))[0]} (IGME-BRGM-INYPSA, 2002-2010) · Nombres: GeoNames y OSM" if geomorfologia else "Textura: hoja topográfica 1:50 000 (DMA/NIMA, 1989; Biblioteca PCL, UT Austin)" if textura else "Nombres: GeoNames y OpenStreetMap · Marco: hoja 1:50 000")
    if rios and not textura:                                                    # ríos de la capa propia: se dice de dónde vienen
        cr = credito_rios or ("Geoside" if "geoside" in os.path.basename(str(rios)).lower() else "capa propia")
        lin2 = lin2.replace("Nombres: GeoNames y OpenStreetMap", "Nombres: GeoNames y OSM").replace("Nombres: GeoNames y OSM", f"Ríos: {cr} · Nombres: GeoNames y OSM")
    _texto(dr, (xr, by0 + 17 * u), lin2, _f("Poppins-Light.ttf", 9.2 * u), (96, 86, 62), tracking=0.05, anchor="r")
    _texto(dr, (xr, by0 + 34 * u), "Diseño estilo pergamino · Elaboración: @Elisaury Suarez", _f("Poppins-Light.ttf", 9.2 * u), (96, 86, 62), tracking=0.05, anchor="r")
    _P(0.96, "Guardando la imagen…")
    if salida.lower().endswith(".png"): im.save(salida, optimize=False, compress_level=6, dpi=(300, 300))       # PNG: sin pérdida
    else: im.save(salida, quality=calidad_jpg, subsampling=0, dpi=(300, 300))
    print("listo:", salida, im.size)
    if mostrar:
        try:
            from IPython.display import display; display(im.resize((ancho // 4, H // 4)))
        except Exception: pass
    _P(1.0, "Listo")
    return salida
