"""Panel interactivo (ipywidgets) para Colab: elegir la hoja 1:50 000, el estilo y las capas de nombres, y generar la hoja con barra de progreso.

    import panel_hoja as ph
    ph.mostrar()

Capas de nombres: pueblos, parajes, picos, montañas (sierras, lomas, valles), ríos, agua y sabanas (GeoNames + OpenStreetMap).
Variantes: pergamino + nombres, textura de la hoja impresa, geología (SGN 1:50 000) y geomorfología (SGN 1:100 000)."""
import glob, os, shutil, time, traceback

DEMS = [("GEM-15 de Google (15 m, automático)", "gem15"), ("GEM-15 en mi Drive (GEM15_DTM_15m_RD.tif)", "drive"), ("Copernicus GLO-30 (30 m)", "cop30")]
CALIDADES = [("borrador · 3000 px", (3000, 90)), ("normal · 6000 px", (6000, 95)), ("alta · 9000 px", (9000, 97)), ("máxima · 12000 px (pide ~11 GB de RAM)", (12000, 98))]
ESTILOS = [("pergamino · verde → caqui (el de siempre)", "pergamino"), ("eduard · rojo → rosa", "eduard"), ("eduard_gris · solo el sombreado, gris sobre crema", "eduard_gris"),
           ("suizo · verdes y cremas, sombras azuladas", "suizo"), ("ocre · desierto, ocres y arena", "ocre")]
VARIANTES = [("Pergamino + nombres", "pergamino"), ("Textura de la hoja impresa", "textura"), ("Geología (SGN 1:50 000)", "geologia"), ("Geomorfología (SGN 1:100 000)", "geomorfologia")]
OTRA = "Otra (manual)"


def hojas_menu():
    import hojas
    return hojas.listado() + [OTRA]


def dem_drive(ruta=""):
    """Monta Drive y devuelve una copia local del GEM-15 (la ruta escrita o la que encuentre), o None."""
    from google.colab import drive
    if not os.path.isdir("/content/drive"): drive.mount("/content/drive")
    dem = ruta if ruta and os.path.exists(ruta) else None
    if not dem:
        for patron in ("/content/drive/MyDrive/**/GEM15_DTM_15m_RD.tif", "/content/drive/Shareddrives/**/GEM15_DTM_15m_RD.tif"):
            h = glob.glob(patron, recursive=True)
            if h: dem = h[0]; break
    if not dem: return None
    if not os.path.exists("dem15_local.tif"): shutil.copy(dem, "dem15_local.tif")
    return "dem15_local.tif"


# Capa de ríos por defecto (Geoside, en el Drive de @elisaurysuárez, compartida con enlace). Se puede cambiar en «Archivo de ríos»
# o con ph.mostrar(rios="otro enlace o ruta").
RIOS_DEFECTO = "https://drive.google.com/file/d/1U7uYU9EZdt9avHJ8TLM_WdEgBLhu8NdB/view?usp=drive_link"


def id_drive(txt):
    """ID de un archivo de Google Drive a partir de su enlace (…/file/d/ID/…, …?id=ID) o del ID solo; None si no lo es."""
    import re
    t = txt.strip()
    m = re.search(r"/file/d/([A-Za-z0-9_-]{20,})", t) or re.search(r"[?&]id=([A-Za-z0-9_-]{20,})", t)
    if m: return m.group(1)
    return t if re.fullmatch(r"[A-Za-z0-9_-]{25,}", t) and not os.path.exists(t) else None


def bajar_drive(fid):
    """Baja un archivo de Drive por su ID a Colab (una vez; luego usa la copia). Primero como enlace compartido (gdown);
    si es privado, con tu cuenta de Google (te pide permiso una vez). Devuelve la ruta local (.zip, .gpkg o .shp según su contenido)."""
    hecho = glob.glob(f"rios_drive_{fid}.*")
    if hecho: return hecho[0]
    tmp = f"rios_drive_{fid}.tmp"
    try:
        import gdown
        gdown.download(id=fid, output=tmp, quiet=True)
    except Exception: pass
    if not os.path.exists(tmp) or os.path.getsize(tmp) < 1000 or open(tmp, "rb").read(15).lower().startswith(b"<!doctype html"):
        from google.colab import auth
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaIoBaseDownload
        auth.authenticate_user(); srv = build("drive", "v3")
        with open(tmp, "wb") as fh:
            dl = MediaIoBaseDownload(fh, srv.files().get_media(fileId=fid, supportsAllDrives=True)); fin = False
            while not fin: _, fin = dl.next_chunk()
    cab = open(tmp, "rb").read(16)
    ext = ".zip" if cab.startswith(b"PK") else ".gpkg" if cab.startswith(b"SQLite format 3") else ".shp"
    os.replace(tmp, f"rios_drive_{fid}{ext}"); return f"rios_drive_{fid}{ext}"


