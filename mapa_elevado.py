"""Provincia LEVANTADA sobre su entorno (idea del tutorial geoblender de joewdavies, adaptada a RD).

La provincia sale en relieve y a color (hipsometría oliva→marrón); las provincias vecinas quedan como una losa plana gris, y el mar/Haití
queda como suelo blanco azulado con la sombra larga de la provincia. Render con Blender (Cycles), cámara ortográfica cenital.

    from mapa_elevado import generar_render_elevado
    generar_render_elevado("Ocoa", limites=dict(archivo="provincias.gpkg", campo="TOPONIMIA"), blender=ruta)

Necesita provincias.gpkg (IGN) con todas las provincias: las vecinas se sacan de ahí. Haití no se dibuja (queda como suelo).
"""
import math, os, subprocess
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
import mapa_cobertura as mc
import mapa_hipso as mh

AQUI = os.path.dirname(os.path.abspath(__file__))
GRIS_VECINA = (158, 164, 172)


def _mascara_vecinas(limites, provincia, P, ss=2):
    """Máscara (0-255) de todas las demás provincias en la rejilla de P."""
    import geopandas as gpd
    g = gpd.read_file(limites["archivo"]).to_crs(32619); campo = limites["campo"]
    nm = g[campo].map(lambda s: mc._norm(str(s))); otros = g[nm != mc._norm(provincia)]
    w2, h2, cs, X0, Y1 = P["w2"], P["h2"], P["cs"], P["X0"], P["Y1"]
    mk = Image.new("L", (w2 * ss, h2 * ss), 0); d = ImageDraw.Draw(mk)
    px = lambda ring: [((x - X0) / cs * ss, (Y1 - y) / cs * ss) for x, y in ring.coords]
    for geo in otros.geometry:
        for pl in (geo.geoms if hasattr(geo, "geoms") else [geo]):
            d.polygon(px(pl.exterior), fill=255)
            for hole in pl.interiors: d.polygon(px(hole), fill=0)
    return np.asarray(mk.resize((w2, h2), Image.LANCZOS))


