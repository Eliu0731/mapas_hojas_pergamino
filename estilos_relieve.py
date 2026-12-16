"""Estilos de relieve para las hojas: sombreado tipo Eduard (generalizado, luz ajustada localmente, llanos neutros y
perspectiva aérea) y varias paletas de color por altura que se multiplican con ese sombreado.

Eduard (eduard.earth) es un programa de pago que sombrea con una red neuronal entrenada con relieves suizos dibujados a mano.
Aquí no se usa el programa: se imitan con código propio las capas que describe su guía de usuario:
  · generalización (macro/micro): se simplifican las formas grandes y se quita detalle pequeño;
  · dirección de luz ajustada localmente: la luz gira (hasta ±30°) para quedar perpendicular a cada sierra o valle;
  · zonas llanas: gris neutro con un poco de textura para que no queden vacías;
  · perspectiva aérea: más contraste en lo alto, menos en lo bajo;
  · texture shading (Leland Brown): textura de la forma del terreno;
  · luz de varias direcciones mezclada con la principal, con un gris mínimo para que ninguna ladera quede negra;
  · luz ambiental (sky-view factor / oclusión ambiental): valles algo más oscuros y crestas algo más claras, sin sombras duras;
  · curva final de brillo y contraste.
El sombreado se calcula sobre el DEM remuestreado con spline cúbico (≈1,5× más fino) y se amplía a la salida en bicúbico.
El color sale de una rampa por altura multiplicada por el sombreado, como se hace al combinar la exportación de Eduard
con tintas hipsométricas.

    from estilos_relieve import relieve_estilo, ESTILOS
    col = relieve_estilo(P, "eduard", exag=1.6)       # P = dict(z0, zs, cs, zlo, zhi) como en mapa_hipso._preparar
"""
import math
import numpy as np
from scipy import ndimage as ndi

# estilo -> paleta (t de 0 = bajo a 1 = alto), tinte de sombras (exponentes por canal), ajustes del sombreado
ESTILOS = {
    "pergamino": None,                                                     # el relieve verde → caqui → marrón de siempre (mapa_pergamino._relieve)
    "eduard": dict(                                                        # rojo intenso en lo bajo → rosa → blanco en lo alto (como el ejemplo de Nuevo México)
        rampa=[(0.00, (214, 50, 36)), (0.16, (226, 78, 52)), (0.36, (224, 116, 100)), (0.58, (226, 158, 156)),
               (0.80, (238, 204, 206)), (1.00, (250, 238, 238))],
        sombra=(0.78, 1.25, 1.08), luz=0.25, llano=0.90, contraste=1.10, perspectiva=0.45),
    "eduard_gris": dict(                                                   # solo el sombreado, en gris sobre papel crema (la exportación de Eduard tal cual)
        rampa=[(0.0, (240, 236, 224)), (1.0, (250, 248, 242))],
        sombra=(1.0, 1.0, 1.0), llano=0.86, contraste=1.20, perspectiva=0.40),
    "suizo": dict(                                                         # al estilo de los relieves suizos: verdes y cremas, sombras azuladas, luces cálidas
        rampa=[(0.00, (150, 184, 140)), (0.18, (176, 200, 154)), (0.40, (208, 214, 168)), (0.62, (228, 220, 186)),
               (0.82, (238, 232, 214)), (1.00, (250, 248, 244))],
        sombra=(1.22, 1.08, 0.82), llano=0.90, contraste=1.10, perspectiva=0.50),
    "ocre": dict(                                                          # desierto: ocres y arena
        rampa=[(0.00, (184, 128, 78)), (0.25, (206, 160, 104)), (0.50, (224, 192, 140)), (0.75, (236, 216, 178)), (1.00, (248, 240, 224))],
        sombra=(0.92, 1.05, 1.18), llano=0.90, contraste=1.10, perspectiva=0.40),
}


def lista_estilos():
    return list(ESTILOS)


def _rampa(t, stops):
    xs = [s[0] for s in stops]; out = np.zeros(t.shape + (3,), np.float32)
    for c in range(3): out[..., c] = np.interp(t, xs, [s[1][c] for s in stops])
    return out


def _textura_brown(z, alfa=0.5, pad=64):
    """Texture shading de Leland Brown: laplaciano fraccionario |k|^alfa del DEM por FFT. Devuelve ~[-1, 1]."""
    zp = np.pad(z.astype(np.float32) - float(np.mean(z)), pad, mode="reflect")
    F = np.fft.rfft2(zp)
    ky = np.fft.fftfreq(zp.shape[0])[:, None]; kx = np.fft.rfftfreq(zp.shape[1])[None, :]
    F *= (kx * kx + ky * ky) ** (alfa / 2.0)
    t = np.fft.irfft2(F, s=zp.shape)[pad:-pad, pad:-pad].astype(np.float32); del F, zp
    return np.clip(t / (np.percentile(np.abs(t), 99) + 1e-9), -1, 1)


