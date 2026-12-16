# mapa_cobertura (Colab)
Mapa de cobertura del suelo (Esri Land Cover, Sentinel-2 10 m) sobre relieve, fondo blanco, con los límites del IGN.

Colab: abre `mapa_cobertura_colab.ipynb`, sube este zip, cambia `PROVINCIA` (`PASTEL=True` por defecto).
Terminal: `python mapa_cobertura.py "La Vega" --limites provincias.gpkg --campo-limites TOPONIMIA --quitar 4 9`

Parámetros de `generar(...)`: `anio` (2017–2024), `quitar_clases` (códigos a ocultar: 4 vegetación inundada, 9 nieve/hielo, 8 suelo desnudo, 10 nubes…),
`titulo`/`subtitulo`, `tinte_relieve`, `exageracion`, `dem`, `limites=dict(archivo=..., campo=...)`. Varias unidades: "Santo Domingo + Distrito Nacional".
Clases: 1 agua, 2 árboles (cobertura boscosa), 4 vegetación inundada, 5 cultivos, 7 construido, 8 suelo desnudo, 9 nieve/hielo, 10 nubes, 11 pastizal.
Datos de Esri Land Cover: licencia CC BY 4.0, citar a Esri / Impact Observatory.


## Gráfico de pastel (nuevo)
`generar(...)` ahora añade por defecto el gráfico «% de cobertura», la silueta de la provincia y el mosaico de colores al pie. La leyenda solo lista las clases presentes. Para el diseño anterior usa `pastel=False` (o `--sin-pastel` en terminal).

Los porcentajes del pastel se calculan solo sobre las clases visibles (si usas `quitar_clases`, se renormalizan) y salen de una muestra de la rejilla.


## Cambios (27-nov-2026)
- Se quitó la bandera.
- Subtítulo por defecto bajo el nombre de la provincia: **Uso y Cobertura**.
- Créditos: «Fuente: Esri Land Cover … y Copernicus GLO-30 | Límite: … | Blender+Claude».


## Estilo póster (28-nov-2026)
`mapa_poster.py` → `generar_poster("La Vega", limites=dict(archivo="provincias.gpkg", campo="TOPONIMIA"))`.
Fondo crema, título fino a la izquierda, relieve sombreado con colores apagados, leyenda «porcentaje del territorio», barra de escala y créditos (cobertura, relieve, límites, elaboración). Horizontal o vertical según la forma; el mapa se coloca evitando la leyenda y los créditos. Tipografía: Fira Sans (carpeta `fuentes/`, licencia OFL).

### Póster con Blender
`generar_poster("La Vega", blender=instalar_blender(), gpu=True, muestras=40, ancho_render=3600, limites=...)`. El relieve se renderiza en Blender/Cycles (cámara ortográfica cenital, sol azimut 315°, elevación 26°); el resto del diseño es igual y el crédito pasa a «Blender+Claude». Con CPU en una sesión de ~8 GB, `ancho_render` > 3600 puede quedarse sin memoria en el paso de reducción de ruido. Prueba en CPU (Ocoa, 3000 px, 16 muestras): ≈ 2,5 min.

Luz del render Blender: `sol=4.2` y `ambiente=0.75` (más bajos salía ~30 % más oscuro que los colores de la paleta). Si lo quieres más claro u oscuro, cambia esos dos números en `generar_poster(...)`.

### Póster con forge3d (experimental)
`generar_poster("La Vega", forge3d=True, ancho_render=2400, limites=...)` (requiere `pip install forge3d`). Path tracing por wgpu: usa la GPU si hay Vulkan/DX12/Metal; si no, cae a CPU por software (muy lento: ≈ 4 min para 1000 px en CPU de prueba). Parámetros: `exageracion_f3d=2`, `sol_f3d=8`, `ambiente_f3d=3.5`, `elevacion_f3d=40`, `gamma_f3d=2.2` (forge3d trata el color como lineal; con gamma 1 sale lavado y con luz baja, oscuro). `python probar_forge3d.py` mide el tiempo en tu equipo y dice qué adaptador usa.

Colocación del mapa (30-nov): el mapa usa todo el lienzo y solo evita el título, la leyenda y los créditos (sube hacia la esquina libre). `reutilizar_render=True` reutiliza un render de Blender ya hecho en `trabajo/` y solo recompone el diseño.


