"""Hojas geomorfológicas 1:100 000 del SGN (PDF vectorial «HGM<cuadrante>_<Nombre>.pdf») -> mapa de formaciones superficiales en una malla UTM 19N.

Cada cuadrante 1:100 000 cubre cuatro hojas topográficas 1:50 000 (I-IV): la hoja «5970 III» (Polo) cae en el cuadrante 5970 (Barahona).
Pasos:
  1. Georreferencia con las marcas de grados (graticula en lat/lon impresa en el marco, cada 5'): ajuste afín píxel-PDF -> UTM 19N (WGS84)
     por mínimos cuadrados, comparando la longitud/latitud de cada marca con la de la transformación.
  2. Lee la leyenda «FORMACIONES SUPERFICIALES»: recuadros de color con una letra de unidad, su descripción y el grupo (fluviales, marinas, lacustres…).
  3. Rasteriza los rellenos del recuadro del mapa, en el orden de dibujo, con un número de clase por color.
  4. `geologia_hoja.clases_en_malla(...)` remuestrea ese ráster a cualquier malla UTM (mismo formato de salida que `geologia_hoja.leer_hoja`).
No se reproducen tramas ni símbolos lineales (fallas, escarpes…), solo el color de relleno de cada formación.
"""
import os, re, unicodedata, urllib.request
import numpy as np

URL_HGM100 = "https://sgn.gob.do/images/docs/repo/mgm100/HGM{codigo}_{nombre}.pdf"
CUADRANTES = {
    "5869": "CaboRojo", "5870": "Pedernales", "5871": "Jimani", "5873": "Restauracion", "5874": "Dajabon", "5875": "MonteCristi",
    "5969": "Enriquillo", "5970": "Barahona", "5971": "Neiba", "5973": "ArroyoLimon", "5974": "Mao", "5975": "LaIsabela",
    "6070": "SabanaBuey", "6071": "Azua", "6072": "Constanza", "6073": "LaVega", "6074": "Santiago", "6075": "PuertoPlata",
    "6170": "Bani", "6172": "Bonao", "6173": "SFcodeMacoris", "6174": "Salcedo", "6175": "SabanetadeYasica",
    "6271": "SantoDomingo", "6272": "MontePlata", "6273": "Sanchez", "6274": "Nagua", "6371": "SPedrodeMacoris", "6372": "ElSeibo", "6373": "Samana",
    "6470": "Granchorra", "6471": "laRomana", "6472": "LasLisas", "6571_72": "Juanillo-Bavaro",
}


def cuadrante(codigo):
    """'5970 III' / '5970-III' / '5970' -> ('5970', 'Barahona'); None si el SGN no publica ese cuadrante."""
    m = re.match(r"\s*(\d{4})", str(codigo))
    if not m: return None
    c = m.group(1)
    if c in ("6571", "6572"): c = "6571_72"
    return (c, CUADRANTES[c]) if c in CUADRANTES else None


def descargar(codigo, nombre=None, carpeta="datos_sgn100"):
    """Baja la hoja geomorfológica 1:100 000 del cuadrante de `codigo` (p. ej. '5970 III' o '5970') si no está en caché."""
    q = cuadrante(codigo)
    if q is None and nombre: q = (str(codigo), nombre)
    if q is None: raise RuntimeError(f"El SGN no publica hoja geomorfológica 1:100 000 para «{codigo}».")
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, f"HGM{q[0]}_{q[1]}.pdf")
    if not os.path.exists(ruta) or os.path.getsize(ruta) < 100000:
        req = urllib.request.Request(URL_HGM100.format(codigo=q[0], nombre=q[1]), headers={"User-Agent": "curl/8.5.0"})        # sgn.gob.do rechaza el agente de urllib
        with urllib.request.urlopen(req, timeout=240) as r, open(ruta, "wb") as f:
            f.write(r.read())
    return ruta


def _k(c):
    return tuple(round(float(v), 3) for v in c)


def _sin_acentos(s):
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()


def _marco(dr, pg=None):
    """Recuadro del mapa: la unión de las franjas de imagen del mapa (si las hay); si no, el rectángulo grande más pequeño."""
    if pg is not None:
        bbs = [pg.get_image_bbox(im) for im in pg.get_images(full=True) if im[2] >= 1500 and im[3] <= 400]
        if len(bbs) >= 3:
            import pymupdf
            r = pymupdf.Rect(bbs[0])
            for b in bbs[1:]: r |= b
            return r
    c = [d["rect"] for d in dr if d["rect"].width > 1000 and d["rect"].height > 700]
    if not c: raise RuntimeError("No encuentro el marco del mapa.")
    return max(c, key=lambda r: r.width * r.height)


