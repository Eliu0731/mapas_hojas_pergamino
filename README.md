# Mapas de hojas 1:50 000 en estilo pergamino

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/mapas_hojas_pergamino/blob/main/mapa_hoja_colab.ipynb)

Las **121 hojas topográficas** de República Dominicana (1:50 000; catálogo de la Biblioteca PCL, UT Austin) como losa de papel con relieve del DTM de 15 m, ríos, todos los nombres de la zona y, opcionalmente, la **geología del SGN**.

**Panel en Colab** (`mapa_hoja_colab.ipynb`, sin GPU): eliges hoja, variante, estilo del relieve y nombres, pulsas **Generar hoja** y una barra muestra cómo va (`panel_hoja.py`).

Cuatro variantes:
- **pergamino + nombres**: relieve, agua, ríos y nombres (GeoNames + OpenStreetMap) sin solaparse.
- **textura de la hoja impresa**: GeoPDF de la Biblioteca PCL (UT Austin) georreferenciado y sombreado con el DTM.
- **geología (SGN 1:50 000)**: color de cada unidad de la hoja geológica del SGN sobre el relieve, con contactos y leyenda.
- **geomorfología (SGN 1:100 000)**: formaciones superficiales (coluviones, abanicos, terrazas, fondos de dolina…) de la hoja geomorfológica del SGN sobre el relieve, con leyenda de las que aparecen en la hoja.

```python
from mapa_hoja import generar_hoja
generar_hoja("Jarabacoa", dem15="gem15", ancho=6000, geologia=True)
generar_hoja("Polo", dem15="gem15", ancho=6000, geomorfologia=True)   # cuadrante 1:100 000 5970 (cubre 4 hojas)   # cualquier hoja por nombre o código: "6073 II"
```

**Calidad:** en el panel de Colab se elige en «Calidad» (borrador 3000 px, normal 6000, alta 9000, máxima 12000; «Ancho manual» la reemplaza). En Python: `ancho=` y `calidad_jpg=`. Más píxeles tardan más y gastan más RAM (≈2 GB a 3000 px, ≈3,7 GB a 6000, ≈6,5 GB a 9000, ≈10 GB a 12000). El DEM de 15 m fija el detalle real del relieve; por encima de ~6000 px ganan nitidez las líneas, los nombres y los ríos.

**Etiquetas:** en el panel de Colab, casillas de pueblos, parajes, picos, montañas, ríos, agua y sabanas. En Python: `etiquetas=["picos", "sierras"]` (grupos: `poblados`, `parajes`, `picos`, `sierras`, `rios`, `agua`, `sabanas`). Los nombres de ríos van en curva, sobre el cauce dibujado; si un río no tiene tramo dibujado donde rotularlo, se omite.
Los ríos se rotulan de mayor a menor caudal, cada nombre en su propio tramo (un arroyo no se corre aguas abajo por el río principal) y un río de OSM que entra y sale de la hoja cuenta aunque la mitad de su trazo quede fuera; así aparece, por ejemplo, el **Río Yuna** en Bonao (6172 IV).

**Estilo del relieve:** en el panel de Colab, «Estilo del relieve»; en Python, `estilo_relieve=` (`estilos_relieve.py`):
- `pergamino`: el de siempre (verde → caqui).
- `eduard`: sombreado al modo del programa Eduard (formas generalizadas, luz que gira para quedar perpendicular a cada sierra, llanos neutros, más contraste en lo alto, textura de Leland Brown) con tintas de rojo a rosa.
- `eduard_gris`: solo ese sombreado, gris sobre crema.
- `suizo` y `ocre`: el mismo sombreado con paletas de verdes y cremas o de desierto.

**Luz:** todos los estilos llevan luz ambiental (valles encajados algo más oscuros, filos algo más claros, sin sombras duras) y un gris mínimo para que ninguna ladera quede negra; los estilos tipo Eduard mezclan además luces de varias direcciones con la principal. El sombreado se calcula sobre el DEM remuestreado en cúbico (≈1,5× más fino) y se amplía en bicúbico. En el pergamino verde las laderas en sombra salen aclaradas (fuerza de la sombra 0,6; 1 = como antes). En el panel: «Ajustar la luz a mano» → «Fuerza de la sombra». En Python: `sombra`, `ambiente`, `gris_min`, `crestas`, `multidireccional`, `radio_ambiente_m`.

**Rótulos de sierras:** los nombres grandes de sierras, firmes y cuchillas tienen tamaño (no mostrar, pequeño, mediano, grande) y letra (mayúsculas espaciadas, mayúsculas finas, cursiva) en el panel; por defecto mediano. Ninguno pasa de ~30 % del ancho de la hoja. En Python: `tam_sierras=` y `estilo_sierras=`.

