# Relaves y población en Chile — Atlas Nacional Interactivo (16 regiones, Fase 1)

Mapa web nacional interactivo (con selección de **todo Chile, macrozonas o cualquier combinación libre de regiones**), mapas regionales detallados, vista comparativa nacional, flujo reproducible en Python (`GeoPandas` + `Folium`) y tablas comunales para difusión y docencia sobre la **cercanía espacial y susceptibilidad ambiental potencial entre depósitos de relaves y población** en Chile. Cubre el **100 % del Catastro Nacional Sernageomin 2026** (**828 depósitos vigentes**, 16 regiones, 345 comunas cartografiadas y 18.480.372 habitantes + 60 hab. de Antártica).

> **Advertencia metodológica:** **Cercanía no equivale a riesgo, y la susceptibilidad ambiental potencial (Fase 1) no equivale a contaminación ni riesgo geotécnico comprobado.** Este proyecto integra distancia geométrica horizontal con indicadores oficiales desagregados (muro aguas arriba, geoquímica en depósito, conectividad con red hidrográfica, población vulnerable, fuente de agua y sistemas APR). No reemplaza modelación física de colapso, dispersión atmosférica ni muestreos ambientales en receptores.

---

## Entregables publicados (Todo Chile — 16 regiones)

- **Mapa Nacional Interactivo (`index.html`, 2,34 MB):** cubre las 16 regiones / 345 comunas y los 828 depósitos vigentes, con botones de grupo (**Todo Chile**, **Con relaves (9)**, **Norte Grande**, **Norte Chico**, **Zona Central**, **Sur y Austral**), checkboxes individuales para combinar libremente cualquier conjunto de regiones, recálculo en vivo de KPIs, selector de 4 indicadores × 3 radios (1, 5 y 10 km) y encuadre automático.
- **Mapas regionales detallados** (con Red Hidrográfica completa MOP/DGA y SNASPE) para las 9 regiones con relaves: `tarapaca.html`, `antofagasta.html`, `atacama.html`, `coquimbo.html`, `valparaiso.html`, `metropolitana.html`, `ohiggins.html`, `maule.html` y `aysen.html`.
- **Vista comparativa nacional y Top 25 comunas:** `comparativa.html`.
- **Mapa de Economía Circular Minera (`economia_circular.html`, 1,54 MB):** tamizaje nacional de **Minería Secundaria** (Cu, Co, Tierras Raras REY, V, Mo, Ag y Fe₂O₃) y candidatos a **«Doble Dividendo»** (pasivos abandonados/inactivos con presión territorial y alto potencial geoquímico preliminar), más tabla descargable `output/chile_economia_circular_relaves.csv`.
- **Tablas CSV consolidadas nacionales:**
  - `output/consolidado_relaves_poblacion_comunal.csv` (345 comunas, 16 regiones)
  - `output/consolidado_relaves_enriquecidos_fase1.csv` (828 depósitos vigentes con geoquímica y distancia a cauces)
  - `output/chile_economia_circular_relaves.csv` (828 depósitos con minerales críticos, REY y exposición individual)
- **Scripts reproducibles:**
  - `config_regiones.py`, `scripts/01_descargar_datos.py`, `scripts/02_procesar_y_generar_mapa.py`, `scripts/04_generar_mapa_nacional.py`, `scripts/05_economia_circular.py`.

---

## 1. Fuentes oficiales de datos

Todos los datos provienen exclusivamente de fuentes oficiales públicas de Chile, sin datos simulados ni estimaciones inventadas:

| Conjunto de datos | Organismo | Servicio / Enlace oficial | CRS nativo | Última actualización oficial | Fecha de descarga |
|---|---|---|---|---|---|
| **Catastro Nacional de Depósitos de Relaves 2026 (Puntos)** | Sernageomin | [ArcGIS REST `Catastro_Relaves_Dashboard/FeatureServer/30`](https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/30) (vía [sernageomin.cl](https://www.sernageomin.cl)) | `EPSG:3857` (atributos WGS84/UTM) | 22-10-2026 (`CD_R2026_FeatureToPoint`, 839 depósitos nacionales) | 29-12-2026 |
| **Catastro Nacional de Depósitos de Relaves 2026 (Polígonos)** | Sernageomin | [ArcGIS REST `Catastro_Relaves_Dashboard/FeatureServer/31`](https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/31) | `EPSG:3857` | 22-10-2026 (`CD_R2026`, 839 polígonos nacionales) | 29-12-2026 |
| **Censo 2024: Manzanas y Entidades Rurales** | INE Chile | [ArcGIS REST `Censo2024_v2/FeatureServer/5`](https://services5.arcgis.com/hUyD8u3TeZLKPe4T/arcgis/rest/services/Censo2024_v2/FeatureServer/5) (vía [visualizador.ine.gob.cl](https://visualizador.ine.gob.cl/)) | `EPSG:4674` (SIRGAS 2000) | 13-03-2026 (`Manzanas_Entidades_CPV24`, 15.320 polígonos en Coquimbo) | 29-12-2026 |
| **Censo 2024: Límites y Población Comunal** | INE Chile | [ArcGIS REST `Censo2024_v2/FeatureServer/11`](https://services5.arcgis.com/hUyD8u3TeZLKPe4T/arcgis/rest/services/Censo2024_v2/FeatureServer/11) | `EPSG:4674` (SIRGAS 2000) | 08-02-2026 (`Comunal_CPV24`, 15 comunas en Coquimbo) | 29-12-2026 |
| **Censo 2024: Tabla Oficial D1 (verificación)** | INE Chile | [D1_Poblacion-censada-por-sexo-y-edad-en-grupos-quinquenales.xlsx](https://censo2024.ine.gob.cl/wp-content/uploads/2025/03/D1_Poblacion-censada-por-sexo-y-edad-en-grupos-quinquenales.xlsx) (vía [censo2024.ine.gob.cl/estadisticas](https://censo2024.ine.gob.cl/estadisticas/)) | Tabular | 27-03-2025 | 29-12-2026 |
| **Registro Geoquímico de Depósitos de Relaves 2026** | Sernageomin | [ArcGIS REST `Catastro_Relaves_Dashboard/FeatureServer/2`](https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/2) | `EPSG:3857` | 22-10-2026 (2.131 muestras nacionales; 1.128 en Coquimbo) | 29-12-2026 |
| **Red Hidrográfica Oficial (1:250.000)** | MOP / DGA | [ArcGIS REST `MAPA_BASE/RED_HIDROGRAFICA/MapServer/16`](https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/RED_HIDROGRAFICA/MapServer/16) | `EPSG:32719` | Servicio vigente MOP (1.238 tramos en entorno regional) | 29-12-2026 |
| **Agua Potable Rural (APR / SSR)** | MOP / DOH | [ArcGIS REST `DOH/APR/MapServer/0`](https://rest-sit.mop.gob.cl/arcgis/rest/services/DOH/APR/MapServer/0) | `EPSG:4674` | Servicio vigente MOP (215 sistemas dentro de Coquimbo) | 29-12-2026 |
| **Áreas y Zonas Protegidas (SNASPE y Sitios Prioritarios)** | MOP / CONAF | [ArcGIS REST `MAPA_BASE/SNASPE/MapServer/0`](https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/SNASPE/MapServer/0) | `EPSG:4674` | Servicio vigente MOP (36 polígonos intersectando Coquimbo) | 29-12-2026 |

---

## 2. Metodología

### 2.1 Sistema de coordenadas y cálculo de distancias
- Todas las capas se reproyectan al sistema métrico **WGS 84 / UTM Zona 19 Sur (`EPSG:32719`)** para el piloto de la Región de Coquimbo. Para regiones del sur de Chile (Maule a Magallanes), `config_regiones.py` selecciona automáticamente `EPSG:32718`.
- Las distancias de **1, 5 y 10 km** se miden desde el **borde exterior del polígono oficial del depósito (`CD_R2026`)**, lo que refleja con mayor fidelidad la extensión real de grandes tranques (p. ej., El Mauro en Los Vilos ~10 km², Teck-CDA Hipógeno en Andacollo ~4,6 km² o Los Quillayes en Salamanca ~3,9 km²), manteniendo los puntos (`CD_R2026_FeatureToPoint`) para la visualización en el mapa web.

### 2.2 Tratamiento de estados de relaves y regiones vecinas
- Del Catastro Nacional 2026 (839 depósitos en Chile; 423 en Coquimbo) se **excluyen los depósitos con estado `ELIMINADO`** (11 a nivel nacional; 3 en Coquimbo: *Desconocido* en Andacollo, *Anta Colla 2* en Illapel y *Agua Grande* en La Higuera), por corresponder a depósitos retirados.
- Se incluyen en el cálculo y en capas ocultables los **420 depósitos vigentes en Coquimbo**: **Activo** (44), **Inactivo** (170), **Abandonado** (195) y una 4.ª categoría **En construcción / En revisión** (9 en construcción + 2 en revisión).
- Para evitar efectos de borde regional, el cálculo usa el **catastro nacional completo (828 depósitos no eliminados)**, incorporando automáticamente **4 depósitos de regiones vecinas** cuyo radio de 10 km incide sobre la Región de Coquimbo:
  - `0256-3N` — *Planta Cachiyuyo / Cachiyuyo 1-2* (Vallenar, Atacama; Abandonado)
  - `0738-5C` — *Planta Los Molles / Los Molles 1* (La Ligua, Valparaíso; Abandonado)
  - `0752-5C` — *Planta Tránsito (Las Palmas) / Tranque 1-2-3-4* (Petorca, Valparaíso; Abandonado)
  - `0754-5C` — *Planta Los Hoyos / Los Hoyos* (Petorca, Valparaíso; Abandonado)

### 2.3 Prevención de doble conteo
- Para cada radio (`r ∈ {1, 5, 10}` km), se generan buffers de `r × 1000` metros alrededor de todos los polígonos de relaves vigentes y se **disuelven en una única geometría (`union_all` / `unary_union`)** antes de cruzar con la población. Así, cada manzana o entidad censal solo puede contarse una vez aunque se ubique cerca de múltiples depósitos simultáneamente.

### 2.4 Asignación de población de manzanas y entidades rurales (y error potencial)
- **Criterio principal:** a cada polígono de `Manzanas_Entidades_CPV24` (11.915 manzanas urbanas, 1.357 manzanas de aldea y 2.048 entidades rurales en Coquimbo) se le asigna su población `n_per` completa al radio `r` si su **punto representativo interior (`representative_point()`)** cae dentro de la unión de buffers de radio `r`. A diferencia del centroide geométrico simple, `representative_point()` garantiza que el punto quede estrictamente dentro del polígono (útil en geometrías cóncavas o multipolígonos).
- **Qué error puede introducir este método:**
  - En **manzanas urbanas** (diagonal mediana de **135 m**, percentil 90 de **351 m**), el error de frontera es muy pequeño.
  - En **entidades rurales** (diagonal mediana de **2,01 km**, percentil 90 de **10,25 km**, máximo de **90,38 km**), concentrar a todos los habitantes en un solo punto puede **subestimar** (si el caserío está dentro del radio pero el centro geométrico del polígono rural queda fuera) o **sobreestimar** (caso inverso).
- **Análisis de sensibilidad incluido:** para cuantificar la magnitud de este error, el script calcula adicionalmente (y guarda en el CSV y JSON):
  1. **Interpolación areal:** asigna la fracción de `n_per` proporcional al área del polígono dentro del buffer (suaviza saltos en el borde, pero asume densidad uniforme dentro de grandes predios rurales mayormente deshabitados).
  2. **Distancia desde el punto oficial del relave (`CD_R2026_FeatureToPoint`):** mide el efecto de usar el punto del catastro en vez del borde del polígono del depósito.

| Radio | Método principal (pto. interior + borde polígono) | Sensibilidad A: interpolación areal | Sensibilidad B: desde punto de relave |
|---:|---:|---:|---:|
| **≤ 1 km** | **67.057 hab. (8,05 %)** | 65.761,6 hab. (7,90 %) | 59.959 hab. (7,20 %) |
| **≤ 5 km** | **429.387 hab. (51,56 %)** | 427.494,2 hab. (51,33 %) | 420.901 hab. (50,54 %) |
| **≤ 10 km** | **638.305 hab. (76,64 %)** | 638.785,4 hab. (76,70 %) | 635.327 hab. (76,28 %) |

> **Lectura metodológica:** a escala regional, la diferencia entre punto representativo e interpolación areal es menor a **0,25 puntos porcentuales** en los tres radios. Usar el **borde del polígono** del depósito en vez del punto oficial aumenta la población contabilizada a ≤1 km en **+7.098 personas (+0,85 pp)**, reflejando la extensión física real de los depósitos de mayor tamaño.

### 2.5 Denominador del porcentaje y secreto estadístico INE
- El porcentaje comunal se calcula usando como denominador la **población total oficial del INE (`Comunal_CPV24` / Excel D1 = 832.864 hab.)**, lo que representa una cota conservadora consistente con las cifras oficiales publicadas por comuna.
- En el CSV también se informa la población efectivamente georreferenciada en manzanas/entidades (`817.236 hab.`), la brecha no asignada (`15.628 hab.`, **1,88 %**) y el porcentaje calculado sobre población georreferenciada (`pct_cercana_*_sobre_georef`).

---

## 3. Resultados principales — Resumen Nacional (16 regiones de Chile)

| Región | Pob. INE 2024 | Depósitos vigentes (Aguas arriba) | Pob. ≤ 1 km (%) | Pob. ≤ 5 km (%) | Pob. ≤ 10 km (%) | APR ≤ 5 km |
|---|---:|---:|---:|---:|---:|---:|
| **Arica y Parinacota (15)** | 244.569 | 0 (0) | 0 (0,00 %) | 0 (0,00 %) | 0 (0,00 %) | 0 |
| **Tarapacá (1)** | 369.806 | 6 (0) | 0 (0,00 %) | 0 (0,00 %) | 0 (0,00 %) | 0 |
| **Antofagasta (2)** | 635.416 | 57 (6) | 7.603 (1,20 %) | 21.368 (3,36 %) | 172.621 (27,17 %) | 1 |
| **Atacama (3)** | 299.180 | 200 (29) | 89.211 (29,82 %) | 269.311 (90,02 %) | 280.111 (93,63 %) | 9 |
| **Coquimbo (4)** | 832.864 | 420 (171) | 67.057 (8,05 %) | 429.387 (51,56 %) | 638.305 (76,64 %) | 71 |
| **Valparaíso (5)** | 1.896.053 | 81 (18) | 34.955 (1,84 %) | 184.473 (9,73 %) | 428.211 (22,58 %) | 48 |
| **Metropolitana (13)** | 7.400.741 | 27 (0) | 4.048 (0,05 %) | 279.871 (3,78 %) | 1.467.925 (19,83 %) | 15 |
| **O'Higgins (6)** | 987.228 | 19 (5) | 3.390 (0,34 %) | 49.551 (5,02 %) | 432.265 (43,79 %) | 11 |
| **Maule (7)** | 1.123.008 | 6 (0) | 41 (0,00 %) | 4.062 (0,36 %) | 11.360 (1,01 %) | 3 |
| **Ñuble (16) a Los Lagos (10)** *(5 regiones)* | 4.424.285 | 0 (0) | 0 (0,00 %) | 0 (0,00 %) | 0 (0,00 %) | 0 |
| **Aysén (11)** | 100.745 | 12 (2) | 18 (0,02 %) | 536 (0,53 %) | 834 (0,83 %) | 2 |
| **Magallanes (12)*** | 166.477 | 0 (0) | 0 (0,00 %) | 0 (0,00 %) | 0 (0,00 %) | 0 |
| **Total Chile (16 regiones · 345 comunas)*** | **18.480.372** | **828 (231)** | **206.323 (1,12 %)** | **1.238.559 (6,70 %)** | **3.431.632 (18,57 %)** | **160** |

*\*Nota censal: el total nacional del Excel oficial D1 del INE es 18.480.432 hab. (346 comunas); la diferencia exacta de 60 hab. corresponde a la comuna de Antártica (`CUT 12202`, sin relaves), cuyo polígono no figura en `Comunal_CPV24`. En todas las 345 comunas cartografiadas la coincidencia con el Excel D1 es exacta (`diff = 0`).*

- **Población vulnerable (0–13 y 60+) a nivel nacional:** 77.661 (≤1 km), 449.858 (≤5 km) y 1.250.518 (≤10 km).
- **Población cerca de depósitos con muro «aguas arriba» (231 en Chile):** 56.837 (≤1 km), 317.762 (≤5 km) y 444.202 (≤10 km).
- **Sistemas APR cercanos (MOP/DOH):** 27 (≤1 km), 160 (≤5 km) y 352 (≤10 km).

### 3.2 Economía Circular Minera — Minería Secundaria y «Doble Dividendo» (`economia_circular.html`)

Sobre los **828 depósitos vigentes** del Catastro Nacional Sernageomin 2026 (**637** enlazados a ≤500 m con las 2.131 muestras del Registro Geoquímico oficial), `scripts/05_economia_circular.py` calcula la mediana geoquímica por depósito de **7 minerales críticos/valorizables** y los cruza con la exposición territorial individual de cada depósito:

| Mineral crítico / valorizable | Mediana nacional (p50) | Umbral Top 25 % (p75) | Umbral Top 10 % (p90) | Máximo (mediana depósito) |
|---|---:|---:|---:|---:|
| **Cobre (`Cu`)** | 1.267 g/T (0,13 %) | 2.560 g/T (0,26 %) | 3.979 g/T (0,40 %) | 23.285 g/T (2,33 %) |
| **Cobalto (`Co`)** | 13,0 g/T | 21,0 g/T | 35,0 g/T | 527,0 g/T |
| **Tierras Raras + Y + Sc (`REY`)** | 122,6 g/T | 152,8 g/T | 193,7 g/T | 2.321,8 g/T |
| **Vanadio (`V`)** | 136,0 g/T | 166,0 g/T | 203,4 g/T | 699,0 g/T |
| **Molibdeno (`Mo`)** | 10,0 g/T | 18,6 g/T | 45,4 g/T | 1.074,0 g/T |
| **Plata (`Ag`)** | 8,3 g/T | 13,6 g/T | 26,0 g/T | 384,9 g/T |
| **Hierro (`Fe₂O₃`)** | 9,33 % | 13,69 % | 20,60 % | 72,78 % |

- **Clasificación transparente de «Doble Dividendo» (828 depósitos):**
  - **230 en Doble Dividendo Prioritario** (Coquimbo 131, Atacama 52, Valparaíso 19, Antofagasta 9, RM 7, O'Higgins 6, Aysén 5, Maule 1): pasivos (`ABANDONADO` / `INACTIVO`) con presión territorial (población ≤5 km, muro aguas arriba, cauce ≤500 m o APR ≤5 km) y al menos un mineral en el **Top 10 % nacional (≥p90)**.
  - **179 en Doble Dividendo Potencial:** pasivos con presión territorial y al menos un mineral en **Top 25 % (≥p75)**.
  - **125 en Potencial Minero (Top 25 %):** activos o pasivos remotos con mineral ≥p75.
  - **103 con geoquímica bajo p75** y **191 sin muestra geoquímica** en el registro Sernageomin.
- **Limitación clave:** el potencial geoquímico preliminar **no equivale a viabilidad económica ni a reserva minera explotable** (las muestras son superficiales/puntuales y el tonelaje catastrado es el *autorizado*, sin estudios de recuperación metalúrgica ni de costos).

### Detalle comunal del piloto — Región de Coquimbo

| Comuna | Población INE 2024 | Depósitos en comuna | Pob. ≤ 1 km (%) | Pob. ≤ 5 km (%) | Pob. ≤ 10 km (%) |
|---|---:|---:|---:|---:|---:|
| **Andacollo** | 11.566 | 128 | 10.006 (86,51 %) | 11.281 (97,54 %) | 11.517 (99,58 %) |
| **Illapel** | 32.009 | 72 | 13.987 (43,70 %) | 27.542 (86,04 %) | 29.956 (93,59 %) |
| **La Higuera** | 4.335 | 48 | 1.718 (39,63 %) | 1.970 (45,44 %) | 2.246 (51,81 %) |
| **Combarbalá** | 12.954 | 30 | 3.493 (26,96 %) | 9.407 (72,62 %) | 11.283 (87,10 %) |
| **Punitaqui** | 12.076 | 16 | 1.835 (15,20 %) | 8.253 (68,34 %) | 10.279 (85,12 %) |
| **Río Hurtado** | 4.334 | 2 | 565 (13,04 %) | 1.917 (44,23 %) | 2.657 (61,31 %) |
| **Salamanca** | 27.823 | 16 | 3.270 (11,75 %) | 19.169 (68,90 %) | 25.145 (90,37 %) |
| **Coquimbo** | 263.719 | 15 | 25.323 (9,60 %) | 235.701 (89,38 %) | 246.687 (93,54 %) |
| **Canela** | 9.639 | 6 | 830 (8,61 %) | 3.806 (39,49 %) | 6.048 (62,75 %) |
| **Vicuña** | 28.047 | 23 | 717 (2,56 %) | 4.348 (15,50 %) | 6.721 (23,96 %) |
| **Los Vilos** | 22.879 | 6 | 575 (2,51 %) | 1.196 (5,23 %) | 2.697 (11,79 %) |
| **Monte Patria** | 29.997 | 13 | 432 (1,44 %) | 7.547 (25,16 %) | 21.531 (71,78 %) |
| **La Serena** | 250.141 | 25 | 3.506 (1,40 %) | 44.003 (17,59 %) | 160.998 (64,36 %) |
| **Ovalle** | 118.696 | 19 | 800 (0,67 %) | 52.516 (44,24 %) | 98.727 (83,18 %) |
| **Paihuano** | 4.649 | 1 | 0 (0,00 %) | 731 (15,72 %) | 1.813 (39,00 %) |
| **Total Coquimbo** | **832.864** | **420** | **67.057 (8,05 %)** | **429.387 (51,56 %)** | **638.305 (76,64 %)** |

*(Ordenado por % de población a ≤1 km. Detalle completo y análisis de sensibilidad en `output/coquimbo_relaves_poblacion_comunal.csv`).*

### 3.1 Indicadores ambientales desagregados — Fase 1 (Región de Coquimbo)

Sin construir puntajes compuestos con pesos arbitrarios, la Fase 1 incorpora indicadores transparentes de peligro en la fuente, conectividad hídrica y receptores vulnerables:

| Indicador ambiental (Región de Coquimbo) | ≤ 1 km | ≤ 5 km | ≤ 10 km | Base regional |
|---|---:|---:|---:|---:|
| **Población total cercana** | 67.057 (8,05 %) | 429.387 (51,56 %) | 638.305 (76,64 %) | 832.864 hab. |
| **Población vulnerable (niños 0–13 y adultos mayores 60+)** | 27.081 (8,76 %) | 159.038 (51,43 %) | 236.322 (76,43 %) | 309.207 hab. |
| **Viviendas con agua de pozo/noria o río/vertiente** | 702 (6,04 %) | 5.051 (43,42 %) | 8.169 (70,23 %) | 11.632 viv. |
| **Población cercana a depósitos con muro «aguas arriba»** | 27.330 (3,28 %) | 68.735 (8,25 %) | 149.512 (17,95 %) | 832.864 hab. (171 dep.) |
| **Sistemas de Agua Potable Rural (APR / DOH)** | 19 (19.715 benef. est.) | 71 (66.245 benef. est.) | 142 (108.255 benef. est.) | 215 APR en región |

- **Perfil de los 420 depósitos vigentes en Coquimbo:** **171 (40,7 %)** tienen método constructivo **aguas arriba** (concentrando la mayor exposición a ≤1 km en Andacollo: 85,02 %, Illapel: 38,60 % y Combarbalá: 24,67 %); **371 (88,3 %)** no registran resolución de Plan de Cierre (`RES_PDC_APRUEBA`); **45 (10,7 %)** se ubican a ≤500 m de la Red Hidrográfica oficial MOP/DGA (destacando Illapel con 20 y Combarbalá con 9); y **332 (79,0 %)** enlazan con muestras del Registro Geoquímico Sernageomin (≤500 m del borde del depósito).
- **Áreas y zonas protegidas (capa MOP `SNASPE`):** **15 de 36** polígonos en la región están a ≤10 km de algún depósito, incluyendo áreas SNASPE estrictas como la **Reserva Nacional Las Chinchillas** (243 m) y el **Monumento Natural Pichasca** (1,14 km), además de Sitios Prioritarios de Biodiversidad (`SPB`, p. ej. *Humedales de la bahía de Tongoy* a 118 m) y zonas `ZOIT`/`ZPBC` contenidas en la capa oficial del MOP.
- **Advertencia sobre geoquímica:** los valores de As, Pb, Cd, Hg, Cu (mg/kg) y S (%) mostrados en las fichas provienen de muestras tomadas *en el propio depósito de relaves* (cubeta, muro o sedimentos inmediatos) y no representan concentraciones medidas en suelos residenciales ni en agua potable.

---

## 4. Verificación y hallazgos de auditoría

### 4.1 Cuadratura con cifras oficiales del INE
- **`Comunal_CPV24` vs. Tabla Excel oficial `D1`:** coincidencia exacta (**diferencia = 0** en las 15 comunas; total regional = **832.864 hab.**).
- **Discrepancia reportada (`Manzanas_Entidades_CPV24` vs. Total oficial INE):** la suma de `n_per` en los 15.320 polígonos de manzanas y entidades es **817.236 hab.**, es decir, **15.628 personas menos (−1,88 %)**.
  - **Causa verificada:** en la capa de manzanas y entidades del INE no existen registros publicados con 1, 2 o 3 habitantes (el umbral de secreto estadístico suprime 2.922 polígonos poniéndolos en `n_per = 0` con `n_per_ = NULL`, mientras que 604 polígonos son genuinamente deshabitados). A ello se suma la población censada en viviendas colectivas, situación de calle o registros no asignables a manzana. Las mayores brechas ocurren en Coquimbo (−6.193; 2,35 %), Ovalle (−5.083; 4,28 %) y La Serena (−1.898; 0,76 %).

### 4.2 Verificación geográfica de depósitos de relaves
- **0 puntos fuera de Chile continental** sobre los 839 registros nacionales (`lon ∈ [-72,66631, -68,43531]`, `lat ∈ [-46,86235, -20,60912]`).
- **0 geometrías nulas** y **0 discrepancias > 0,01°** entre la geometría del servicio y los campos `LATITUD`/`LONGITUD`.

### 4.3 Revisión manual de 3 distancias (UTM `EPSG:32719` vs. Geodésica WGS84 y Haversine)

| Caso | Unidad censal (`MANZENT` / Comuna / Coord. WGS84) | Depósito más cercano (`ID` / Nombre / Región) | Distancia `EPSG:32719` | Geodésica WGS84 (`pyproj.Geod`) | Haversine (esfera) | Diferencia UTM vs. Geodésica |
|---|---|---|---:|---:|---:|---:|
| **1. Urbano cercano (<1 km)** | `4103011001005` · Andacollo (320 hab.) `(-30.226845, -71.079739)` | `0320-4N` · Planta Arizona / Arizona 1 (Coquimbo, Abandonado) borde `(-30.225470, -71.078996)` | **168,35 m** | **168,33 m** | 168,69 m | 0,02 m (0,009 %) |
| **2. Intermedio (2–7 km)** | `4101051011039` · La Serena (2.665 hab.) `(-29.950853, -71.253326)` | `0376-4N` · Planta San Ramón / San Ramón (Coquimbo, Abandonado) borde `(-29.985580, -71.238665)` | **4.102,12 m** | **4.101,38 m** | 4.111,62 m | 0,74 m (0,018 %) |
| **3. Transfronterizo (región vecina)** | `4203042031091` · Los Vilos (50 hab., rural) `(-32.142566, -71.155827)` | `0752-5C` · Planta Tránsito (Las Palmas) / Tranque 1-2-3-4 (Petorca, **Valparaíso**, Abandonado) borde `(-32.172174, -71.147609)` | **3.373,83 m** | **3.373,47 m** | 3.381,91 m | 0,36 m (0,011 %) |

Todas las distancias verificadas coinciden con la distancia geodésica real sobre el elipsoide WGS84 con error relativo inferior a **0,02 %**.

---

## 5. Limitaciones

1. **Cercanía ≠ riesgo:** la distancia euclidiana ignora topografía, cuencas hidrográficas, vientos dominantes, ingeniería del muro, estado de cierre, monitoreos geotécnicos y composición geoquímica.
2. **Secreto estadístico censal (1,88 % en Coquimbo):** las personas en manzanas/entidades suprimidas (<4 hab.) o sin polígono censal asignado no pueden ubicarse dentro o fuera de los radios; el porcentaje reportado constituye una cota conservadora.
3. **Granularidad rural:** las entidades rurales extensas agregan viviendas dispersas en un único polígono (hasta 90 km de diagonal), introduciendo incertidumbre local en zonas rurales fronterizas a 1, 5 o 10 km.
4. **Cobertura temporal y catastral:** refleja el estado del Catastro Sernageomin al 22-10-2026 y la población residente censada en 2024; excluye los depósitos marcados como `ELIMINADO` y no captura población flotante o laboral diurna.
5. **Simplificación visual:** en `index.html`, los contornos comunales se simplifican a 120 m *exclusivamente para aligerar la visualización web en celulares*; todos los cálculos de población y distancias se ejecutan sobre las geometrías oficiales sin simplificar.

---

## 6. Cómo reproducir y extender a otras regiones de Chile

### Requisitos
```bash
pip install geopandas folium openpyxl pandas
```

### Ejecutar el piloto (Región de Coquimbo, código `4`)
```bash
python scripts/01_descargar_datos.py --region 4
python scripts/02_procesar_y_generar_mapa.py --region 4
```

### Ejecutar en cualquier otra región de Chile
Basta cambiar `--region` por el código oficial del INE definido en `config_regiones.py` (por ejemplo, `3` = Atacama, `5` = Valparaíso, `13` = Metropolitana, `6` = O'Higgins):

```bash
python scripts/01_descargar_datos.py --region 3
python scripts/02_procesar_y_generar_mapa.py --region 3
```

El script descargará las capas censales de esa región (reutilizando el catastro nacional de relaves ya descargado), aplicará el CRS métrico correspondiente (`EPSG:32719` o `EPSG:32718`), incluirá depósitos de regiones vecinas dentro de 10 km y guardará el CSV, la auditoría JSON y el mapa HTML en `output/`.

---

## 7. Publicación y ejecución en la nube vía API (GitHub Actions + GitHub Pages)

El proyecto incluye el workflow `.github/workflows/actualizar_mapa.yml`, que descarga las fuentes oficiales, recalcula los indicadores, valida los resultados y publica automáticamente el mapa y los datos en **GitHub Pages** (costo $0 en repositorios públicos).

### Paso 1: Subir la carpeta `mapa_relaves_chile` a un repositorio de GitHub
```bash
cd mapa_relaves_chile
git init -b main
git add .
git commit -m "Piloto Coquimbo: mapa de cercanía relaves y población"
git remote add origin https://github.com/<TU_USUARIO>/<TU_REPO>.git
git push -u origin main
```

### Paso 2: Activar GitHub Pages (una sola vez)
En tu repositorio de GitHub ve a **Settings → Pages → Build and deployment → Source** y selecciona **GitHub Actions**.

Tras el primer despliegue, quedarán publicados automáticamente:
- **Mapa web interactivo:** `https://<TU_USUARIO>.github.io/<TU_REPO>/`
- **CSV descargable:** `https://<TU_USUARIO>.github.io/<TU_REPO>/output/coquimbo_relaves_poblacion_comunal.csv`
- **JSON de auditoría:** `https://<TU_USUARIO>.github.io/<TU_REPO>/output/coquimbo_verificacion_y_sensibilidad.json`

### Paso 3: Disparar la ejecución en la nube mediante la API REST de GitHub
Además de ejecutarse automáticamente cada mes (`cron: 0 6 1 * *`) y manualmente desde la pestaña **Actions**, puedes gatillar el workflow desde cualquier sistema externo (n8n, scripts, etc.) usando un *Fine-grained Personal Access Token* con permiso `Actions: Read and write`:

```bash
curl -X POST \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer <TU_GITHUB_TOKEN>" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/<TU_USUARIO>/<TU_REPO>/actions/workflows/actualizar_mapa.yml/dispatches \
  -d '{"ref":"main","inputs":{"regiones":"4","forzar_descarga":true}}'
```

*(Para procesar varias regiones en una sola corrida, cambia `"regiones":"4"` por ejemplo a `"regiones":"3,4,5"`).*