def rios_capa(ruta="", nombre="rios_geoside"):
    """Ruta local de la capa propia de ríos (.gpkg, .shp o un .zip que los traiga): la escrita (archivo o carpeta), o la que
    encuentre en Colab (/content y sus subcarpetas) y luego en Drive (lo monta): primero por nombre (rios_geoside, también
    «rios_geoside (1).zip»), luego cualquier archivo con «geoside» o que empiece por «rio» en el nombre. Copia a Colab lo de
    Drive para leer rápido. None si no hay."""
    exts = (".gpkg", ".zip", ".shp")
    def abrir(a):
        if os.path.isdir(a):
            h = sorted(glob.glob(os.path.join(a, "**", "*"), recursive=True))
            h = [q for q in h if q.lower().endswith(exts)]
            if not h: return None
            a = min(h, key=lambda q: (not q.lower().endswith(".gpkg"), len(q)))
        if a.lower().endswith(".zip"):
            import zipfile
            with zipfile.ZipFile(a) as z:
                nombres = [n for n in z.namelist() if not n.startswith(("/", "\\")) and ".." not in n and "__MACOSX" not in n]
                dentro = [n for n in nombres if n.lower().endswith((".gpkg", ".shp"))]
                if not dentro: return None
                z.extractall("rios_capa", nombres)
                return os.path.join("rios_capa", min(dentro, key=lambda n: (not n.lower().endswith(".gpkg"), len(n))))
        return a
    if ruta:
        fid = id_drive(ruta)
        if fid: return abrir(bajar_drive(fid))
        if ruta.startswith("/content/drive") and not os.path.isdir("/content/drive"):
            from google.colab import drive; drive.mount("/content/drive")
        if os.path.exists(ruta): return abrir(ruta)
        raise FileNotFoundError(f"No encuentro la capa de ríos «{ruta}»")
    def buscar(bases, profundo):
        cand = []
        for b in bases:
            for pat in (["**/*"] if profundo else ["*", "*/*", "*/*/*"]):
                cand += [q for q in glob.glob(os.path.join(b, pat), recursive=profundo) if q.lower().endswith(exts)]
        cand = [q for q in cand if "/sample_data/" not in q and "/rios_capa/" not in q and (profundo or not q.startswith("/content/drive"))]
        bn = lambda q: os.path.basename(q).lower()
        for prueba in (lambda q: bn(q).startswith(nombre), lambda q: "geoside" in bn(q), lambda q: bn(q).startswith(("rio", "río"))):
            h = sorted((q for q in cand if prueba(q)), key=lambda q: (not q.lower().endswith(".gpkg"), len(q)))
            if h: return h[0]
        return None
    a = buscar(["/content"], False)
    if a: return abrir(a)
    local = os.path.abspath("rios_local.gpkg")
    if os.path.exists(local): return local
    try:
        from google.colab import drive
        if not os.path.isdir("/content/drive"): drive.mount("/content/drive")
    except ImportError: return None
    a = buscar([q for q in ("/content/drive/MyDrive", "/content/drive/Shareddrives") if os.path.isdir(q)], True)
    if not a: return None
    if a.lower().endswith(".gpkg"): shutil.copy(a, local); return local
    return abrir(a)


# Orden de recarga: primero los módulos de los que dependen los demás. Así un «git pull» se
# aplica entero aunque no reinicies el entorno de Colab (si no, quedaba en memoria un
# mapa_pergamino viejo y fallaba con «_relieve() got an unexpected keyword argument»).
_ORDEN = ("gem15", "hojas", "catalogo_utexas", "georef_hoja", "mapa_cobertura", "mapa_poster",
          "mapa_hipso", "mapa_rios", "mapa_pergamino", "estilos_relieve", "geologia_hoja",
          "geomorfologia_hoja", "mapa_elevado", "mapa_hoja")


