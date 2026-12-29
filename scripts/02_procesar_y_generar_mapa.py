"""Análisis espacial de cercanía entre relaves (Sernageomin 2026) y población (INE Censo 2024).

Calcula población y porcentaje por comuna a menos de 1, 5 y 10 km de depósitos de relaves
sin doble conteo (buffers disueltos en CRS métrico), incluye relaves de regiones vecinas,
realiza análisis de sensibilidad y verificaciones automáticas, y genera:
  - Tabla CSV comunal (output/<region>_relaves_poblacion_comunal.csv)
  - Reporte de verificación y sensibilidad (output/<region>_verificacion_y_sensibilidad.json)
  - Mapa web interactivo publicable (index.html para el piloto o output/<region>_index.html)

Uso:
    python scripts/02_procesar_y_generar_mapa.py --region 4
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path

import folium
import geopandas as gpd
import openpyxl
import pandas as pd
from pyproj import Geod
from shapely.ops import nearest_points

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config_regiones import (
    BASE_DIR,
    COLORES_ESTADO,
    DATA_RAW_DIR,
    ESTADOS_EXCLUIDOS,
    FUENTES_OFICIALES,
    MAPA_ESTADO_GRUPO,
    ORDEN_GRUPOS_ESTADO,
    OUTPUT_DIR,
    RADIOS_KM,
    REGIONES_CHILE,
)

# Paleta secuencial ColorBrewer PuBu (6 clases + 0% diferenciado), apta para daltonismo
CLASES_COROPLETA = [
    (0.0, 0.0, "#F8FAFC", "0 %"),
    (0.0001, 5.0, "#E0ECF4", ">0 % – 5 %"),
    (5.0, 15.0, "#BFD3E6", "5 % – 15 %"),
    (15.0, 35.0, "#8C96C6", "15 % – 35 %"),
    (35.0, 60.0, "#4D69A8", "35 % – 60 %"),
    (60.0, 100.1, "#1D356B", ">60 %"),
]


def color_por_porcentaje(pct: float) -> str:
    if pct <= 0:
        return CLASES_COROPLETA[0][2]
    for lo, hi, color, _ in CLASES_COROPLETA[1:]:
        if pct <= hi:
            return color
    return CLASES_COROPLETA[-1][2]


def fmt_int(n: float | int) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_pct(x: float) -> str:
    return f"{x:.2f} %".replace(".", ",")


def union_geoms(geoseries: gpd.GeoSeries):
    if hasattr(geoseries, "union_all"):
        return geoseries.union_all()
    return geoseries.unary_union


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371008.8  # radio medio WGS84 (m)
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def cargar_totales_d1_excel(excel_path: Path, cod_region: int) -> dict[int, dict]:
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb["2"]  # Hoja 2: Población censada por sexo según comuna
    totales = {}
    for row in ws.iter_rows(values_only=True):
        if row and row[0] == cod_region:
            cut = int(row[4])
            totales[cut] = {
                "comuna_d1": str(row[5]).strip(),
                "poblacion_d1": int(row[6]),
                "hombres_d1": int(row[7]),
                "mujeres_d1": int(row[8]),
            }
    wb.close()
    return totales


def leer_metadata_geojson(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {
        "source_url": data.get("source_url"),
        "native_crs": data.get("native_crs"),
        "downloaded_crs": data.get("downloaded_crs"),
        "source_last_edit": data.get("source_last_edit"),
        "download_date_utc": data.get("download_date_utc"),
        "feature_count": len(data.get("features", [])),
    }


def verificar_puntos_en_chile(rel_pts_wgs84: gpd.GeoDataFrame) -> dict:
    lons = rel_pts_wgs84.geometry.x
    lats = rel_pts_wgs84.geometry.y
    en_chile_cont = (lons >= -76.0) & (lons <= -66.0) & (lats >= -56.6) & (lats <= -17.4)
    fuera = rel_pts_wgs84[~en_chile_cont]
    return {
        "total_nacional": int(len(rel_pts_wgs84)),
        "geometrias_nulas": int(rel_pts_wgs84.geometry.isna().sum()),
        "fuera_de_chile_continental": int(len(fuera)),
        "lon_min": round(float(lons.min()), 5),
        "lon_max": round(float(lons.max()), 5),
        "lat_min": round(float(lats.min()), 5),
        "lat_max": round(float(lats.max()), 5),
        "ids_fuera": fuera["ID"].tolist() if len(fuera) else [],
    }


def verificar_tres_distancias_manuales(
    manz_m: gpd.GeoDataFrame,
    rel_pol_m: gpd.GeoDataFrame,
    rel_pts_m: gpd.GeoDataFrame,
    cod_region: int,
    crs_metrico: str,
) -> list[dict]:
    """Selecciona 3 casos reales y verifica la distancia EPSG:32719 contra geodésica WGS84 y Haversine."""
    geod = Geod(ellps="WGS84")
    manz_hab = manz_m[manz_m["n_per"] >= 20].copy()
    manz_hab["rep_pt"] = manz_hab.geometry.representative_point()

    # Para cada manzana poblada, buscar el depósito más cercano (borde polígono)
    rep_gdf = gpd.GeoDataFrame(
        manz_hab[["OBJECTID", "MANZENT", "CUT", "COMUNA", "AREA_C", "CATEGORIA", "n_per"]],
        geometry=manz_hab["rep_pt"],
        crs=crs_metrico,
    )
    nearest = gpd.sjoin_nearest(
        rep_gdf,
        rel_pol_m[["ID", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "CUT_REG", "REGION", "COMUNA", "ESTADO_INSTALACION_2026", "geometry"]].rename(
            columns={"COMUNA": "COMUNA_RELAVE"}
        ),
        how="left",
        distance_col="dist_m_utm",
    ).drop_duplicates(subset=["MANZENT"])

    reg_str = f"{cod_region:02d}"
    seleccion = []

    # Caso 1: Urbano muy cercano (< 1 km), preferentemente Andacollo en Coquimbo
    c1_pool = nearest[(nearest["AREA_C"] == "URBANO") & (nearest["dist_m_utm"] >= 150) & (nearest["dist_m_utm"] <= 850)]
    if (c1_pool["COMUNA"].str.upper() == "ANDACOLLO").any():
        c1_pool = c1_pool[c1_pool["COMUNA"].str.upper() == "ANDACOLLO"]
    if len(c1_pool):
        seleccion.append(("Caso 1: Urbano cercano (<1 km)", c1_pool.sort_values("n_per", ascending=False).iloc[0]))

    # Caso 2: Distancia intermedia (entre 2 y 7 km), otra comuna distinta al caso 1
    used_com = {s[1]["COMUNA"] for s in seleccion}
    c2_pool = nearest[(nearest["dist_m_utm"] >= 2000) & (nearest["dist_m_utm"] <= 7000) & (~nearest["COMUNA"].isin(used_com))]
    if len(c2_pool):
        seleccion.append(("Caso 2: Intermedio (2–7 km)", c2_pool.sort_values("n_per", ascending=False).iloc[0]))

    # Caso 3: Transfronterizo (depósito más cercano en otra región y <= 15 km)
    c3_pool = nearest[(nearest["CUT_REG"] != reg_str) & (nearest["dist_m_utm"] <= 15000)]
    if len(c3_pool):
        seleccion.append(("Caso 3: Transfronterizo (relave en región vecina)", c3_pool.sort_values("dist_m_utm").iloc[0]))
    else:
        # Si la región no tiene transfronterizos, elegir un caso rural entre 5 y 10 km
        c3_alt = nearest[(nearest["AREA_C"] == "RURAL") & (nearest["dist_m_utm"] >= 5000) & (nearest["dist_m_utm"] <= 10000)]
        if len(c3_alt):
            seleccion.append(("Caso 3: Rural (5–10 km)", c3_alt.sort_values("n_per", ascending=False).iloc[0]))

    # Indexar geometrías por ID
    pol_by_id = rel_pol_m.set_index("ID").geometry
    pt_by_id = rel_pts_m.set_index("ID").geometry

    resultados = []
    for etiqueta, row in seleccion:
        rid = row["ID"]
        pt_manz_m = row.geometry
        poly_rel_m = pol_by_id.loc[rid]
        pt_rel_m = pt_by_id.loc[rid]

        # Punto exacto más cercano sobre el borde del polígono del relave
        _, pt_borde_m = nearest_points(pt_manz_m, poly_rel_m)

        # Transformar ambos puntos a WGS84 para cálculo geodésico y Haversine independiente
        pair_wgs = gpd.GeoSeries([pt_manz_m, pt_borde_m, pt_rel_m], crs=crs_metrico).to_crs("EPSG:4326")
        p_manz_wgs, p_borde_wgs, p_centro_wgs = pair_wgs.iloc[0], pair_wgs.iloc[1], pair_wgs.iloc[2]

        dist_utm_borde = float(pt_manz_m.distance(poly_rel_m))
        dist_utm_punto = float(pt_manz_m.distance(pt_rel_m))
        _, _, dist_geod_borde = geod.inv(p_manz_wgs.x, p_manz_wgs.y, p_borde_wgs.x, p_borde_wgs.y)
        dist_hav_borde = haversine_m(p_manz_wgs.x, p_manz_wgs.y, p_borde_wgs.x, p_borde_wgs.y)
        diff_utm_geod_m = abs(dist_utm_borde - dist_geod_borde)
        diff_utm_geod_pct = (diff_utm_geod_m / dist_geod_borde * 100.0) if dist_geod_borde > 0 else 0.0

        resultados.append({
            "caso": etiqueta,
            "manzent": int(row["MANZENT"]),
            "comuna_poblacion": str(row["COMUNA"]),
            "area_c": str(row["AREA_C"]),
            "n_per_manz": int(row["n_per"]),
            "manz_lat": round(float(p_manz_wgs.y), 6),
            "manz_lon": round(float(p_manz_wgs.x), 6),
            "relave_id": str(rid),
            "relave_nombre": f"{row['NOMBRE_FAENA']} / {row['NOMBRE_INSTALACION']}",
            "relave_region": str(row["REGION"]),
            "relave_comuna": str(row["COMUNA_RELAVE"]),
            "relave_estado": str(row["ESTADO_INSTALACION_2026"]),
            "relave_borde_lat": round(float(p_borde_wgs.y), 6),
            "relave_borde_lon": round(float(p_borde_wgs.x), 6),
            "relave_punto_lat": round(float(p_centro_wgs.y), 6),
            "relave_punto_lon": round(float(p_centro_wgs.x), 6),
            "dist_utm_borde_m": round(dist_utm_borde, 2),
            "dist_geodesica_wgs84_borde_m": round(float(dist_geod_borde), 2),
            "dist_haversine_borde_m": round(dist_hav_borde, 2),
            "diff_utm_vs_geod_m": round(diff_utm_geod_m, 2),
            "diff_utm_vs_geod_pct": round(diff_utm_geod_pct, 4),
            "dist_utm_punto_m": round(dist_utm_punto, 2),
        })
    return resultados


def construir_popup_comuna(row: pd.Series) -> str:
    comuna = html.escape(str(row["comuna"]).title())
    prov = html.escape(str(row["provincia"]).title())
    pob_ine = fmt_int(row["poblacion_total_ine"])
    pob_geo = fmt_int(row["poblacion_manz_ent"])
    brecha = fmt_int(row["poblacion_no_asignada_manz_ent"])
    brecha_pct = fmt_pct(row["pct_no_asignada_manz_ent"])

    filas_radios = ""
    for r in RADIOS_KM:
        pob_r = fmt_int(row[f"pob_cercana_{r}km"])
        pct_r = fmt_pct(row[f"pct_cercana_{r}km"])
        filas_radios += (
            f"<tr>"
            f"<td style='padding:4px 6px;border-bottom:1px solid #e2e8f0;font-weight:600;'>&le; {r} km</td>"
            f"<td style='padding:4px 6px;border-bottom:1px solid #e2e8f0;text-align:right;'>{pob_r}</td>"
            f"<td style='padding:4px 6px;border-bottom:1px solid #e2e8f0;text-align:right;font-weight:700;color:#1D356B;'>{pct_r}</td>"
            f"</tr>"
        )

    n_tot = int(row["n_relaves_en_comuna"])
    n_act = int(row["n_relaves_activo"])
    n_ina = int(row["n_relaves_inactivo"])
    n_aba = int(row["n_relaves_abandonado"])
    n_otr = int(row["n_relaves_en_const_o_rev"])
    n_inf10 = int(row["n_relaves_influencia_10km"])
    nota_vecinos = ""
    if n_inf10 > n_tot:
        nota_vecinos = (
            f"<div style='font-size:11px;color:#475569;margin-top:3px;'>"
            f"Incluye influencia a &le;10 km de <b>{n_inf10 - n_tot}</b> depósito(s) en comunas/regiones vecinas "
            f"(total influyentes: {n_inf10}).</div>"
        )

    return (
        f"<div style='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;width:260px;max-width:78vw;color:#0f172a;line-height:1.35;'>"
        f"<div style='border-bottom:2px solid #1D356B;padding-bottom:5px;margin-bottom:7px;'>"
        f"<div style='font-size:15px;font-weight:700;color:#0f172a;'>{comuna}</div>"
        f"<div style='font-size:11.5px;color:#475569;'>Provincia de {prov} &middot; CUT {int(row['cut'])}</div>"
        f"</div>"
        f"<div style='background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:6px 8px;margin-bottom:8px;font-size:12px;'>"
        f"<div>Población total INE (2024): <b>{pob_ine}</b> hab.</div>"
        f"<div style='font-size:11px;color:#64748b;margin-top:2px;'>Georreferenciada en manz./ent.: {pob_geo} hab. "
        f"(no asignada por secreto estadístico: {brecha}; {brecha_pct})</div>"
        f"</div>"
        f"<div style='font-size:12px;font-weight:700;margin-bottom:4px;'>Población cercana a depósitos de relaves</div>"
        f"<table style='width:100%;border-collapse:collapse;font-size:12px;margin-bottom:8px;'>"
        f"<thead><tr style='background:#f1f5f9;color:#334155;'>"
        f"<th style='padding:4px 6px;text-align:left;'>Radio</th>"
        f"<th style='padding:4px 6px;text-align:right;'>Personas</th>"
        f"<th style='padding:4px 6px;text-align:right;'>% INE</th>"
        f"</tr></thead><tbody>{filas_radios}</tbody></table>"
        f"<div style='font-size:12px;font-weight:700;margin-bottom:3px;'>Depósitos de relaves en la comuna: {n_tot}</div>"
        f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:3px 8px;font-size:11.5px;color:#334155;'>"
        f"<div><span style='color:#D55E00;font-weight:700;'>&#9679;</span> Activos: <b>{n_act}</b></div>"
        f"<div><span style='color:#009E73;font-weight:700;'>&#9679;</span> Inactivos: <b>{n_ina}</b></div>"
        f"<div><span style='color:#E69F00;font-weight:700;'>&#9679;</span> Abandonados: <b>{n_aba}</b></div>"
        f"<div><span style='color:#CC79A7;font-weight:700;'>&#9679;</span> Const./Rev.: <b>{n_otr}</b></div>"
        f"</div>"
        f"{nota_vecinos}"
        f"<div style='margin-top:7px;padding-top:5px;border-top:1px dashed #cbd5e1;font-size:10.5px;color:#64748b;'>"
        f"<b>Cercanía no equivale a riesgo.</b> Distancia medida desde el borde oficial del depósito (EPSG:32719)."
        f"</div></div>"
    )


def construir_popup_relave(row: pd.Series, es_vecino: bool) -> str:
    inst = html.escape(str(row.get("NOMBRE_INSTALACION") or "Sin nombre"))
    faena = html.escape(str(row.get("NOMBRE_FAENA") or "—"))
    emp = html.escape(str(row.get("NOMBRE_EMPRESA_O_PRODUCTOR_MINE") or "—"))
    com = html.escape(str(row.get("COMUNA") or "—"))
    reg = html.escape(str(row.get("REGION") or "—"))
    est = html.escape(str(row.get("ESTADO_INSTALACION_2026") or "—"))
    grupo = str(row.get("estado_grupo"))
    color = COLORES_ESTADO[grupo]["fill"]
    tipo = html.escape(str(row.get("TIPO_DEPOSITO") or "Sin dato"))
    rec = html.escape(str(row.get("RECURSO") or "Sin dato"))
    met = html.escape(str(row.get("METODO_CONSTRUCTIVO_MURO") or "Sin dato"))
    ton = row.get("TONELAJE_AUTORIZADO")
    ton_str = f"{fmt_int(ton)} t" if pd.notna(ton) and ton > 0 else "Sin dato"
    badge_vec = (
        "<div style='display:inline-block;background:#fef3c7;color:#92400e;border:1px solid #f59e0b;"
        "border-radius:4px;padding:1px 6px;font-size:10.5px;font-weight:600;margin-bottom:5px;'>"
        "Depósito de región vecina (incide a &le;10 km)</div>"
        if es_vecino
        else ""
    )
    return (
        f"<div style='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;width:245px;max-width:75vw;color:#0f172a;font-size:12px;line-height:1.35;'>"
        f"{badge_vec}"
        f"<div style='font-size:13.5px;font-weight:700;margin-bottom:2px;'>{inst}</div>"
        f"<div style='font-size:11.5px;color:#475569;margin-bottom:6px;'>Faena: {faena} &middot; ID {html.escape(str(row.get('ID')))}</div>"
        f"<div style='margin-bottom:6px;'><span style='display:inline-block;background:{color};color:#fff;"
        f"padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;text-shadow:0 1px 1px rgba(0,0,0,.35);'>{est}</span></div>"
        f"<div><b>Empresa / Productor:</b> {emp}</div>"
        f"<div><b>Ubicación:</b> {com}, {reg}</div>"
        f"<div><b>Tipo:</b> {tipo} &middot; <b>Recurso:</b> {rec}</div>"
        f"<div><b>Método muro:</b> {met}</div>"
        f"<div><b>Tonelaje autorizado:</b> {ton_str}</div>"
        f"<div style='font-size:10.5px;color:#64748b;margin-top:5px;'>WGS84: {row['LATITUD']:.5f}, {row['LONGITUD']:.5f}</div>"
        f"</div>"
    )


def redondear_coords(obj, ndigits: int = 5):
    if isinstance(obj, float):
        return round(obj, ndigits)
    if isinstance(obj, list):
        return [redondear_coords(x, ndigits) for x in obj]
    if isinstance(obj, dict):
        return {k: (redondear_coords(v, ndigits) if k == "coordinates" else redondear_coords(v, ndigits) if k in ("features", "geometry") else v) for k, v in obj.items()}
    return obj


def generar_mapa_folium(
    comunas_wgs: gpd.GeoDataFrame,
    relaves_mapa_wgs: gpd.GeoDataFrame,
    buffers_wgs: dict[int, dict],
    resumen_regional: dict,
    reg_info: dict,
    out_html: Path,
) -> None:
    bounds = comunas_wgs.total_bounds  # minx, miny, maxx, maxy
    center_lat = (bounds[1] + bounds[3]) / 2
    center_lon = (bounds[0] + bounds[2]) / 2

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=reg_info["zoom"],
        tiles=None,
        control_scale=True,
        prefer_canvas=True,
    )
    # Mapas base gratuitos sin API key (Esri Light Gray Canvas limpio por defecto + OpenStreetMap opcional)
    base_gray = folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ",
        name="Mapa base claro (Esri)",
        control=False,
        max_zoom=16,
    )
    base_gray.add_to(m)
    base_labels = folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
        attr="Labels &copy; Esri",
        name="Etiquetas Esri",
        overlay=True,
        control=False,
        max_zoom=16,
    )
    base_labels.add_to(m)
    base_osm = folium.TileLayer(
        tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr="&copy; OpenStreetMap contributors",
        name="OpenStreetMap",
        control=False,
        show=False,
        max_zoom=19,
    )

    # Preparar GeoJSON liviano de comunas (simplificado 120 m en CRS métrico solo para visualización web)
    com_disp = comunas_wgs.to_crs(reg_info["crs_metrico"]).copy()
    com_disp["geometry"] = com_disp.geometry.simplify(120, preserve_topology=True)
    com_disp = com_disp.to_crs("EPSG:4326")
    com_disp["comuna_titulo"] = com_disp["comuna"].astype(str).str.title()
    com_disp["popup_html"] = com_disp.apply(construir_popup_comuna, axis=1)
    for r in RADIOS_KM:
        com_disp[f"pct_{r}km_txt"] = com_disp[f"pct_cercana_{r}km"].map(fmt_pct)
        com_disp[f"pob_{r}km_txt"] = com_disp[f"pob_cercana_{r}km"].map(lambda v: f"{fmt_int(v)} hab.")

    keep_cols = [
        "cut", "comuna_titulo", "n_relaves_en_comuna", "popup_html", "geometry",
    ] + [f"pct_cercana_{r}km" for r in RADIOS_KM] + [f"pct_{r}km_txt" for r in RADIOS_KM] + [f"pob_{r}km_txt" for r in RADIOS_KM]
    com_geojson_dict = redondear_coords(json.loads(com_disp[keep_cols].to_json()), ndigits=5)

    # Crear 3 capas coropléticas (1, 5 y 10 km); por defecto activa 5 km (muy informativa en Coquimbo)
    radio_inicial = 5
    choropleth_var_names: dict[int, str] = {}
    for r in RADIOS_KM:
        pct_col = f"pct_cercana_{r}km"
        pct_txt_col = f"pct_{r}km_txt"
        pob_txt_col = f"pob_{r}km_txt"

        def make_style(col_name):
            def style_fn(feature):
                val = feature["properties"].get(col_name, 0.0) or 0.0
                return {
                    "fillColor": color_por_porcentaje(val),
                    "color": "#334155",
                    "weight": 1.2,
                    "fillOpacity": 0.72,
                }
            return style_fn

        def highlight_fn(_feature):
            return {
                "weight": 2.8,
                "color": "#0f172a",
                "fillOpacity": 0.85,
            }

        fg = folium.FeatureGroup(name=f"Comunas ({r} km)", show=(r == radio_inicial))
        gj = folium.GeoJson(
            data=com_geojson_dict,
            style_function=make_style(pct_col),
            highlight_function=highlight_fn,
            tooltip=folium.GeoJsonTooltip(
                fields=["comuna_titulo", pct_txt_col, pob_txt_col, "n_relaves_en_comuna"],
                aliases=["Comuna:", f"% pob. a ≤{r} km:", f"Pob. a ≤{r} km:", "Relaves en comuna:"],
                localize=False,
                sticky=True,
                style="font-family:system-ui,sans-serif;font-size:12px;padding:6px 8px;border-radius:6px;",
            ),
            popup=folium.GeoJsonPopup(
                fields=["popup_html"],
                labels=False,
                max_width=300,
            ),
        )
        gj.add_to(fg)
        fg.add_to(m)
        choropleth_var_names[r] = fg.get_name()

    # Capas opcionales de buffers disueltos (1, 5, 10 km), inicialmente ocultas
    buffer_var_names: dict[int, str] = {}
    for r in RADIOS_KM:
        bfg = folium.FeatureGroup(name=f"Zona buffer {r} km", show=False)
        folium.GeoJson(
            data=redondear_coords(buffers_wgs[r], ndigits=5),
            style_function=lambda _f: {
                "fillColor": "#0F172A",
                "color": "#0F172A",
                "weight": 1.2,
                "dashArray": "4 4",
                "fillOpacity": 0.12,
            },
            interactive=False,
        ).add_to(bfg)
        bfg.add_to(m)
        buffer_var_names[r] = bfg.get_name()

    # Capas de puntos de relaves por estado (ocultables individualmente)
    estado_var_names: dict[str, str] = {}
    estado_counts: dict[str, int] = {}
    for grupo in ORDEN_GRUPOS_ESTADO:
        sub = relaves_mapa_wgs[relaves_mapa_wgs["estado_grupo"] == grupo]
        estado_counts[grupo] = int(len(sub))
        fg = folium.FeatureGroup(name=f"Relaves: {grupo}", show=True)
        sty = COLORES_ESTADO[grupo]
        for _, row in sub.iterrows():
            es_vec = bool(row["es_region_vecina"])
            folium.CircleMarker(
                location=[float(row.geometry.y), float(row.geometry.x)],
                radius=sty["radius"],
                color="#0F172A" if es_vec else sty["stroke"],
                weight=2.0 if es_vec else 1.1,
                dash_array="2 2" if es_vec else None,
                fill=True,
                fill_color=sty["fill"],
                fill_opacity=0.92,
                tooltip=f"{row['NOMBRE_INSTALACION']} ({row['ESTADO_INSTALACION_2026']} · {row['COMUNA']})",
                popup=folium.Popup(construir_popup_relave(row, es_vec), max_width=270),
            ).add_to(fg)
        fg.add_to(m)
        estado_var_names[grupo] = fg.get_name()

    # Ajustar vista a los límites de la región
    m.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]], padding=(20, 20))

    # Inyectar interfaz responsiva en español: nota fija, selector de radio, toggles por estado y leyenda
    map_var = m.get_name()
    legend_rows = "".join(
        f"<div class='leg-item'><span class='leg-swatch' style='background:{color};'></span><span>{label}</span></div>"
        for _, _, color, label in CLASES_COROPLETA
    )
    estado_toggles_html = ""
    for idx, grupo in enumerate(ORDEN_GRUPOS_ESTADO):
        sty = COLORES_ESTADO[grupo]
        cnt = estado_counts[grupo]
        estado_toggles_html += (
            f"<label class='chk-row'>"
            f"<input type='checkbox' checked data-estado-idx='{idx}' onchange='toggleEstado({idx}, this.checked)' />"
            f"<span class='dot-swatch' style='background:{sty['fill']};border-color:{sty['stroke']};'></span>"
            f"<span class='chk-label'>{html.escape(grupo)}</span>"
            f"<span class='chk-cnt'>{cnt}</span>"
            f"</label>"
        )

    kpis_js = json.dumps(
        {
            str(r): {
                "pob": fmt_int(resumen_regional[f"pob_cercana_{r}km"]),
                "pct": fmt_pct(resumen_regional[f"pct_cercana_{r}km"]),
            }
            for r in RADIOS_KM
        },
        ensure_ascii=False,
    )
    choropleth_js = json.dumps({str(r): choropleth_var_names[r] for r in RADIOS_KM})
    buffers_js = json.dumps({str(r): buffer_var_names[r] for r in RADIOS_KM})
    estados_js = json.dumps([estado_var_names[g] for g in ORDEN_GRUPOS_ESTADO])

    ui_html = f"""
    <style>
      html, body {{
        margin: 0; padding: 0; height: 100%; width: 100%;
        font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      }}
      .caution-banner {{
        position: fixed; top: 10px; left: 50%; transform: translateX(-50%);
        z-index: 1200; background: #FFFBEB; color: #78350F;
        border: 1.5px solid #D97706; border-radius: 999px;
        padding: 6px 14px; font-size: 13px; font-weight: 700;
        box-shadow: 0 3px 12px rgba(15, 23, 42, 0.16);
        display: flex; align-items: center; gap: 7px;
        white-space: nowrap; max-width: calc(100vw - 24px);
      }}
      .caution-banner small {{
        font-weight: 400; color: #92400E; font-size: 11.5px;
      }}
      .panel-toggle-btn {{
        display: none; position: fixed; bottom: 16px; left: 12px; z-index: 1250;
        background: #0F172A; color: #FFFFFF; border: none; border-radius: 999px;
        padding: 10px 16px; font-size: 13px; font-weight: 700;
        box-shadow: 0 4px 14px rgba(15,23,42,0.3); cursor: pointer;
      }}
      .control-panel {{
        position: fixed; top: 56px; left: 12px; z-index: 1150;
        width: 288px; max-height: calc(100vh - 82px); overflow-y: auto;
        background: rgba(255, 255, 255, 0.96); backdrop-filter: blur(6px);
        border: 1px solid #CBD5E1; border-radius: 12px;
        padding: 12px 14px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.14);
        color: #0F172A;
      }}
      .panel-title {{
        font-size: 15px; font-weight: 800; line-height: 1.25; margin: 0 0 3px 0;
        color: #0F172A;
      }}
      .panel-sub {{
        font-size: 11.5px; color: #475569; margin: 0 0 10px 0;
      }}
      .sec-label {{
        font-size: 11px; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.04em; color: #475569; margin: 10px 0 6px 0;
      }}
      .radius-group {{
        display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
      }}
      .radius-btn {{
        border: 1.5px solid #CBD5E1; background: #F8FAFC; color: #1E293B;
        border-radius: 8px; padding: 7px 4px; font-size: 13px; font-weight: 700;
        cursor: pointer; transition: all 0.15s ease; min-height: 36px;
      }}
      .radius-btn.active {{
        background: #1D356B; color: #FFFFFF; border-color: #1D356B;
        box-shadow: 0 2px 6px rgba(29, 53, 107, 0.32);
      }}
      .kpi-box {{
        margin-top: 8px; background: #F1F5F9; border-radius: 8px;
        padding: 8px 10px; border-left: 4px solid #1D356B;
      }}
      .kpi-main {{ font-size: 15px; font-weight: 800; color: #0F172A; }}
      .kpi-sub {{ font-size: 11px; color: #475569; margin-top: 2px; }}
      .chk-row {{
        display: flex; align-items: center; gap: 7px; font-size: 12.5px;
        padding: 4px 0; cursor: pointer; user-select: none;
      }}
      .chk-row input {{ width: 16px; height: 16px; accent-color: #1D356B; cursor: pointer; }}
      .dot-swatch {{
        width: 11px; height: 11px; border-radius: 50%; display: inline-block;
        border: 1.5px solid #1F2937; flex-shrink: 0;
      }}
      .chk-label {{ flex: 1; color: #1E293B; }}
      .chk-cnt {{
        font-size: 11px; font-weight: 700; color: #475569;
        background: #E2E8F0; border-radius: 999px; padding: 1px 7px;
      }}
      .leg-grid {{
        display: grid; grid-template-columns: 1fr 1fr; gap: 4px 8px; font-size: 11.5px;
      }}
      .leg-item {{ display: flex; align-items: center; gap: 6px; color: #334155; }}
      .leg-swatch {{
        width: 16px; height: 12px; border-radius: 3px; border: 1px solid #64748B; flex-shrink: 0;
      }}
      .panel-foot {{
        margin-top: 10px; padding-top: 8px; border-top: 1px solid #E2E8F0;
        font-size: 10.5px; color: #64748B; line-height: 1.35;
      }}
      .leaflet-control-zoom {{ top: 56px !important; }}
      @media (max-width: 720px) {{
        .caution-banner {{
          top: 8px; padding: 5px 11px; font-size: 12px;
        }}
        .caution-banner small {{ display: none; }}
        .panel-toggle-btn {{ display: block; }}
        .control-panel {{
          top: auto; bottom: 62px; left: 10px; right: 10px; width: auto;
          max-height: 62vh; display: none;
        }}
        .control-panel.open {{ display: block; }}
        .leaflet-control-zoom {{ top: 48px !important; }}
      }}
    </style>

    <div class="caution-banner" role="note" aria-label="Advertencia metodológica">
      <span>&#9888;&#65039; Cercanía no equivale a riesgo</span>
      <small>&middot; Mide distancia espacial, no riesgo geotécnico ni ambiental</small>
    </div>

    <button id="panelToggleBtn" class="panel-toggle-btn" onclick="toggleMobilePanel()">
      &#9776; Controles y leyenda
    </button>

    <aside id="controlPanel" class="control-panel" aria-label="Controles del mapa">
      <h1 class="panel-title">Relaves y población en Chile</h1>
      <p class="panel-sub">Piloto: <b>{html.escape(reg_info['nombre'])}</b> &middot; Toca una comuna o depósito para ver el detalle.</p>

      <div class="sec-label">Radio de cercanía</div>
      <div class="radius-group" role="radiogroup" aria-label="Selector de radio">
        <button id="btn-r-1" class="radius-btn" onclick="setRadio(1)">1 km</button>
        <button id="btn-r-5" class="radius-btn active" onclick="setRadio(5)">5 km</button>
        <button id="btn-r-10" class="radius-btn" onclick="setRadio(10)">10 km</button>
      </div>

      <div class="kpi-box">
        <div class="kpi-main"><span id="kpi-pob">{fmt_int(resumen_regional['pob_cercana_5km'])}</span> hab. (<span id="kpi-pct">{fmt_pct(resumen_regional['pct_cercana_5km'])}</span>)</div>
        <div class="kpi-sub">Población regional a &le; <span id="kpi-radio">5</span> km de algún depósito (sobre {fmt_int(resumen_regional['poblacion_total_ine'])} hab. INE 2024).</div>
      </div>

      <label class="chk-row" style="margin-top:6px;">
        <input type="checkbox" id="chkBuffer" onchange="toggleBuffer(this.checked)" />
        <span class="chk-label" style="font-size:12px;">Mostrar área del radio activo</span>
      </label>

      <div class="sec-label">Depósitos de relaves (ocultables)</div>
      {estado_toggles_html}
      <div style="font-size:10.5px;color:#64748b;margin-top:2px;">
        Borde punteado oscuro = depósito en región vecina dentro de 10 km.
      </div>

      <div class="sec-label">% población comunal cercana</div>
      <div class="leg-grid">
        {legend_rows}
      </div>

      <div class="panel-foot">
        <b>Fuentes oficiales:</b> Sernageomin (Catastro Nacional de Depósitos de Relaves 2026, excl. eliminados) e INE (Censo 2024, manzanas/entidades y comunas). Distancias en {html.escape(reg_info['crs_metrico'])}.
      </div>
    </aside>

    <script>
      (function() {{
        const KPI_DATA = {kpis_js};
        const CHORO_NAMES = {choropleth_js};
        const BUFFER_NAMES = {buffers_js};
        const ESTADO_NAMES = {estados_js};
        let activeRadio = {radio_inicial};
        let showBuffer = false;

        function getMap() {{ return window["{map_var}"]; }}
        function getLayer(name) {{ return window[name]; }}

        window.setRadio = function(r) {{
          const map = getMap();
          if (!map) return;
          activeRadio = r;
          [1, 5, 10].forEach(function(k) {{
            const lyr = getLayer(CHORO_NAMES[String(k)]);
            const btn = document.getElementById("btn-r-" + k);
            if (k === r) {{
              if (lyr && !map.hasLayer(lyr)) map.addLayer(lyr);
              if (btn) btn.classList.add("active");
            }} else {{
              if (lyr && map.hasLayer(lyr)) map.removeLayer(lyr);
              if (btn) btn.classList.remove("active");
            }}
            const blyr = getLayer(BUFFER_NAMES[String(k)]);
            if (blyr) {{
              if (showBuffer && k === r) {{
                if (!map.hasLayer(blyr)) map.addLayer(blyr);
              }} else {{
                if (map.hasLayer(blyr)) map.removeLayer(blyr);
              }}
            }}
          }});
          // Mantener los marcadores de relaves encima de las comunas
          ESTADO_NAMES.forEach(function(name) {{
            const elyr = getLayer(name);
            if (elyr && map.hasLayer(elyr) && elyr.bringToFront) {{
              elyr.bringToFront();
            }}
          }});
          const d = KPI_DATA[String(r)];
          document.getElementById("kpi-pob").textContent = d.pob;
          document.getElementById("kpi-pct").textContent = d.pct;
          document.getElementById("kpi-radio").textContent = String(r);
        }};

        window.toggleEstado = function(idx, checked) {{
          const map = getMap();
          const lyr = getLayer(ESTADO_NAMES[idx]);
          if (!map || !lyr) return;
          if (checked) {{
            if (!map.hasLayer(lyr)) map.addLayer(lyr);
          }} else {{
            if (map.hasLayer(lyr)) map.removeLayer(lyr);
          }}
        }};

        window.toggleBuffer = function(checked) {{
          showBuffer = checked;
          window.setRadio(activeRadio);
        }};

        window.toggleMobilePanel = function() {{
          const p = document.getElementById("controlPanel");
          const btn = document.getElementById("panelToggleBtn");
          const open = p.classList.toggle("open");
          btn.innerHTML = open ? "&#10005; Cerrar controles" : "&#9776; Controles y leyenda";
        }};
      }})();
    </script>
    """

    m.get_root().header.add_child(
        folium.Element(
            f"<title>Relaves y población en Chile — {html.escape(reg_info['nombre'])}</title>"
            "<meta name='description' content='Mapa web interactivo sobre cercanía entre depósitos de relaves (Sernageomin 2026) y población (INE Censo 2024).'>"
        )
    )
    m.get_root().html.add_child(folium.Element(ui_html))

    out_html.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out_html))
    print(f"[MAPA GUARDADO] {out_html} ({out_html.stat().st_size / 1e6:.2f} MB)")


def procesar_region(cod_region: int) -> None:
    if cod_region not in REGIONES_CHILE:
        raise ValueError(f"Código de región inválido: {cod_region}")

    reg_info = REGIONES_CHILE[cod_region]
    crs_m = reg_info["crs_metrico"]
    slug = reg_info["slug"]
    reg_str = f"{cod_region:02d}"
    print(f"=== Procesando {reg_info['nombre']} (COD_REGION={cod_region}, CRS={crs_m}) ===")

    # Rutas de archivos oficiales
    p_rel_pts = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_puntos"]["archivo"]
    p_rel_pol = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_poligonos"]["archivo"]
    p_manz = DATA_RAW_DIR / FUENTES_OFICIALES["manzanas_entidades"]["archivo_tpl"].format(cod=cod_region)
    p_com = DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod_region)
    p_d1 = DATA_RAW_DIR / FUENTES_OFICIALES["excel_d1"]["archivo"]

    for p in (p_rel_pts, p_rel_pol, p_manz, p_com, p_d1):
        if not p.exists():
            raise FileNotFoundError(
                f"Falta archivo oficial: {p}. Ejecuta primero: python scripts/01_descargar_datos.py --region {cod_region}"
            )

    # 1. Carga y verificación geográfica inicial
    rel_pts_all = gpd.read_file(p_rel_pts)
    rel_pol_all = gpd.read_file(p_rel_pol)
    manz = gpd.read_file(p_manz)
    comunas = gpd.read_file(p_com)

    verif_chile = verificar_puntos_en_chile(rel_pts_all)
    print("Verificación geográfica Chile:", verif_chile)

    # Normalizar y filtrar estados de relaves (excluir ELIMINADO)
    rel_pts_all["ESTADO_NORM"] = rel_pts_all["ESTADO_INSTALACION_2026"].astype(str).str.strip().str.upper()
    rel_pol_all["ESTADO_NORM"] = rel_pol_all["ESTADO_INSTALACION_2026"].astype(str).str.strip().str.upper()

    excl_nac = int((rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)).sum())
    excl_reg = int(((rel_pts_all["CUT_REG"] == reg_str) & (rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS))).sum())

    rel_pts = rel_pts_all[~rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pol = rel_pol_all[~rel_pol_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pts["estado_grupo"] = rel_pts["ESTADO_NORM"].map(MAPA_ESTADO_GRUPO)
    rel_pol["estado_grupo"] = rel_pol["ESTADO_NORM"].map(MAPA_ESTADO_GRUPO)

    if rel_pts["estado_grupo"].isna().any():
        desconocidos = rel_pts.loc[rel_pts["estado_grupo"].isna(), "ESTADO_NORM"].unique().tolist()
        raise ValueError(f"Estados de relave no mapeados: {desconocidos}")

    # 2. Reproyección a CRS métrico y validación geométrica
    rel_pts_m = rel_pts.to_crs(crs_m)
    rel_pol_m = rel_pol.to_crs(crs_m)
    manz_m = manz.to_crs(crs_m)
    comunas_m = comunas.to_crs(crs_m)

    rel_pol_m["geometry"] = rel_pol_m.geometry.make_valid()
    manz_m["geometry"] = manz_m.geometry.make_valid()
    comunas_m["geometry"] = comunas_m.geometry.make_valid()

    # Identificar depósitos de regiones vecinas cuyo borde cae a <= 10 km de la región
    reg_union_m = union_geoms(comunas_m.geometry)
    max_r_m = max(RADIOS_KM) * 1000
    reg_buffer_max = reg_union_m.buffer(max_r_m)

    rel_pol_m["en_region"] = rel_pol_m["CUT_REG"] == reg_str
    rel_pol_m["incide_10km_region"] = rel_pol_m.geometry.intersects(reg_buffer_max)
    vecinos_influyentes = rel_pol_m[(~rel_pol_m["en_region"]) & (rel_pol_m["incide_10km_region"])].copy()
    print(f"Depósitos en la región (sin eliminados): {int(rel_pol_m['en_region'].sum())}")
    print(f"Depósitos de regiones vecinas dentro de 10 km: {len(vecinos_influyentes)}")

    # Subconjunto relevante de depósitos nacionales para buffers (todos los que están a <= 15 km de la región)
    rel_relev_pol = rel_pol_m[rel_pol_m.geometry.intersects(reg_union_m.buffer(max_r_m + 5000))].copy()
    rel_relev_pts = rel_pts_m[rel_pts_m["ID"].isin(rel_relev_pol["ID"])].copy()

    # 3. Cálculo de población cercana (principal: punto representativo + polígono relave; sensibilidad: areal y punto relave)
    manz_m["n_per"] = manz_m["n_per"].fillna(0).astype(int)
    manz_m["area_m2"] = manz_m.geometry.area
    rep_pts_m = manz_m.geometry.representative_point()

    buffers_poly_disueltos: dict[int, object] = {}
    buffers_wgs_geojson: dict[int, dict] = {}

    for r in RADIOS_KM:
        r_m = r * 1000
        # Unión disuelta de buffers sobre polígonos de relaves -> garantiza 0 doble conteo
        buf_poly = union_geoms(rel_relev_pol.geometry.buffer(r_m))
        buffers_poly_disueltos[r] = buf_poly

        # Guardar buffer recortado a la región (+1 km) y simplificado para visualización web opcional
        buf_vis = gpd.GeoSeries([buf_poly.intersection(reg_union_m.buffer(1000))], crs=crs_m).simplify(150).to_crs("EPSG:4326")
        buffers_wgs_geojson[r] = json.loads(buf_vis.to_json())

        # Método principal: punto representativo interior dentro del buffer del polígono de relave
        in_main = rep_pts_m.intersects(buf_poly)
        manz_m[f"pob_main_{r}km"] = manz_m["n_per"].where(in_main, 0)

        # Sensibilidad A: interpolación areal (proporción del área de cada manzana/entidad dentro del buffer)
        cand_idx = list(manz_m.sindex.query(buf_poly, predicate="intersects"))
        pob_areal = pd.Series(0.0, index=manz_m.index)
        if cand_idx:
            sub = manz_m.iloc[cand_idx]
            inter_area = sub.geometry.intersection(buf_poly).area
            frac = (inter_area / sub["area_m2"].replace(0, pd.NA)).fillna(0.0).clip(0.0, 1.0)
            pob_areal.iloc[cand_idx] = (sub["n_per"] * frac).values
        manz_m[f"pob_areal_{r}km"] = pob_areal

        # Sensibilidad B: distancia desde punto oficial del relave (CD_R2026_FeatureToPoint)
        buf_pt = union_geoms(rel_relev_pts.geometry.buffer(r_m))
        in_pt = rep_pts_m.intersects(buf_pt)
        manz_m[f"pob_punto_relave_{r}km"] = manz_m["n_per"].where(in_pt, 0)

    # 4. Agregación por comuna y verificación cruzada con Excel D1 oficial
    d1_totales = cargar_totales_d1_excel(p_d1, cod_region)
    manz_agg = manz_m.groupby("CUT").agg(
        n_poligonos_censales=("OBJECTID", "count"),
        n_manzanas_urbanas=("AREA_C", lambda s: int((s == "URBANO").sum())),
        n_entidades_rurales=("AREA_C", lambda s: int((s == "RURAL").sum())),
        poblacion_manz_ent=("n_per", "sum"),
        **{f"pob_cercana_{r}km": (f"pob_main_{r}km", "sum") for r in RADIOS_KM},
        **{f"pob_areal_{r}km": (f"pob_areal_{r}km", "sum") for r in RADIOS_KM},
        **{f"pob_punto_relave_{r}km": (f"pob_punto_relave_{r}km", "sum") for r in RADIOS_KM},
    ).reset_index()

    # Conteo de depósitos por comuna (por CUT_COM oficial y espacial para influencia 10 km)
    rel_reg_pts = rel_pts_m[rel_pts_m["CUT_REG"] == reg_str].copy()
    rel_reg_pts["CUT_INT"] = rel_reg_pts["CUT_COM"].astype(int)

    filas_comunas = []
    for _, crow in comunas_m.sort_values("CUT").iterrows():
        cut = int(crow["CUT"])
        com_geom = crow.geometry
        sub_r = rel_reg_pts[rel_reg_pts["CUT_INT"] == cut]
        # Depósitos (propios + vecinos) cuyo buffer de 10 km toca la comuna
        n_inf_10 = int(rel_relev_pol.geometry.intersects(com_geom.buffer(10000)).sum())

        d1_info = d1_totales.get(cut, {})
        pob_d1 = d1_info.get("poblacion_d1")
        pob_comunal_layer = int(crow["n_per"])

        m_row = manz_agg[manz_agg["CUT"] == cut].iloc[0]
        pob_manz = int(m_row["poblacion_manz_ent"])
        brecha = pob_comunal_layer - pob_manz

        rec = {
            "cut": cut,
            "region": reg_info["nombre"],
            "provincia": str(crow["PROVINCIA"]),
            "comuna": str(crow["COMUNA"]),
            "poblacion_total_ine": pob_comunal_layer,
            "poblacion_excel_d1": pob_d1,
            "diff_comunal_vs_d1": (pob_comunal_layer - pob_d1) if pob_d1 is not None else None,
            "poblacion_manz_ent": pob_manz,
            "poblacion_no_asignada_manz_ent": brecha,
            "pct_no_asignada_manz_ent": round(brecha / pob_comunal_layer * 100.0, 2) if pob_comunal_layer else 0.0,
            "n_poligonos_censales": int(m_row["n_poligonos_censales"]),
            "n_relaves_en_comuna": int(len(sub_r)),
            "n_relaves_activo": int((sub_r["estado_grupo"] == "Activo").sum()),
            "n_relaves_inactivo": int((sub_r["estado_grupo"] == "Inactivo").sum()),
            "n_relaves_abandonado": int((sub_r["estado_grupo"] == "Abandonado").sum()),
            "n_relaves_en_const_o_rev": int((sub_r["estado_grupo"] == "En construcción / En revisión").sum()),
            "n_relaves_influencia_10km": n_inf_10,
        }
        for r in RADIOS_KM:
            p_main = int(m_row[f"pob_cercana_{r}km"])
            p_areal = round(float(m_row[f"pob_areal_{r}km"]), 1)
            p_pt = int(m_row[f"pob_punto_relave_{r}km"])
            rec[f"pob_cercana_{r}km"] = p_main
            rec[f"pct_cercana_{r}km"] = round(p_main / pob_comunal_layer * 100.0, 2) if pob_comunal_layer else 0.0
            rec[f"pct_cercana_{r}km_sobre_georef"] = round(p_main / pob_manz * 100.0, 2) if pob_manz else 0.0
            rec[f"sens_areal_pob_{r}km"] = p_areal
            rec[f"sens_areal_pct_{r}km"] = round(p_areal / pob_comunal_layer * 100.0, 2) if pob_comunal_layer else 0.0
            rec[f"sens_punto_relave_pob_{r}km"] = p_pt
            rec[f"sens_punto_relave_pct_{r}km"] = round(p_pt / pob_comunal_layer * 100.0, 2) if pob_comunal_layer else 0.0
        filas_comunas.append(rec)

    df_comunas = pd.DataFrame(filas_comunas)

    # Resumen regional
    tot_ine = int(df_comunas["poblacion_total_ine"].sum())
    tot_d1 = int(df_comunas["poblacion_excel_d1"].sum())
    tot_manz = int(df_comunas["poblacion_manz_ent"].sum())
    resumen_regional = {
        "region": reg_info["nombre"],
        "cod_region": cod_region,
        "crs_metrico": crs_m,
        "poblacion_total_ine": tot_ine,
        "poblacion_excel_d1": tot_d1,
        "diff_comunal_vs_d1": tot_ine - tot_d1,
        "poblacion_manz_ent": tot_manz,
        "poblacion_no_asignada_manz_ent": tot_ine - tot_manz,
        "pct_no_asignada_manz_ent": round((tot_ine - tot_manz) / tot_ine * 100.0, 2),
        "n_relaves_nacional_bruto": int(len(rel_pts_all)),
        "n_relaves_eliminados_nacional": excl_nac,
        "n_relaves_eliminados_region": excl_reg,
        "n_relaves_en_region": int(df_comunas["n_relaves_en_comuna"].sum()),
        "n_relaves_vecinos_10km": int(len(vecinos_influyentes)),
        "vecinos_influyentes_detalle": vecinos_influyentes[
            ["ID", "REGION", "COMUNA", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "ESTADO_INSTALACION_2026"]
        ].to_dict(orient="records"),
    }
    for r in RADIOS_KM:
        pm = int(df_comunas[f"pob_cercana_{r}km"].sum())
        pa = round(float(df_comunas[f"sens_areal_pob_{r}km"].sum()), 1)
        pp = int(df_comunas[f"sens_punto_relave_pob_{r}km"].sum())
        resumen_regional[f"pob_cercana_{r}km"] = pm
        resumen_regional[f"pct_cercana_{r}km"] = round(pm / tot_ine * 100.0, 2)
        resumen_regional[f"sens_areal_pob_{r}km"] = pa
        resumen_regional[f"sens_areal_pct_{r}km"] = round(pa / tot_ine * 100.0, 2)
        resumen_regional[f"sens_punto_relave_pob_{r}km"] = pp
        resumen_regional[f"sens_punto_relave_pct_{r}km"] = round(pp / tot_ine * 100.0, 2)

    # 5. Verificación manual de 3 distancias reales
    verif_3_dist = verificar_tres_distancias_manuales(manz_m, rel_relev_pol, rel_relev_pts, cod_region, crs_m)

    # 6. Exportar tabla CSV por comuna (UTF-8 con BOM para compatibilidad directa con Excel)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_DIR / f"{slug}_relaves_poblacion_comunal.csv"
    df_comunas.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"[CSV GUARDADO] {csv_path}")

    # Exportar auditoría JSON completa
    audit = {
        "resumen_regional": resumen_regional,
        "verificacion_chile": verif_chile,
        "verificacion_3_distancias": verif_3_dist,
        "metadatos_archivos": {
            "relaves_puntos": leer_metadata_geojson(p_rel_pts),
            "relaves_poligonos": leer_metadata_geojson(p_rel_pol),
            "manzanas_entidades": leer_metadata_geojson(p_manz),
            "comunas": leer_metadata_geojson(p_com),
        },
        "tabla_comunal": df_comunas.to_dict(orient="records"),
    }
    audit_path = OUTPUT_DIR / f"{slug}_verificacion_y_sensibilidad.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[AUDITORÍA GUARDADA] {audit_path}")

    # 7. Generar mapa web interactivo Folium
    comunas_merge = comunas.merge(df_comunas, left_on="CUT", right_on="cut", how="left")
    ids_mapa = set(rel_pol_m.loc[rel_pol_m["en_region"] | rel_pol_m["incide_10km_region"], "ID"])
    relaves_mapa_wgs = rel_pts[rel_pts["ID"].isin(ids_mapa)].copy()
    relaves_mapa_wgs["es_region_vecina"] = relaves_mapa_wgs["CUT_REG"] != reg_str

    # El piloto (Coquimbo, cod 4) escribe en index.html en la raíz; otras regiones en output/<slug>_index.html
    html_path = (BASE_DIR / "index.html") if cod_region == 4 else (OUTPUT_DIR / f"{slug}_index.html")
    generar_mapa_folium(
        comunas_wgs=comunas_merge,
        relaves_mapa_wgs=relaves_mapa_wgs,
        buffers_wgs=buffers_wgs_geojson,
        resumen_regional=resumen_regional,
        reg_info=reg_info,
        out_html=html_path,
    )

    # Imprimir resumen en consola
    print("\n=== RESUMEN REGIONAL ===")
    print(f"Población oficial INE (Comunal / D1): {tot_ine:,} / {tot_d1:,} (diff={tot_ine - tot_d1})")
    print(f"Población en manzanas/entidades:      {tot_manz:,} (brecha secreto estadístico: {tot_ine - tot_manz:,} = {resumen_regional['pct_no_asignada_manz_ent']}%)")
    for r in RADIOS_KM:
        print(
            f"  Radio {r:2d} km -> Principal: {resumen_regional[f'pob_cercana_{r}km']:>7,} ({resumen_regional[f'pct_cercana_{r}km']:5.2f}%) "
            f"| Areal: {resumen_regional[f'sens_areal_pob_{r}km']:>9,.1f} ({resumen_regional[f'sens_areal_pct_{r}km']:5.2f}%) "
            f"| Punto relave: {resumen_regional[f'sens_punto_relave_pob_{r}km']:>7,} ({resumen_regional[f'sens_punto_relave_pct_{r}km']:5.2f}%)"
        )
    print("\n=== VERIFICACIÓN MANUAL DE 3 DISTANCIAS ===")
    for v in verif_3_dist:
        print(
            f"  {v['caso']}: MANZENT={v['manzent']} ({v['comuna_poblacion']}, {v['n_per_manz']} hab.) -> "
            f"{v['relave_id']} ({v['relave_nombre']}, {v['relave_region']}) | "
            f"UTM={v['dist_utm_borde_m']} m vs Geodésica={v['dist_geodesica_wgs84_borde_m']} m "
            f"(diff={v['diff_utm_vs_geod_m']} m / {v['diff_utm_vs_geod_pct']}%) | Haversine={v['dist_haversine_borde_m']} m"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Procesa cercanía relaves-población y genera mapa Folium.")
    parser.add_argument("--region", type=int, default=4, help="Código numérico de región INE (default: 4 = Coquimbo)")
    args = parser.parse_args()
    procesar_region(args.region)


if __name__ == "__main__":
    main()