def _abrir(zp, R, cs, dirs, pasos):
    """Ángulo máximo de horizonte medio (radianes) de cada celda de zp (ya con borde R), en `dirs` direcciones hasta R celdas."""
    H, W = zp.shape[0] - 2 * R, zp.shape[1] - 2 * R
    z = zp[R:R + H, R:R + W]; suma = np.zeros((H, W), np.float32)
    for a in np.linspace(0, 2 * math.pi, dirs, endpoint=False):
        dy, dx = math.sin(a), math.cos(a); mx = np.full((H, W), -1.6, np.float32)
        for d in pasos:
            iy, ix = int(round(dy * d)), int(round(dx * d))
            if iy == 0 and ix == 0: continue
            dist = math.hypot(iy, ix) * cs
            np.maximum(mx, np.arctan((zp[R + iy:R + iy + H, R + ix:R + ix + W] - z) / dist), out=mx)
        suma += mx
    return suma / dirs


def luz_ambiental(z, cs, radio_m=300.0, dirs=16, exag=1.0, celda_min=10.0):
    """Luz ambiental del terreno: (valles, crestas) en [0, 1].
    valles = 1 - sky-view factor normalizado (1 = fondo de valle encajado, casi no ve cielo);
    crestas = apertura negativa normalizada (1 = cresta o filo). Si la celda es más fina que celda_min (m), se calcula
    a celda_min y se amplía en bicúbico (la luz ambiental es suave; así tarda mucho menos)."""
    if cs < 0.95 * celda_min:
        r = cs / celda_min; zz = ndi.zoom(z.astype(np.float32), r, order=1, mode="nearest", grid_mode=True)
        v, c = luz_ambiental(zz, cs * z.shape[0] / zz.shape[0], radio_m, dirs, exag, celda_min); del zz
        return np.clip(_ampliar(v, z.shape), 0, 1), np.clip(_ampliar(c, z.shape), 0, 1)
    R = int(max(3, min(80, round(radio_m / cs))))
    pasos = sorted(set(int(round(v)) for v in np.geomspace(1, R, 14)))
    zp = np.pad(z.astype(np.float32) * exag, R, mode="edge")
    hor = _abrir(zp, R, cs, dirs, pasos)                                    # horizonte alto = poco cielo
    neg = _abrir(-zp, R, cs, dirs, pasos); del zp                           # visto desde abajo: alto en crestas
    svf = 1.0 - np.sin(np.clip(hor, 0, None)); del hor
    lo, hi = np.percentile(svf, (1, 99.5)); valles = np.clip((hi - svf) / max(hi - lo, 1e-6), 0, 1); del svf
    lo, hi = np.percentile(neg, (50, 99.5)); crestas = np.clip((neg - lo) / max(hi - lo, 1e-6), 0, 1); del neg
    return valles.astype(np.float32), crestas.astype(np.float32)


def _max_suave(a, b, k=0.06):
    """max(a, b) con la esquina redondeada (no se ve un corte donde empieza el gris mínimo)."""
    return 0.5 * (a + b + np.sqrt((a - b) ** 2 + k * k))