def recargar_modulos():
    import importlib, sys
    import estilos_relieve, mapa_hoja                                     # noqa: F401 (garantiza que existan)
    raiz = os.path.dirname(os.path.abspath(__file__))
    for nombre in _ORDEN:
        m = sys.modules.get(nombre)
        if m is not None and os.path.dirname(os.path.abspath(getattr(m, "__file__", "") or "")) == raiz:
            importlib.reload(m)


def mostrar(carpeta="salidas_hoja", rios=None):
    import ipywidgets as W
    from IPython.display import display, Image as IPImage, clear_output
    recargar_modulos()                                                       # usa la versión recién descargada
    import mapa_hoja
    est = {"description_width": "130px"}
    ancho = lambda w="460px": W.Layout(width=w)        # un Layout propio por control
    menu = hojas_menu()
    dd_hoja = W.Dropdown(options=menu, value="Bonao · 6172 IV" if "Bonao · 6172 IV" in menu else menu[0], description="Hoja", layout=ancho(), style=est)
    t_nom = W.Text(description="Nombre", placeholder="p. ej. Mi hoja", layout=ancho(), style=est)
    t_cod = W.Text(description="Código", placeholder="p. ej. 6172 IV", layout=ancho(), style=est)
    t_bbox = W.Text(description="Marco", placeholder="lon0, lat0, lon1, lat1 (las hojas miden 15′ × 10′)", layout=ancho(), style=est)
    t_sub = W.Text(description="Subtítulo", placeholder="vacío = República Dominicana", layout=ancho(), style=est)
    caja_otra = W.VBox([t_nom, t_cod, t_bbox, t_sub])
    tb_var = W.ToggleButtons(options=VARIANTES, value="pergamino", description="Variante", style={"description_width": "130px", "button_width": "210px"})
    t_geo_c = W.Text(description="Código SGN", placeholder="solo si no se resuelve sola, p. ej. 5970-III", layout=ancho(), style=est)
    t_geo_n = W.Text(description="Nombre SGN", placeholder="p. ej. Polo", layout=ancho(), style=est)
    caja_geo = W.VBox([t_geo_c, t_geo_n])
    t_geom = W.Text(description="Cuadrante", placeholder="solo si no se encuentra solo, p. ej. 5970 o 6571_72", layout=ancho(), style=est)
    dd_est = W.Dropdown(options=ESTILOS, value="pergamino", description="Estilo del relieve", layout=ancho(), style=est)
    cb_luz = W.Checkbox(value=False, description="Ajustar la luz a mano (si no, la de cada estilo)", indent=False, layout=W.Layout(width="420px"))
    sl = lambda d, v, mx: W.FloatSlider(value=v, min=0, max=mx, step=0.05, description=d, readout_format=".2f", layout=ancho(), style=est)
    s_amb = sl("Luz ambiental", 0.30, 0.8); s_multi = sl("Varias direcciones", 0.35, 1.0); s_gris = sl("Gris mínimo", 0.30, 0.5); s_cre = sl("Crestas", 0.06, 0.4); s_som = sl("Fuerza de la sombra", 0.6, 1.0)
    ayuda_luz = W.HTML("<span style='font:12px sans-serif;color:#555'>Luz ambiental: oscurece los valles encajados. Varias direcciones: luces de apoyo que suavizan las sombras. "
                       "Gris mínimo: ninguna ladera baja de ese brillo. Crestas: aclara los filos. Fuerza de la sombra: menos = laderas en sombra más claras.</span>")
    caja_luz = W.VBox([ayuda_luz, s_som, s_amb, s_multi, s_gris, s_cre])
    dd_dem = W.Dropdown(options=DEMS, value="gem15", description="Relieve (DEM)", layout=ancho(), style=est)
    t_ruta = W.Text(description="Ruta en Drive", placeholder="vacío = buscar GEM15_DTM_15m_RD.tif", layout=ancho(), style=est)
    dd_cal = W.Dropdown(options=CALIDADES, value=(6000, 95), description="Calidad", layout=ancho(), style=est)
    n_ancho = W.BoundedIntText(value=0, min=0, max=20000, description="Ancho manual (px)", layout=ancho("260px"), style=est)
    n_exa = W.BoundedFloatText(value=1.6, min=0.5, max=5, step=0.1, description="Exageración", layout=ancho("260px"), style=est)
    n_rios = W.BoundedFloatText(value=1.5, min=0.1, max=50, step=0.1, description="Ríos desde (km²)", layout=ancho("260px"), style=est)
    dd_rios = W.Dropdown(options=[("Mi capa de ríos (Geoside u otra)", "propia"), ("Calculados del relieve (DEM)", "dem")], value="propia",
                         description="Ríos", layout=ancho(), style=est)
    _ult = os.path.expanduser("~/.rios_hoja.txt")                                # el último enlace o ruta que funcionó (vale mientras dure la sesión de Colab)
    t_rios = W.Text(value=rios or RIOS_DEFECTO, description="Archivo de ríos", placeholder="enlace de Drive, ruta, o vacío = buscar rios_geoside en Colab y Drive", layout=ancho(), style=est)
    t_rios_c = W.Text(value="NOMBRE", description="Campo del nombre", layout=ancho("300px"), style=est)
    rios_lbl = W.HTML("<span style='font:12px sans-serif;color:#555'>Con tu capa se dibujan tus ríos y se rotulan con su nombre (sin «Canal» ni «Cauce abandonado»). "
                      "Ya viene tu capa de Geoside (enlace de Drive). Puedes pegar otro enlace de Drive o una ruta, o dejarlo vacío para buscar rios_geoside en Colab y en tu Drive.</span>")
    caja_rios = W.VBox([rios_lbl, t_rios, t_rios_c])
    capas = [("Pueblos", "poblados"), ("Parajes", "parajes"), ("Picos", "picos"), ("Montañas", "sierras"), ("Ríos", "rios"), ("Agua", "agua"), ("Sabanas", "sabanas")]
    cbs = {g: W.Checkbox(value=True, description=d, indent=False, layout=W.Layout(width="110px")) for d, g in capas}
    capas_lbl = W.HTML("<span style='font:12px sans-serif;color:#555'>Nombres sobre la hoja (GeoNames y OpenStreetMap). Desmarca todo para una hoja sin nombres:</span>")
    dd_tsie = W.Dropdown(options=[("No mostrar", "no"), ("Pequeño", "pequeño"), ("Mediano", "mediano"), ("Grande (el de antes)", "grande")], value="mediano",
                         description="Sierras: tamaño", layout=ancho("300px"), style=est)
    dd_esie = W.Dropdown(options=[("Mayúsculas espaciadas", "espaciado"), ("Mayúsculas finas", "fino"), ("Cursiva", "cursiva")], value="espaciado",
                         description="Sierras: letra", layout=ancho("300px"), style=est)
    sie_lbl = W.HTML("<span style='font:12px sans-serif;color:#555'>Rótulos grandes de sierras, firmes y cuchillas (si desmarcas «Montañas» tampoco salen):</span>")
    caja_capas = W.VBox([capas_lbl, W.HBox([cbs[g] for g in ("poblados", "parajes", "picos", "sierras")]), W.HBox([cbs[g] for g in ("rios", "agua", "sabanas")]),
                         sie_lbl, W.HBox([dd_tsie, dd_esie])])
    dd_fmt = W.ToggleButtons(options=[("JPG", "jpg"), ("PNG", "png")], value="jpg", description="Formato", style={"description_width": "130px", "button_width": "90px"},
                             tooltips=["Archivo más liviano", "Sin pérdida, archivo más pesado"])
    cb_desc = W.Checkbox(value=True, description="Descargar al terminar (solo la hoja)", indent=False, layout=W.Layout(width="420px"))
    b_gen = W.Button(description="Generar hoja", button_style="primary", icon="map", layout=W.Layout(width="200px"))
    barra = W.FloatProgress(value=0, min=0, max=1, description="Progreso", bar_style="info", layout=W.Layout(width="560px"), style=est)
    etq = W.HTML("<span style='font:12px sans-serif;color:#555'>En espera</span>")
    out = W.Output()
    hist = W.Dropdown(options=[], description="Ya generadas", layout=W.Layout(width="560px"), style=est)
    b_redesc = W.Button(description="Descargar", icon="download", layout=W.Layout(width="130px"))

    def prog(f, t=""):
        barra.value = max(0.0, min(1.0, f)); etq.value = f"<span style='font:12px sans-serif;color:#333'><b>{int(barra.value * 100)} %</b> · {t}</span>"

    def cambia(_=None):
        v = tb_var.value
        caja_otra.layout.display = "" if dd_hoja.value == OTRA else "none"
        caja_geo.layout.display = "" if v == "geologia" else "none"
        t_geom.layout.display = "" if v == "geomorfologia" else "none"
        caja_capas.layout.display = "none" if v == "textura" else ""      # la hoja impresa ya trae sus nombres
        t_ruta.layout.display = "" if dd_dem.value == "drive" else "none"
        caja_luz.layout.display = "" if cb_luz.value else "none"
        caja_rios.layout.display = "" if dd_rios.value == "propia" else "none"
        n_rios.layout.display = "" if dd_rios.value == "dem" else "none"
        s_multi.layout.display = "none" if dd_est.value == "pergamino" else ""   # el pergamino ya usa varias luces
        if not cb_luz.value:                                                 # muestra los valores del estilo elegido
            ped = dd_est.value == "pergamino"
            s_amb.value, s_gris.value, s_cre.value, s_som.value = (0.20, 0.17, 0.10, 0.6) if ped else (0.30, 0.30, 0.06, 1.0)
    for w_ in (dd_hoja, tb_var, dd_dem, cb_luz, dd_est, dd_rios): w_.observe(cambia, names="value")
    cambia()

    def descargar(arch):
        try:
            from google.colab import files
            for a in arch:
                if os.path.exists(a): files.download(a)
        except ImportError: print("(fuera de Colab: los archivos quedan en", os.path.abspath(carpeta), ")")

    def refrescar_hist():
        hist.options = sorted(f for f in os.listdir(carpeta) if f.lower().endswith((".jpg", ".png")) and not f.startswith("_")) if os.path.isdir(carpeta) else []

    def generar(_):
        b_gen.disabled = True; barra.bar_style = "info"; prog(0.0, "Iniciando…")
        with out:
            clear_output(); t0 = time.time()
            try:
                os.makedirs(carpeta, exist_ok=True)
                if dd_hoja.value == OTRA:
                    if not (t_nom.value.strip() and t_bbox.value.strip()): raise ValueError("Con «Otra» escribe al menos el nombre y el marco lon0, lat0, lon1, lat1")
                    kw = dict(nombre=t_nom.value.strip(), codigo=t_cod.value.strip() or None, bbox=tuple(float(v) for v in t_bbox.value.split(",")),
                              subtitulo=t_sub.value.strip() or "República Dominicana")
                    rotulo = kw["nombre"]
                else: kw = dict(nombre=dd_hoja.value); rotulo = dd_hoja.value
                prog(0.01, "Preparando el relieve…")
                dem = dd_dem.value
                if dem == "drive":
                    dem = dem_drive(t_ruta.value.strip())
                    if not dem: print("No encontré el GEM-15 en Drive: se usa Copernicus de 30 m.")
                elif dem == "cop30": dem = None
                v = tb_var.value
                extra = {"pergamino": {}, "textura": dict(textura=True), "geologia": dict(geologia=True), "geomorfologia": dict(geomorfologia=True)}[v]
                if v == "geologia" and t_geo_c.value.strip() and t_geo_n.value.strip():
                    import geologia_hoja; prog(0.02, "Bajando la hoja geológica del SGN…")
                    extra["pdf_geologia"] = geologia_hoja.descargar(t_geo_c.value.strip(), t_geo_n.value.strip(), "datos_sgn50")
                if v == "geomorfologia" and t_geom.value.strip():
                    import geomorfologia_hoja; prog(0.02, "Bajando la hoja geomorfológica del SGN…")
                    extra["pdf_geomorfologia"] = geomorfologia_hoja.descargar(t_geom.value.strip(), None, "datos_sgn100")
                rios = None
                if dd_rios.value == "propia" and v != "textura":
                    prog(0.02, "Buscando tu capa de ríos…"); rios = rios_capa(t_rios.value.strip())
                    if rios:
                        print("Ríos de tu capa:", os.path.basename(rios))
                        if t_rios.value.strip(): open(_ult, "w").write(t_rios.value.strip())
                    else: print("⚠ No encontré tu capa de ríos (rios_geoside .gpkg o .zip en la carpeta de Colab o en Drive): "
                                "los ríos se calculan del relieve. Escribe la ruta en «Archivo de ríos» o sube el archivo.")
                etq_sel = [g for g, cb in cbs.items() if cb.value]
                nombres = v != "textura" and bool(etq_sel)
                an, jpg = dd_cal.value
                if n_ancho.value: an = int(n_ancho.value)
                if an > 12000: print("AVISO: más de 12000 px puede agotar la RAM de Colab")
                base = (kw["nombre"].split(" · ")[0]).lower().replace(" ", "_")
                sal = os.path.join(carpeta, f"hoja_{base}_{v}_{dd_est.value}.{dd_fmt.value}")
                print(f"Generando {rotulo} · { {b: a for a, b in VARIANTES}[v] } · relieve {dd_est.value} · {an} px…")
                luz = {}
                if cb_luz.value:
                    luz = dict(ambiente=s_amb.value, gris_min=s_gris.value, crestas=s_cre.value, sombra=s_som.value)
                    if dd_est.value != "pergamino": luz["multidireccional"] = s_multi.value
                sal = mapa_hoja.generar_hoja(**luz, estilo_relieve=dd_est.value, dem15=dem, ancho=an, calidad_jpg=jpg, etiquetas=etq_sel if len(etq_sel) < len(cbs) else None,
                                             exageracion=n_exa.value, umbral_rios_km2=n_rios.value, nombres=nombres, salida=sal, mostrar=False, progreso=prog,
                                             tam_sierras=dd_tsie.value, estilo_sierras=dd_esie.value, rios=rios, campo_nombre_rios=t_rios_c.value.strip() or "NOMBRE",
                                             **extra, **kw)
                from PIL import Image
                Image.MAX_IMAGE_PIXELS = None
                im = Image.open(sal); im.thumbnail((1600, 1600)); vp = os.path.join(carpeta, "_vista.jpg"); im.convert("RGB").save(vp, quality=90); display(IPImage(vp))
                print(f"Listo en {(time.time() - t0) / 60:.1f} min: {os.path.basename(sal)}")
                fuente_r = ("ríos de tu capa (" + os.path.basename(rios) + ")") if rios else "ríos calculados del relieve" + (" (no encontré tu capa)" if dd_rios.value == "propia" and v != "textura" else "")
                refrescar_hist(); barra.bar_style = "success" if (rios or dd_rios.value != "propia" or v == "textura") else "warning"
                prog(1.0, f"Listo en {(time.time() - t0) / 60:.1f} min · {fuente_r}")
                if cb_desc.value: descargar([sal])                                 # solo la hoja (el CSV de nombres queda en la carpeta)
            except BaseException as e:
                if isinstance(e, KeyboardInterrupt): raise
                barra.bar_style = "danger"; etq.value = "<span style='font:12px sans-serif;color:#b00'>Falló (ver detalle abajo)</span>"
                print("Falló:", repr(e)[:300]); traceback.print_exc()
        b_gen.disabled = False
    b_gen.on_click(generar)

    def redescargar(_):
        with out:
            if hist.value: descargar([os.path.join(carpeta, hist.value)])
    b_redesc.on_click(redescargar); refrescar_hist()
    panel = W.VBox([W.HTML("<h3>Hoja topográfica 1:50 000 · estilo pergamino</h3><div style='font:12px sans-serif;color:#555'>Elige la hoja, la variante, el estilo del relieve y los nombres, "
                           "y pulsa <b>Generar hoja</b>. La barra muestra cómo va. Puedes repetir con otra hoja o estilo sin volver a ejecutar la celda.</div>"),
                    dd_hoja, caja_otra, tb_var, caja_geo, t_geom, dd_est, cb_luz, caja_luz, dd_dem, t_ruta, dd_cal, W.HBox([n_ancho, n_exa]), dd_rios, caja_rios, n_rios, caja_capas, dd_fmt, cb_desc,
                    b_gen, barra, etq, out, W.HBox([hist, b_redesc])])
    display(panel); return dict(hoja=dd_hoja, generar=generar, panel=panel)