## Relieve hipsométrico: póster «Geo Edición» y render con sombra larga (2-dic-2026)
`mapa_hipso.py` (no descarga cobertura Esri; solo límite + DEM):
```python
from mapa_hipso import generar_poster_hipso, generar_render_hipso
lim = dict(archivo="provincias.gpkg", campo="TOPONIMIA")
generar_poster_hipso("Ocoa", limites=lim)                      # A: póster (relieve sombreado en Python, ~10 s)
generar_poster_hipso("Ocoa", limites=lim, blender=ruta)        # A con relieve renderizado en Blender
generar_render_hipso("Ocoa", limites=lim, blender=ruta)        # B: render limpio con sombra larga (necesita Blender)
```
Terminal: `python mapa_hipso.py Ocoa --estilo poster --ign`  |  `python mapa_hipso.py Ocoa --estilo render --ign --blender RUTA`.

**A (póster).** Fondo blanco, marco doble, título arriba a la derecha con filete y rombo, subtítulo en cobre (`subtitulo=`), leyenda de altitud con marcas redondas, brújula, escala con denominador (a 200 dpi), créditos (elevación, límites, elaboración). Las provincias vecinas se rotulan siguiendo la frontera; los tramos libres del límite se rotulan «MAR CARIBE», «OCÉANO ATLÁNTICO» o «HAITÍ» (regla por posición: es una aproximación; si alguna sale mal, `etiquetas=False`). Las etiquetas que no caben sin tapar la provincia se omiten. Otros parámetros: `tinte_relieve`, `gamma_color`, `orientacion`, `lado_largo`.

**B (render).** Blender/Cycles cenital con sol bajo: `elevacion` (28° por defecto; menos = sombra más larga), `sol_ang` (suavidad de la sombra), `separacion` (altura del relieve sobre el suelo, fracción del lado mayor), `sombra` (intensidad), `exageracion` (auto), `azimut`. El encuadre se calcula para que quepan el relieve y su sombra. Hace una segunda pasada rápida solo con el terreno para separar el relieve de su sombra y teñirla de azul. Pruebas en CPU (Ocoa): 1600 px/12 muestras ≈ 1,5 min.


### Estilo «alpino» (2-dic-2026, a partir de un video de relieve sombreado de Utah)
`generar_poster_hipso("Ocoa", limites=lim, estilo_relieve="alpino", perfil=True)`
- Tinte por altura con paleta fría (turquesa → verde → crema → blanco), sombreado multidireccional y **sombras azuladas con luz cálida**.
- **Textura Sentinel-2** (EOX Sentinel-2 cloudless 2016, CC BY 4.0, se descarga sola) mezclada solo en el terreno bajo y plano (`textura=False` la quita). La atribución sale en los créditos.
- **Agua y zonas urbanas** de la cobertura Esri 2024 (`agua=False` las quita; descarga la cobertura la primera vez, como el resto del paquete).
- **Cima(s)** con su altitud (`picos=n`, `nombres_picos=["Pico X"]` para poner nombre; el DEM no trae nombres).
- **Perfil de elevación** oeste→este por la cima más alta, con relleno degradado y exageración vertical indicada (`perfil=True`, `exag_perfil=3`). Ocupa una franja inferior, así que el mapa queda algo más pequeño.
- Sin Blender (relieve en Python). No incluido del video: nombres curvos sobre cordilleras (se hacían a mano en Illustrator) y variantes de paleta.

### Alpino con Blender y notebook de Colab (2-dic-2026)
`generar_poster_hipso("Ocoa", limites=lim, estilo_relieve="alpino", blender=ruta, gpu=True, ancho_render=3600, muestras=64)`: Cycles renderiza la luz y las sombras del relieve (superficie gris) y de ahí se saca el mapa de sombreado, calibrado al contraste del sombreado en Python; el color alpino, la textura Sentinel-2, el agua, lo urbano y las etiquetas se aplican en Python. Por defecto en este modo: `elevacion=48`, `ambiente=0.8`. Prueba en CPU (Ocoa, 2400 px, 12 muestras): ≈ 2,5 min.

**`mapas_relieve_sombreado.ipynb`**: cuaderno aparte con selector de provincia (32), estilo (alpino / póster hipsométrico / render con sombra larga), motor (Blender GPU o Python), calidad (borrador / final), perfil, nombre de la cima y celda para varias provincias en un zip. Sube `mapas_relieve_sombreado.zip` cuando lo pida.
En lienzos horizontales el perfil sale más bajo (exageración < 3); `perfil=False` da un mapa más grande.