def sombreado_eduard(z, cs, exag=1.6, azimut=315.0, altura=45.0, macro_m=90.0, micro=0.35, ajuste_luz=30.0,
                     llanos=0.5, perspectiva=0.45, textura=0.30, llano=0.88, contraste=1.15, zlo=None, zhi=None,
                     multidireccional=0.35, gris_min=0.30, ambiente=0.30, crestas=0.06, radio_ambiente_m=300.0, sombra=1.0):
    """Sombreado gris 0..1 al estilo de la sombra «manual» de Eduard.
    z: alturas (m), cs: tamaño de celda (m). macro_m: radio de generalización de las formas; micro: fracción de detalle fino
    que se conserva (0 = muy generalizado, 1 = todo el detalle); ajuste_luz: giro máximo local de la luz (grados);
    llanos: textura en zonas llanas; perspectiva: contraste extra en lo alto (0 = sin efecto); llano: gris de lo llano.
    multidireccional: peso de la luz de varias direcciones (0 = solo la principal); gris_min: brillo mínimo de las sombras;
    ambiente: cuánto oscurecen los valles por la luz ambiental; crestas: cuánto se aclaran los filos; radio_ambiente_m: alcance;
    sombra: fuerza de las laderas en sombra (1 = normal; menos = sombras más claras)."""
    z = z.astype(np.float32)
    zlo = float(np.percentile(z, 0.5)) if zlo is None else zlo; zhi = float(np.percentile(z, 99.8)) if zhi is None else zhi
    # 1) generalización: formas grandes + una parte del detalle fino
    base = ndi.gaussian_filter(z, max(1.0, macro_m / cs)); zg = base + micro * (ndi.gaussian_filter(z, 0.8) - base); del base
    # 2) luz ajustada localmente: perpendicular al eje dominante de sierras y valles (campo de orientaciones de doble ángulo)
    big = ndi.gaussian_filter(z, max(2.0, 250.0 / cs)); gyb, gxb = np.gradient(big, cs); del big
    e, n = -gxb, gyb; del gxb, gyb                                          # dirección hacia la que mira la ladera (este, norte)
    sig = max(3.0, 700.0 / cs)
    C = ndi.gaussian_filter(n * n - e * e, sig); S = ndi.gaussian_filter(2 * e * n, sig); M = ndi.gaussian_filter(n * n + e * e, sig) + 1e-12; del e, n
    eje = 0.5 * np.degrees(np.arctan2(S, C)); coh = np.clip(np.hypot(C, S) / M, 0, 1); del C, S, M
    dev = (eje - azimut + 90.0) % 180.0 - 90.0                              # giro que pondría la luz perpendicular al eje (entre -90 y 90)
    delta = np.clip(dev, -ajuste_luz, ajuste_luz) * np.clip((coh - 0.15) / 0.5, 0, 1) * np.clip((88.0 - np.abs(dev)) / 18.0, 0, 1); del dev, coh, eje
    az = np.radians(azimut + delta); ca = ndi.gaussian_filter(np.cos(az), sig * 0.5); sa = ndi.gaussian_filter(np.sin(az), sig * 0.5); az = np.arctan2(sa, ca); del ca, sa, delta
    # 3) sombreado con la luz local
    gy, gx = np.gradient(zg * exag, cs); slope = np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy); del gx, gy, zg
    alt = math.radians(altura)
    hs = math.sin(alt) * np.cos(slope) + math.cos(alt) * np.sin(slope) * np.cos(az - asp)
    s0 = math.sin(alt)
    if multidireccional > 0:                                                # luces de apoyo: a los lados de la principal y casi cenital
        apoyo = ((-60.0, 40.0, 0.35), (60.0, 40.0, 0.30), (180.0, 55.0, 0.10), (0.0, 72.0, 0.25))
        hm = np.zeros_like(hs); sm = 0.0
        for dz, el, w in apoyo:
            e_ = math.radians(el); hm += w * (math.sin(e_) * np.cos(slope) + math.cos(e_) * np.sin(slope) * np.cos(az + math.radians(dz) - asp)); sm += w * math.sin(e_)
        sw = sum(w for _, _, w in apoyo)
        hs = (1 - multidireccional) * hs + multidireccional * (hm / sw - sm / sw + s0); del hm
    del az, asp
    rel = np.where(hs >= s0, (hs - s0) / (1.0 - s0), (hs - s0) / (1.0 + s0)); del hs   # 0 en lo llano; -1 sombra plena, +1 luz plena
    # 4) perspectiva aérea: más contraste arriba, menos abajo
    t = np.clip((z - zlo) / max(zhi - zlo, 1.0), 0, 1)
    rel = rel * (1.0 + perspectiva * (2.0 * t - 1.0)); del t
    rel = np.tanh(1.6 * contraste * rel) / math.tanh(1.6)                   # curva suave: sin negros ni blancos quemados
    if sombra != 1.0: rel = np.where(rel < 0, rel * sombra, rel)
    lum = llano + np.where(rel < 0, rel * llano * 0.78, rel * (1.0 - llano) * 0.95); del rel
    # 5) textura del terreno (Leland Brown) y detalle en lo llano
    if textura > 0 or llanos > 0:
        tx = _textura_brown(z)
        plano = np.exp(-(np.degrees(slope) / 5.0) ** 2)
        lum = lum + 0.10 * textura * tx * (1 - 0.5 * plano) + 0.08 * llanos * tx * plano; del tx, plano
    del slope
    # 6) luz ambiental: valles encajados algo más oscuros, filos algo más claros (sin sombras proyectadas duras)
    if ambiente > 0 or crestas > 0:
        val, cre = luz_ambiental(z, cs, radio_ambiente_m, exag=max(1.0, exag * 0.6))
        lum = lum * (1.0 - 0.45 * ambiente * val) + crestas * 0.25 * cre * (1.0 - lum); del val, cre
    # 7) gris mínimo: ninguna ladera llega a negro
    if gris_min > 0: lum = _max_suave(lum, gris_min)
    return np.clip(lum, 0.0, 1.0).astype(np.float32)


AJUSTES = ("azimut", "altura", "macro_m", "micro", "ajuste_luz", "llanos", "perspectiva", "textura", "llano", "contraste",
           "multidireccional", "gris_min", "ambiente", "crestas", "radio_ambiente_m", "sombra")


