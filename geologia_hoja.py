"""Hojas geológicas 1:50 000 del SGN (PDF vectorial, series «MG_<codigo>_<Nombre>.pdf») -> mapa de unidades en una malla UTM 19N.

Pasos:
  1. Georreferencia con la cuadrícula kilométrica azul impresa (líneas + rótulos de este y norte); ajuste afín píxel-PDF -> UTM.
  2. Lee la leyenda: cada recuadro de color con los números de unidad que contiene y su descripción.
  3. Rasteriza los rellenos del recuadro del mapa, en el orden de dibujo, con un número de clase por color.
  4. `clases_en_malla(...)` remuestrea ese ráster a cualquier malla UTM (vecino más próximo).
No se reproducen tramas ni símbolos (solo el color de relleno de cada unidad).
"""
import os, re, urllib.request
import numpy as np

URL_MG50 = "https://sgn.gob.do/images/docs/repo/mg50/MG_{codigo}_{nombre}.pdf"
AZUL_CUADRICULA = (0.0, 0.57, 1.0)


def descargar(codigo, nombre, carpeta="datos_sgn50"):
    """Baja la hoja geológica 1:50 000 (p. ej. '5970-III', 'Polo') si no está en caché."""
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, f"MG_{codigo}_{nombre}.pdf")
    if not os.path.exists(ruta) or os.path.getsize(ruta) < 100000:
        with urllib.request.urlopen(URL_MG50.format(codigo=codigo, nombre=nombre.replace(" ", "_")), timeout=180) as r, open(ruta, "wb") as f:
            f.write(r.read())
    return ruta


def _k(c):
    return tuple(round(float(v), 3) for v in c)


def _georref(pg, dr):
    """Devuelve (coef_E, coef_N, marco) con E,N = coef · [x, y, 1] y marco = (x0, y0, x1, y1) en puntos del PDF."""
    V, H = [], []
    for d in dr:
        col = d.get("color")
        if not col or tuple(round(v, 2) for v in col) != AZUL_CUADRICULA: continue
        r = d["rect"]
        if not (r.height > 600 or r.width > 600): continue
        pts = []
        for it in d["items"]:
            if it[0] == "l": pts += [it[1], it[2]]
        if len(pts) < 2: continue
        a, b = (pts[0].x, pts[0].y), (pts[-1].x, pts[-1].y)
        if r.height > r.width: V.append((a, b))
        else: H.append((a, b))
    if len(V) < 5 or len(H) < 5: raise RuntimeError("No encuentro la cuadrícula kilométrica azul de la hoja.")
    xmax_h = max(max(a[0], b[0]) for a, b in H)
    H = [h for h in H if max(h[0][0], h[1][0]) > xmax_h - 30]                     # descarta tramos truncados
    pal = [(w[0], w[1], w[2], w[3], w[4]) for w in pg.get_text("words")]
    ymin = min(min(a[1], b[1]) for a, b in V); xmin = min(min(a[0], b[0]) for a, b in H)
    # rótulos: este (3 cifras) sobre el borde superior, norte (4 cifras) a la izquierda
    Le = [((w[0] + w[2]) / 2, int(w[4])) for w in pal if re.fullmatch(r"\d{3}", w[4]) and ymin - 25 < w[1] < ymin + 2]
    Ln = [((w[1] + w[3]) / 2, int(w[4])) for w in pal if re.fullmatch(r"\d{4}", w[4]) and xmin - 60 < w[0] < xmin + 1]
    V.sort(); H.sort(key=lambda t: -t[0][1])
    def asignar(valores, pos, lab):
        out = []
        for p in pos:
            c = min(lab, key=lambda t: abs(t[0] - p))
            out.append(c[1] * 1000 if abs(c[0] - p) < 15 else None)
        return out
    Ei = asignar(None, [(v[0][0] + v[1][0]) / 2 if False else v[1][0] for v in V], Le)       # x en el borde superior
    Nj = asignar(None, [h[0][1] for h in H], Ln)
    if any(e is None for e in Ei) or any(n is None for n in Nj): raise RuntimeError("Rótulos de la cuadrícula sin asignar.")
    def inter(v, h):
        (x0, y0), (x1, y1) = v; (X0, Y0), (X1, Y1) = h
        sx = (x1 - x0) / (y1 - y0); sy = (Y1 - Y0) / (X1 - X0); y = Y0
        for _ in range(6): x = x0 + (y - y0) * sx; y = Y0 + (x - X0) * sy
        return x, y
    P = np.array([inter(v, h) for v in V for h in H]); U = np.array([(e, n) for e in Ei for n in Nj], float)
    A = np.c_[P, np.ones(len(P))]
    ok = np.ones(len(P), bool)
    for _ in range(3):
        cE = np.linalg.lstsq(A[ok], U[ok, 0], rcond=None)[0]; cN = np.linalg.lstsq(A[ok], U[ok, 1], rcond=None)[0]
        res = np.hypot(A @ cE - U[:, 0], A @ cN - U[:, 1]); ok = res < max(6.0, 3 * np.median(res))
    marco = (xmin, ymin, xmax_h, max(max(a[1], b[1]) for a, b in V))
    return cE, cN, marco, float(np.median(res[ok]))