### Estilo «Elevación y ríos» (2-dic-2026, diseño de Milos Popovic para la Península Ibérica)
`from mapa_rios import generar_mapa_rios; generar_mapa_rios("Ocoa", limites=lim)` (o `blender=ruta` para que Cycles dé la luz). Relieve cobrizo con sombreado de textura, ríos en azul con grosor según el caudal, fondo crema con sombra suave, título arriba a la derecha y créditos centrados abajo («Diseño inspirado en Milos Popovic»).
Los ríos se derivan del DEM con acumulación de flujo (`pyflwdir`, a 30 m, salidas en el borde del DEM y en el mar): `umbral_km2` (0.3 por defecto; menor = más ríos), `k_pend`/`s_min` evitan ríos falsos en llanos, `grosor_rios`, `color_rio`, `fondo`. Con `rios="cauces.gpkg"` se usan cauces propios (líneas) en vez de los derivados. Está en el notebook como cuarto estilo. Ojo: con `outlets="min"` pyflwdir rellena las cuencas hasta la divisoria y aparecen rayas diagonales falsas; por eso se usa `"edge"`.

### Segundo diseño de ríos: «Ríos y relieve» (2-dic-2026, a partir de «Rivers and terrain: Iberia» de Milos Popovic)
`generar_mapa_rios("Ocoa", limites=lim, diseno="terreno")`. Fondo blanco, formato cuadrado, relieve verde→crema→ocre→marrón con sombreado marcado, ríos azul marino con borde oscuro (grosor según caudal), sombra larga y suave hacia el noroeste, título en serif abajo a la derecha («Ríos y relieve» + nombre en negrita) y créditos abajo a la izquierda. Mismos parámetros que el diseño `cobre` (`umbral_km2`, `grosor_rios`, `blender=`…). Está en el notebook como quinto estilo. Fuentes Liberation Serif incluidas en `fuentes/`.

### Ajustes de ríos tras probar Pedernales con Blender (3-dic-2026)
`_red_flujo` descarta ahora las cuencas cerradas rellenadas (`max_relleno=4` m; evitaban rayas paralelas falsas junto a depresiones como la hoya de Enriquillo), los tramos sueltos de menos de `min_celdas=10` celdas y usa `s_min=0.022`. `diseno="terreno"` + `blender=ruta` funciona (Pedernales, 2400 px, 16 muestras: ≈3,4 min en CPU). Limitación: en llanuras kársticas (suroeste de Pedernales) quedan algunos trazos cortos paralelos; subir `umbral_km2` o `k_pend` los reduce.

### Red de ríos propia (4-dic-2026)
`generar_mapa_rios("Ocoa", limites=lim, diseno="terreno", rios="Red densa_rios.gpkg")`. Lee solo los tramos de la provincia (filtro espacial; un gpkg nacional de 180 MB no es problema), acepta cualquier CRS, y dibuja el grosor según el orden de Strahler (`campo_orden="strahler"`; `orden_min=2` quita los arroyos de orden 1). `recorte_borde_m` (120 por defecto con ríos propios) quita el falso «río» que las redes extraídas de un DEM recortado dejan pegado al límite provincial.