def _ampliar(a, forma):
    """Amplía (o reduce) a la forma pedida con spline bicúbico."""
    if a.shape == tuple(forma): return a
    b = ndi.zoom(a, (forma[0] / a.shape[0], forma[1] / a.shape[1]), order=3, mode="nearest", grid_mode=True)
    b = b[:forma[0], :forma[1]]
    if b.shape != tuple(forma): b = np.pad(b, ((0, forma[0] - b.shape[0]), (0, forma[1] - b.shape[1])), mode="edge")
    return b


def relieve_estilo(P, estilo="eduard", exag=1.6, P_nativo=None, sobremuestreo=1.5, **kw):
    """Color RGB float (0..255) del relieve en el estilo pedido. P = dict(z0, zs, cs, zlo, zhi) a la resolución de salida.
    P_nativo: la misma rejilla a su resolución original; si se da, el sombreado se calcula sobre ella remuestreada en cúbico
    `sobremuestreo` veces más fina (sin pasar de la salida) y se amplía a P en bicúbico.
    kw: ajustes del sombreado (AJUSTES). En «pergamino» valen sombra, gris_min, ambiente, crestas y radio_ambiente_m."""
    if estilo not in ESTILOS: raise ValueError(f"estilo de relieve desconocido «{estilo}»; usa uno de {list(ESTILOS)}")
    raro = [k for k in kw if k not in AJUSTES]
    if raro: raise TypeError(f"ajustes de relieve desconocidos: {raro}; usa {list(AJUSTES)}")
    Q = P_nativo if P_nativo is not None else P
    forma = P["z0"].shape
    if ESTILOS[estilo] is None:                                             # pergamino: su sombreado multidireccional de siempre + luz ambiental
        import inspect, importlib, mapa_pergamino
        if "sombra" not in inspect.signature(mapa_pergamino._relieve).parameters:
            importlib.reload(mapa_pergamino)                                # quedaba en memoria una versión vieja
        _relieve = mapa_pergamino._relieve
        col = _relieve(P, exag, sombra=kw.get("sombra", 0.6))                 # sombras algo más claras que en el pergamino de provincias
        amb, cre, gmin = kw.get("ambiente", 0.20), kw.get("crestas", 0.10), kw.get("gris_min", 0.17)
        if amb > 0 or cre > 0:
            val, cr = luz_ambiental(Q["z0"], Q["cs"], kw.get("radio_ambiente_m", 300.0), exag=max(1.0, exag * 0.6))
            val, cr = np.clip(_ampliar(val, forma), 0, 1), np.clip(_ampliar(cr, forma), 0, 1)
            col = col * (1.0 - 0.40 * amb * val)[..., None] + (cre * 0.25 * cr)[..., None] * (255.0 - col); del val, cr
        if gmin > 0:                                                        # gris mínimo: aclara solo lo más oscuro, sin cambiar el tono
            L = np.maximum(col.mean(axis=2) / 255.0, 1e-3)
            col = col * (_max_suave(L, gmin) / L)[..., None]; del L
        return np.clip(col, 0, 255)
    e = ESTILOS[estilo]
    prm = dict(llano=e["llano"], contraste=e["contraste"], perspectiva=e["perspectiva"]); prm.update(kw)
    z, cs = Q["z0"], Q["cs"]
    k = max(1.0, min(float(sobremuestreo), forma[0] / z.shape[0]))
    if k > 1.01: z = ndi.zoom(z.astype(np.float32), k, order=3, mode="nearest", grid_mode=True); cs = cs * Q["z0"].shape[0] / z.shape[0]
    lum = sombreado_eduard(z, cs, exag=exag, zlo=P["zlo"], zhi=P["zhi"], **prm); del z
    lum = np.clip(_ampliar(lum, forma), 0, 1)
    t = np.clip((P["z0"] - P["zlo"]) / max(P["zhi"] - P["zlo"], 1.0), 0, 1) ** 0.85
    col = _rampa(t, e["rampa"]) / 255.0; del t
    # multiplicar por la sombra; cada canal con su exponente para teñir las sombras (y aclarar las luces un poco)
    lum_n = np.clip(lum / prm["llano"], 0, 1.25)
    out = np.empty(col.shape, np.float32)
    for c, g in enumerate(e["sombra"]):
        sh = np.where(lum_n < 1.0, lum_n ** g, lum_n)
        out[..., c] = col[..., c] * sh
    luz = np.clip(lum_n - 1.0, 0, 0.25)[..., None] * 4.0                    # luces: hacia blanco cálido
    k = e.get("luz", 0.35)
    out = out * (1 - k * luz) + np.array([1.0, 0.98, 0.92], np.float32) * k * luz
    return np.clip(out * 255.0, 0, 255)