def generar_render_elevado(provincia, salida=None, trabajo="trabajo_elevado", dem=None, limites=None, blender=None, margen_km=12,
                           ancho_render=3600, muestras=24, gpu=False, azimut=315, elevacion=28, sol=5.2, ambiente=0.55, sol_ang=12,
                           exageracion=None, losa=0.05, separacion=0.02, sombra=0.5, gamma_color=0.85, gris=GRIS_VECINA, fondo=mh.FONDO_B,
                           reutilizar_render=False, nombres=True, titulo=None, mostrar=True):
    """margen_km: cuánto entorno (vecinas) se ve alrededor. losa: grosor de la provincia sobre las vecinas (fracción del relieve útil).
    exageracion: vertical (auto si None). El resto de parámetros igual que generar_render_hipso."""
    if not blender: raise SystemExit("necesita Blender: blender=mapa_blender.instalar_blender()")
    if not limites: raise SystemExit("necesita limites=dict(archivo='provincias.gpkg', campo='TOPONIMIA')")
    P = mh._preparar(provincia, trabajo, dem, limites, margen=int(margen_km * 1000)); slug = P["slug"]
    salida = salida or f"render_{slug}_elevado.jpg"
    a = (P["alfa"] / 255.0).astype(np.float32); av = _mascara_vecinas(limites, provincia, P)
    a_s = np.clip(ndi.gaussian_filter(a, 0.8), 0, 1)
    p99 = max(P["zhi"] - P["zlo"], 100.0)
    ex = exageracion or float(np.clip(3.0 * (1500 / p99) ** 0.6, 2.5, 8.0))
    zlo = P["zlo"]; z = zlo + losa * p99 + np.maximum(P["z0"] - zlo, 0) * a_s
    z = np.where(a_s > 0.001, z, zlo)                                          # vecinas y mar: losa plana al nivel base
    rgb_p = mh._color(P, mh.RAMPA_B, gamma_color).astype(np.float32)
    rgb = rgb_p * a_s[..., None] + np.array(gris, np.float32) * (1 - a_s[..., None])
    alfa = np.maximum(P["alfa"], av).astype(np.uint8)
    P2 = dict(P); P2["alfa"] = alfa
    paso = max(1, math.ceil(math.sqrt(P["w2"] * P["h2"] / 3.5e6)))
    Wm, Hm = (len(range(0, P["w2"], paso)) - 1) * P["cs"] * paso, (len(range(0, P["h2"], paso)) - 1) * P["cs"] * paso
    sep = separacion * max(Wm, Hm)
    L = min((p99 * ex + sep) / math.tan(math.radians(elevacion)), 0.30 * max(Wm, Hm))
    sx, sy = -math.sin(math.radians(azimut)) * L * 0.65, -math.cos(math.radians(azimut)) * L * 0.65
    A = float(np.clip((Wm + abs(sx)) / (Hm + abs(sy)), 0.75, 4 / 3))
    nw, nh = (Wm + abs(sx)) * 1.02, (Hm + abs(sy)) * 1.02
    FW = max(nw, nh * A); FH = FW / A
    if FH < nh: FH = nh; FW = FH * A
    RW = int(round(ancho_render * (1 if A >= 1 else A)))
    print(f"{provincia}: relieve útil {p99:.0f} m, exageración ×{ex:.1f}, ventana {Wm/1000:.0f}×{Hm/1000:.0f} km, render {RW}×{int(RW/A)} px")
    carp = os.path.abspath(f"{trabajo}/{slug}_render_elevado")
    extra = dict(suelo=True, marco=[FW / Wm, FH / Hm], desplaza=-(sx / 2) / Wm, camara_dy=(sy / 2) / Hm, separacion_m=sep, sol_ang=sol_ang,
                 mundo=[0.86, 0.91, 1.0], alfa_salida=f"{carp}/alfa.png")
    prm, _ = mh._correr_blender(blender, carp, P2, rgb, z, ex, RW, muestras, gpu, azimut, elevacion, sol, ambiente, extra)
    out_png = prm["salida"]
    if not (reutilizar_render and os.path.exists(out_png) and os.path.exists(prm["alfa_salida"])):
        for f in (out_png, prm["alfa_salida"]):
            if os.path.exists(f): os.remove(f)
        r = subprocess.run(mh._comando(f"{carp}/params.json", blender), capture_output=True, text=True)
        if r.returncode or not os.path.exists(out_png):
            print(r.stdout[-1500:], r.stderr[-2500:]); raise SystemExit("falló el render de Blender")
    R = np.asarray(Image.open(out_png).convert("RGBA"), np.float32) / 255.0
    At = np.asarray(Image.open(prm["alfa_salida"]).convert("RGBA"), np.float32)[..., 3] / 255.0
    At = np.clip(ndi.gaussian_filter(At, 0.6), 0, 1)
    rgb_t, A1 = R[..., :3], R[..., 3]
    a_sh = ndi.gaussian_filter(np.clip((A1 - At) / np.maximum(1 - At, 1e-3), 0, 1) * (At < 0.999), 1.2)
    bg = np.array(fondo, np.float32) / 255.0
    k = np.array([0.62, 0.52, 0.34]) * sombra * 1.6
    base = bg[None, None, :] * (1 - np.clip(a_sh[..., None] * k[None, None, :], 0, 0.95))
    out = rgb_t * At[..., None] + base * (1 - At[..., None])
    img = Image.fromarray(np.clip(out * 255, 0, 255).astype(np.uint8))
    if nombres: _rotular(img, limites, provincia, P, Wm, Hm, FW, sx, sy, titulo=titulo)
    img.save(salida, quality=95, dpi=(200, 200)); print("listo:", salida, img.size)
    if mostrar:
        try:
            from IPython.display import display; display(img.resize((img.width // 4, img.height // 4)))
        except Exception: pass
    return salida


def _rotular(img, limites, provincia, P, Wm, Hm, FW, sx, sy, titulo=None):
    """Nombres de las provincias vecinas (sobre su losa gris) y título arriba a la izquierda."""
    import geopandas as gpd
    from shapely.geometry import box
    from mapa_poster import _fuente, _texto
    g = gpd.read_file(limites["archivo"]).to_crs(32619); campo = limites["campo"]
    nm = g[campo].map(lambda s: mc._norm(str(s))); obj = mc._norm(provincia)
    RW, RH = img.size; cs, X0, Y1 = P["cs"], P["X0"], P["Y1"]
    camx, camy = Wm / 2 + sx / 2, Hm / 2 + sy / 2                  # posición de la cámara (igual que en render_bl.py)
    pr = lambda x, y: ((x - X0 - camx) / FW * RW + RW / 2, RH / 2 - ((Hm - (Y1 - y)) - camy) / FW * RW)
    ventana = box(X0, Y1 - Hm, X0 + Wm, Y1).buffer(-1500)
    d = ImageDraw.Draw(img); fo = _fuente("Medium", RW * 0.0125)
    for n, geo in zip(g[campo][nm != obj], g.geometry[nm != obj]):
        gi = geo.intersection(ventana)
        if gi.is_empty or gi.area < 6e7: continue
        gi = max(gi.geoms, key=lambda q: q.area) if hasattr(gi, "geoms") else gi
        p = gi.representative_point(); x, y = pr(p.x, p.y); t = str(n).upper()
        w = sum(d.textlength(ch, font=fo) + 0.22 * fo.size for ch in t) - 0.22 * fo.size
        if 0.02 * RW < x - w / 2 and x + w / 2 < 0.98 * RW and 0.02 * RH < y < 0.98 * RH:
            _texto(d, (x - w / 2, y - fo.size / 2), t, fo, (250, 251, 253), tracking=0.22)
    ft = _fuente("Light", RW * 0.05); _texto(d, (RW * 0.05, RH * 0.035), (titulo or provincia).upper(), ft, (84, 96, 86), tracking=0.18)