def _grados(t):
    m = re.fullmatch(r"(\d+)°(\d+)'(\d+(?:\.\d+)?)\"([NSEW])", t.strip())
    if not m: return None
    v = int(m[1]) + int(m[2]) / 60 + float(m[3]) / 3600
    return -v if m[4] in "SW" else v


def _georref(pg, dr, marco):
    """-> (coef_E, coef_N, error_mediano_m): E, N = coef · [x, y, 1] (UTM 19N WGS84), ajustadas con las marcas de grados del marco."""
    from pyproj import Transformer
    from scipy.optimize import least_squares
    fx0, fy0, fx1, fy1 = marco.x0, marco.y0, marco.x1, marco.y1
    vt, ht = [], []                                                              # marcas largas (cada 5'): verticales (arriba/abajo) y horizontales (izq./der.)
    for d in dr:
        r = d["rect"]
        if r.width < 2 and 3.5 < r.height < 9 and (abs(r.y1 - fy0) < 3 or abs(r.y0 - fy1) < 3): vt.append(((r.x0 + r.x1) / 2, "t" if abs(r.y1 - fy0) < 3 else "b"))
        elif r.height < 2 and 3.5 < r.width < 9 and (abs(r.x1 - fx0) < 3 or abs(r.x0 - fx1) < 3): ht.append(((r.y0 + r.y1) / 2, "l" if abs(r.x1 - fx0) < 3 else "r"))
    obs = []                                                                     # (x, y, "lon"|"lat", valor)
    for w in pg.get_text("words"):
        v = _grados(w[4])
        if v is None: continue
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        if w[4].endswith(("W", "E")):
            lado = "t" if cy < fy0 else "b" if cy > fy1 else None
            c = [x for x, s in vt if s == lado and abs(x - cx) < 14]
            if lado and c: x = min(c, key=lambda x: abs(x - cx)); obs.append((x, fy0 if lado == "t" else fy1, "lon", v))
        else:
            lado = "l" if cx < fx0 else "r" if cx > fx1 else None
            c = [y for y, s in ht if s == lado and abs(y - cy) < 14]
            if lado and c: y = min(c, key=lambda y: abs(y - cy)); obs.append((fx0 if lado == "l" else fx1, y, "lat", v))
    if sum(o[2] == "lon" for o in obs) < 4 or sum(o[2] == "lat" for o in obs) < 4: raise RuntimeError("No encuentro suficientes marcas de grados en el marco de la hoja geomorfológica.")
    lon_m = np.mean([o[3] for o in obs if o[2] == "lon"]); lat_m = np.mean([o[3] for o in obs if o[2] == "lat"])
    T = Transformer.from_crs(32619, 4326, always_xy=True); T0 = Transformer.from_crs(4326, 32619, always_xy=True)
    E0, N0 = T0.transform(lon_m, lat_m); xc, yc = (fx0 + fx1) / 2, (fy0 + fy1) / 2; s0 = 100000 * 0.0254 / 72            # 1 pt a 1:100 000
    kx = 111320 * np.cos(np.radians(lat_m)); ky = 110574
    def pt(p, x, y): return p[0] * x + p[1] * y + p[2], p[3] * x + p[4] * y + p[5]
    def res(p):
        out = []
        for x, y, tipo, v in obs:
            E, N = pt(p, x, y); lo, la = T.transform(E, N)
            out.append((lo - v) * kx if tipo == "lon" else (la - v) * ky)
        return out
    p0 = [s0, 0, E0 - s0 * xc, 0, -s0, N0 + s0 * yc]
    sol = least_squares(res, p0, x_scale=[1e-2, 1e-2, 10, 1e-2, 1e-2, 10]); r = np.abs(res(sol.x))
    p = sol.x
    return (p[0], p[1], p[2]), (p[3], p[4], p[5]), float(np.median(r))


