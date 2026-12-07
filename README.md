# Mapas de hojas 1:50 000 en estilo pergamino

Hojas topográficas de República Dominicana (1:50 000) como losa de papel con relieve del DTM de 15 m, ríos, todos los nombres de la zona y, opcionalmente, la **geología del SGN**.

Tres variantes (`mapa_hoja_colab.ipynb`, sin GPU):
- **pergamino + nombres**: relieve, agua, ríos y nombres (GeoNames + OpenStreetMap) sin solaparse.
- **textura de la hoja impresa**: GeoPDF de la Biblioteca PCL (UT Austin) georreferenciado y sombreado con el DTM.
- **geología (SGN 1:50 000)**: color de cada unidad de la hoja geológica del SGN sobre el relieve, con contactos y leyenda.

```python
from mapa_hoja import generar_hoja
generar_hoja("Polo", dem15="gem15", ancho=6000, geologia=True)
```

## Abrir en Colab
- [Hoja 1:50 000 (pergamino · textura · geología)](https://colab.research.google.com/github/Eliu0731/mapas_hojas_pergamino/blob/main/mapa_hoja_colab.ipynb)
- [Provincias en pergamino](https://colab.research.google.com/github/Eliu0731/mapas_hojas_pergamino/blob/main/mapa_pergamino_colab.ipynb)

El notebook clona este repositorio solo y lee el DTM de 15 m de **GEM-15 (Google, CC BY 4.0)** directo de su bucket público (`gem15.py`); no hace falta Drive. Alternativa: tu `GEM15_DTM_15m_RD.tif` en Drive.

## Archivos
- `gem15.py` — localiza y lee las celdas de 1° del DTM GEM-15 (COG remoto por ventana; respaldo: descarga de la celda).
- `mapa_hoja.py` — generador de la hoja (`generar_hoja`, hoja `Polo` 5970-III incluida).
- `geologia_hoja.py` — lee la hoja geológica del SGN (PDF vectorial): georreferencia con su cuadrícula kilométrica, lee la leyenda y rasteriza los colores.
- `georef_hoja.py` — georreferencia GeoPDF topográficos (datum NAS/NAR/WGE).
- `mapa_pergamino.py`, `mapa_hipso.py`, `mapa_cobertura.py` — motor de relieve, texto y datos.
- `mapa_hoja_colab.ipynb`, `mapa_pergamino_colab.ipynb` — cuadernos para Colab.

## Límites
- La geología reproduce solo el color de relleno; no las tramas ni los símbolos (fallas, buzamientos). Varias unidades cuaternarias comparten color en el original.
- La variante de geología solo está probada con Polo (5970-III).
- Los nombres vienen de GeoNames y OpenStreetMap, no de la hoja impresa.

## Créditos
Relieve: GEM-15, © Google, CC BY 4.0 (Batchu et al., 2026). Geología: Servicio Geológico Nacional, hojas 1:50 000 (Consorcio IGME-BRGM-INYPSA). Topografía: DMA/NIMA 1989 (Biblioteca PCL, UT Austin; revisa los términos antes de publicar). Fuentes: Poppins, Gelasio, Fira Sans (OFL). Elaboración: Elisaury Suarez.