**Tus ríos:** en el panel, «Ríos: Mi capa de ríos» dibuja y rotula los ríos de tu capa (p. ej. `rios_geoside.gpkg` de Geoside, con su campo `NOMBRE`) en vez de calcularlos del relieve. Pega en «Archivo de ríos» el enlace de Drive del `.zip` o `.gpkg`, o súbelo a la carpeta de archivos de Colab o a tu Drive y el panel lo busca por nombre. En Python: `rios=` y `campo_nombre_rios=`.

Se afina con `azimut`, `altura`, `macro_m` (generalización), `ajuste_luz` (grados que gira la luz), `perspectiva` y `textura`, por ejemplo `generar_hoja("Bonao", dem15="gem15", estilo_relieve="eduard", ajuste_luz=20)`. Se luce en la variante pergamino + nombres; en las otras la capa de encima tapa casi todo el relieve.

## Abrir en Colab
- [Hoja 1:50 000 (pergamino · textura · geología)](https://colab.research.google.com/github/Eliu0731/mapas_hojas_pergamino/blob/main/mapa_hoja_colab.ipynb)
- [Provincias en pergamino](https://colab.research.google.com/github/Eliu0731/mapas_hojas_pergamino/blob/main/mapa_pergamino_colab.ipynb)

El notebook clona este repositorio solo y lee el DTM de 15 m de **GEM-15 (Google, CC BY 4.0)** directo de su bucket público (`gem15.py`); no hace falta Drive. Alternativa: tu `GEM15_DTM_15m_RD.tif` en Drive.

## Archivos
- `gem15.py` — localiza y lee las celdas de 1° del DTM GEM-15 (COG remoto por ventana; respaldo: descarga de la celda).
- `hojas.py`, `catalogo.json`, `catalogo_utexas.py` — listado de las 121 hojas y cálculo automático de su marco desde el GeoPDF.
- `geo_sgn50.json` — hojas con geología 1:50 000 del SGN (104 de 121) y su nombre de archivo.
- `mapa_hoja.py` — generador de la hoja (`generar_hoja`, hoja `Polo` 5970-III incluida).
- `correcciones_nombres.json` — nombres corregidos por la autora (p. ej. Loma Siete Picos y Loma Novillero en Villa Altagracia), con el punto de su cima; la altura sale del relieve salvo que se indique `cota`.
- `geomorfologia_hoja.py` — lee la hoja geomorfológica 1:100 000 del SGN (34 cuadrantes; el mapa va como imágenes): georreferencia con las marcas de grados y clasifica por el color exacto de la leyenda «Formaciones superficiales».
- `geologia_hoja.py` — lee la hoja geológica del SGN (PDF vectorial): georreferencia con su cuadrícula kilométrica, lee la leyenda y rasteriza los colores.
- `georef_hoja.py` — georreferencia GeoPDF topográficos (datum NAS/NAR/WGE).
- `mapa_pergamino.py`, `mapa_hipso.py`, `mapa_cobertura.py` — motor de relieve, texto y datos.
- `mapa_hoja_colab.ipynb`, `mapa_pergamino_colab.ipynb` — cuadernos para Colab.

## Límites
- La geología reproduce solo el color de relleno; no las tramas ni los símbolos (fallas, buzamientos). Varias unidades cuaternarias comparten color en el original.
- Geomorfología: el datum se asume WGS84 (puede haber ~100 m de desplazamiento); no se dibujan fallas ni escarpes; en algunos cuadrantes la leyenda y el mapa usan paletas distintas o el formato cambia y el programa lo avisa (ver la lista siguiente). Hoja probada de punta a punta: Polo (cuadrante 5970).
- Geomorfología, cuadrantes que el lector procesa bien (12 de 34, probados el 7-dic-2026): 5871, 5873, 5874, 5875, 5969, 5970, 5971, 5973, 5974, 6174, 6273 y 6472. En los otros 22 el SGN usó una paleta distinta en mapa y leyenda, o el marco/leyenda tiene otro formato, y la capa se rechaza con un aviso. Solo se verificó a ojo la hoja Polo (5970).
- La geología está probada con Polo (5970-III) y Jarabacoa (6073-II); las leyendas del SGN tienen dos formatos y otras hojas pueden fallar (el error lo dice). 17 hojas no tienen PDF geológico con el nombre esperado: pasa `pdf_geologia=`.
- Las zonas sin color propio en la leyenda (p. ej. trazas de falla) toman la unidad vecina.
- Los nombres vienen de GeoNames y OpenStreetMap, no de la hoja impresa.

## Créditos
Relieve: GEM-15, © Google, CC BY 4.0 (Batchu et al., 2026). Geología: Servicio Geológico Nacional, hojas 1:50 000 (Consorcio IGME-BRGM-INYPSA). Topografía: DMA/NIMA 1989 (Biblioteca PCL, UT Austin; revisa los términos antes de publicar). Fuentes: Poppins, Gelasio, Fira Sans (OFL). Elaboración: Elisaury Suarez.