def _leyenda(pg, dr, marco):
    """-> lista de dict(color, unidades=[letras], textos={letra: descripcion}, grupo, y) en el orden de la leyenda «FORMACIONES SUPERFICIALES»."""
    lineas = []
    for b in pg.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            if t: lineas.append((l["bbox"][0], l["bbox"][1], l["bbox"][2], l["bbox"][3], t))
    head = [l for l in lineas if _sin_acentos(l[4]).upper().startswith("FORMACIONES SUPERFICIALES") and l[2] < marco.x0]
    if not head: raise RuntimeError("No encuentro la leyenda «FORMACIONES SUPERFICIALES» en la hoja geomorfológica.")
    hx0, hy0 = head[0][0], head[0][1]
    xmax = marco.x0 - 20
    # recuadros de color de la leyenda (a la derecha del encabezado de la leyenda de formas) y su letra
    sw = []
    for d in dr:
        f = d.get("fill")
        r = d["rect"]
        if not f or not (38 < r.width < 80 and 12 < r.height < 40 and hx0 - 25 < r.x0 < xmax and hy0 < r.y0 < marco.y1 + 80): continue
        if min(f) > 0.985 or max(f) < 0.02: continue
        sw.append((r, f))
    words = pg.get_text("words")
    grupos = [(l[1], l[4].title()) for l in lineas if _sin_acentos(l[4]).upper().startswith("FORMACIONES ") and not _sin_acentos(l[4]).upper().startswith("FORMACIONES SUPERFICIALES") and hx0 - 10 < l[0] < xmax and l[1] > hy0]
    grupos.sort()
    cuerpo = [l for l in lineas if hx0 - 10 < l[0] < xmax and l[1] > hy0 and not _sin_acentos(l[4]).upper().startswith("FORMACIONES ")]
    sw.sort(key=lambda s: (s[0].x0 // 200, s[0].y0))
    out, usados_lineas = {}, set()
    for r, f in sw:
        cw = [w for w in words if r.x0 <= (w[0] + w[2]) / 2 <= r.x1 and r.y0 <= (w[1] + w[3]) / 2 <= r.y1]
        letra = cw[0][4] if cw and len(cw[0][4]) <= 2 else None
        if not letra: continue
        # texto: líneas a la derecha del recuadro, en su fila y las de continuación inmediatas
        fila = [l for l in cuerpo if l[0] >= r.x1 and l[0] - r.x1 < 40 and r.y0 - 6 <= (l[1] + l[3]) / 2 <= r.y1 + 6]
        txt = ""
        if fila:
            fila.sort(key=lambda l: l[1]); y_ult = fila[0][3]; txt = fila[0][4]
            for l in cuerpo:
                if l in fila: continue
                if l[0] >= r.x1 and l[0] - r.x1 < 40 and 0 <= l[1] - y_ult < 7 and l[1] > fila[0][1]: txt += " " + l[4]; y_ult = l[3]
        txt = re.sub(r"^\s*" + re.escape(letra) + r"\.?\s+", "", txt.strip(), flags=re.I)
        g = [t for y, t in grupos if y < r.y0]
        out.setdefault(_k(f), dict(color=_k(f), unidades=[], textos={}, grupo=g[-1] if g else "", y=r.y0))
        e = out[_k(f)]
        if letra not in e["textos"]: e["unidades"].append(letra); e["textos"][letra] = txt
    ley = sorted(out.values(), key=lambda e: e["y"] if e["y"] else 0)
    ley.sort(key=lambda e: 0)                                                   # estable: conserva el orden de la leyenda (arriba a abajo)
    return ley


def _subcaminos(items):
    from geologia_hoja import _subcaminos as sc
    return sc(items)


def _imagenes_mapa(doc, pg, marco, S):
    """Mapa impreso como imágenes (franjas de ~17 m/px): se une en un ráster RGB a S px/pt alineado con el marco; None si el mapa es vectorial."""
    import pymupdf
    from PIL import Image
    fr = []
    for im in pg.get_images(full=True):
        if im[2] < 1500: continue
        bb = pg.get_image_bbox(im)
        if bb.width < 0.9 * marco.width or bb.y1 < marco.y0 - 5 or bb.y0 > marco.y1 + 5: continue
        pix = pymupdf.Pixmap(doc, im[0])
        if pix.n != 3: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
        fr.append((bb, np.ascontiguousarray(a[::-1])))                         # las franjas vienen invertidas en vertical
    if not fr: return None
    W_ = int(round(marco.width * S)) + 1; H_ = int(round(marco.height * S)) + 1
    out = np.zeros((H_, W_, 3), np.uint8) + 255
    for bb, a in sorted(fr, key=lambda t: t[0].y0):
        y0 = int(round((bb.y0 - marco.y0) * S)); y1 = int(round((bb.y1 - marco.y0) * S)); x0 = int(round((bb.x0 - marco.x0) * S))
        if y1 <= y0: continue
        b = np.asarray(Image.fromarray(a).resize((int(round(bb.width * S)), y1 - y0), Image.NEAREST))
        ya, yb = max(0, y0), min(H_, y1); xa, xb = max(0, x0), min(W_, x0 + b.shape[1])
        out[ya:yb, xa:xb] = b[ya - y0:yb - y0, :xb - xa]
    return out


def _clases_raster(rgb, ley, tol=3, relleno_px=5):
    """Clase por píxel = color de leyenda más cercano (tolerancia `tol`); las líneas y símbolos de color (no blancos) dentro de `relleno_px` toman la clase vecina."""
    from scipy import ndimage as ndi
    cls = np.zeros(rgb.shape[:2], np.uint8); sub = rgb.astype(np.int16)
    for i, u in enumerate(ley):
        c = np.array([int(round(v * 255)) for v in u["color"]], np.int16)
        cls[(np.abs(sub - c).max(axis=2) <= tol) & (cls == 0)] = i + 1
    ya = cls > 0
    if ya.any():
        d, (iy, ix) = ndi.distance_transform_edt(~ya, return_indices=True)
        blanco = (rgb.min(axis=2) >= 250)
        cls = np.where(~ya & ~blanco & (d <= relleno_px), cls[iy, ix], cls)
    return cls


def leer_hoja(pdf, px_por_pt=2.0, verbose=True, cobertura_min=0.03):
    """Lee la hoja y devuelve dict(clases=ráster uint8 (0 = sin unidad), colores=[(r,g,b)], unidades=[...], cE, cN, marco, px_por_pt), igual que geologia_hoja.leer_hoja."""
    import pymupdf
    doc = pymupdf.open(pdf); pg = doc[0]; dr = pg.get_drawings(); mr = _marco(dr, pg)
    cE, cN, err = _georref(pg, dr, mr)
    ley = _leyenda(pg, dr, mr)
    if verbose: print(f"  georreferencia: error mediano {err:.1f} m; leyenda: {len(ley)} colores, unidades {''.join(sorted({n for u in ley for n in u['unidades']}))}")
    if len(ley) < 2: raise RuntimeError("No pude leer la leyenda de esta hoja geomorfológica (formato distinto).")
    S = px_por_pt
    rgb = _imagenes_mapa(doc, pg, mr, S); ras = rgb is not None
    if ras:
        cls = _clases_raster(rgb, ley, relleno_px=max(2, int(round(2.5 * S)))); del rgb
    else:
        cls = _clases_vectorial(dr, ley, mr, S)
    n_pres = {i + 1: int((cls == i + 1).sum()) for i in range(len(ley))}
    keep = [i for i in range(len(ley)) if n_pres[i + 1] > 0]                      # solo las unidades que aparecen en la hoja
    if len(keep) < len(ley):
        remap = np.zeros(len(ley) + 1, np.uint8)
        for j, i in enumerate(keep): remap[i + 1] = j + 1
        cls = remap[cls]; ley = [ley[i] for i in keep]
    if ras and cobertura_min and (cls > 0).mean() < cobertura_min: raise RuntimeError("Los colores de la leyenda no coinciden con los del mapa de esta hoja geomorfológica (el SGN usó otra paleta); no se puede clasificar de forma fiable.")
    if verbose: print(f"  ráster {cls.shape[1]}x{cls.shape[0]} px; cobertura {100 * (cls > 0).mean():.0f}%; {len(ley)} colores presentes")
    return dict(clases=cls, colores=[tuple(int(round(v * 255)) for v in u["color"]) for u in ley], unidades=ley, cE=cE, cN=cN,
                marco=(mr.x0, mr.y0, mr.x1, mr.y1), px_por_pt=S)


def _clases_vectorial(dr, ley, mr, S):
    """Respaldo para hojas cuyo mapa es vectorial (rellenos de polígono)."""
    from PIL import Image, ImageDraw, ImageChops
    idx = {u["color"]: i + 1 for i, u in enumerate(ley)}
    x0, y0, x1, y1 = mr.x0, mr.y0, mr.x1, mr.y1
    W_, H_ = int(round((x1 - x0) * S)) + 1, int(round((y1 - y0) * S)) + 1
    cls = Image.new("L", (W_, H_), 0)
    for d in dr:
        f = d.get("fill")
        if not f: continue
        c = idx.get(_k(f))
        if not c: continue
        r = d["rect"]
        if r.x1 < x0 or r.x0 > x1 or r.y1 < y0 or r.y0 > y1 or r.width * r.height < 0.5 or r.x0 < x0 - 5 and r.x1 < x0: continue
        if r.x1 < x0 + 5 or r.x0 > x1 - 5: continue
        subs = _subcaminos(d["items"])
        if not subs: continue
        bx0, by0 = int(np.floor((max(r.x0, x0) - x0) * S)), int(np.floor((max(r.y0, y0) - y0) * S))
        bx1, by1 = int(np.ceil((min(r.x1, x1) - x0) * S)) + 1, int(np.ceil((min(r.y1, y1) - y0) * S)) + 1
        if bx1 <= bx0 or by1 <= by0: continue
        mask = Image.new("1", (bx1 - bx0, by1 - by0), 0)
        for s_ in subs:
            t = Image.new("1", mask.size, 0)
            ImageDraw.Draw(t).polygon([((x - x0) * S - bx0, (y - y0) * S - by0) for x, y in s_], fill=1)
            mask = ImageChops.logical_xor(mask, t) if d.get("even_odd", True) and len(subs) > 1 else ImageChops.logical_or(mask, t)
        cls.paste(c, (bx0, by0), mask)
    return np.array(cls)