### Hoja 1:50 000: Río Yuna y relieve estilo Eduard (16-dic-2026)
En Bonao (6172 IV) no salía «Río Yuna»: los nombres de arroyos podían correrse aguas abajo y ocupar el cauce principal, el punto del Yuna en GeoNames está en la desembocadura (fuera de la hoja) y una vía de OSM se descartaba si la mitad de su trazo caía fuera. Ahora cada río se rotula en su propio tramo (hasta la confluencia o a lo largo de su trazo de OSM), de mayor a menor caudal, y los tramos de OSM del mismo río se unen. Nuevo `estilos_relieve.py` con los estilos `eduard`, `eduard_gris`, `suizo` y `ocre` (`estilo_relieve=` en `generar_hoja`, `ESTILO_RELIEVE` en el cuaderno).
El cuaderno `mapa_hoja_colab.ipynb` pasa a un panel (`panel_hoja.py`, ipywidgets) con botón «Generar hoja» y barra de progreso, como en uso_cobertura; `generar_hoja` acepta `progreso=funcion(fraccion, texto)`.
Relieve más nítido y sin sombras duras: luz de varias direcciones mezclada con la principal, gris mínimo, luz ambiental (sky-view factor y apertura negativa a 10 m, 16 direcciones, 300 m) y sombreado sobre el DEM remuestreado en cúbico ×1,5 con ampliación bicúbica (antes lineal). El pergamino también lleva luz ambiental y gris mínimo. Ajustes a mano en el panel.
Sombras del pergamino verde más claras: las laderas en sombra se aclaran (`sombra=0.6` por defecto en la hoja; `_relieve` de mapa_pergamino sigue en 1 para las provincias). Control «Fuerza de la sombra» en el panel.
Ríos en Bonao: el Yuboa ya no se rotula sobre el Yuna y vuelve el Río Juma. El DEM de la hoja corta la cuenca alta del Yuna y en la confluencia el Yuboa parecía mayor; ahora el río principal sigue su trazo de OSM aguas arriba, y un río de GeoNames no se pone sobre el trazo OSM de otro río. «Río Juma» y «Arroyo Juma» ya no se toman por el mismo nombre (se distinguen río, arroyo, cañada, caño…).
Rótulos de sierras: tamaño y letra a escoger en el panel (`tam_sierras`: no/pequeño/mediano/grande; `estilo_sierras`: espaciado/fino/cursiva), por defecto mediano, y nunca más de ~30 % del ancho de la hoja (en Azua salían enormes).
Capa propia de ríos en la hoja: `generar_hoja(..., rios="rios_geoside.gpkg", campo_nombre_rios="NOMBRE")` dibuja las líneas de esa capa (cualquier CRS; se lee solo lo que cae en la hoja) en vez de calcular los ríos del DEM, y los rótulos de ríos salen de su campo de nombre (no de GeoNames ni OSM), justo sobre su línea. Sin orden de Strahler, el ancho sale del área aportante del DEM a lo largo de la línea y, como mínimo, de la que da el largo total del río por la ley de Hack (el Yuna, que entra de fuera de la hoja, no sale fino). «Canal» y «Cauce abandonado» se dibujan más finos y no se rotulan. En el panel: «Ríos: Mi capa de ríos» (por defecto) busca `rios_geoside` (.gpkg o .zip) en Colab y en Drive, o la ruta escrita. El pie dice «Ríos: Geoside».
Búsqueda de la capa de ríos más amplia: también «rios_geoside (1).zip», subcarpetas de /content y cualquier archivo con «geoside» o que empiece por «rio»; la ruta puede ser una carpeta. Si no la encuentra, la barra termina en naranja y dice «ríos calculados del relieve (no encontré tu capa)».
Descarga: el panel descarga solo la hoja, en JPG o PNG (control «Formato»); el CSV de nombres ya no se descarga (queda en `salidas_hoja`). `generar_hoja` guarda PNG si `salida` termina en .png.
«Archivo de ríos» acepta el enlace de Google Drive del archivo (o su ID): lo baja una vez a Colab (gdown si está compartido con enlace; si no, con la cuenta de Google) y recuerda el último enlace que funcionó mientras dure la sesión.
`ph.mostrar(rios="enlace de Drive o ruta")` deja fijo el archivo de ríos en «Archivo de ríos» (para ponerlo en tu copia del cuaderno sin publicarlo en el repositorio).
El panel trae fijo el enlace de Drive de la capa de ríos de Geoside (`RIOS_DEFECTO` en panel_hoja.py), a pedido de la autora; el archivo debe seguir compartido con «cualquiera con el enlace».

## Corregir nombres de lugares
`correcciones_nombres.json` cambia nombres que vienen mal de GeoNames u OSM y los pone en su cima. Cada entrada lleva los nombres viejos (`de`), el nombre bueno (`a`), la clase (`cumbre`) y el punto `lon`/`lat` de la cima; `cota` es opcional (si falta, la altura sale del relieve). Ya trae, en Villa Altagracia, «Monte Siete Picos» → «Loma Siete Picos» y «Monte Mogote» → «Loma Novillero».

## Nombres en el mar
Los poblados y parajes cuyo punto cae en el mar (o en un lago grande) no se dibujan: en el agua solo van los nombres azules, como Bahía de Ocoa. El mar sale de las celdas sin datos del DEM (`dem_15m_recorte_sin_datos.tif`, que se crea al recortar; una hoja ya recortada sin ese archivo se recorta otra vez una sola vez) y del agua de la cobertura.
