"""Análisis espacial (Piloto + Fase 1 Ambiental) entre relaves (Sernageomin 2026),
población y vulnerabilidad (INE Censo 2024) y capas hídricas/ambientales (MOP).

Calcula sin doble conteo en CRS métrico (EPSG:32719 para Coquimbo) por comuna (1, 5 y 10 km):
  - Población total cercana (método principal + sensibilidad areal y punto de relave)
  - Población vulnerable cercana (niños 0–13 años y adultos mayores 60+)
  - Viviendas con agua de pozo/noria o río/vertiente cercanas
  - Población cercana a depósitos construidos con muro "aguas arriba"
  - Sistemas de Agua Potable Rural (APR / DOH) y áreas protegidas (SNASPE) cercanos
  - Enlace de muestras geoquímicas (Sernageomin) y distancia a Red Hidrográfica (MOP/DGA)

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
    UMBRAL_CAUCE_M,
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
    for _, hi, color, _ in CLASES_COROPLETA[1:]:
        if pct <= hi:
            return color
    return CLASES_COROPLETA[-1][2]


def fmt_int(n: float | int) -> str:
    if pd.isna(n):
        return "0"
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_num(x: float, dec: int = 1) -> str:
    if pd.isna(x):
        return "—"
    return f"{float(x):,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pct(x: float) -> str:
    if pd.isna(x):
        return "0,00 %"
    return f"{float(x):.2f} %".replace(".", ",")


def union_geoms(geoseries: gpd.GeoSeries):
    if len(geoseries) == 0:
        return None
    if hasattr(geoseries, "union_all"):
        return geoseries.union_all()
    return geoseries.unary_union


def redondear_coords(obj, ndigits: int = 5):
    if isinstance(obj, float):
        return round(obj, ndigits)
    if isinstance(obj, list):
        return [redondear_coords(x, ndigits) for x in obj]
    if isinstance(obj, dict):
        return {
            k: (redondear_coords(v, ndigits) if k in ("coordinates", "features", "geometry") else v)
            for k, v in obj.items()
        }
    return obj


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371008.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def cargar_totales_d1_excel(excel_path: Path, cod_region: int) -> dict[int, dict]:
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb["2"]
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
    geod = Geod(ellps="WGS84")
    manz_hab = manz_m[manz_m["n_per"] >= 20].copy()
    manz_hab["rep_pt"] = manz_hab.geometry.representative_point()

    rep_gdf = gpd.GeoDataFrame(
        manz_hab[["OBJECTID", "MANZENT", "CUT", "COMUNA", "AREA_C", "CATEGORIA", "n_per"]],
        geometry=manz_hab["rep_pt"],
        crs=crs_metrico,
    )
    nearest = gpd.sjoin_nearest(
        rep_gdf,
        rel_pol_m[
            ["ID", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "CUT_REG", "REGION", "COMUNA", "ESTADO_INSTALACION_2026", "geometry"]
        ].rename(columns={"COMUNA": "COMUNA_RELAVE"}),
        how="left",
        distance_col="dist_m_utm",
    ).drop_duplicates(subset=["MANZENT"])

    reg_str = f"{cod_region:02d}"
    seleccion = []

    c1_pool = nearest[(nearest["AREA_C"] == "URBANO") & (nearest["dist_m_utm"] >= 150) & (nearest["dist_m_utm"] <= 850)]
    if (c1_pool["COMUNA"].str.upper() == "ANDACOLLO").any():
        c1_pool = c1_pool[c1_pool["COMUNA"].str.upper() == "ANDACOLLO"]
    if len(c1_pool):
        seleccion.append(("Caso 1: Urbano cercano (<1 km)", c1_pool.sort_values("n_per", ascending=False).iloc[0]))

    used_com = {s[1]["COMUNA"] for s in seleccion}
    c2_pool = nearest[(nearest["dist_m_utm"] >= 2000) & (nearest["dist_m_utm"] <= 7000) & (~nearest["COMUNA"].isin(used_com))]
    if len(c2_pool):
        seleccion.append(("Caso 2: Intermedio (2–7 km)", c2_pool.sort_values("n_per", ascending=False).iloc[0]))

    c3_pool = nearest[(nearest["CUT_REG"] != reg_str) & (nearest["dist_m_utm"] <= 15000)]
    if len(c3_pool):
        seleccion.append(("Caso 3: Transfronterizo (relave en región vecina)", c3_pool.sort_values("dist_m_utm").iloc[0]))
    else:
        c3_alt = nearest[(nearest["AREA_C"] == "RURAL") & (nearest["dist_m_utm"] >= 5000) & (nearest["dist_m_utm"] <= 10000)]
        if len(c3_alt):
            seleccion.append(("Caso 3: Rural (5–10 km)", c3_alt.sort_values("n_per", ascending=False).iloc[0]))

    pol_by_id = rel_pol_m.set_index("ID").geometry
    pt_by_id = rel_pts_m.set_index("ID").geometry

    resultados = []
    for etiqueta, row in seleccion:
        rid = row["ID"]
        pt_manz_m = row.geometry
        poly_rel_m = pol_by_id.loc[rid]
        pt_rel_m = pt_by_id.loc[rid]
        _, pt_borde_m = nearest_points(pt_manz_m, poly_rel_m)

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
    pob_vuln_tot = fmt_int(row["pob_vuln_total_ine"])
    viv_loc_tot = fmt_int(row["viv_agua_local_total_ine"])
    brecha_pct = fmt_pct(row["pct_no_asignada_manz_ent"])

    filas = ""
    for r in RADIOS_KM:
        filas += (
            f"<tr>"
            f"<td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;font-weight:700;'>&le;{r} km</td>"
            f"<td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>{fmt_pct(row[f'pct_cercana_{r}km'])}<br><span style='font-size:10px;color:#64748b;'>{fmt_int(row[f'pob_cercana_{r}km'])}</span></td>"
            f"<td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>{fmt_pct(row[f'pct_vuln_cercana_{r}km'])}<br><span style='font-size:10px;color:#64748b;'>{fmt_int(row[f'pob_vuln_cercana_{r}km'])}</span></td>"
            f"<td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>{fmt_pct(row[f'pct_aguas_arriba_{r}km'])}<br><span style='font-size:10px;color:#64748b;'>{fmt_int(row[f'pob_aguas_arriba_{r}km'])}</span></td>"
            f"</tr>"
        )

    n_tot = int(row["n_relaves_en_comuna"])
    n_aa = int(row["n_relaves_aguas_arriba"])
    n_spdc = int(row["n_relaves_sin_pdc"])
    n_cauce = int(row["n_relaves_cauce_500m"])
    n_gq = int(row["n_relaves_con_gq"])
    n_apr5 = int(row["n_apr_cercanos_5km"])
    n_apr_tot = int(row["n_apr_comuna"])
    viv5 = int(row["viv_agua_local_cercana_5km"])
    viv5_pct = fmt_pct(row["pct_viv_agua_local_cercana_5km"])

    return (
        f"<div style='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;width:285px;max-width:80vw;color:#0f172a;line-height:1.32;font-size:11.5px;'>"
        f"<div style='border-bottom:2px solid #1D356B;padding-bottom:4px;margin-bottom:6px;'>"
        f"<div style='font-size:14.5px;font-weight:800;'>{comuna}</div>"
        f"<div style='font-size:11px;color:#475569;'>Provincia de {prov} &middot; CUT {int(row['cut'])}</div>"
        f"</div>"
        f"<div style='background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:5px 7px;margin-bottom:6px;'>"
        f"<div><b>Población total INE 2024:</b> {pob_ine} hab. <span style='color:#64748b;font-size:10.5px;'>(sec. est.: {brecha_pct})</span></div>"
        f"<div><b>Pob. vulnerable (0–13 y 60+):</b> {pob_vuln_tot} hab.</div>"
        f"<div><b>Viv. agua pozo/río:</b> {viv_loc_tot} (<b>{viv5}</b> a &le;5 km; {viv5_pct})</div>"
        f"</div>"
        f"<table style='width:100%;border-collapse:collapse;font-size:11px;margin-bottom:6px;'>"
        f"<thead><tr style='background:#f1f5f9;color:#334155;'>"
        f"<th style='padding:3px 4px;text-align:left;'>Radio</th>"
        f"<th style='padding:3px 4px;text-align:right;'>Total</th>"
        f"<th style='padding:3px 4px;text-align:right;'>Vuln.</th>"
        f"<th style='padding:3px 4px;text-align:right;'>Ag. Arriba</th>"
        f"</tr></thead><tbody>{filas}</tbody></table>"
        f"<div style='font-weight:700;margin-bottom:2px;'>Depósitos en la comuna: {n_tot}</div>"
        f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:2px 6px;font-size:11px;color:#334155;margin-bottom:5px;'>"
        f"<div><span style='color:#D55E00;'>&#9679;</span> Activos: <b>{int(row['n_relaves_activo'])}</b></div>"
        f"<div><span style='color:#009E73;'>&#9679;</span> Inactivos: <b>{int(row['n_relaves_inactivo'])}</b></div>"
        f"<div><span style='color:#E69F00;'>&#9679;</span> Abandonados: <b>{int(row['n_relaves_abandonado'])}</b></div>"
        f"<div><span style='color:#CC79A7;'>&#9679;</span> Const./Rev.: <b>{int(row['n_relaves_en_const_o_rev'])}</b></div>"
        f"</div>"
        f"<div style='background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:5px 7px;font-size:10.8px;color:#78350f;'>"
        f"<div><b>Indicadores ambientales (Fase 1):</b></div>"
        f"<div>&bull; Muro aguas arriba: <b>{n_aa}</b> &middot; Sin plan cierre reg.: <b>{n_spdc}</b></div>"
        f"<div>&bull; A &le;{UMBRAL_CAUCE_M} m de cauce DGA: <b>{n_cauce}</b> &middot; Con geoquímica: <b>{n_gq}</b></div>"
        f"<div>&bull; Sistemas APR en comuna: <b>{n_apr_tot}</b> (a &le;5 km de relave: <b>{n_apr5}</b>)</div>"
        f"</div>"
        f"<div style='margin-top:5px;font-size:10px;color:#64748b;'>"
        f"<b>Cercanía y susceptibilidad potencial &ne; contaminación ni riesgo comprobado.</b>"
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
    es_aa = bool(row.get("muro_aguas_arriba"))
    pdc = row.get("RES_PDC_APRUEBA")
    pdc_str = f"Sí (Res. {int(pdc)})" if pd.notna(pdc) else "Sin registro"
    ton = row.get("TONELAJE_AUTORIZADO")
    ton_str = f"{fmt_int(ton)} t" if pd.notna(ton) and ton > 0 else "Sin dato"
    dist_cauce = row.get("dist_cauce_m")
    cauce_str = f"{fmt_int(dist_cauce)} m" if pd.notna(dist_cauce) else "Sin dato"

    badge_vec = (
        "<div style='display:inline-block;background:#fef3c7;color:#92400e;border:1px solid #f59e0b;"
        "border-radius:4px;padding:1px 6px;font-size:10px;font-weight:700;margin-bottom:4px;'>"
        "Región vecina (incide a &le;10 km)</div>"
        if es_vecino
        else ""
    )
    badge_aa = (
        " <span style='background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;'>AGUAS ARRIBA</span>"
        if es_aa
        else ""
    )

    n_gq = int(row.get("n_muestras_gq") or 0)
    if n_gq > 0:
        gq_html = (
            f"<div style='margin-top:6px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:5px 7px;font-size:11px;'>"
            f"<div style='font-weight:700;color:#0f172a;margin-bottom:2px;'>Geoquímica en depósito (Sernageomin, n={n_gq})</div>"
            f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:2px 6px;'>"
            f"<div>As máx.: <b>{fmt_num(row['as_max_mgkg'], 1)}</b> mg/kg</div>"
            f"<div>Pb máx.: <b>{fmt_num(row['pb_max_mgkg'], 1)}</b> mg/kg</div>"
            f"<div>Cd máx.: <b>{fmt_num(row['cd_max_mgkg'], 2)}</b> mg/kg</div>"
            f"<div>Hg máx.: <b>{fmt_num(row['hg_max_mgkg'], 2)}</b> mg/kg</div>"
            f"<div>Cu máx.: <b>{fmt_num(row['cu_max_mgkg'], 0)}</b> mg/kg</div>"
            f"<div>Azufre S: <b>{fmt_num(row['s_max_pct'], 2)} %</b></div>"
            f"</div>"
            f"<div style='font-size:9.8px;color:#64748b;margin-top:2px;'>Muestras tomadas en el relave (no en suelo residencial).</div>"
            f"</div>"
        )
    else:
        gq_html = (
            "<div style='margin-top:6px;font-size:10.5px;color:#64748b;font-style:italic;'>"
            "Sin muestras asociadas (&le;500 m) en el Registro Geoquímico Sernageomin."
            "</div>"
        )

    return (
        f"<div style='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;width:260px;max-width:78vw;color:#0f172a;font-size:11.5px;line-height:1.33;'>"
        f"{badge_vec}"
        f"<div style='font-size:13px;font-weight:800;margin-bottom:2px;'>{inst}</div>"
        f"<div style='font-size:11px;color:#475569;margin-bottom:5px;'>Faena: {faena} &middot; ID {html.escape(str(row.get('ID')))}</div>"
        f"<div style='margin-bottom:5px;'><span style='display:inline-block;background:{color};color:#fff;"
        f"padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;text-shadow:0 1px 1px rgba(0,0,0,.35);'>{est}</span>{badge_aa}</div>"
        f"<div><b>Empresa:</b> {emp}</div>"
        f"<div><b>Ubicación:</b> {com}, {reg}</div>"
        f"<div><b>Tipo / Recurso:</b> {tipo} &middot; {rec}</div>"
        f"<div><b>Muro:</b> {met} &middot; <b>Plan cierre:</b> {pdc_str}</div>"
        f"<div><b>Tonelaje aut.:</b> {ton_str} &middot; <b>Dist. cauce DGA:</b> {cauce_str}</div>"
        f"{gq_html}"
        f"<div style='font-size:10px;color:#64748b;margin-top:4px;'>WGS84: {row['LATITUD']:.5f}, {row['LONGITUD']:.5f}</div>"
        f"</div>"
    )


# Regiones con relaves en el selector de mapas detallados (orden norte-sur)
REGIONES_NAV_DEFAULT = [1, 2, 3, 4, 5, 13, 6, 7, 11]


def archivo_html_region(cod_region: int) -> str:
    return f"{REGIONES_CHILE[cod_region]['slug']}.html"


def generar_mapa_folium(
    comunas_wgs: gpd.GeoDataFrame,
    relaves_mapa_wgs: gpd.GeoDataFrame,
    buffers_wgs: dict[int, dict],
    red_hidro_wgs: gpd.GeoDataFrame,
    apr_wgs: gpd.GeoDataFrame,
    snaspe_wgs: gpd.GeoDataFrame,
    resumen_regional: dict,
    reg_info: dict,
    cod_region: int,
    regiones_nav: list[int],
    out_html: Path,
) -> None:
    # Encuadre continental (evita que Rapa Nui / Juan Fernández en Valparaíso alejen el zoom al océano)
    com_cont = comunas_wgs[comunas_wgs.geometry.bounds["maxx"] > -76.5]
    bounds = com_cont.total_bounds if len(com_cont) else comunas_wgs.total_bounds
    center_lat = (bounds[1] + bounds[3]) / 2
    center_lon = (bounds[0] + bounds[2]) / 2

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=reg_info["zoom"],
        tiles=None,
        control_scale=True,
        prefer_canvas=True,
    )
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ",
        name="Mapa base claro (Esri)",
        control=False,
        max_zoom=16,
    ).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
        attr="Labels &copy; Esri",
        name="Etiquetas Esri",
        overlay=True,
        control=False,
        max_zoom=16,
    ).add_to(m)

    # 1. Capa única de comunas (se recolorea dinámicamente con setStyle para los 4 indicadores x 3 radios!)
    com_disp = comunas_wgs.to_crs(reg_info["crs_metrico"]).copy()
    com_disp["geometry"] = com_disp.geometry.simplify(120, preserve_topology=True)
    com_disp = com_disp.to_crs("EPSG:4326")
    com_disp["comuna_titulo"] = com_disp["comuna"].astype(str).str.title()
    com_disp["popup_html"] = com_disp.apply(construir_popup_comuna, axis=1)

    metric_cols = []
    for r in RADIOS_KM:
        metric_cols.extend([
            f"pct_cercana_{r}km", f"pob_cercana_{r}km",
            f"pct_vuln_cercana_{r}km", f"pob_vuln_cercana_{r}km",
            f"pct_viv_agua_local_cercana_{r}km", f"viv_agua_local_cercana_{r}km",
            f"pct_aguas_arriba_{r}km", f"pob_aguas_arriba_{r}km",
        ])
    keep_cols = ["cut", "comuna_titulo", "n_relaves_en_comuna", "popup_html", "geometry"] + metric_cols
    com_geojson_dict = redondear_coords(json.loads(com_disp[keep_cols].to_json()), ndigits=5)

    def initial_style(feature):
        val = feature["properties"].get("pct_cercana_5km", 0.0) or 0.0
        return {
            "fillColor": color_por_porcentaje(val),
            "color": "#334155",
            "weight": 1.2,
            "fillOpacity": 0.72,
        }

    def highlight_style(_feature):
        return {"weight": 2.8, "color": "#0f172a", "fillOpacity": 0.86}

    com_gj = folium.GeoJson(
        data=com_geojson_dict,
        name="Comunas",
        style_function=initial_style,
        highlight_function=highlight_style,
        popup=folium.GeoJsonPopup(fields=["popup_html"], labels=False, max_width=315),
    )
    com_gj.add_to(m)
    com_gj_var = com_gj.get_name()

    # 2. Capas ambientales de contexto (inicialmente ocultas)
    # 2a. Buffers disueltos (1, 5, 10 km)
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

    # 2b. Red hidrográfica MOP/DGA
    hidro_fg = folium.FeatureGroup(name="Red hidrográfica (MOP/DGA)", show=False)
    if len(red_hidro_wgs):
        rh_disp = red_hidro_wgs.to_crs(reg_info["crs_metrico"]).copy()
        rh_disp["geometry"] = rh_disp.geometry.simplify(120, preserve_topology=True)
        rh_disp = rh_disp.to_crs("EPSG:4326")
        rh_json = redondear_coords(json.loads(rh_disp[["NOMBRE", "TIPO", "geometry"]].to_json()), ndigits=5)
        folium.GeoJson(
            data=rh_json,
            style_function=lambda _f: {"color": "#0284C7", "weight": 1.4, "opacity": 0.8},
            tooltip=folium.GeoJsonTooltip(fields=["NOMBRE", "TIPO"], aliases=["Cauce:", "Tipo:"]),
        ).add_to(hidro_fg)
    hidro_fg.add_to(m)
    hidro_var = hidro_fg.get_name()

    # 2c. Áreas Protegidas SNASPE
    snaspe_fg = folium.FeatureGroup(name="Áreas Protegidas (SNASPE)", show=False)
    if len(snaspe_wgs):
        sn_disp = snaspe_wgs.to_crs(reg_info["crs_metrico"]).copy()
        sn_disp["geometry"] = sn_disp.geometry.simplify(120, preserve_topology=True)
        sn_disp = sn_disp.to_crs("EPSG:4326")
        sn_disp["dist_txt"] = sn_disp["dist_relave_m"].map(lambda d: f"{fmt_num(d / 1000.0, 2)} km" if pd.notna(d) else "—")
        sn_json = redondear_coords(
            json.loads(sn_disp[["NOMBRE", "TIPO", "DECRETO", "dist_txt", "geometry"]].to_json()),
            ndigits=5,
        )
        folium.GeoJson(
            data=sn_json,
            style_function=lambda _f: {
                "fillColor": "#15803D",
                "color": "#14532D",
                "weight": 1.8,
                "dashArray": "5 3",
                "fillOpacity": 0.18,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["NOMBRE", "TIPO", "dist_txt"],
                aliases=["Área protegida:", "Categoría:", "Relave más cercano:"],
            ),
        ).add_to(snaspe_fg)
    snaspe_fg.add_to(m)
    snaspe_var = snaspe_fg.get_name()

    # 2d. Sistemas de Agua Potable Rural (APR / DOH)
    apr_fg = folium.FeatureGroup(name="Agua Potable Rural (APR)", show=False)
    for _, arow in apr_wgs.iterrows():
        cerca5 = bool(arow.get("dist_relave_m", 9e9) <= 5000)
        benef = arow.get("BENEF_EST")
        arr = arow.get("CANT_ARR")
        dist_km = arow.get("dist_relave_m", 0) / 1000.0
        pop_apr = (
            f"<div style='font-family:system-ui,sans-serif;width:230px;font-size:11.5px;line-height:1.35;'>"
            f"<div style='font-weight:800;color:#0369A1;margin-bottom:2px;'>APR: {html.escape(str(arow.get('NOMBRE_SSR') or 'Sin nombre'))}</div>"
            f"<div><b>Comuna:</b> {html.escape(str(arow.get('COMUNA') or '—'))}</div>"
            f"<div><b>Arranques:</b> {fmt_int(arr) if pd.notna(arr) else '—'} &middot; <b>Benef. est.:</b> {fmt_int(benef) if pd.notna(benef) else '—'}</div>"
            f"<div><b>Relave más cercano:</b> {fmt_num(dist_km, 2)} km ({html.escape(str(arow.get('relave_cercano_nombre') or '—'))})</div>"
            f"</div>"
        )
        folium.CircleMarker(
            location=[float(arow.geometry.y), float(arow.geometry.x)],
            radius=5.2 if cerca5 else 4.0,
            color="#B45309" if cerca5 else "#FFFFFF",
            weight=2.0 if cerca5 else 1.0,
            fill=True,
            fill_color="#0284C7",
            fill_opacity=0.92,
            tooltip=f"APR {arow.get('NOMBRE_SSR')} ({fmt_num(dist_km, 1)} km a relave)",
            popup=folium.Popup(pop_apr, max_width=250),
        ).add_to(apr_fg)
    apr_fg.add_to(m)
    apr_var = apr_fg.get_name()

    # 3. Capas de puntos de relaves por estado (ocultables individualmente)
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
                popup=folium.Popup(construir_popup_relave(row, es_vec), max_width=285),
            ).add_to(fg)
        fg.add_to(m)
        estado_var_names[grupo] = fg.get_name()

    m.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]], padding=(20, 20))

    # 4. Interfaz responsiva (selector región + selector indicador + selector radio + capas + leyenda)
    map_var = m.get_name()
    slug = reg_info["slug"]
    reg_options_html = "<option value='index.html'>&#127464;&#127473; Todo Chile / Grupos (multi-región)</option>"
    for rc in regiones_nav:
        if rc in REGIONES_CHILE:
            r_href = archivo_html_region(rc)
            r_nom = html.escape(REGIONES_CHILE[rc]["nombre"])
            sel = " selected" if rc == cod_region else ""
            reg_options_html += f"<option value='{r_href}'{sel}>{r_nom}</option>"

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
            f"<input type='checkbox' checked onchange='toggleEstado({idx}, this.checked)' />"
            f"<span class='dot-swatch' style='background:{sty['fill']};border-color:{sty['stroke']};'></span>"
            f"<span class='chk-label'>{html.escape(grupo)}</span>"
            f"<span class='chk-cnt'>{cnt}</span>"
            f"</label>"
        )

    kpis_js = json.dumps(
        {
            "total": {
                "titulo": "Población total",
                "unidad": "hab.",
                "den_txt": f"sobre {fmt_int(resumen_regional['poblacion_total_ine'])} hab. INE 2024",
                "prop_pct": "pct_cercana_",
                "prop_val": "pob_cercana_",
                "radios": {
                    str(r): {"val": fmt_int(resumen_regional[f"pob_cercana_{r}km"]), "pct": fmt_pct(resumen_regional[f"pct_cercana_{r}km"])}
                    for r in RADIOS_KM
                },
            },
            "vuln": {
                "titulo": "Pob. vulnerable (0–13 y 60+)",
                "unidad": "hab.",
                "den_txt": f"sobre {fmt_int(resumen_regional['pob_vuln_total_ine'])} hab. 0–13 y 60+",
                "prop_pct": "pct_vuln_cercana_",
                "prop_val": "pob_vuln_cercana_",
                "radios": {
                    str(r): {"val": fmt_int(resumen_regional[f"pob_vuln_cercana_{r}km"]), "pct": fmt_pct(resumen_regional[f"pct_vuln_cercana_{r}km"])}
                    for r in RADIOS_KM
                },
            },
            "agua": {
                "titulo": "Viv. con agua de pozo/río",
                "unidad": "viv.",
                "den_txt": f"sobre {fmt_int(resumen_regional['viv_agua_local_total_ine'])} viv. con pozo/río",
                "prop_pct": "pct_viv_agua_local_cercana_",
                "prop_val": "viv_agua_local_cercana_",
                "radios": {
                    str(r): {"val": fmt_int(resumen_regional[f"viv_agua_local_cercana_{r}km"]), "pct": fmt_pct(resumen_regional[f"pct_viv_agua_local_cercana_{r}km"])}
                    for r in RADIOS_KM
                },
            },
            "aguas_arriba": {
                "titulo": "Pob. cerca de muro aguas arriba",
                "unidad": "hab.",
                "den_txt": f"sobre {fmt_int(resumen_regional['poblacion_total_ine'])} hab. ({resumen_regional['n_relaves_aguas_arriba']} dep. aguas arriba)",
                "prop_pct": "pct_aguas_arriba_",
                "prop_val": "pob_aguas_arriba_",
                "radios": {
                    str(r): {"val": fmt_int(resumen_regional[f"pob_aguas_arriba_{r}km"]), "pct": fmt_pct(resumen_regional[f"pct_aguas_arriba_{r}km"])}
                    for r in RADIOS_KM
                },
            },
        },
        ensure_ascii=False,
    )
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
        padding: 6px 14px; font-size: 12.5px; font-weight: 700;
        box-shadow: 0 3px 12px rgba(15, 23, 42, 0.16);
        display: flex; align-items: center; gap: 6px;
        white-space: nowrap; max-width: calc(100vw - 20px);
      }}
      .caution-banner small {{
        font-weight: 400; color: #92400E; font-size: 11px;
      }}
      .panel-toggle-btn {{
        display: none; position: fixed; bottom: 16px; left: 12px; z-index: 1250;
        background: #0F172A; color: #FFFFFF; border: none; border-radius: 999px;
        padding: 10px 16px; font-size: 13px; font-weight: 700;
        box-shadow: 0 4px 14px rgba(15,23,42,0.3); cursor: pointer;
      }}
      .control-panel {{
        position: fixed; top: 54px; left: 12px; z-index: 1150;
        width: 304px; max-height: calc(100vh - 76px); overflow-y: auto;
        background: rgba(255, 255, 255, 0.96); backdrop-filter: blur(6px);
        border: 1px solid #CBD5E1; border-radius: 12px;
        padding: 12px 14px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.14);
        color: #0F172A;
      }}
      .panel-title {{ font-size: 15px; font-weight: 800; line-height: 1.2; margin: 0 0 2px 0; }}
      .panel-sub {{ font-size: 11px; color: #475569; margin: 0 0 8px 0; }}
      .sec-label {{
        font-size: 10.5px; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.04em; color: #475569; margin: 9px 0 5px 0;
      }}
      .ind-select {{
        width: 100%; padding: 7px 8px; border-radius: 8px;
        border: 1.5px solid #CBD5E1; background: #F8FAFC; color: #0F172A;
        font-size: 12.5px; font-weight: 600; cursor: pointer;
      }}
      .radius-group {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }}
      .radius-btn {{
        border: 1.5px solid #CBD5E1; background: #F8FAFC; color: #1E293B;
        border-radius: 8px; padding: 6px 4px; font-size: 12.5px; font-weight: 700;
        cursor: pointer; transition: all 0.15s ease; min-height: 34px;
      }}
      .radius-btn.active {{
        background: #1D356B; color: #FFFFFF; border-color: #1D356B;
        box-shadow: 0 2px 6px rgba(29, 53, 107, 0.32);
      }}
      .kpi-box {{
        margin-top: 7px; background: #F1F5F9; border-radius: 8px;
        padding: 7px 9px; border-left: 4px solid #1D356B;
      }}
      .kpi-main {{ font-size: 14.5px; font-weight: 800; color: #0F172A; }}
      .kpi-sub {{ font-size: 10.8px; color: #475569; margin-top: 2px; }}
      .chk-row {{
        display: flex; align-items: center; gap: 7px; font-size: 12px;
        padding: 3px 0; cursor: pointer; user-select: none;
      }}
      .chk-row input {{ width: 15px; height: 15px; accent-color: #1D356B; cursor: pointer; }}
      .dot-swatch {{
        width: 11px; height: 11px; border-radius: 50%; display: inline-block;
        border: 1.5px solid #1F2937; flex-shrink: 0;
      }}
      .line-swatch {{
        width: 14px; height: 3px; border-radius: 2px; display: inline-block; flex-shrink: 0;
      }}
      .box-swatch {{
        width: 12px; height: 10px; border-radius: 2px; display: inline-block;
        border: 1.5px dashed #14532D; background: rgba(21,128,61,0.2); flex-shrink: 0;
      }}
      .chk-label {{ flex: 1; color: #1E293B; }}
      .chk-cnt {{
        font-size: 10.5px; font-weight: 700; color: #475569;
        background: #E2E8F0; border-radius: 999px; padding: 1px 6px;
      }}
      .leg-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4px 8px; font-size: 11px; }}
      .leg-item {{ display: flex; align-items: center; gap: 6px; color: #334155; }}
      .leg-swatch {{
        width: 15px; height: 11px; border-radius: 3px; border: 1px solid #64748B; flex-shrink: 0;
      }}
      .panel-foot {{
        margin-top: 8px; padding-top: 7px; border-top: 1px solid #E2E8F0;
        font-size: 10px; color: #64748B; line-height: 1.35;
      }}
      .leaflet-control-zoom {{ top: 54px !important; }}
      @media (max-width: 720px) {{
        .caution-banner {{ top: 8px; padding: 5px 10px; font-size: 11.5px; }}
        .caution-banner small {{ display: none; }}
        .panel-toggle-btn {{ display: block; }}
        .control-panel {{
          top: auto; bottom: 62px; left: 10px; right: 10px; width: auto;
          max-height: 64vh; display: none;
        }}
        .control-panel.open {{ display: block; }}
        .leaflet-control-zoom {{ top: 46px !important; }}
      }}
    </style>

    <div class="caution-banner" role="note" aria-label="Advertencia metodológica">
      <span>&#9888;&#65039; Cercanía no equivale a riesgo</span>
      <small>&middot; Susceptibilidad potencial (Fase 1) &ne; contaminación ni riesgo comprobado</small>
    </div>

    <button id="panelToggleBtn" class="panel-toggle-btn" onclick="toggleMobilePanel()">
      &#9776; Controles y leyenda
    </button>

    <aside id="controlPanel" class="control-panel" aria-label="Controles del mapa">
      <h1 class="panel-title">Relaves y población en Chile</h1>
      <p class="panel-sub"><a href="index.html" style="color:#1D356B;font-weight:700;text-decoration:none;">&#128506;&#65039; Mapa Nacional</a> &middot; <a href="comparativa.html" style="color:#1D356B;font-weight:700;text-decoration:none;">&#128202; Tabla nacional y CSV</a></p>

      <div class="sec-label">Región</div>
      <select id="regionSelect" class="ind-select" onchange="if(this.value) window.location.href=this.value;" aria-label="Selector de región">
        {reg_options_html}
      </select>

      <div class="sec-label">Indicador comunal (color del mapa)</div>
      <select id="indSelect" class="ind-select" onchange="setIndicador(this.value)">
        <option value="total" selected>% Población total cercana</option>
        <option value="vuln">% Población vulnerable cercana (0–13 y 60+)</option>
        <option value="agua">% Viviendas con agua de pozo/río cercanas</option>
        <option value="aguas_arriba">% Población cerca de muro "aguas arriba"</option>
      </select>

      <div class="sec-label">Radio de cercanía</div>
      <div class="radius-group" role="radiogroup" aria-label="Selector de radio">
        <button id="btn-r-1" class="radius-btn" onclick="setRadio(1)">1 km</button>
        <button id="btn-r-5" class="radius-btn active" onclick="setRadio(5)">5 km</button>
        <button id="btn-r-10" class="radius-btn" onclick="setRadio(10)">10 km</button>
      </div>

      <div class="kpi-box">
        <div class="kpi-main"><span id="kpi-val">{fmt_int(resumen_regional['pob_cercana_5km'])}</span> <span id="kpi-unit">hab.</span> (<span id="kpi-pct">{fmt_pct(resumen_regional['pct_cercana_5km'])}</span>)</div>
        <div class="kpi-sub"><span id="kpi-desc">Población total</span> a &le; <span id="kpi-radio">5</span> km (<span id="kpi-den">sobre {fmt_int(resumen_regional['poblacion_total_ine'])} hab. INE 2024</span>).</div>
      </div>

      <div class="sec-label">Depósitos de relaves (clic para ver geoquímica)</div>
      {estado_toggles_html}

      <div class="sec-label">Capas ambientales de contexto (Fase 1)</div>
      <label class="chk-row">
        <input type="checkbox" onchange="toggleSimpleLayer('{hidro_var}', this.checked)" />
        <span class="line-swatch" style="background:#0284C7;"></span>
        <span class="chk-label">Red hidrográfica (MOP/DGA)</span>
        <span class="chk-cnt">{len(red_hidro_wgs)}</span>
      </label>
      <label class="chk-row">
        <input type="checkbox" onchange="toggleSimpleLayer('{apr_var}', this.checked)" />
        <span class="dot-swatch" style="background:#0284C7;border-color:#B45309;"></span>
        <span class="chk-label">Agua Potable Rural (APR/DOH)</span>
        <span class="chk-cnt">{len(apr_wgs)}</span>
      </label>
      <label class="chk-row">
        <input type="checkbox" onchange="toggleSimpleLayer('{snaspe_var}', this.checked)" />
        <span class="box-swatch"></span>
        <span class="chk-label">Áreas Protegidas (SNASPE)</span>
        <span class="chk-cnt">{len(snaspe_wgs)}</span>
      </label>
      <label class="chk-row">
        <input type="checkbox" id="chkBuffer" onchange="toggleBuffer(this.checked)" />
        <span class="box-swatch" style="border-color:#0F172A;background:rgba(15,23,42,0.12);"></span>
        <span class="chk-label">Área del radio activo</span>
      </label>

      <div class="sec-label">Escala comunal (% del indicador)</div>
      <div class="leg-grid">{legend_rows}</div>

      <div class="panel-foot">
        <div style="margin-bottom:5px;">
          <a href="output/{slug}_relaves_poblacion_comunal.csv" download style="color:#1D356B;font-weight:700;text-decoration:none;">&#11015;&#65039; Descargar CSV comunal</a> &middot;
          <a href="output/{slug}_relaves_enriquecidos_fase1.csv" download style="color:#1D356B;font-weight:700;text-decoration:none;">CSV relaves</a>
        </div>
        <b>Fuentes:</b> Sernageomin 2026 (Catastro y Registro Geoquímico), INE Censo 2024 y MOP (DGA/DOH/SNASPE). Distancias en {html.escape(reg_info['crs_metrico'])}.
      </div>
    </aside>

    <script>
      (function() {{
        const KPI_DATA = {kpis_js};
        const BUFFER_NAMES = {buffers_js};
        const ESTADO_NAMES = {estados_js};
        const COM_LAYER_NAME = "{com_gj_var}";
        let activeRadio = 5;
        let activeInd = "total";
        let showBuffer = false;

        function getMap() {{ return window["{map_var}"]; }}
        function getLayer(name) {{ return window[name]; }}

        function colorForPct(pct) {{
          if (!pct || pct <= 0) return "#F8FAFC";
          if (pct <= 5) return "#E0ECF4";
          if (pct <= 15) return "#BFD3E6";
          if (pct <= 35) return "#8C96C6";
          if (pct <= 60) return "#4D69A8";
          return "#1D356B";
        }}

        function fmtIntEs(n) {{
          return Math.round(n || 0).toString().replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, ".");
        }}

        function fmtPctEs(x) {{
          return Number(x || 0).toFixed(2).replace(".", ",") + " %";
        }}

        function refreshView() {{
          const map = getMap();
          const comLyr = getLayer(COM_LAYER_NAME);
          if (!map || !comLyr) return;
          const cfg = KPI_DATA[activeInd];
          const pctField = cfg.prop_pct + activeRadio + "km";
          const valField = cfg.prop_val + activeRadio + "km";

          comLyr.setStyle(function(feature) {{
            const v = feature.properties[pctField] || 0;
            return {{
              fillColor: colorForPct(v),
              color: "#334155",
              weight: 1.2,
              fillOpacity: 0.72
            }};
          }});

          comLyr.eachLayer(function(sub) {{
            const p = sub.feature.properties;
            const tip =
              "<div style='font-family:system-ui,sans-serif;font-size:12px;'>" +
              "<b>" + p.comuna_titulo + "</b><br>" +
              cfg.titulo + " (&le;" + activeRadio + " km): <b>" + fmtPctEs(p[pctField]) + "</b> (" + fmtIntEs(p[valField]) + " " + cfg.unidad + ")<br>" +
              "Depósitos en comuna: <b>" + p.n_relaves_en_comuna + "</b></div>";
            sub.unbindTooltip();
            sub.bindTooltip(tip, {{ sticky: true }});
          }});

          [1, 5, 10].forEach(function(k) {{
            const btn = document.getElementById("btn-r-" + k);
            if (btn) btn.classList.toggle("active", k === activeRadio);
            const blyr = getLayer(BUFFER_NAMES[String(k)]);
            if (blyr) {{
              if (showBuffer && k === activeRadio) {{
                if (!map.hasLayer(blyr)) map.addLayer(blyr);
              }} else {{
                if (map.hasLayer(blyr)) map.removeLayer(blyr);
              }}
            }}
          }});

          ESTADO_NAMES.forEach(function(name) {{
            const elyr = getLayer(name);
            if (elyr && map.hasLayer(elyr) && elyr.bringToFront) elyr.bringToFront();
          }});

          const rd = cfg.radios[String(activeRadio)];
          document.getElementById("kpi-val").textContent = rd.val;
          document.getElementById("kpi-unit").textContent = cfg.unidad;
          document.getElementById("kpi-pct").textContent = rd.pct;
          document.getElementById("kpi-desc").textContent = cfg.titulo;
          document.getElementById("kpi-radio").textContent = String(activeRadio);
          document.getElementById("kpi-den").textContent = cfg.den_txt;
        }}

        window.setRadio = function(r) {{ activeRadio = r; refreshView(); }};
        window.setIndicador = function(ind) {{ activeInd = ind; refreshView(); }};
        window.toggleBuffer = function(checked) {{ showBuffer = checked; refreshView(); }};
        window.toggleEstado = function(idx, checked) {{
          const map = getMap();
          const lyr = getLayer(ESTADO_NAMES[idx]);
          if (!map || !lyr) return;
          if (checked) {{ if (!map.hasLayer(lyr)) map.addLayer(lyr); }}
          else {{ if (map.hasLayer(lyr)) map.removeLayer(lyr); }}
        }};
        window.toggleSimpleLayer = function(name, checked) {{
          const map = getMap();
          const lyr = getLayer(name);
          if (!map || !lyr) return;
          if (checked) {{
            if (!map.hasLayer(lyr)) map.addLayer(lyr);
            ESTADO_NAMES.forEach(function(en) {{
              const el = getLayer(en);
              if (el && map.hasLayer(el) && el.bringToFront) el.bringToFront();
            }});
          }} else {{
            if (map.hasLayer(lyr)) map.removeLayer(lyr);
          }}
        }};
        window.toggleMobilePanel = function() {{
          const p = document.getElementById("controlPanel");
          const btn = document.getElementById("panelToggleBtn");
          const open = p.classList.toggle("open");
          btn.innerHTML = open ? "&#10005; Cerrar controles" : "&#9776; Controles y leyenda";
        }};

        window.addEventListener("load", function() {{ refreshView(); }});
      }})();
    </script>
    """

    m.get_root().header.add_child(
        folium.Element(
            f"<title>Relaves y población en Chile (Fase 1) — {html.escape(reg_info['nombre'])}</title>"
            "<meta name='description' content='Mapa web interactivo de cercanía y susceptibilidad ambiental potencial entre relaves (Sernageomin 2026), población vulnerable (INE Censo 2024) y capas hídricas (MOP).'>"
        )
    )
    m.get_root().html.add_child(folium.Element(ui_html))

    out_html.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out_html))
    print(f"[MAPA GUARDADO] {out_html} ({out_html.stat().st_size / 1e6:.2f} MB)")


