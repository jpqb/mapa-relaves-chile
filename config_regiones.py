"""Configuración de regiones de Chile y fuentes oficiales para el proyecto.

Permite ejecutar el piloto en la Región de Coquimbo (COD_REGION = 4) y
reutilizar el mismo flujo (piloto + Fase 1 ambiental) en cualquier otra región.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_RAW_DIR = BASE_DIR / "data" / "raw"
OUTPUT_DIR = BASE_DIR / "output"

# Radios de proximidad en kilómetros (convertidos a metros en CRS métrico)
RADIOS_KM = [1, 5, 10]

# Umbral de proximidad directa de un depósito a cauce superficial (Red Hidrográfica MOP/DGA)
UMBRAL_CAUCE_M = 500

# Estados Sernageomin 2026:
# - ELIMINADO se excluye del análisis y visualización (depósito retirado).
# - EN CONSTRUCCION y EN REVISION se agrupan en una 4.ª capa ocultable.
ESTADOS_EXCLUIDOS = {"ELIMINADO"}

MAPA_ESTADO_GRUPO = {
    "ACTIVO": "Activo",
    "INACTIVO": "Inactivo",
    "ABANDONADO": "Abandonado",
    "EN CONSTRUCCION": "En construcción / En revisión",
    "EN REVISION": "En construcción / En revisión",
}

ORDEN_GRUPOS_ESTADO = [
    "Activo",
    "Inactivo",
    "Abandonado",
    "En construcción / En revisión",
]

# Paleta categórica Okabe-Ito apta para daltonismo (marcadores de relaves)
COLORES_ESTADO = {
    "Activo": {"fill": "#D55E00", "stroke": "#FFFFFF", "radius": 6.0},
    "Inactivo": {"fill": "#009E73", "stroke": "#FFFFFF", "radius": 5.0},
    "Abandonado": {"fill": "#E69F00", "stroke": "#1F2937", "radius": 4.8},
    "En construcción / En revisión": {"fill": "#CC79A7", "stroke": "#1F2937", "radius": 5.5},
}

# Fuentes oficiales (URLs y metadatos)
FUENTES_OFICIALES = {
    "relaves_puntos": {
        "nombre": "Sernageomin — Catastro Nacional de Depósitos de Relaves 2026 (Puntos)",
        "url": "https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/30",
        "portal": "https://www.sernageomin.cl",
        "archivo": "sernageomin_relaves_2026_puntos.geojson",
    },
    "relaves_poligonos": {
        "nombre": "Sernageomin — Catastro Nacional de Depósitos de Relaves 2026 (Polígonos)",
        "url": "https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/31",
        "portal": "https://www.sernageomin.cl",
        "archivo": "sernageomin_relaves_2026_poligonos.geojson",
    },
    "relaves_geoquimica": {
        "nombre": "Sernageomin — Registro Geoquímico de Depósitos de Relaves 2026",
        "url": "https://services1.arcgis.com/OyjvVdFTl5hfSdX3/ArcGIS/rest/services/Catastro_Relaves_Dashboard/FeatureServer/2",
        "portal": "https://www.sernageomin.cl",
        "archivo": "sernageomin_geoquimica_relaves_2026.geojson",
    },
    "manzanas_entidades": {
        "nombre": "INE Chile — Censo 2024: Manzanas y Entidades Rurales (Manzanas_Entidades_CPV24)",
        "url": "https://services5.arcgis.com/hUyD8u3TeZLKPe4T/arcgis/rest/services/Censo2024_v2/FeatureServer/5",
        "portal": "https://visualizador.ine.gob.cl/",
        "archivo_tpl": "ine_censo2024_manzanas_entidades_r{cod:02d}.geojson",
    },
    "comunas": {
        "nombre": "INE Chile — Censo 2024: Límites y Población Comunal (Comunal_CPV24)",
        "url": "https://services5.arcgis.com/hUyD8u3TeZLKPe4T/arcgis/rest/services/Censo2024_v2/FeatureServer/11",
        "portal": "https://visualizador.ine.gob.cl/",
        "archivo_tpl": "ine_censo2024_comunas_r{cod:02d}.geojson",
    },
    "excel_d1": {
        "nombre": "INE Chile — Censo 2024: Tabla D1 Población censada por sexo y edad",
        "url": "https://censo2024.ine.gob.cl/wp-content/uploads/2025/03/D1_Poblacion-censada-por-sexo-y-edad-en-grupos-quinquenales.xlsx",
        "portal": "https://censo2024.ine.gob.cl/estadisticas/",
        "archivo": "ine_censo2024_D1_poblacion_oficial.xlsx",
    },
    "red_hidrografica": {
        "nombre": "MOP / DGA — Red Hidrográfica Oficial (Escala 1:250.000)",
        "url": "https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/RED_HIDROGRAFICA/MapServer/16",
        "portal": "https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/RED_HIDROGRAFICA/MapServer",
        "archivo_tpl": "mop_red_hidrografica_r{cod:02d}.geojson",
    },
    "apr_doh": {
        "nombre": "MOP / DOH — Sistemas de Agua Potable Rural (APR / SSR)",
        "url": "https://rest-sit.mop.gob.cl/arcgis/rest/services/DOH/APR/MapServer/0",
        "portal": "https://rest-sit.mop.gob.cl/arcgis/rest/services/DOH/APR/MapServer",
        "archivo_tpl": "mop_doh_apr_r{cod:02d}.geojson",
    },
    "snaspe": {
        "nombre": "MOP / CONAF — Áreas de Zonas Protegidas (SNASPE)",
        "url": "https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/SNASPE/MapServer/0",
        "portal": "https://rest-sit.mop.gob.cl/arcgis/rest/services/MAPA_BASE/SNASPE/MapServer",
        "archivo_tpl": "mop_snaspe_r{cod:02d}.geojson",
    },
}

# Catálogo de las 16 regiones de Chile con CRS métrico óptimo (UTM Huso 19S o 18S)
REGIONES_CHILE = {
    15: {"nombre": "Región de Arica y Parinacota", "slug": "arica_y_parinacota", "crs_metrico": "EPSG:32719", "zoom": 8},
    1:  {"nombre": "Región de Tarapacá", "slug": "tarapaca", "crs_metrico": "EPSG:32719", "zoom": 8},
    2:  {"nombre": "Región de Antofagasta", "slug": "antofagasta", "crs_metrico": "EPSG:32719", "zoom": 7},
    3:  {"nombre": "Región de Atacama", "slug": "atacama", "crs_metrico": "EPSG:32719", "zoom": 7},
    4:  {"nombre": "Región de Coquimbo", "slug": "coquimbo", "crs_metrico": "EPSG:32719", "zoom": 8},
    5:  {"nombre": "Región de Valparaíso", "slug": "valparaiso", "crs_metrico": "EPSG:32719", "zoom": 8},
    13: {"nombre": "Región Metropolitana de Santiago", "slug": "metropolitana", "crs_metrico": "EPSG:32719", "zoom": 9},
    6:  {"nombre": "Región del Libertador General Bernardo O'Higgins", "slug": "ohiggins", "crs_metrico": "EPSG:32719", "zoom": 8},
    7:  {"nombre": "Región del Maule", "slug": "maule", "crs_metrico": "EPSG:32718", "zoom": 8},
    16: {"nombre": "Región de Ñuble", "slug": "nuble", "crs_metrico": "EPSG:32718", "zoom": 9},
    8:  {"nombre": "Región del Biobío", "slug": "biobio", "crs_metrico": "EPSG:32718", "zoom": 8},
    9:  {"nombre": "Región de La Araucanía", "slug": "araucania", "crs_metrico": "EPSG:32718", "zoom": 8},
    14: {"nombre": "Región de Los Ríos", "slug": "los_rios", "crs_metrico": "EPSG:32718", "zoom": 8},
    10: {"nombre": "Región de Los Lagos", "slug": "los_lagos", "crs_metrico": "EPSG:32718", "zoom": 7},
    11: {"nombre": "Región de Aysén del General Carlos Ibáñez del Campo", "slug": "aysen", "crs_metrico": "EPSG:32718", "zoom": 7},
    12: {"nombre": "Región de Magallanes y de la Antártica Chilena", "slug": "magallanes", "crs_metrico": "EPSG:32718", "zoom": 6},
}
