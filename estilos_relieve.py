"""Estilos de relieve para las hojas: sombreado tipo Eduard (generalizado, luz ajustada localmente, llanos neutros y
perspectiva aérea) y varias paletas de color por altura que se multiplican con ese sombreado.

Eduard (eduard.earth) es un programa de pago que sombrea con una red neuronal entrenada con relieves suizos dibujados a mano.
Aquí no se usa el programa: se imitan con código propio las capas que describe su guía de usuario:
  · generalización (macro/micro): se simplifican las formas grandes y se quita detalle pequeño;
  · dirección de luz ajustada localmente: la luz gira (hasta ±30°) para quedar perpendicular a cada sierra o valle;
  · zonas llanas: gris neutro con un poco de textura para que no queden vacías;
  · perspectiva aérea: más contraste en lo alto, menos en lo bajo;
  · texture shading (Leland Brown): textura de la forma del terreno;
  · curva final de brillo y contraste.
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


def sombreado_eduard(z, cs, exag=1.6, azimut=315.0, altura=45.0, macro_m=90.0, micro=0.35, ajuste_luz=30.0,
                     llanos=0.5, perspectiva=0.45, textura=0.30, llano=0.88, contraste=1.15, zlo=None, zhi=None):
    """Sombreado gris 0..1 al estilo de la sombra «manual» de Eduard.
    z: alturas (m), cs: tamaño de celda (m). macro_m: radio de generalización de las formas; micro: fracción de detalle fino
    que se conserva (0 = muy generalizado, 1 = todo el detalle); ajuste_luz: giro máximo local de la luz (grados);
    llanos: textura en zonas llanas; perspectiva: contraste extra en lo alto (0 = sin efecto); llano: gris de lo llano."""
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
    hs = math.sin(alt) * np.cos(slope) + math.cos(alt) * np.sin(slope) * np.cos(az - asp); del az, asp
    s0 = math.sin(alt)
    rel = np.where(hs >= s0, (hs - s0) / (1.0 - s0), (hs - s0) / (1.0 + s0)); del hs   # 0 en lo llano; -1 sombra plena, +1 luz plena
    # 4) perspectiva aérea: más contraste arriba, menos abajo
    t = np.clip((z - zlo) / max(zhi - zlo, 1.0), 0, 1)
    rel = rel * (1.0 + perspectiva * (2.0 * t - 1.0)); del t
    rel = np.tanh(1.6 * contraste * rel) / math.tanh(1.6)                   # curva suave: sin negros ni blancos quemados
    lum = llano + np.where(rel < 0, rel * llano * 0.78, rel * (1.0 - llano) * 0.95); del rel
    # 5) textura del terreno (Leland Brown) y detalle en lo llano
    if textura > 0 or llanos > 0:
        tx = _textura_brown(z)
        plano = np.exp(-(np.degrees(slope) / 5.0) ** 2)
        lum = lum + 0.10 * textura * tx * (1 - 0.5 * plano) + 0.08 * llanos * tx * plano; del tx, plano
    del slope
    return np.clip(lum, 0.0, 1.0).astype(np.float32)


def relieve_estilo(P, estilo="eduard", exag=1.6, P_nativo=None, **kw):
    """Color RGB float (0..255) del relieve en el estilo pedido. P = dict(z0, zs, cs, zlo, zhi) a la resolución de salida.
    P_nativo: la misma rejilla a su resolución original; si se da, el sombreado se calcula ahí (más rápido y con menos memoria)
    y se amplía a P."""
    if estilo not in ESTILOS: raise ValueError(f"estilo de relieve desconocido «{estilo}»; usa uno de {list(ESTILOS)}")
    if ESTILOS[estilo] is None:
        from mapa_pergamino import _relieve
        return _relieve(P, exag)
    e = ESTILOS[estilo]
    prm = dict(llano=e["llano"], contraste=e["contraste"], perspectiva=e["perspectiva"]); prm.update(kw)
    Q = P_nativo if P_nativo is not None else P
    lum = sombreado_eduard(Q["z0"], Q["cs"], exag=exag, zlo=P["zlo"], zhi=P["zhi"], **prm)
    if lum.shape != P["z0"].shape:
        lum = ndi.zoom(lum, (P["z0"].shape[0] / lum.shape[0], P["z0"].shape[1] / lum.shape[1]), order=1, mode="nearest")
        lum = lum[:P["z0"].shape[0], :P["z0"].shape[1]]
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