def procesar_region(cod_region: int, regiones_nav: list[int] | None = None) -> None:
    if cod_region not in REGIONES_CHILE:
        raise ValueError(f"Código de región inválido: {cod_region}")
    if regiones_nav is None:
        regiones_nav = list(REGIONES_NAV_DEFAULT)
    if cod_region not in regiones_nav:
        regiones_nav = sorted(set(regiones_nav + [cod_region]))

    reg_info = REGIONES_CHILE[cod_region]
    crs_m = reg_info["crs_metrico"]
    slug = reg_info["slug"]
    reg_str = f"{cod_region:02d}"
    print(f"=== Procesando {reg_info['nombre']} (Piloto + Fase 1, CRS={crs_m}) ===")

    p_rel_pts = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_puntos"]["archivo"]
    p_rel_pol = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_poligonos"]["archivo"]
    p_rel_gq = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_geoquimica"]["archivo"]
    p_manz = DATA_RAW_DIR / FUENTES_OFICIALES["manzanas_entidades"]["archivo_tpl"].format(cod=cod_region)
    p_com = DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod_region)
    p_d1 = DATA_RAW_DIR / FUENTES_OFICIALES["excel_d1"]["archivo"]
    p_hidro = DATA_RAW_DIR / FUENTES_OFICIALES["red_hidrografica"]["archivo_tpl"].format(cod=cod_region)
    p_apr = DATA_RAW_DIR / FUENTES_OFICIALES["apr_doh"]["archivo_tpl"].format(cod=cod_region)
    p_snaspe = DATA_RAW_DIR / FUENTES_OFICIALES["snaspe"]["archivo_tpl"].format(cod=cod_region)

    for p in (p_rel_pts, p_rel_pol, p_rel_gq, p_manz, p_com, p_d1, p_hidro, p_apr, p_snaspe):
        if not p.exists():
            raise FileNotFoundError(
                f"Falta archivo oficial: {p}. Ejecuta primero: python scripts/01_descargar_datos.py --region {cod_region}"
            )

    # 1. Carga y validación geográfica
    rel_pts_all = gpd.read_file(p_rel_pts)
    rel_pol_all = gpd.read_file(p_rel_pol)
    gq_all = gpd.read_file(p_rel_gq)
    manz = gpd.read_file(p_manz)
    comunas = gpd.read_file(p_com)
    red_hidro = gpd.read_file(p_hidro)
    apr_raw = gpd.read_file(p_apr)
    snaspe_raw = gpd.read_file(p_snaspe)

    verif_chile = verificar_puntos_en_chile(rel_pts_all)
    print("Verificación geográfica Chile:", verif_chile)

    rel_pts_all["ESTADO_NORM"] = rel_pts_all["ESTADO_INSTALACION_2026"].astype(str).str.strip().str.upper()
    rel_pol_all["ESTADO_NORM"] = rel_pol_all["ESTADO_INSTALACION_2026"].astype(str).str.strip().str.upper()
    excl_nac = int((rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)).sum())
    excl_reg = int(((rel_pts_all["CUT_REG"] == reg_str) & (rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS))).sum())

    rel_pts = rel_pts_all[~rel_pts_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pol = rel_pol_all[~rel_pol_all["ESTADO_NORM"].isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pts["estado_grupo"] = rel_pts["ESTADO_NORM"].map(MAPA_ESTADO_GRUPO)
    rel_pol["estado_grupo"] = rel_pol["ESTADO_NORM"].map(MAPA_ESTADO_GRUPO)

    # Banderas físicas/administrativas desde Sernageomin 2026
    rel_pts["muro_aguas_arriba"] = (
        rel_pts["METODO_CONSTRUCTIVO_MURO"].fillna("").astype(str).str.upper().str.contains("AGUAS ARRIBA")
    )
    rel_pts["sin_plan_cierre"] = rel_pts["RES_PDC_APRUEBA"].isna()
    aa_ids = set(rel_pts.loc[rel_pts["muro_aguas_arriba"], "ID"])
    rel_pol["muro_aguas_arriba"] = rel_pol["ID"].isin(aa_ids)

    # 2. Reproyección a CRS métrico
    rel_pts_m = rel_pts.to_crs(crs_m)
    rel_pol_m = rel_pol.to_crs(crs_m)
    gq_m = gq_all.to_crs(crs_m)
    manz_m = manz.to_crs(crs_m)
    comunas_m = comunas.to_crs(crs_m)
    red_hidro_m = red_hidro.to_crs(crs_m) if len(red_hidro) else gpd.GeoDataFrame(columns=["NOMBRE", "TIPO", "geometry"], crs=crs_m)
    apr_m_all = apr_raw.to_crs(crs_m) if len(apr_raw) else gpd.GeoDataFrame(columns=["NOMBRE_SSR", "COMUNA", "CANT_ARR", "BENEF_EST", "geometry"], crs=crs_m)
    snaspe_m_all = snaspe_raw.to_crs(crs_m) if len(snaspe_raw) else gpd.GeoDataFrame(columns=["NOMBRE", "TIPO", "DECRETO", "geometry"], crs=crs_m)

    rel_pol_m["geometry"] = rel_pol_m.geometry.make_valid()
    manz_m["geometry"] = manz_m.geometry.make_valid()
    comunas_m["geometry"] = comunas_m.geometry.make_valid()
    if len(snaspe_m_all):
        snaspe_m_all["geometry"] = snaspe_m_all.geometry.make_valid()

    reg_union_m = union_geoms(comunas_m.geometry)
    max_r_m = max(RADIOS_KM) * 1000
    reg_buffer_max = reg_union_m.buffer(max_r_m)

    rel_pol_m["en_region"] = rel_pol_m["CUT_REG"] == reg_str
    rel_pol_m["incide_10km_region"] = rel_pol_m.geometry.intersects(reg_buffer_max)
    vecinos_influyentes = rel_pol_m[(~rel_pol_m["en_region"]) & (rel_pol_m["incide_10km_region"])].copy()

    rel_relev_pol = rel_pol_m[rel_pol_m.geometry.intersects(reg_union_m.buffer(max_r_m + 5000))].copy()
    rel_relev_pts = rel_pts_m[rel_pts_m["ID"].isin(rel_relev_pol["ID"])].copy()
    rel_relev_aa_pol = rel_relev_pol[rel_relev_pol["muro_aguas_arriba"]].copy()

    # 3. Enlace espacial: Geoquímica Sernageomin -> Depósitos (muestras a <= 500 m del borde del depósito)
    gq_join = gpd.sjoin_nearest(
        gq_m[["OBJECTID", "CON_AS", "CON_PB", "CON_CD", "CON_HG", "CON_CU", "CON_ZN", "POR_S", "geometry"]],
        rel_relev_pol[["ID", "geometry"]],
        how="inner",
        max_distance=500.0,
        distance_col="dist_gq_m",
    ).drop_duplicates(subset=["OBJECTID"])

    gq_agg = (
        gq_join.groupby("ID")
        .agg(
            n_muestras_gq=("OBJECTID", "count"),
            as_max_mgkg=("CON_AS", "max"),
            as_med_mgkg=("CON_AS", "median"),
            pb_max_mgkg=("CON_PB", "max"),
            cd_max_mgkg=("CON_CD", "max"),
            hg_max_mgkg=("CON_HG", "max"),
            cu_max_mgkg=("CON_CU", "max"),
            zn_max_mgkg=("CON_ZN", "max"),
            s_max_pct=("POR_S", "max"),
        )
        .reset_index()
    )

    # 4. Distancia de cada depósito relevante a la Red Hidrográfica oficial (MOP/DGA)
    if len(red_hidro_m):
        red_hidro_reg_m = red_hidro_m[red_hidro_m.geometry.intersects(reg_union_m.buffer(15000))].copy()
        cauce_join = gpd.sjoin_nearest(
            rel_relev_pol[["ID", "geometry"]],
            red_hidro_reg_m[["NOMBRE", "TIPO", "geometry"]],
            how="left",
            distance_col="dist_cauce_m",
        ).drop_duplicates(subset=["ID"])[["ID", "dist_cauce_m", "NOMBRE"]].rename(columns={"NOMBRE": "cauce_cercano"})
    else:
        red_hidro_reg_m = red_hidro_m
        cauce_join = pd.DataFrame({"ID": rel_relev_pol["ID"], "dist_cauce_m": pd.NA, "cauce_cercano": None})

    # Unir atributos enriquecidos a los depósitos del mapa
    ids_mapa = set(rel_pol_m.loc[rel_pol_m["en_region"] | rel_pol_m["incide_10km_region"], "ID"])
    relaves_mapa_wgs = rel_pts[rel_pts["ID"].isin(ids_mapa)].copy()
    relaves_mapa_wgs["es_region_vecina"] = relaves_mapa_wgs["CUT_REG"] != reg_str
    relaves_mapa_wgs = relaves_mapa_wgs.merge(gq_agg, on="ID", how="left").merge(cauce_join, on="ID", how="left")
    relaves_mapa_wgs["n_muestras_gq"] = relaves_mapa_wgs["n_muestras_gq"].fillna(0).astype(int)
    relaves_mapa_wgs["cerca_cauce_500m"] = relaves_mapa_wgs["dist_cauce_m"].fillna(9e9) <= UMBRAL_CAUCE_M

    # Guardar tabla de depósitos enriquecidos (Fase 1)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cols_rel_csv = [
        "ID", "REGION", "PROVINCIA", "COMUNA", "CUT_REG", "CUT_COM", "es_region_vecina",
        "NOMBRE_EMPRESA_O_PRODUCTOR_MINE", "NOMBRE_FAENA", "NOMBRE_INSTALACION",
        "ESTADO_INSTALACION_2026", "estado_grupo", "TIPO_DEPOSITO", "RECURSO",
        "METODO_CONSTRUCTIVO_MURO", "muro_aguas_arriba", "TONELAJE_AUTORIZADO",
        "VOL_AUTORIZADO", "RES_PDC_APRUEBA", "sin_plan_cierre",
        "dist_cauce_m", "cerca_cauce_500m", "cauce_cercano",
        "n_muestras_gq", "as_max_mgkg", "as_med_mgkg", "pb_max_mgkg", "cd_max_mgkg",
        "hg_max_mgkg", "cu_max_mgkg", "zn_max_mgkg", "s_max_pct", "LATITUD", "LONGITUD",
    ]
    rel_csv_path = OUTPUT_DIR / f"{slug}_relaves_enriquecidos_fase1.csv"
    relaves_mapa_wgs[cols_rel_csv].sort_values(["es_region_vecina", "COMUNA", "ID"]).to_csv(
        rel_csv_path, index=False, encoding="utf-8-sig"
    )
    print(f"[CSV RELAVES GUARDADO] {rel_csv_path} ({len(relaves_mapa_wgs)} depósitos)")

    # 5. Cruce espacial con población total, vulnerable, agua local y muro aguas arriba
    num_cols_manz = [
        "n_per", "n_edad_0_5", "n_edad_6_13", "n_edad_60_mas",
        "denominador_fuente_agua", "n_fuente_agua_publica",
        "n_fuente_agua_pozo", "n_fuente_agua_camion", "n_fuente_agua_rio",
    ]
    for c in num_cols_manz:
        manz_m[c] = manz_m[c].fillna(0).astype(int)
        comunas_m[c] = comunas_m[c].fillna(0).astype(int)

    manz_m["n_ninos_0_13"] = manz_m["n_edad_0_5"] + manz_m["n_edad_6_13"]
    manz_m["n_vuln"] = manz_m["n_ninos_0_13"] + manz_m["n_edad_60_mas"]
    manz_m["n_viv_agua_local"] = manz_m["n_fuente_agua_pozo"] + manz_m["n_fuente_agua_rio"]
    manz_m["area_m2"] = manz_m.geometry.area
    rep_pts_m = manz_m.geometry.representative_point()

    buffers_wgs_geojson: dict[int, dict] = {}
    buffers_poly: dict[int, object] = {}

    for r in RADIOS_KM:
        r_m = r * 1000
        buf_poly = union_geoms(rel_relev_pol.geometry.buffer(r_m))
        buffers_poly[r] = buf_poly
        buf_vis = gpd.GeoSeries([buf_poly.intersection(reg_union_m.buffer(1000))], crs=crs_m).simplify(150).to_crs("EPSG:4326")
        buffers_wgs_geojson[r] = json.loads(buf_vis.to_json())

        # Método principal (todos los relaves vigentes)
        in_main = rep_pts_m.intersects(buf_poly)
        manz_m[f"pob_main_{r}km"] = manz_m["n_per"].where(in_main, 0)
        manz_m[f"ninos_0_13_{r}km"] = manz_m["n_ninos_0_13"].where(in_main, 0)
        manz_m[f"mayores_60_{r}km"] = manz_m["n_edad_60_mas"].where(in_main, 0)
        manz_m[f"vuln_{r}km"] = manz_m["n_vuln"].where(in_main, 0)
        manz_m[f"viv_agua_local_{r}km"] = manz_m["n_viv_agua_local"].where(in_main, 0)
        manz_m[f"viv_agua_camion_{r}km"] = manz_m["n_fuente_agua_camion"].where(in_main, 0)

        # Solo relaves con muro AGUAS ARRIBA
        if len(rel_relev_aa_pol):
            buf_aa = union_geoms(rel_relev_aa_pol.geometry.buffer(r_m))
            in_aa = rep_pts_m.intersects(buf_aa)
            manz_m[f"pob_aa_{r}km"] = manz_m["n_per"].where(in_aa, 0)
        else:
            manz_m[f"pob_aa_{r}km"] = 0

        # Sensibilidad A: interpolación areal
        cand_idx = list(manz_m.sindex.query(buf_poly, predicate="intersects"))
        pob_areal = pd.Series(0.0, index=manz_m.index)
        if cand_idx:
            sub = manz_m.iloc[cand_idx]
            inter_area = sub.geometry.intersection(buf_poly).area
            frac = (inter_area / sub["area_m2"].replace(0, pd.NA)).fillna(0.0).clip(0.0, 1.0)
            pob_areal.iloc[cand_idx] = (sub["n_per"] * frac).values
        manz_m[f"pob_areal_{r}km"] = pob_areal

        # Sensibilidad B: distancia desde punto oficial del relave
        buf_pt = union_geoms(rel_relev_pts.geometry.buffer(r_m))
        in_pt = rep_pts_m.intersects(buf_pt)
        manz_m[f"pob_punto_relave_{r}km"] = manz_m["n_per"].where(in_pt, 0)

    # 6. Sistemas APR (MOP/DOH) y Áreas Protegidas SNASPE dentro de la región
    if len(apr_m_all):
        apr_reg_m = gpd.sjoin(apr_m_all, comunas_m[["CUT", "geometry"]], how="inner", predicate="within").drop(columns=["index_right"])
        apr_near = gpd.sjoin_nearest(
            apr_reg_m,
            rel_relev_pol[["ID", "NOMBRE_INSTALACION", "geometry"]].rename(columns={"ID": "relave_cercano_id", "NOMBRE_INSTALACION": "relave_cercano_nombre"}),
            how="left",
            distance_col="dist_relave_m",
        ).drop_duplicates(subset=["OBJECTID"])
        apr_reg_wgs = apr_near.to_crs("EPSG:4326")
    else:
        apr_near = gpd.GeoDataFrame(columns=["CUT", "BENEF_EST", "dist_relave_m"], crs=crs_m)
        apr_reg_wgs = apr_near

    if len(snaspe_m_all):
        snaspe_reg_m = snaspe_m_all[snaspe_m_all.geometry.intersects(reg_union_m)].copy()
        if len(snaspe_reg_m):
            snaspe_near = gpd.sjoin_nearest(
                snaspe_reg_m,
                rel_relev_pol[["ID", "NOMBRE_INSTALACION", "geometry"]].rename(columns={"ID": "relave_cercano_id", "NOMBRE_INSTALACION": "relave_cercano_nombre"}),
                how="left",
                distance_col="dist_relave_m",
            ).drop_duplicates(subset=["OBJECTID"])
            snaspe_reg_wgs = snaspe_near.to_crs("EPSG:4326")
        else:
            snaspe_near = snaspe_reg_m
            snaspe_reg_wgs = snaspe_reg_m
    else:
        snaspe_near = gpd.GeoDataFrame(columns=["NOMBRE", "TIPO", "dist_relave_m"], crs=crs_m)
        snaspe_reg_wgs = snaspe_near

    # 7. Agregación por comuna y verificación cruzada con Excel D1
    d1_totales = cargar_totales_d1_excel(p_d1, cod_region)
    agg_dict = {
        "n_poligonos_censales": ("OBJECTID", "count"),
        "poblacion_manz_ent": ("n_per", "sum"),
        "pob_vuln_manz_ent": ("n_vuln", "sum"),
        "viv_agua_local_manz_ent": ("n_viv_agua_local", "sum"),
    }
    for r in RADIOS_KM:
        agg_dict[f"pob_cercana_{r}km"] = (f"pob_main_{r}km", "sum")
        agg_dict[f"pob_ninos_0_13_cercana_{r}km"] = (f"ninos_0_13_{r}km", "sum")
        agg_dict[f"pob_mayores_60_cercana_{r}km"] = (f"mayores_60_{r}km", "sum")
        agg_dict[f"pob_vuln_cercana_{r}km"] = (f"vuln_{r}km", "sum")
        agg_dict[f"viv_agua_local_cercana_{r}km"] = (f"viv_agua_local_{r}km", "sum")
        agg_dict[f"viv_agua_camion_cercana_{r}km"] = (f"viv_agua_camion_{r}km", "sum")
        agg_dict[f"pob_aguas_arriba_{r}km"] = (f"pob_aa_{r}km", "sum")
        agg_dict[f"pob_areal_{r}km"] = (f"pob_areal_{r}km", "sum")
        agg_dict[f"pob_punto_relave_{r}km"] = (f"pob_punto_relave_{r}km", "sum")
    manz_agg = manz_m.groupby("CUT").agg(**agg_dict).reset_index()

    rel_reg_enr = relaves_mapa_wgs[~relaves_mapa_wgs["es_region_vecina"]].copy()
    rel_reg_enr["CUT_INT"] = rel_reg_enr["CUT_COM"].astype(int)

    filas_comunas = []
    for _, crow in comunas_m.sort_values("CUT").iterrows():
        cut = int(crow["CUT"])
        com_geom = crow.geometry
        sub_r = rel_reg_enr[rel_reg_enr["CUT_INT"] == cut]
        n_inf_10 = int(rel_relev_pol.geometry.intersects(com_geom.buffer(10000)).sum())

        sub_apr = apr_near[apr_near["CUT"] == cut] if len(apr_near) else apr_near
        d1_info = d1_totales.get(cut, {})
        pob_d1 = d1_info.get("poblacion_d1")
        pob_ine = int(crow["n_per"])
        pob_vuln_ine = int(crow["n_edad_0_5"] + crow["n_edad_6_13"] + crow["n_edad_60_mas"])
        viv_loc_ine = int(crow["n_fuente_agua_pozo"] + crow["n_fuente_agua_rio"])

        m_row = manz_agg[manz_agg["CUT"] == cut].iloc[0]
        pob_manz = int(m_row["poblacion_manz_ent"])
        brecha = pob_ine - pob_manz

        rec = {
            "cut": cut,
            "region": reg_info["nombre"],
            "provincia": str(crow["PROVINCIA"]),
            "comuna": str(crow["COMUNA"]),
            "poblacion_total_ine": pob_ine,
            "poblacion_excel_d1": pob_d1,
            "diff_comunal_vs_d1": (pob_ine - pob_d1) if pob_d1 is not None else None,
            "poblacion_manz_ent": pob_manz,
            "poblacion_no_asignada_manz_ent": brecha,
            "pct_no_asignada_manz_ent": round(brecha / pob_ine * 100.0, 2) if pob_ine else 0.0,
            "pob_vuln_total_ine": pob_vuln_ine,
            "viv_agua_local_total_ine": viv_loc_ine,
            "n_poligonos_censales": int(m_row["n_poligonos_censales"]),
            "n_relaves_en_comuna": int(len(sub_r)),
            "n_relaves_activo": int((sub_r["estado_grupo"] == "Activo").sum()),
            "n_relaves_inactivo": int((sub_r["estado_grupo"] == "Inactivo").sum()),
            "n_relaves_abandonado": int((sub_r["estado_grupo"] == "Abandonado").sum()),
            "n_relaves_en_const_o_rev": int((sub_r["estado_grupo"] == "En construcción / En revisión").sum()),
            "n_relaves_aguas_arriba": int(sub_r["muro_aguas_arriba"].sum()),
            "n_relaves_sin_pdc": int(sub_r["sin_plan_cierre"].sum()),
            "n_relaves_cauce_500m": int(sub_r["cerca_cauce_500m"].sum()),
            "n_relaves_con_gq": int((sub_r["n_muestras_gq"] > 0).sum()),
            "as_max_comuna_mgkg": round(float(sub_r["as_max_mgkg"].max()), 2) if sub_r["as_max_mgkg"].notna().any() else None,
            "pb_max_comuna_mgkg": round(float(sub_r["pb_max_mgkg"].max()), 2) if sub_r["pb_max_mgkg"].notna().any() else None,
            "s_max_comuna_pct": round(float(sub_r["s_max_pct"].max()), 2) if sub_r["s_max_pct"].notna().any() else None,
            "n_relaves_influencia_10km": n_inf_10,
            "n_apr_comuna": int(len(sub_apr)),
        }
        for r in RADIOS_KM:
            p_main = int(m_row[f"pob_cercana_{r}km"])
            p_vuln = int(m_row[f"pob_vuln_cercana_{r}km"])
            p_ninos = int(m_row[f"pob_ninos_0_13_cercana_{r}km"])
            p_may = int(m_row[f"pob_mayores_60_cercana_{r}km"])
            v_loc = int(m_row[f"viv_agua_local_cercana_{r}km"])
            v_cam = int(m_row[f"viv_agua_camion_cercana_{r}km"])
            p_aa = int(m_row[f"pob_aguas_arriba_{r}km"])
            p_areal = round(float(m_row[f"pob_areal_{r}km"]), 1)
            p_pt = int(m_row[f"pob_punto_relave_{r}km"])
            apr_r = sub_apr[sub_apr["dist_relave_m"] <= r * 1000] if len(sub_apr) else sub_apr

            rec[f"pob_cercana_{r}km"] = p_main
            rec[f"pct_cercana_{r}km"] = round(p_main / pob_ine * 100.0, 2) if pob_ine else 0.0
            rec[f"pct_cercana_{r}km_sobre_georef"] = round(p_main / pob_manz * 100.0, 2) if pob_manz else 0.0
            rec[f"pob_ninos_0_13_cercana_{r}km"] = p_ninos
            rec[f"pob_mayores_60_cercana_{r}km"] = p_may
            rec[f"pob_vuln_cercana_{r}km"] = p_vuln
            rec[f"pct_vuln_cercana_{r}km"] = round(p_vuln / pob_vuln_ine * 100.0, 2) if pob_vuln_ine else 0.0
            rec[f"viv_agua_local_cercana_{r}km"] = v_loc
            rec[f"pct_viv_agua_local_cercana_{r}km"] = round(v_loc / viv_loc_ine * 100.0, 2) if viv_loc_ine else 0.0
            rec[f"viv_agua_camion_cercana_{r}km"] = v_cam
            rec[f"pob_aguas_arriba_{r}km"] = p_aa
            rec[f"pct_aguas_arriba_{r}km"] = round(p_aa / pob_ine * 100.0, 2) if pob_ine else 0.0
            rec[f"n_apr_cercanos_{r}km"] = int(len(apr_r))
            rec[f"benef_apr_cercanos_{r}km"] = int(apr_r["BENEF_EST"].fillna(0).sum()) if len(apr_r) else 0
            rec[f"sens_areal_pob_{r}km"] = p_areal
            rec[f"sens_areal_pct_{r}km"] = round(p_areal / pob_ine * 100.0, 2) if pob_ine else 0.0
            rec[f"sens_punto_relave_pob_{r}km"] = p_pt
            rec[f"sens_punto_relave_pct_{r}km"] = round(p_pt / pob_ine * 100.0, 2) if pob_ine else 0.0
        filas_comunas.append(rec)

    df_comunas = pd.DataFrame(filas_comunas)

    # Resumen regional
    tot_ine = int(df_comunas["poblacion_total_ine"].sum())
    tot_d1 = int(df_comunas["poblacion_excel_d1"].sum())
    tot_manz = int(df_comunas["poblacion_manz_ent"].sum())
    tot_vuln = int(df_comunas["pob_vuln_total_ine"].sum())
    tot_viv_loc = int(df_comunas["viv_agua_local_total_ine"].sum())

    snaspe_cerca = []
    if len(snaspe_near):
        for _, srow in snaspe_near.sort_values("dist_relave_m").iterrows():
            if pd.notna(srow["dist_relave_m"]) and srow["dist_relave_m"] <= 10000:
                snaspe_cerca.append({
                    "nombre": str(srow.get("NOMBRE")),
                    "tipo": str(srow.get("TIPO")),
                    "dist_relave_m": round(float(srow["dist_relave_m"]), 1),
                    "relave_cercano": str(srow.get("relave_cercano_nombre")),
                })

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
        "pob_vuln_total_ine": tot_vuln,
        "viv_agua_local_total_ine": tot_viv_loc,
        "n_relaves_nacional_bruto": int(len(rel_pts_all)),
        "n_relaves_eliminados_nacional": excl_nac,
        "n_relaves_eliminados_region": excl_reg,
        "n_relaves_en_region": int(df_comunas["n_relaves_en_comuna"].sum()),
        "n_relaves_aguas_arriba": int(df_comunas["n_relaves_aguas_arriba"].sum()),
        "n_relaves_sin_pdc": int(df_comunas["n_relaves_sin_pdc"].sum()),
        "n_relaves_cauce_500m": int(df_comunas["n_relaves_cauce_500m"].sum()),
        "n_relaves_con_gq": int(df_comunas["n_relaves_con_gq"].sum()),
        "n_relaves_vecinos_10km": int(len(vecinos_influyentes)),
        "n_apr_region": int(df_comunas["n_apr_comuna"].sum()),
        "n_snaspe_region": int(len(snaspe_reg_wgs)),
        "snaspe_dentro_10km": snaspe_cerca,
        "vecinos_influyentes_detalle": vecinos_influyentes[
            ["ID", "REGION", "COMUNA", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "ESTADO_INSTALACION_2026"]
        ].to_dict(orient="records"),
    }
    for r in RADIOS_KM:
        pm = int(df_comunas[f"pob_cercana_{r}km"].sum())
        pv = int(df_comunas[f"pob_vuln_cercana_{r}km"].sum())
        vl = int(df_comunas[f"viv_agua_local_cercana_{r}km"].sum())
        paa = int(df_comunas[f"pob_aguas_arriba_{r}km"].sum())
        pa = round(float(df_comunas[f"sens_areal_pob_{r}km"].sum()), 1)
        pp = int(df_comunas[f"sens_punto_relave_pob_{r}km"].sum())
        resumen_regional[f"pob_cercana_{r}km"] = pm
        resumen_regional[f"pct_cercana_{r}km"] = round(pm / tot_ine * 100.0, 2)
        resumen_regional[f"pob_vuln_cercana_{r}km"] = pv
        resumen_regional[f"pct_vuln_cercana_{r}km"] = round(pv / tot_vuln * 100.0, 2) if tot_vuln else 0.0
        resumen_regional[f"viv_agua_local_cercana_{r}km"] = vl
        resumen_regional[f"pct_viv_agua_local_cercana_{r}km"] = round(vl / tot_viv_loc * 100.0, 2) if tot_viv_loc else 0.0
        resumen_regional[f"pob_aguas_arriba_{r}km"] = paa
        resumen_regional[f"pct_aguas_arriba_{r}km"] = round(paa / tot_ine * 100.0, 2)
        resumen_regional[f"n_apr_cercanos_{r}km"] = int(df_comunas[f"n_apr_cercanos_{r}km"].sum())
        resumen_regional[f"benef_apr_cercanos_{r}km"] = int(df_comunas[f"benef_apr_cercanos_{r}km"].sum())
        resumen_regional[f"sens_areal_pob_{r}km"] = pa
        resumen_regional[f"sens_areal_pct_{r}km"] = round(pa / tot_ine * 100.0, 2)
        resumen_regional[f"sens_punto_relave_pob_{r}km"] = pp
        resumen_regional[f"sens_punto_relave_pct_{r}km"] = round(pp / tot_ine * 100.0, 2)

    verif_3_dist = verificar_tres_distancias_manuales(manz_m, rel_relev_pol, rel_relev_pts, cod_region, crs_m)

    # 8. Exportar CSV comunal y auditoría JSON
    csv_path = OUTPUT_DIR / f"{slug}_relaves_poblacion_comunal.csv"
    df_comunas.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"[CSV COMUNAL GUARDADO] {csv_path}")

    audit = {
        "resumen_regional": resumen_regional,
        "verificacion_chile": verif_chile,
        "verificacion_3_distancias": verif_3_dist,
        "metadatos_archivos": {
            "relaves_puntos": leer_metadata_geojson(p_rel_pts),
            "relaves_poligonos": leer_metadata_geojson(p_rel_pol),
            "relaves_geoquimica": leer_metadata_geojson(p_rel_gq),
            "manzanas_entidades": leer_metadata_geojson(p_manz),
            "comunas": leer_metadata_geojson(p_com),
            "red_hidrografica": leer_metadata_geojson(p_hidro),
            "apr_doh": leer_metadata_geojson(p_apr),
            "snaspe": leer_metadata_geojson(p_snaspe),
        },
        "tabla_comunal": df_comunas.to_dict(orient="records"),
    }
    audit_path = OUTPUT_DIR / f"{slug}_verificacion_y_sensibilidad.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[AUDITORÍA GUARDADA] {audit_path}")

    # 9. Generar mapa web Folium (en la raíz: index.html para Coquimbo y <slug>.html para otras regiones)
    comunas_merge = comunas.merge(df_comunas, left_on="CUT", right_on="cut", how="left")
    red_hidro_wgs = red_hidro_reg_m.to_crs("EPSG:4326") if len(red_hidro_reg_m) else red_hidro
    html_path = BASE_DIR / archivo_html_region(cod_region)
    generar_mapa_folium(
        comunas_wgs=comunas_merge,
        relaves_mapa_wgs=relaves_mapa_wgs,
        buffers_wgs=buffers_wgs_geojson,
        red_hidro_wgs=red_hidro_wgs,
        apr_wgs=apr_reg_wgs,
        snaspe_wgs=snaspe_reg_wgs,
        resumen_regional=resumen_regional,
        reg_info=reg_info,
        cod_region=cod_region,
        regiones_nav=regiones_nav,
        out_html=html_path,
    )

    print("\n=== RESUMEN REGIONAL FASE 1 ===")
    print(f"Población oficial INE (Comunal / D1): {tot_ine:,} / {tot_d1:,} (diff={tot_ine - tot_d1})")
    print(f"Relaves en región: {resumen_regional['n_relaves_en_region']} | Aguas arriba: {resumen_regional['n_relaves_aguas_arriba']} | Sin PDC: {resumen_regional['n_relaves_sin_pdc']} | A <=500m cauce: {resumen_regional['n_relaves_cauce_500m']} | Con GQ: {resumen_regional['n_relaves_con_gq']}")
    print(f"APR en región: {resumen_regional['n_apr_region']} | SNASPE en región: {resumen_regional['n_snaspe_region']} (<=10 km: {len(snaspe_cerca)})")
    for r in RADIOS_KM:
        print(
            f"  {r:2d} km | Total: {resumen_regional[f'pob_cercana_{r}km']:>7,} ({resumen_regional[f'pct_cercana_{r}km']:5.2f}%) "
            f"| Vuln: {resumen_regional[f'pob_vuln_cercana_{r}km']:>7,} ({resumen_regional[f'pct_vuln_cercana_{r}km']:5.2f}%) "
            f"| Viv.agua: {resumen_regional[f'viv_agua_local_cercana_{r}km']:>5,} ({resumen_regional[f'pct_viv_agua_local_cercana_{r}km']:5.2f}%) "
            f"| Ag.Arriba: {resumen_regional[f'pob_aguas_arriba_{r}km']:>7,} ({resumen_regional[f'pct_aguas_arriba_{r}km']:5.2f}%) "
            f"| APR: {resumen_regional[f'n_apr_cercanos_{r}km']:>3d}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Procesa cercanía + Fase 1 ambiental y genera mapa Folium.")
    parser.add_argument("--region", type=int, default=4, help="Código numérico de región INE (default: 4 = Coquimbo)")
    parser.add_argument(
        "--nav-regiones",
        type=str,
        default="1,2,3,4,5,13,6,7,11",
        help="Lista de códigos de regiones separadas por coma para el selector web",
    )
    args = parser.parse_args()
    nav = [int(x.strip()) for x in args.nav_regiones.split(",") if x.strip()]
    procesar_region(args.region, regiones_nav=nav)


if __name__ == "__main__":
    main()