def _leyenda(pg, dr, marco):
    """-> lista de dict(color, unidades=[n...], textos={n: descripcion}) en el orden de la leyenda (de joven a antigua)."""
    W = pg.get_text("words")
    # descripciones: líneas «N texto» a la derecha de la columna de recuadros; las que empiezan con espacio continúan la anterior
    lineas = []
    for b in pg.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            if t: lineas.append((l["bbox"][0], l["bbox"][1], t))
    lineas.sort(key=lambda t: (round(t[1] / 2), t[0]))
    desc, ult = {}, None
    xmin_c = marco[0]
    for x, y, t in lineas:
        if not (190 < y < 600 and 380 < x < 700): continue
        m = re.match(r"^(\d{1,2})\s+(\S.*)$", t)
        if m and int(m[1]) <= 60 and x < 480: ult = int(m[1]); desc[ult] = m[2].strip()
        elif ult is not None and x > 480 - 1 and y - lineas[0][1] > 0 and not re.match(r"^\d{1,2}\s", t) and ult in desc and len(t) < 90 and y < 600:
            desc[ult] += " " + t.strip()
    # recuadros de color de la columna de leyenda
    sw = {}
    for d in dr:
        f = d.get("fill")
        if not f: continue
        r = d["rect"]
        if 215 < r.x0 < 300 and 195 < r.y0 < 560 and 20 < r.width < 400 and r.height > 5: sw.setdefault(_k(f), []).append(r)
    numeros = [(w[4], (w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in W if re.fullmatch(r"\d{1,2}", w[4]) and 215 < w[0] < 360 and 195 < w[1] < 560]
    asign = {}
    for t, cx, cy in numeros:
        if int(t) not in desc: continue
        cand = [(r.width * r.height, col) for col, rs in sw.items() for r in rs if r.x0 <= cx <= r.x1 and r.y0 <= cy <= r.y1]
        if cand: asign.setdefault(min(cand)[1], set()).add(int(t))
    out = [dict(color=col, unidades=sorted(us, reverse=True), y=min(r.y0 for r in sw[col])) for col, us in asign.items()]
    out.sort(key=lambda u: -max(u["unidades"]))
    for u in out: u["textos"] = {n: desc[n] for n in u["unidades"]}
    return out


def _subcaminos(items):
    subs, cur = [], []
    for it in items:
        k = it[0]
        if k == "re":
            r = it[1]; subs.append([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]); continue
        if k == "qu":
            q = it[1]; subs.append([(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]); continue
        if k == "l":
            seg = [(it[1].x, it[1].y), (it[2].x, it[2].y)]
        elif k == "c":
            p0, p1, p2, p3 = [(q.x, q.y) for q in it[1:5]]
            t = np.linspace(0, 1, 9)[:, None]
            pts = (1 - t) ** 3 * np.array(p0) + 3 * (1 - t) ** 2 * t * np.array(p1) + 3 * (1 - t) * t ** 2 * np.array(p2) + t ** 3 * np.array(p3)
            seg = [tuple(p) for p in pts]
        else: continue
        if cur and (abs(cur[-1][0] - seg[0][0]) > 0.05 or abs(cur[-1][1] - seg[0][1]) > 0.05): subs.append(cur); cur = []
        cur.extend(seg if not cur else seg[1:])
    if cur: subs.append(cur)
    return [s for s in subs if len(s) >= 3]


def leer_hoja(pdf, px_por_pt=3.0, verbose=True):
    """Lee la hoja y devuelve dict(clases=ráster uint8 (0 = sin dato), colores=[(r,g,b)], unidades=[...], aff=(cE,cN), marco, px_por_pt)."""
    import pymupdf
    from PIL import Image, ImageDraw, ImageChops
    pg = pymupdf.open(pdf)[0]; dr = pg.get_drawings()
    cE, cN, marco, err = _georref(pg, dr)
    ley = _leyenda(pg, dr, marco)
    if verbose: print(f"  georreferencia: error mediano {err:.1f} m; leyenda: {len(ley)} colores, unidades {sorted({n for u in ley for n in u['unidades']})}")
    idx = {u["color"]: i + 1 for i, u in enumerate(ley)}
    x0, y0, x1, y1 = marco; S = px_por_pt
    W_, H_ = int(round((x1 - x0) * S)) + 1, int(round((y1 - y0) * S)) + 1
    cls = Image.new("L", (W_, H_), 0)
    for d in dr:
        f = d.get("fill")
        if not f: continue
        c = idx.get(_k(f))
        if not c: continue
        r = d["rect"]
        if r.x1 < x0 or r.x0 > x1 or r.y1 < y0 or r.y0 > y1 or r.width * r.height < 0.5: continue
        subs = _subcaminos(d["items"])
        if not subs: continue
        bx0, by0 = int(np.floor((max(r.x0, x0) - x0) * S)), int(np.floor((max(r.y0, y0) - y0) * S))
        bx1, by1 = int(np.ceil((min(r.x1, x1) - x0) * S)) + 1, int(np.ceil((min(r.y1, y1) - y0) * S)) + 1
        if bx1 <= bx0 or by1 <= by0: continue
        mask = Image.new("1", (bx1 - bx0, by1 - by0), 0)
        for s in subs:
            t = Image.new("1", mask.size, 0)
            ImageDraw.Draw(t).polygon([((x - x0) * S - bx0, (y - y0) * S - by0) for x, y in s], fill=1)
            mask = ImageChops.logical_xor(mask, t) if d.get("even_odd", True) and len(subs) > 1 else ImageChops.logical_or(mask, t)
        cls.paste(c, (bx0, by0), mask)
    cls = np.array(cls)
    # huecos sin relleno (líneas de contacto, rótulos): se rellenan con la clase más cercana
    from scipy import ndimage as ndi
    vacio = cls == 0
    if vacio.any() and (~vacio).any():
        _, (iy, ix) = ndi.distance_transform_edt(vacio, return_indices=True)
        d_ = ndi.distance_transform_edt(vacio)
        cls = np.where(vacio & (d_ < 6 * S), cls[iy, ix], cls)
    pct = 100 * (cls > 0).mean()
    if verbose: print(f"  ráster {cls.shape[1]}x{cls.shape[0]} px; cobertura {pct:.0f}%")
    return dict(clases=cls, colores=[tuple(int(round(v * 255)) for v in u["color"]) for u in ley], unidades=ley, cE=cE, cN=cN, marco=marco, px_por_pt=S)


def clases_en_malla(g, E, N):
    """Clase (0 = fuera/sin dato) en las coordenadas UTM E, N (arreglos del mismo tamaño). Invierte el ajuste afín."""
    cE, cN = g["cE"], g["cN"]
    M = np.array([[cE[0], cE[1]], [cN[0], cN[1]]]); t = np.array([E - cE[2], N - cN[2]])
    inv = np.linalg.inv(M); x = inv[0, 0] * t[0] + inv[0, 1] * t[1]; y = inv[1, 0] * t[0] + inv[1, 1] * t[1]
    x0, y0, x1, y1 = g["marco"]; S = g["px_por_pt"]; cls = g["clases"]
    ix = np.round((x - x0) * S).astype(int); iy = np.round((y - y0) * S).astype(int)
    ok = (ix >= 0) & (ix < cls.shape[1]) & (iy >= 0) & (iy < cls.shape[0])
    out = np.zeros(E.shape, np.uint8); out[ok] = cls[iy[ok], ix[ok]]
    return out
