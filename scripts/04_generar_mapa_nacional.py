"""Genera el Mapa Web Interactivo Nacional (16 regiones, 345 comunas, 828 depósitos vigentes)
y la consolidación nacional completa (CSV + comparativa.html).

Permite seleccionar:
  - Todo Chile (16 regiones)
  - Solo regiones con relaves (9)
  - Macrozonas (Norte Grande, Norte Chico, Zona Central, Sur y Austral)
  - Cualquier combinación libre de regiones mediante checkboxes individuales

Uso:
    python scripts/04_generar_mapa_nacional.py
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

import folium
import geopandas as gpd
import openpyxl
import pandas as pd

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

# Orden geográfico Norte -> Sur de las 16 regiones de Chile
ORDEN_NORTE_SUR = [15, 1, 2, 3, 4, 5, 13, 6, 7, 16, 8, 9, 14, 10, 11, 12]

# Regiones con presencia de depósitos de relaves (propias o dentro de 15 km)
REGIONES_CON_RELAVES = [1, 2, 3, 4, 5, 13, 6, 7, 11]

MACROZONAS = [
    {"id": "todo", "label": "Todo Chile (16)", "regiones": ORDEN_NORTE_SUR},
    {"id": "relaves", "label": "Con relaves (9)", "regiones": REGIONES_CON_RELAVES},
    {"id": "norte_grande", "label": "Norte Grande", "regiones": [15, 1, 2]},
    {"id": "norte_chico", "label": "Norte Chico", "regiones": [3, 4]},
    {"id": "central", "label": "Zona Central", "regiones": [5, 13, 6, 7]},
    {"id": "sur_austral", "label": "Sur y Austral", "regiones": [16, 8, 9, 14, 10, 11, 12]},
]

NOMBRES_CORTOS = {
    15: "Arica y Parinacota",
    1: "Tarapacá",
    2: "Antofagasta",
    3: "Atacama",
    4: "Coquimbo",
    5: "Valparaíso",
    13: "Metropolitana",
    6: "O'Higgins",
    7: "Maule",
    16: "Ñuble",
    8: "Biobío",
    9: "La Araucanía",
    14: "Los Ríos",
    10: "Los Lagos",
    11: "Aysén",
    12: "Magallanes",
}

CLASES_COROPLETA = [
    (0.0, 0.0, "#F8FAFC", "0 %"),
    (0.0001, 5.0, "#E0ECF4", ">0 % – 5 %"),
    (5.0, 15.0, "#BFD3E6", "5 % – 15 %"),
    (15.0, 35.0, "#8C96C6", "15 % – 35 %"),
    (35.0, 60.0, "#4D69A8", "35 % – 60 %"),
    (60.0, 100.1, "#1D356B", ">60 %"),
]


def fmt_int(n: float | int) -> str:
    if pd.isna(n):
        return "0"
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_pct(x: float) -> str:
    if pd.isna(x):
        return "0,00 %"
    return f"{float(x):.2f} %".replace(".", ",")


def redondear_coords(obj, ndigits: int = 4):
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


def cargar_d1_nacional(excel_path: Path) -> dict[int, int]:
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb["2"]
    d1 = {}
    for row in ws.iter_rows(values_only=True):
        if row and isinstance(row[0], int) and row[0] > 0:
            d1[int(row[4])] = int(row[6])
    wb.close()
    return d1


def construir_tabla_region_sin_relaves(cod: int, com_chile: gpd.GeoDataFrame, d1: dict[int, int]) -> pd.DataFrame:
    sub = com_chile[com_chile["COD_REGION"] == cod].sort_values("CUT")
    reg_nom = REGIONES_CHILE[cod]["nombre"]
    filas = []
    for _, row in sub.iterrows():
        cut = int(row["CUT"])
        pob_ine = int(row["n_per"] or 0)
        pob_d1 = d1.get(cut, pob_ine)
        pob_vuln = int((row["n_edad_0_5"] or 0) + (row["n_edad_6_13"] or 0) + (row["n_edad_60_mas"] or 0))
        viv_loc = int((row["n_fuente_agua_pozo"] or 0) + (row["n_fuente_agua_rio"] or 0))
        rec = {
            "cod_region": cod,
            "cut": cut,
            "region": reg_nom,
            "provincia": str(row["PROVINCIA"]),
            "comuna": str(row["COMUNA"]),
            "poblacion_total_ine": pob_ine,
            "poblacion_excel_d1": pob_d1,
            "diff_comunal_vs_d1": pob_ine - pob_d1,
            "poblacion_manz_ent": pob_ine,
            "poblacion_no_asignada_manz_ent": 0,
            "pct_no_asignada_manz_ent": 0.0,
            "pob_vuln_total_ine": pob_vuln,
            "viv_agua_local_total_ine": viv_loc,
            "n_poligonos_censales": 0,
            "n_relaves_en_comuna": 0,
            "n_relaves_activo": 0,
            "n_relaves_inactivo": 0,
            "n_relaves_abandonado": 0,
            "n_relaves_en_const_o_rev": 0,
            "n_relaves_aguas_arriba": 0,
            "n_relaves_sin_pdc": 0,
            "n_relaves_cauce_500m": 0,
            "n_relaves_con_gq": 0,
            "as_max_comuna_mgkg": None,
            "pb_max_comuna_mgkg": None,
            "s_max_comuna_pct": None,
            "n_relaves_influencia_10km": 0,
            "n_apr_comuna": 0,
        }
        for r in RADIOS_KM:
            rec[f"pob_cercana_{r}km"] = 0
            rec[f"pct_cercana_{r}km"] = 0.0
            rec[f"pct_cercana_{r}km_sobre_georef"] = 0.0
            rec[f"pob_ninos_0_13_cercana_{r}km"] = 0
            rec[f"pob_mayores_60_cercana_{r}km"] = 0
            rec[f"pob_vuln_cercana_{r}km"] = 0
            rec[f"pct_vuln_cercana_{r}km"] = 0.0
            rec[f"viv_agua_local_cercana_{r}km"] = 0
            rec[f"pct_viv_agua_local_cercana_{r}km"] = 0.0
            rec[f"viv_agua_camion_cercana_{r}km"] = 0
            rec[f"pob_aguas_arriba_{r}km"] = 0
            rec[f"pct_aguas_arriba_{r}km"] = 0.0
            rec[f"n_apr_cercanos_{r}km"] = 0
            rec[f"benef_apr_cercanos_{r}km"] = 0
            rec[f"sens_areal_pob_{r}km"] = 0.0
            rec[f"sens_areal_pct_{r}km"] = 0.0
            rec[f"sens_punto_relave_pob_{r}km"] = 0
            rec[f"sens_punto_relave_pct_{r}km"] = 0.0
        filas.append(rec)
    return pd.DataFrame(filas)


def generar_nacional() -> None:
    com_nat_path = DATA_RAW_DIR / "ine_censo2024_comunas_chile_simp.geojson"
    if not com_nat_path.exists():
        raise FileNotFoundError(f"Falta {com_nat_path}. Ejecuta scripts/01_descargar_datos.py --nacional-comunas")

    com_chile = gpd.read_file(com_nat_path)
    d1 = cargar_d1_nacional(DATA_RAW_DIR / FUENTES_OFICIALES["excel_d1"]["archivo"])

    # 1. Consolidar las 16 regiones (345 comunas) y los 828 depósitos vigentes
    dfs_com = []
    dfs_rel = []
    resumenes_reg = []

    for cod in ORDEN_NORTE_SUR:
        slug = REGIONES_CHILE[cod]["slug"]
        p_com = OUTPUT_DIR / f"{slug}_relaves_poblacion_comunal.csv"
        p_rel = OUTPUT_DIR / f"{slug}_relaves_enriquecidos_fase1.csv"
        p_aud = OUTPUT_DIR / f"{slug}_verificacion_y_sensibilidad.json"

        if p_com.exists() and p_aud.exists():
            df_c = pd.read_csv(p_com)
            if "cod_region" not in df_c.columns:
                df_c.insert(0, "cod_region", cod)
            dfs_com.append(df_c)
            if p_rel.exists():
                df_r = pd.read_csv(p_rel)
                dfs_rel.append(df_r[df_r["es_region_vecina"] == False].copy())  # noqa: E712
            aud = json.loads(p_aud.read_text(encoding="utf-8"))
            res = aud["resumen_regional"]
            res["tiene_mapa_detalle"] = (BASE_DIR / f"{slug}.html").exists()
            resumenes_reg.append(res)
        else:
            # Región verificada con 0 depósitos propios y 0 dentro de 15 km
            df_c = construir_tabla_region_sin_relaves(cod, com_chile, d1)
            dfs_com.append(df_c)
            pob_t = int(df_c["poblacion_total_ine"].sum())
            pob_v = int(df_c["pob_vuln_total_ine"].sum())
            viv_l = int(df_c["viv_agua_local_total_ine"].sum())
            res_zero = {
                "region": REGIONES_CHILE[cod]["nombre"],
                "cod_region": cod,
                "crs_metrico": REGIONES_CHILE[cod]["crs_metrico"],
                "poblacion_total_ine": pob_t,
                "pob_vuln_total_ine": pob_v,
                "viv_agua_local_total_ine": viv_l,
                "n_relaves_en_region": 0,
                "n_relaves_aguas_arriba": 0,
                "n_relaves_sin_pdc": 0,
                "n_relaves_cauce_500m": 0,
                "n_relaves_con_gq": 0,
                "n_apr_region": 0,
                "tiene_mapa_detalle": False,
            }
            for r in RADIOS_KM:
                res_zero[f"pob_cercana_{r}km"] = 0
                res_zero[f"pct_cercana_{r}km"] = 0.0
                res_zero[f"pob_vuln_cercana_{r}km"] = 0
                res_zero[f"pct_vuln_cercana_{r}km"] = 0.0
                res_zero[f"viv_agua_local_cercana_{r}km"] = 0
                res_zero[f"pct_viv_agua_local_cercana_{r}km"] = 0.0
                res_zero[f"pob_aguas_arriba_{r}km"] = 0
                res_zero[f"pct_aguas_arriba_{r}km"] = 0.0
                res_zero[f"n_apr_cercanos_{r}km"] = 0
                res_zero[f"benef_apr_cercanos_{r}km"] = 0
            resumenes_reg.append(res_zero)

    df_com_all = pd.concat(dfs_com, ignore_index=True)
    df_rel_all = pd.concat(dfs_rel, ignore_index=True).drop_duplicates(subset=["ID"])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_com_csv = OUTPUT_DIR / "consolidado_relaves_poblacion_comunal.csv"
    out_rel_csv = OUTPUT_DIR / "consolidado_relaves_enriquecidos_fase1.csv"
    df_com_all.to_csv(out_com_csv, index=False, encoding="utf-8-sig")
    df_rel_all.to_csv(out_rel_csv, index=False, encoding="utf-8-sig")
    print(f"[CSV NACIONAL COMUNAL] {out_com_csv} ({len(df_com_all)} comunas)")
    print(f"[CSV NACIONAL RELAVES] {out_rel_csv} ({len(df_rel_all)} depósitos únicos)")

    # 2. Preparar geometrías compactas para el Mapa Nacional Interactivo (index.html)
    com_merge = com_chile[["CUT", "geometry"]].merge(df_com_all, left_on="CUT", right_on="cut", how="inner")
    com_merge["comuna_titulo"] = com_merge["comuna"].astype(str).str.title()
    com_merge["prov_titulo"] = com_merge["provincia"].astype(str).str.title()
    # Simplificación suave + filtrado de microislotes australes (<0.0003 deg2) SOLO para aligerar visualización web móvil
    from shapely.geometry import MultiPolygon

    def simplificar_visual(geom):
        g = geom.simplify(0.0045, preserve_topology=True)
        if isinstance(g, MultiPolygon) and len(g.geoms) > 1:
            grandes = [p for p in g.geoms if p.area >= 0.0003]
            if grandes:
                return MultiPolygon(grandes) if len(grandes) > 1 else grandes[0]
            # Si todos son pequeños (comuna insular pequeña), conservar el mayor
            return max(g.geoms, key=lambda p: p.area)
        return g

    com_merge["geometry"] = com_merge.geometry.apply(simplificar_visual)

    # Bounding boxes continentales por región (para fitBounds inteligente al cambiar de grupo)
    reg_bounds = {}
    for cod in ORDEN_NORTE_SUR:
        sub_g = com_merge[com_merge["cod_region"] == cod]
        sub_cont = sub_g[sub_g.geometry.bounds["maxx"] > -76.5]
        b = (sub_cont if len(sub_cont) else sub_g).total_bounds
        reg_bounds[str(cod)] = [round(float(b[1]), 4), round(float(b[0]), 4), round(float(b[3]), 4), round(float(b[2]), 4)]

    # Propiedades compactas de comunas (popup se arma dinámicamente en JS -> ahorra >1 MB!)
    props_com_keep = [
        "cod_region", "cut", "comuna_titulo", "prov_titulo",
        "poblacion_total_ine", "pob_vuln_total_ine", "viv_agua_local_total_ine",
        "pct_no_asignada_manz_ent",
        "n_relaves_en_comuna", "n_relaves_activo", "n_relaves_inactivo",
        "n_relaves_abandonado", "n_relaves_en_const_o_rev",
        "n_relaves_aguas_arriba", "n_relaves_sin_pdc", "n_relaves_cauce_500m", "n_relaves_con_gq",
        "n_apr_comuna", "n_apr_cercanos_5km",
        "geometry",
    ]
    for r in RADIOS_KM:
        props_com_keep.extend([
            f"pob_cercana_{r}km", f"pct_cercana_{r}km",
            f"pob_vuln_cercana_{r}km", f"pct_vuln_cercana_{r}km",
            f"viv_agua_local_cercana_{r}km", f"pct_viv_agua_local_cercana_{r}km",
            f"pob_aguas_arriba_{r}km", f"pct_aguas_arriba_{r}km",
        ])
    com_geojson_dict = redondear_coords(json.loads(com_merge[props_com_keep].to_json()), ndigits=4)

    # 3. Array compacto de los 828 depósitos vigentes (renderizados en Canvas + filtro en vivo por región y estado!)
    rel_records = []
    for _, r in df_rel_all.iterrows():
        rel_records.append({
            "id": str(r["ID"]),
            "reg": int(str(r["CUT_REG"]).strip()),
            "reg_nom": str(r["REGION"]),
            "com": str(r["COMUNA"]),
            "emp": str(r["NOMBRE_EMPRESA_O_PRODUCTOR_MINE"]) if pd.notna(r["NOMBRE_EMPRESA_O_PRODUCTOR_MINE"]) else "—",
            "fae": str(r["NOMBRE_FAENA"]) if pd.notna(r["NOMBRE_FAENA"]) else "—",
            "ins": str(r["NOMBRE_INSTALACION"]) if pd.notna(r["NOMBRE_INSTALACION"]) else "—",
            "est": str(r["ESTADO_INSTALACION_2026"]),
            "grp": str(r["estado_grupo"]),
            "tip": str(r["TIPO_DEPOSITO"]) if pd.notna(r["TIPO_DEPOSITO"]) else "Sin dato",
            "rec": str(r["RECURSO"]) if pd.notna(r["RECURSO"]) else "Sin dato",
            "mur": str(r["METODO_CONSTRUCTIVO_MURO"]) if pd.notna(r["METODO_CONSTRUCTIVO_MURO"]) else "Sin dato",
            "aa": bool(r["muro_aguas_arriba"]),
            "pdc": int(r["RES_PDC_APRUEBA"]) if pd.notna(r["RES_PDC_APRUEBA"]) else None,
            "ton": int(r["TONELAJE_AUTORIZADO"]) if pd.notna(r["TONELAJE_AUTORIZADO"]) else None,
            "dc": round(float(r["dist_cauce_m"]), 0) if pd.notna(r["dist_cauce_m"]) else None,
            "ngq": int(r["n_muestras_gq"] or 0),
            "as": round(float(r["as_max_mgkg"]), 1) if pd.notna(r["as_max_mgkg"]) else None,
            "pb": round(float(r["pb_max_mgkg"]), 1) if pd.notna(r["pb_max_mgkg"]) else None,
            "cd": round(float(r["cd_max_mgkg"]), 2) if pd.notna(r["cd_max_mgkg"]) else None,
            "hg": round(float(r["hg_max_mgkg"]), 2) if pd.notna(r["hg_max_mgkg"]) else None,
            "cu": round(float(r["cu_max_mgkg"]), 0) if pd.notna(r["cu_max_mgkg"]) else None,
            "s": round(float(r["s_max_pct"]), 2) if pd.notna(r["s_max_pct"]) else None,
            "lat": round(float(r["LATITUD"]), 5),
            "lon": round(float(r["LONGITUD"]), 5),
        })

    # 4. Capas ambientales nacionales opcionales: APR <= 10 km y buffers nacionales 1/5/10 km
    rel_pol_all = gpd.read_file(DATA_RAW_DIR / FUENTES_OFICIALES["relaves_poligonos"]["archivo"])
    rel_pol_all = rel_pol_all[~rel_pol_all["ESTADO_INSTALACION_2026"].astype(str).str.upper().isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pol_all["geometry"] = rel_pol_all.geometry.make_valid()
    rel_pol_3857 = rel_pol_all.to_crs("EPSG:3857")

    # Buffers nacionales simplificados para visualización opcional (nota: el cálculo exacto se hizo en UTM 19S/18S)
    bufs_nat = {}
    for r_km in RADIOS_KM:
        # Factor cos(-32°) ~ 0.848 en Mercator es solo visual; mejor generar buffers por hemisferio UTM 19S (norte) y 18S (sur)!
        norte = rel_pol_all[rel_pol_all["CUT_REG"].isin(["15", "01", "02", "03", "04", "05", "13", "06"])].to_crs("EPSG:32719")
        sur = rel_pol_all[~rel_pol_all["CUT_REG"].isin(["15", "01", "02", "03", "04", "05", "13", "06"])].to_crs("EPSG:32718")
        parts = []
        if len(norte):
            bn = gpd.GeoSeries([norte.geometry.buffer(r_km * 1000).union_all()], crs="EPSG:32719").simplify(250).to_crs("EPSG:4326")
            parts.append(bn.iloc[0])
        if len(sur):
            bs = gpd.GeoSeries([sur.geometry.buffer(r_km * 1000).union_all()], crs="EPSG:32718").simplify(250).to_crs("EPSG:4326")
            parts.append(bs.iloc[0])
        bufs_nat[r_km] = redondear_coords(json.loads(gpd.GeoSeries(parts, crs="EPSG:4326").to_json()), ndigits=4)

    # Recopilar APR a <= 10 km desde los archivos MOP ya descargados de las 9 regiones mineras
    apr_cerca_records = []
    seen_apr = set()
    for cod in REGIONES_CON_RELAVES:
        p_apr = DATA_RAW_DIR / FUENTES_OFICIALES["apr_doh"]["archivo_tpl"].format(cod=cod)
        p_com_raw = DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod)
        if not p_apr.exists() or not p_com_raw.exists():
            continue
        crs_m = REGIONES_CHILE[cod]["crs_metrico"]
        apr_g = gpd.read_file(p_apr).to_crs(crs_m)
        com_g = gpd.read_file(p_com_raw).to_crs(crs_m)
        if len(apr_g) == 0:
            continue
        apr_in = gpd.sjoin(apr_g, com_g[["CUT", "geometry"]], how="inner", predicate="within").drop(columns=["index_right"])
        if len(apr_in) == 0:
            continue
        rel_m = rel_pol_all.to_crs(crs_m)
        apr_n = gpd.sjoin_nearest(
            apr_in,
            rel_m[["ID", "NOMBRE_INSTALACION", "geometry"]].rename(columns={"NOMBRE_INSTALACION": "rel_nom"}),
            how="inner",
            max_distance=10000.0,
            distance_col="dist_m",
        ).drop_duplicates(subset=["OBJECTID"]).to_crs("EPSG:4326")
        for _, ar in apr_n.iterrows():
            key = (cod, int(ar["OBJECTID"]))
            if key in seen_apr:
                continue
            seen_apr.add(key)
            apr_cerca_records.append({
                "reg": cod,
                "nom": str(ar.get("NOMBRE_SSR") or "Sin nombre"),
                "com": str(ar.get("COMUNA") or "—"),
                "arr": int(ar["CANT_ARR"]) if pd.notna(ar.get("CANT_ARR")) else None,
                "ben": int(ar["BENEF_EST"]) if pd.notna(ar.get("BENEF_EST")) else None,
                "dkm": round(float(ar["dist_m"]) / 1000.0, 2),
                "rnom": str(ar.get("rel_nom") or "—"),
                "lat": round(float(ar.geometry.y), 5),
                "lon": round(float(ar.geometry.x), 5),
            })
    print(f"[APR CERCANOS <=10 KM] {len(apr_cerca_records)} sistemas en las 9 regiones")

    # 5. Construir Mapa Nacional Interactivo en Folium (index.html)
    m = folium.Map(
        location=[-31.5, -71.0],
        zoom_start=5,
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

    com_gj = folium.GeoJson(
        data=com_geojson_dict,
        name="Comunas de Chile",
        style_function=lambda _f: {
            "fillColor": "#F8FAFC",
            "color": "#475569",
            "weight": 0.9,
            "fillOpacity": 0.72,
        },
        highlight_function=lambda _f: {"weight": 2.4, "color": "#0F172A", "fillOpacity": 0.86},
    )
    com_gj.add_to(m)
    com_gj_var = com_gj.get_name()

    buffer_var_names = {}
    for r_km in RADIOS_KM:
        bfg = folium.FeatureGroup(name=f"Buffer nacional {r_km} km", show=False)
        folium.GeoJson(
            data=bufs_nat[r_km],
            style_function=lambda _f: {
                "fillColor": "#0F172A",
                "color": "#0F172A",
                "weight": 1.1,
                "dashArray": "4 4",
                "fillOpacity": 0.14,
            },
            interactive=False,
        ).add_to(bfg)
        bfg.add_to(m)
        buffer_var_names[str(r_km)] = bfg.get_name()

    # Conteo de relaves por región para el listado de checkboxes
    rel_cnt_reg = {cod: 0 for cod in ORDEN_NORTE_SUR}
    for rr in rel_records:
        rel_cnt_reg[rr["reg"]] = rel_cnt_reg.get(rr["reg"], 0) + 1

    # HTML de checkboxes de las 16 regiones (orden Norte -> Sur)
    reg_chk_html = ""
    for cod in ORDEN_NORTE_SUR:
        nom = html.escape(NOMBRES_CORTOS[cod])
        cnt = rel_cnt_reg[cod]
        slug = REGIONES_CHILE[cod]["slug"]
        has_det = (BASE_DIR / f"{slug}.html").exists()
        det_link = f"<a class='det-a' href='{slug}.html' title='Ver mapa regional detallado con Red Hidrográfica y SNASPE'>detalle</a>" if has_det else ""
        badge_cls = "chk-cnt" if cnt > 0 else "chk-cnt zero"
        reg_chk_html += (
            f"<div class='reg-row'>"
            f"<label class='reg-lbl'>"
            f"<input type='checkbox' class='reg-chk' value='{cod}' checked onchange='onRegToggle()' />"
            f"<span>{nom}</span>"
            f"</label>"
            f"{det_link}"
            f"<span class='{badge_cls}'>{cnt}</span>"
            f"</div>"
        )

    macro_btns_html = "".join(
        f"<button id='mz-{mz['id']}' class='mz-btn{' active' if mz['id']=='todo' else ''}' onclick=\"selectMacrozona('{mz['id']}')\">{html.escape(mz['label'])}</button>"
        for mz in MACROZONAS
    )

    estado_toggles_html = ""
    for idx, grp in enumerate(ORDEN_GRUPOS_ESTADO):
        sty = COLORES_ESTADO[grp]
        estado_toggles_html += (
            f"<label class='chk-row'>"
            f"<input type='checkbox' class='est-chk' data-grp='{html.escape(grp)}' checked onchange='refreshAll()' />"
            f"<span class='dot-swatch' style='background:{sty['fill']};border-color:{sty['stroke']};'></span>"
            f"<span class='chk-label'>{html.escape(grp)}</span>"
            f"<span id='cnt-est-{idx}' class='chk-cnt'>0</span>"
            f"</label>"
        )

    legend_rows = "".join(
        f"<div class='leg-item'><span class='leg-swatch' style='background:{color};'></span><span>{label}</span></div>"
        for _, _, color, label in CLASES_COROPLETA
    )

    map_var = m.get_name()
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
      .caution-banner small {{ font-weight: 400; color: #92400E; font-size: 11px; }}
      .panel-toggle-btn {{
        display: none; position: fixed; bottom: 16px; left: 12px; z-index: 1250;
        background: #0F172A; color: #FFFFFF; border: none; border-radius: 999px;
        padding: 10px 16px; font-size: 13px; font-weight: 700;
        box-shadow: 0 4px 14px rgba(15,23,42,0.3); cursor: pointer;
      }}
      .control-panel {{
        position: fixed; top: 52px; left: 12px; z-index: 1150;
        width: 318px; max-height: calc(100vh - 70px); overflow-y: auto;
        background: rgba(255, 255, 255, 0.97); backdrop-filter: blur(6px);
        border: 1px solid #CBD5E1; border-radius: 12px;
        padding: 12px 14px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.14);
        color: #0F172A;
      }}
      .panel-title {{ font-size: 15px; font-weight: 800; line-height: 1.2; margin: 0 0 2px 0; }}
      .panel-sub {{ font-size: 11px; color: #475569; margin: 0 0 8px 0; }}
      .sec-label {{
        font-size: 10.5px; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.04em; color: #475569; margin: 9px 0 5px 0;
        display: flex; justify-content: space-between; align-items: center;
      }}
      .mz-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 4px; margin-bottom: 6px; }}
      .mz-btn {{
        border: 1px solid #CBD5E1; background: #F8FAFC; color: #1E293B;
        border-radius: 7px; padding: 5px 6px; font-size: 11.2px; font-weight: 700;
        cursor: pointer; text-align: center;
      }}
      .mz-btn.active {{ background: #1D356B; color: #FFFFFF; border-color: #1D356B; }}
      details.reg-picker {{
        border: 1px solid #E2E8F0; border-radius: 8px; padding: 5px 8px;
        background: #F8FAFC; margin-bottom: 6px;
      }}
      details.reg-picker summary {{
        font-size: 11.5px; font-weight: 700; color: #1D356B; cursor: pointer;
        user-select: none; list-style: none; display: flex; justify-content: space-between;
      }}
      .reg-list {{
        margin-top: 6px; max-height: 180px; overflow-y: auto;
        border-top: 1px solid #E2E8F0; padding-top: 4px;
      }}
      .reg-row {{
        display: flex; align-items: center; gap: 5px; font-size: 11.5px; padding: 2px 0;
      }}
      .reg-lbl {{ display: flex; align-items: center; gap: 5px; flex: 1; cursor: pointer; }}
      .reg-lbl input {{ width: 14px; height: 14px; accent-color: #1D356B; cursor: pointer; }}
      .det-a {{ font-size: 10px; color: #0284C7; text-decoration: none; font-weight: 600; }}
      .det-a:hover {{ text-decoration: underline; }}
      .mini-actions {{ display: flex; gap: 6px; margin-top: 5px; }}
      .mini-btn {{
        flex: 1; font-size: 10.5px; font-weight: 700; padding: 4px 6px;
        border-radius: 6px; border: 1px solid #CBD5E1; background: #FFFFFF;
        color: #1E293B; cursor: pointer;
      }}
      .ind-select {{
        width: 100%; padding: 6px 8px; border-radius: 8px;
        border: 1.5px solid #CBD5E1; background: #F8FAFC; color: #0F172A;
        font-size: 12px; font-weight: 600; cursor: pointer;
      }}
      .radius-group {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }}
      .radius-btn {{
        border: 1.5px solid #CBD5E1; background: #F8FAFC; color: #1E293B;
        border-radius: 8px; padding: 5px 4px; font-size: 12.5px; font-weight: 700;
        cursor: pointer; min-height: 33px;
      }}
      .radius-btn.active {{ background: #1D356B; color: #FFFFFF; border-color: #1D356B; }}
      .kpi-box {{
        margin-top: 7px; background: #F1F5F9; border-radius: 8px;
        padding: 7px 9px; border-left: 4px solid #1D356B;
      }}
      .kpi-main {{ font-size: 14px; font-weight: 800; color: #0F172A; }}
      .kpi-sub {{ font-size: 10.5px; color: #475569; margin-top: 2px; }}
      .chk-row {{
        display: flex; align-items: center; gap: 7px; font-size: 11.8px;
        padding: 2.5px 0; cursor: pointer; user-select: none;
      }}
      .chk-row input {{ width: 15px; height: 15px; accent-color: #1D356B; cursor: pointer; }}
      .dot-swatch {{
        width: 11px; height: 11px; border-radius: 50%; display: inline-block;
        border: 1.5px solid #1F2937; flex-shrink: 0;
      }}
      .box-swatch {{
        width: 12px; height: 10px; border-radius: 2px; display: inline-block;
        border: 1.5px dashed #0F172A; background: rgba(15,23,42,0.12); flex-shrink: 0;
      }}
      .chk-label {{ flex: 1; color: #1E293B; }}
      .chk-cnt {{
        font-size: 10px; font-weight: 700; color: #334155;
        background: #E2E8F0; border-radius: 999px; padding: 1px 6px;
      }}
      .chk-cnt.zero {{ color: #94A3B8; background: #F1F5F9; }}
      .leg-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 3px 8px; font-size: 11px; }}
      .leg-item {{ display: flex; align-items: center; gap: 6px; color: #334155; }}
      .leg-swatch {{
        width: 14px; height: 10px; border-radius: 3px; border: 1px solid #64748B; flex-shrink: 0;
      }}
      .panel-foot {{
        margin-top: 8px; padding-top: 7px; border-top: 1px solid #E2E8F0;
        font-size: 10px; color: #64748B; line-height: 1.35;
      }}
      .leaflet-control-zoom {{ top: 52px !important; }}
      @media (max-width: 720px) {{
        .caution-banner {{ top: 8px; padding: 5px 10px; font-size: 11.5px; }}
        .caution-banner small {{ display: none; }}
        .panel-toggle-btn {{ display: block; }}
        .control-panel {{
          top: auto; bottom: 62px; left: 10px; right: 10px; width: auto;
          max-height: 66vh; display: none;
        }}
        .control-panel.open {{ display: block; }}
        .leaflet-control-zoom {{ top: 46px !important; }}
      }}
    </style>

    <div class="caution-banner" role="note">
      <span>&#9888;&#65039; Cercanía no equivale a riesgo</span>
      <small>&middot; Susceptibilidad potencial (Fase 1) &ne; contaminación ni riesgo comprobado</small>
    </div>

    <button id="panelToggleBtn" class="panel-toggle-btn" onclick="toggleMobilePanel()">
      &#9776; Regiones y filtros
    </button>

    <aside id="controlPanel" class="control-panel" aria-label="Controles del mapa nacional">
      <h1 class="panel-title">Relaves y población en Chile</h1>
      <p class="panel-sub">16 reg. &middot; <a href="comparativa.html" style="color:#1D356B;font-weight:700;text-decoration:none;">&#128202; Tabla</a> &middot; <a href="economia_circular.html" style="color:#065F46;font-weight:700;text-decoration:none;">&#9851;&#65039; Economía Circular</a></p>

      <div class="sec-label">
        <span>Regiones o grupos</span>
        <button class="mini-btn" style="flex:0;padding:2px 7px;" onclick="fitSelectedRegions()" title="Ajustar zoom a las regiones seleccionadas">&#127919; Enfocar</button>
      </div>
      <div class="mz-grid">{macro_btns_html}</div>

      <details class="reg-picker">
        <summary>
          <span>Selección libre (<span id="selCountTxt">16</span> de 16 regiones)</span>
          <span>&#9662;</span>
        </summary>
        <div class="mini-actions">
          <button class="mini-btn" onclick="selectMacrozona('todo')">Marcar todas</button>
          <button class="mini-btn" onclick="clearAllRegions()">Desmarcar</button>
        </div>
        <div class="reg-list">{reg_chk_html}</div>
      </details>

      <div class="sec-label">Indicador comunal</div>
      <select id="indSelect" class="ind-select" onchange="setIndicador(this.value)">
        <option value="total" selected>% Población total cercana</option>
        <option value="vuln">% Población vulnerable cercana (0–13 y 60+)</option>
        <option value="agua">% Viviendas con agua de pozo/río cercanas</option>
        <option value="aguas_arriba">% Población cerca de muro "aguas arriba"</option>
      </select>

      <div class="sec-label">Radio de cercanía</div>
      <div class="radius-group" role="radiogroup">
        <button id="btn-r-1" class="radius-btn" onclick="setRadio(1)">1 km</button>
        <button id="btn-r-5" class="radius-btn active" onclick="setRadio(5)">5 km</button>
        <button id="btn-r-10" class="radius-btn" onclick="setRadio(10)">10 km</button>
      </div>

      <div class="kpi-box">
        <div class="kpi-main"><span id="kpi-val">—</span> <span id="kpi-unit">hab.</span> (<span id="kpi-pct">—</span>)</div>
        <div class="kpi-sub"><span id="kpi-desc">Población total</span> a &le; <span id="kpi-radio">5</span> km en selección (<span id="kpi-den">—</span>).</div>
      </div>

      <div class="sec-label">Depósitos de relaves (clic para ver geoquímica)</div>
      {estado_toggles_html}

      <div class="sec-label">Capas de contexto</div>
      <label class="chk-row">
        <input type="checkbox" id="chkApr" onchange="refreshApr()" />
        <span class="dot-swatch" style="background:#0284C7;border-color:#B45309;"></span>
        <span class="chk-label">Sistemas APR a &le;10 km (MOP/DOH)</span>
        <span id="cnt-apr" class="chk-cnt">{len(apr_cerca_records)}</span>
      </label>
      <label class="chk-row">
        <input type="checkbox" id="chkBuffer" onchange="refreshBuffers()" />
        <span class="box-swatch"></span>
        <span class="chk-label">Área del radio activo</span>
      </label>

      <div class="sec-label">Escala comunal (% del indicador)</div>
      <div class="leg-grid">{legend_rows}</div>

      <div class="panel-foot">
        <div style="margin-bottom:4px;">
          <a href="output/consolidado_relaves_poblacion_comunal.csv" download style="color:#1D356B;font-weight:700;text-decoration:none;">&#11015;&#65039; CSV Chile (345 comunas)</a> &middot;
          <a href="output/consolidado_relaves_enriquecidos_fase1.csv" download style="color:#1D356B;font-weight:700;text-decoration:none;">CSV 828 relaves</a>
        </div>
        <b>Fuentes:</b> Sernageomin 2026 (Catastro + Geoquímica), INE Censo 2024 y MOP (DGA/DOH). Distancias en UTM 19S/18S.
      </div>
    </aside>

    <script>
      (function() {{
        const MACROZONAS = {json.dumps({mz["id"]: mz["regiones"] for mz in MACROZONAS})};
        const REG_BOUNDS = {json.dumps(reg_bounds)};
        const RELAVES = {json.dumps(rel_records, ensure_ascii=False)};
        const APRS = {json.dumps(apr_cerca_records, ensure_ascii=False)};
        const BUFFER_NAMES = {json.dumps(buffer_var_names)};
        const ESTADO_ORDEN = {json.dumps(ORDEN_GRUPOS_ESTADO, ensure_ascii=False)};
        const COLORES_EST = {json.dumps(COLORES_ESTADO, ensure_ascii=False)};
        const COM_LAYER_NAME = "{com_gj_var}";
        const MAP_NAME = "{map_var}";

        const IND_CFG = {{
          total: {{ titulo: "Población total", unidad: "hab.", pct: "pct_cercana_", val: "pob_cercana_", den: "poblacion_total_ine" }},
          vuln: {{ titulo: "Pob. vulnerable (0–13 y 60+)", unidad: "hab.", pct: "pct_vuln_cercana_", val: "pob_vuln_cercana_", den: "pob_vuln_total_ine" }},
          agua: {{ titulo: "Viv. con agua pozo/río", unidad: "viv.", pct: "pct_viv_agua_local_cercana_", val: "viv_agua_local_cercana_", den: "viv_agua_local_total_ine" }},
          aguas_arriba: {{ titulo: "Pob. cerca muro aguas arriba", unidad: "hab.", pct: "pct_aguas_arriba_", val: "pob_aguas_arriba_", den: "poblacion_total_ine" }}
        }};

        let activeRadio = 5;
        let activeInd = "total";
        let selectedRegs = new Set({json.dumps(ORDEN_NORTE_SUR)});
        let relavesGroup = null;
        let aprGroup = null;
        let canvasRenderer = null;

        function getMap() {{ return window[MAP_NAME]; }}
        function getComLayer() {{ return window[COM_LAYER_NAME]; }}

        function colorForPct(pct) {{
          if (!pct || pct <= 0) return "#F8FAFC";
          if (pct <= 5) return "#E0ECF4";
          if (pct <= 15) return "#BFD3E6";
          if (pct <= 35) return "#8C96C6";
          if (pct <= 60) return "#4D69A8";
          return "#1D356B";
        }}

        function fmtInt(n) {{
          if (n === null || n === undefined || isNaN(n)) return "—";
          return Math.round(n).toString().replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, ".");
        }}

        function fmtPct(x) {{
          return Number(x || 0).toFixed(2).replace(".", ",") + " %";
        }}

        function esc(s) {{
          return String(s || "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
        }}

        function buildComunaPopup(p) {{
          let rows = "";
          [1, 5, 10].forEach(r => {{
            rows += `<tr>
              <td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;font-weight:700;'>&le;${{r}} km</td>
              <td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>${{fmtPct(p["pct_cercana_"+r+"km"])}}<br><span style='font-size:10px;color:#64748b;'>${{fmtInt(p["pob_cercana_"+r+"km"])}}</span></td>
              <td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>${{fmtPct(p["pct_vuln_cercana_"+r+"km"])}}<br><span style='font-size:10px;color:#64748b;'>${{fmtInt(p["pob_vuln_cercana_"+r+"km"])}}</span></td>
              <td style='padding:3px 4px;border-bottom:1px solid #e2e8f0;text-align:right;'>${{fmtPct(p["pct_aguas_arriba_"+r+"km"])}}<br><span style='font-size:10px;color:#64748b;'>${{fmtInt(p["pob_aguas_arriba_"+r+"km"])}}</span></td>
            </tr>`;
          }});
          return `<div style='font-family:system-ui,sans-serif;width:275px;max-width:78vw;color:#0f172a;font-size:11.5px;line-height:1.32;'>
            <div style='border-bottom:2px solid #1D356B;padding-bottom:4px;margin-bottom:6px;'>
              <div style='font-size:14px;font-weight:800;'>${{esc(p.comuna_titulo)}}</div>
              <div style='font-size:10.8px;color:#475569;'>Prov. ${{esc(p.prov_titulo)}} &middot; CUT ${{p.cut}}</div>
            </div>
            <div style='background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:5px 7px;margin-bottom:6px;'>
              <div><b>Pob. total INE 2024:</b> ${{fmtInt(p.poblacion_total_ine)}} hab.</div>
              <div><b>Pob. vulnerable (0–13 y 60+):</b> ${{fmtInt(p.pob_vuln_total_ine)}} hab.</div>
              <div><b>Viv. agua pozo/río:</b> ${{fmtInt(p.viv_agua_local_total_ine)}} (<b>${{fmtInt(p.viv_agua_local_cercana_5km)}}</b> a &le;5 km)</div>
            </div>
            <table style='width:100%;border-collapse:collapse;font-size:11px;margin-bottom:6px;'>
              <thead><tr style='background:#f1f5f9;color:#334155;'>
                <th style='padding:3px 4px;text-align:left;'>Radio</th>
                <th style='padding:3px 4px;text-align:right;'>Total</th>
                <th style='padding:3px 4px;text-align:right;'>Vuln.</th>
                <th style='padding:3px 4px;text-align:right;'>Ag. Arriba</th>
              </tr></thead><tbody>${{rows}}</tbody>
            </table>
            <div style='font-weight:700;margin-bottom:2px;'>Depósitos en comuna: ${{p.n_relaves_en_comuna}}</div>
            <div style='font-size:11px;color:#334155;margin-bottom:4px;'>
              Activos: <b>${{p.n_relaves_activo}}</b> &middot; Inactivos: <b>${{p.n_relaves_inactivo}}</b> &middot; Abandonados: <b>${{p.n_relaves_abandonado}}</b> &middot; Otros: <b>${{p.n_relaves_en_const_o_rev}}</b>
            </div>
            <div style='background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:4px 6px;font-size:10.5px;color:#78350f;'>
              Muro aguas arriba: <b>${{p.n_relaves_aguas_arriba}}</b> &middot; Sin plan cierre: <b>${{p.n_relaves_sin_pdc}}</b><br>
              A &le;500 m cauce DGA: <b>${{p.n_relaves_cauce_500m}}</b> &middot; APR &le;5 km: <b>${{p.n_apr_cercanos_5km}}</b>
            </div>
            <div style='margin-top:4px;font-size:9.8px;color:#64748b;'><b>Cercanía &ne; riesgo.</b></div>
          </div>`;
        }}

        function buildRelavePopup(r) {{
          const sty = COLORES_EST[r.grp] || {{fill:"#64748b"}};
          const aaBadge = r.aa ? " <span style='background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;'>AGUAS ARRIBA</span>" : "";
          const gq = r.ngq > 0 ? `<div style='margin-top:5px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:5px 7px;font-size:11px;'>
            <div style='font-weight:700;margin-bottom:2px;'>Geoquímica en depósito (Sernageomin, n=${{r.ngq}})</div>
            <div style='display:grid;grid-template-columns:1fr 1fr;gap:2px 6px;'>
              <div>As máx.: <b>${{r.as ?? "—"}}</b> mg/kg</div><div>Pb máx.: <b>${{r.pb ?? "—"}}</b> mg/kg</div>
              <div>Cd máx.: <b>${{r.cd ?? "—"}}</b> mg/kg</div><div>Hg máx.: <b>${{r.hg ?? "—"}}</b> mg/kg</div>
              <div>Cu máx.: <b>${{r.cu ?? "—"}}</b> mg/kg</div><div>Azufre S: <b>${{r.s ?? "—"}} %</b></div>
            </div>
            <div style='font-size:9.6px;color:#64748b;margin-top:2px;'>Muestras en el depósito (no en suelo residencial).</div>
          </div>` : `<div style='margin-top:5px;font-size:10.5px;color:#64748b;font-style:italic;'>Sin muestras (&le;500 m) en Registro Geoquímico Sernageomin.</div>`;
          return `<div style='font-family:system-ui,sans-serif;width:255px;max-width:76vw;font-size:11.5px;line-height:1.33;color:#0f172a;'>
            <div style='font-size:13px;font-weight:800;'>${{esc(r.ins)}}</div>
            <div style='font-size:10.8px;color:#475569;margin-bottom:5px;'>Faena: ${{esc(r.fae)}} &middot; ID ${{esc(r.id)}}</div>
            <div style='margin-bottom:5px;'><span style='background:${{sty.fill}};color:#fff;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;text-shadow:0 1px 1px rgba(0,0,0,.35);'>${{esc(r.est)}}</span>${{aaBadge}}</div>
            <div><b>Empresa:</b> ${{esc(r.emp)}}</div>
            <div><b>Ubicación:</b> ${{esc(r.com)}}, ${{esc(r.reg_nom)}}</div>
            <div><b>Tipo / Recurso:</b> ${{esc(r.tip)}} &middot; ${{esc(r.rec)}}</div>
            <div><b>Muro:</b> ${{esc(r.mur)}} &middot; <b>Plan cierre:</b> ${{r.pdc ? "Sí (Res. "+r.pdc+")" : "Sin registro"}}</div>
            <div><b>Tonelaje aut.:</b> ${{r.ton ? fmtInt(r.ton)+" t" : "Sin dato"}} &middot; <b>Dist. cauce:</b> ${{r.dc !== null ? fmtInt(r.dc)+" m" : "Sin dato"}}</div>
            ${{gq}}
            <div style='font-size:10px;color:#64748b;margin-top:4px;'>WGS84: ${{r.lat}}, ${{r.lon}}</div>
          </div>`;
        }}

        function getActiveEstados() {{
          const set = new Set();
          document.querySelectorAll(".est-chk").forEach(el => {{ if (el.checked) set.add(el.dataset.grp); }});
          return set;
        }}

        function refreshRelaves() {{
          const map = getMap();
          if (!map) return;
          if (!canvasRenderer) canvasRenderer = L.canvas({{ padding: 0.5 }});
          if (!relavesGroup) relavesGroup = L.layerGroup().addTo(map);
          relavesGroup.clearLayers();

          const activeEst = getActiveEstados();
          const counts = {{}};
          ESTADO_ORDEN.forEach(g => counts[g] = 0);

          RELAVES.forEach(r => {{
            if (!selectedRegs.has(r.reg)) return;
            counts[r.grp] = (counts[r.grp] || 0) + 1;
            if (!activeEst.has(r.grp)) return;
            const sty = COLORES_EST[r.grp] || {{fill:"#64748b", stroke:"#fff", radius:5}};
            const mk = L.circleMarker([r.lat, r.lon], {{
              renderer: canvasRenderer,
              radius: sty.radius,
              color: sty.stroke,
              weight: 1.1,
              fillColor: sty.fill,
              fillOpacity: 0.92
            }});
            mk.bindTooltip(`${{esc(r.ins)}} (${{esc(r.est)}} · ${{esc(r.com)}})`, {{ direction: "top" }});
            mk.bindPopup(() => buildRelavePopup(r), {{ maxWidth: 280 }});
            relavesGroup.addLayer(mk);
          }});

          ESTADO_ORDEN.forEach((g, i) => {{
            const el = document.getElementById("cnt-est-" + i);
            if (el) el.textContent = counts[g] || 0;
          }});
        }}

        window.refreshApr = function() {{
          const map = getMap();
          const chk = document.getElementById("chkApr");
          if (!map) return;
          if (!canvasRenderer) canvasRenderer = L.canvas({{ padding: 0.5 }});
          if (!aprGroup) aprGroup = L.layerGroup();
          aprGroup.clearLayers();

          let cnt = 0;
          APRS.forEach(a => {{
            if (!selectedRegs.has(a.reg)) return;
            cnt++;
            if (chk && chk.checked) {{
              const c5 = a.dkm <= 5.0;
              const mk = L.circleMarker([a.lat, a.lon], {{
                renderer: canvasRenderer,
                radius: c5 ? 5.0 : 3.8,
                color: c5 ? "#B45309" : "#FFFFFF",
                weight: c5 ? 1.8 : 1.0,
                fillColor: "#0284C7",
                fillOpacity: 0.9
              }});
              mk.bindTooltip(`APR ${{esc(a.nom)}} (${{a.dkm}} km a relave)`);
              mk.bindPopup(`<div style='font-family:system-ui,sans-serif;font-size:11.5px;width:225px;'>
                <div style='font-weight:800;color:#0369A1;'>APR: ${{esc(a.nom)}}</div>
                <div><b>Comuna:</b> ${{esc(a.com)}}</div>
                <div><b>Arranques:</b> ${{fmtInt(a.arr)}} &middot; <b>Benef. est.:</b> ${{fmtInt(a.ben)}}</div>
                <div><b>Relave más cercano:</b> ${{a.dkm}} km (${{esc(a.rnom)}})</div>
              </div>`);
              aprGroup.addLayer(mk);
            }}
          }});
          const cEl = document.getElementById("cnt-apr");
          if (cEl) cEl.textContent = cnt;
          if (chk && chk.checked) {{
            if (!map.hasLayer(aprGroup)) map.addLayer(aprGroup);
          }} else {{
            if (map.hasLayer(aprGroup)) map.removeLayer(aprGroup);
          }}
        }};

        window.refreshBuffers = function() {{
          const map = getMap();
          const show = document.getElementById("chkBuffer")?.checked;
          if (!map) return;
          [1, 5, 10].forEach(k => {{
            const b = window[BUFFER_NAMES[String(k)]];
            if (!b) return;
            if (show && k === activeRadio) {{ if (!map.hasLayer(b)) map.addLayer(b); }}
            else {{ if (map.hasLayer(b)) map.removeLayer(b); }}
          }});
        }};

        window.refreshAll = function() {{
          const comLyr = getComLayer();
          if (!comLyr) return;
          const cfg = IND_CFG[activeInd];
          const pctF = cfg.pct + activeRadio + "km";
          const valF = cfg.val + activeRadio + "km";
          const denF = cfg.den;

          let sumVal = 0;
          let sumDen = 0;

          comLyr.eachLayer(sub => {{
            const p = sub.feature.properties;
            const inSel = selectedRegs.has(p.cod_region);
            if (inSel) {{
              sumVal += (p[valF] || 0);
              sumDen += (p[denF] || 0);
              sub.setStyle({{
                fillColor: colorForPct(p[pctF] || 0),
                color: "#334155",
                weight: 1.0,
                fillOpacity: 0.75
              }});
              sub.unbindTooltip();
              sub.bindTooltip(
                `<div style='font-family:system-ui,sans-serif;font-size:12px;'><b>${{esc(p.comuna_titulo)}}</b><br>${{cfg.titulo}} (&le;${{activeRadio}} km): <b>${{fmtPct(p[pctF])}}</b> (${{fmtInt(p[valF])}} ${{cfg.unidad}})<br>Depósitos en comuna: <b>${{p.n_relaves_en_comuna}}</b></div>`,
                {{ sticky: true }}
              );
              if (!sub._popupBound) {{
                sub.bindPopup(() => buildComunaPopup(p), {{ maxWidth: 305 }});
                sub._popupBound = true;
              }}
            }} else {{
              sub.setStyle({{
                fillColor: "#E2E8F0",
                color: "#CBD5E1",
                weight: 0.5,
                fillOpacity: 0.22
              }});
              sub.unbindTooltip();
            }}
          }});

          [1, 5, 10].forEach(k => {{
            document.getElementById("btn-r-" + k)?.classList.toggle("active", k === activeRadio);
          }});

          const pctAgg = sumDen > 0 ? (sumVal / sumDen * 100.0) : 0;
          document.getElementById("kpi-val").textContent = fmtInt(sumVal);
          document.getElementById("kpi-unit").textContent = cfg.unidad;
          document.getElementById("kpi-pct").textContent = fmtPct(pctAgg);
          document.getElementById("kpi-desc").textContent = cfg.titulo;
          document.getElementById("kpi-radio").textContent = String(activeRadio);
          document.getElementById("kpi-den").textContent = `${{fmtInt(sumDen)}} ${{cfg.unidad}} · ${{selectedRegs.size}} reg.`;
          document.getElementById("selCountTxt").textContent = String(selectedRegs.size);

          refreshRelaves();
          window.refreshApr();
          window.refreshBuffers();
        }};

        window.fitSelectedRegions = function() {{
          const map = getMap();
          if (!map || selectedRegs.size === 0) return;
          let minLat = 90, minLon = 180, maxLat = -90, maxLon = -180;
          selectedRegs.forEach(cod => {{
            const b = REG_BOUNDS[String(cod)];
            if (!b) return;
            minLat = Math.min(minLat, b[0]);
            minLon = Math.min(minLon, b[1]);
            maxLat = Math.max(maxLat, b[2]);
            maxLon = Math.max(maxLon, b[3]);
          }});
          if (minLat < maxLat) {{
            map.fitBounds([[minLat, minLon], [maxLat, maxLon]], {{ padding: [24, 24] }});
          }}
        }};

        function syncCheckboxesFromSet() {{
          document.querySelectorAll(".reg-chk").forEach(el => {{
            el.checked = selectedRegs.has(Number(el.value));
          }});
        }}

        function updateMacroBtnActive(activeId) {{
          document.querySelectorAll(".mz-btn").forEach(b => b.classList.remove("active"));
          if (activeId) document.getElementById("mz-" + activeId)?.classList.add("active");
        }}

        window.selectMacrozona = function(id) {{
          const list = MACROZONAS[id] || [];
          selectedRegs = new Set(list);
          syncCheckboxesFromSet();
          updateMacroBtnActive(id);
          window.refreshAll();
          window.fitSelectedRegions();
        }};

        window.clearAllRegions = function() {{
          selectedRegs = new Set();
          syncCheckboxesFromSet();
          updateMacroBtnActive(null);
          window.refreshAll();
        }};

        window.onRegToggle = function() {{
          const s = new Set();
          document.querySelectorAll(".reg-chk").forEach(el => {{ if (el.checked) s.add(Number(el.value)); }});
          selectedRegs = s;
          updateMacroBtnActive(null);
          window.refreshAll();
        }};

        window.setRadio = function(r) {{ activeRadio = r; window.refreshAll(); }};
        window.setIndicador = function(ind) {{ activeInd = ind; window.refreshAll(); }};
        window.toggleMobilePanel = function() {{
          const p = document.getElementById("controlPanel");
          const btn = document.getElementById("panelToggleBtn");
          const open = p.classList.toggle("open");
          btn.innerHTML = open ? "&#10005; Cerrar controles" : "&#9776; Regiones y filtros";
        }};

        window.addEventListener("load", function() {{
          window.refreshAll();
          window.fitSelectedRegions();
        }});
      }})();
    </script>
    """

    m.get_root().header.add_child(
        folium.Element(
            "<title>Relaves y población en Chile — Mapa Nacional Interactivo (16 regiones)</title>"
            "<meta name='description' content='Mapa interactivo de cercanía y susceptibilidad ambiental potencial entre depósitos de relaves (Sernageomin 2026) y población (INE Censo 2024) en las 16 regiones de Chile.'>"
        )
    )
    m.get_root().html.add_child(folium.Element(ui_html))

    out_index = BASE_DIR / "index.html"
    m.save(str(out_index))
    print(f"[MAPA NACIONAL GUARDADO] {out_index} ({out_index.stat().st_size / 1e6:.2f} MB)")

    # 6. Generar comparativa.html nacional (16 regiones + Top 25 comunas de Chile)
    generar_comparativa_nacional(df_com_all, df_rel_all, resumenes_reg)


def generar_comparativa_nacional(df_com_all: pd.DataFrame, df_rel_all: pd.DataFrame, resumenes_reg: list[dict]) -> None:
    tot_pob = sum(r["poblacion_total_ine"] for r in resumenes_reg)
    tot_vuln = sum(r["pob_vuln_total_ine"] for r in resumenes_reg)
    tot_rel = sum(r["n_relaves_en_region"] for r in resumenes_reg)
    tot_aa = sum(r["n_relaves_aguas_arriba"] for r in resumenes_reg)
    tot_p1 = sum(r["pob_cercana_1km"] for r in resumenes_reg)
    tot_p5 = sum(r["pob_cercana_5km"] for r in resumenes_reg)
    tot_p10 = sum(r["pob_cercana_10km"] for r in resumenes_reg)
    tot_aa1 = sum(r["pob_aguas_arriba_1km"] for r in resumenes_reg)
    tot_v5 = sum(r["pob_vuln_cercana_5km"] for r in resumenes_reg)
    tot_apr5 = sum(r["n_apr_cercanos_5km"] for r in resumenes_reg)
    tot_apr = sum(r["n_apr_region"] for r in resumenes_reg)

    filas_reg = ""
    for r in resumenes_reg:
        cod = r["cod_region"]
        slug = REGIONES_CHILE[cod]["slug"]
        nom = html.escape(NOMBRES_CORTOS[cod])
        tiene_det = r.get("tiene_mapa_detalle", False)
        link_nom = f"<a class='map-link' href='{slug}.html'><b>{nom}</b> &rarr;</a>" if tiene_det else f"<b>{nom}</b> <span class='sub'>(sin relaves)</span>"
        dl_cell = f"<a class='dl-mini' href='output/{slug}_relaves_poblacion_comunal.csv' download>CSV</a>" if tiene_det else "<span class='sub'>en nacional</span>"
        apr_cell = f"{r['n_apr_cercanos_5km']} / {r['n_apr_region']}" if r["n_apr_region"] else "0"
        aa_sub = f"<br><span class='sub'>AA: {r['n_relaves_aguas_arriba']}</span>" if r["n_relaves_en_region"] else ""
        filas_reg += (
            f"<tr>"
            f"<td>{link_nom}</td>"
            f"<td class='num'>{fmt_int(r['poblacion_total_ine'])}</td>"
            f"<td class='num'><b>{fmt_int(r['n_relaves_en_region'])}</b>{aa_sub}</td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_1km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_1km'])}</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_5km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_5km'])}</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_10km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_10km'])}</span></td>"
            f"<td class='num'>{fmt_pct(r['pct_aguas_arriba_1km'])}</td>"
            f"<td class='num'>{apr_cell}</td>"
            f"<td class='num'>{dl_cell}</td>"
            f"</tr>"
        )

    filas_reg += (
        f"<tr class='tot-row'>"
        f"<td><b>Total Chile (16 regiones · {len(df_com_all)} comunas)*</b></td>"
        f"<td class='num'><b>{fmt_int(tot_pob)}</b></td>"
        f"<td class='num'><b>{fmt_int(tot_rel)}</b><br><span class='sub'>AA: {tot_aa}</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p1 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p1)}</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p5 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p5)}</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p10 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p10)}</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_aa1 / tot_pob * 100)}</b></td>"
        f"<td class='num'><b>{tot_apr5} / {tot_apr}</b></td>"
        f"<td class='num'><a class='dl-mini' href='output/consolidado_relaves_poblacion_comunal.csv' download>Todo</a></td>"
        f"</tr>"
    )

    top_df = df_com_all.sort_values(["pct_cercana_1km", "pob_cercana_1km"], ascending=False).head(25)
    filas_top = ""
    for rank, (_, row) in enumerate(top_df.iterrows(), start=1):
        cod = int(row["cod_region"])
        slug = REGIONES_CHILE[cod]["slug"]
        com_tit = html.escape(str(row["comuna"]).title())
        reg_c = html.escape(NOMBRES_CORTOS[cod])
        filas_top += (
            f"<tr>"
            f"<td class='num'>{rank}</td>"
            f"<td><a class='map-link' href='{slug}.html'><b>{com_tit}</b></a> <span class='tag'>{reg_c}</span></td>"
            f"<td class='num'>{fmt_int(row['poblacion_total_ine'])}</td>"
            f"<td class='num'>{int(row['n_relaves_en_comuna'])} <span class='sub'>({int(row['n_relaves_aguas_arriba'])} AA)</span></td>"
            f"<td class='num'><b>{fmt_pct(row['pct_cercana_1km'])}</b><br><span class='sub'>{fmt_int(row['pob_cercana_1km'])}</span></td>"
            f"<td class='num'>{fmt_pct(row['pct_cercana_5km'])}<br><span class='sub'>{fmt_int(row['pob_cercana_5km'])}</span></td>"
            f"<td class='num'>{fmt_pct(row['pct_vuln_cercana_1km'])}</td>"
            f"<td class='num'>{fmt_pct(row['pct_aguas_arriba_1km'])}</td>"
            f"<td class='num'>{int(row['n_apr_cercanos_5km'])}</td>"
            f"</tr>"
        )

    page_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Comparativa Nacional — Relaves y población en Chile (16 regiones)</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background: #F8FAFC; color: #0F172A; line-height: 1.45; }}
    .banner {{ background: #FFFBEB; color: #78350F; border-bottom: 1.5px solid #D97706; padding: 8px 16px; text-align: center; font-size: 13px; font-weight: 700; }}
    .banner span {{ font-weight: 400; color: #92400E; }}
    .wrap {{ max-width: 1140px; margin: 0 auto; padding: 20px 16px 40px; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px; margin-bottom: 18px; }}
    h1 {{ margin: 0 0 4px; font-size: 24px; }}
    .lead {{ margin: 0; color: #475569; font-size: 14px; }}
    .nav-pill {{ display: inline-block; background: #1D356B; color: #FFFFFF; text-decoration: none; padding: 9px 16px; border-radius: 999px; font-size: 13px; font-weight: 700; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 18px; }}
    .card {{ background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 14px 16px; border-top: 4px solid #1D356B; }}
    .card-k {{ font-size: 11px; text-transform: uppercase; font-weight: 700; color: #475569; }}
    .card-v {{ font-size: 23px; font-weight: 800; margin: 4px 0 2px; }}
    .card-s {{ font-size: 11.8px; color: #64748B; }}
    .dl-bar {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 20px; background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 10px; padding: 12px 14px; align-items: center; }}
    .dl-btn {{ display: inline-block; background: #0F172A; color: #FFFFFF; text-decoration: none; padding: 7px 12px; border-radius: 8px; font-size: 12.5px; font-weight: 700; }}
    .dl-btn.sec {{ background: #E2E8F0; color: #0F172A; }}
    h2 {{ font-size: 17px; margin: 22px 0 10px; }}
    .tbl-wrap {{ overflow-x: auto; background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid #E2E8F0; text-align: left; }}
    th {{ background: #F1F5F9; color: #334155; font-size: 11px; text-transform: uppercase; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .sub {{ font-size: 11px; color: #64748B; font-weight: 400; }}
    .tot-row td {{ background: #F8FAFC; border-top: 2px solid #94A3B8; }}
    .map-link {{ color: #1D356B; text-decoration: none; }}
    .map-link:hover {{ text-decoration: underline; }}
    .dl-mini {{ display: inline-block; background: #E0ECF4; color: #1D356B; font-weight: 700; padding: 3px 8px; border-radius: 6px; text-decoration: none; font-size: 11px; }}
    .tag {{ display: inline-block; background: #E2E8F0; color: #334155; font-size: 10.5px; padding: 1px 6px; border-radius: 999px; margin-left: 4px; font-weight: 600; }}
    footer {{ margin-top: 24px; font-size: 12px; color: #64748B; border-top: 1px solid #E2E8F0; padding-top: 12px; }}
  </style>
</head>
<body>
  <div class="banner">&#9888;&#65039; Cercanía no equivale a riesgo <span>&middot; Susceptibilidad potencial (Fase 1) &ne; contaminación ni riesgo comprobado</span></div>
  <div class="wrap">
    <header>
      <div>
        <h1>Relaves y población en Chile — Comparativa Nacional</h1>
        <p class="lead">Cobertura completa: <b>16 regiones · {len(df_com_all)} comunas · {fmt_int(tot_rel)} depósitos vigentes</b> (100 % del Catastro Nacional Sernageomin 2026).</p>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;">
        <a class="nav-pill" href="index.html">&#128506;&#65039; Mapa Nacional</a>
        <a class="nav-pill" style="background:#065F46;" href="economia_circular.html">&#9851;&#65039; Economía Circular</a>
      </div>
    </header>

    <section class="cards">
      <div class="card">
        <div class="card-k">Población censada INE 2024*</div>
        <div class="card-v">{fmt_int(tot_pob)}</div>
        <div class="card-s">345 comunas cartografiadas (+60 hab. Antártica)</div>
      </div>
      <div class="card">
        <div class="card-k">Población a &le; 1 km / &le; 5 km</div>
        <div class="card-v">{fmt_pct(tot_p1 / tot_pob * 100)} / {fmt_pct(tot_p5 / tot_pob * 100)}</div>
        <div class="card-s">{fmt_int(tot_p1)} hab. (&le;1 km) &middot; {fmt_int(tot_p5)} hab. (&le;5 km)</div>
      </div>
      <div class="card">
        <div class="card-k">Depósitos vigentes / Aguas arriba</div>
        <div class="card-v">{fmt_int(tot_rel)} / {fmt_int(tot_aa)}</div>
        <div class="card-s">{fmt_pct(tot_aa / tot_rel * 100)} con método constructivo aguas arriba</div>
      </div>
      <div class="card">
        <div class="card-k">APR a &le; 5 km / Pob. vuln. &le; 5 km</div>
        <div class="card-v">{tot_apr5} de {tot_apr}</div>
        <div class="card-s">{fmt_int(tot_v5)} hab. vulnerables (0–13 y 60+) a &le;5 km</div>
      </div>
    </section>

    <section class="dl-bar">
      <strong style="font-size:13px;">Descarga directa (CSV UTF-8):</strong>
      <a class="dl-btn" href="output/consolidado_relaves_poblacion_comunal.csv" download>&#11015;&#65039; Tabla Nacional ({len(df_com_all)} comunas)</a>
      <a class="dl-btn sec" href="output/consolidado_relaves_enriquecidos_fase1.csv" download>&#11015;&#65039; Depósitos Nacionales + Geoquímica ({len(df_rel_all)} relaves)</a>
    </section>

    <h2>1. Resumen por región (Norte a Sur)</h2>
    <div class="tbl-wrap">
      <table>
        <thead>
          <tr>
            <th>Región (mapa detallado)</th>
            <th class="num">Pob. INE 2024</th>
            <th class="num">Depósitos</th>
            <th class="num">Pob. &le; 1 km</th>
            <th class="num">Pob. &le; 5 km</th>
            <th class="num">Pob. &le; 10 km</th>
            <th class="num">Ag. Arriba &le; 1 km</th>
            <th class="num">APR &le; 5 km</th>
            <th class="num">Datos</th>
          </tr>
        </thead>
        <tbody>{filas_reg}</tbody>
      </table>
    </div>

    <h2>2. Top 25 comunas de Chile por % de población a &le; 1 km</h2>
    <div class="tbl-wrap">
      <table>
        <thead>
          <tr>
            <th class="num">#</th>
            <th>Comuna</th>
            <th class="num">Pob. INE 2024</th>
            <th class="num">Depósitos (AA)</th>
            <th class="num">Pob. &le; 1 km</th>
            <th class="num">Pob. &le; 5 km</th>
            <th class="num">Vuln. &le; 1 km</th>
            <th class="num">Ag. Arriba &le; 1 km</th>
            <th class="num">APR &le; 5 km</th>
          </tr>
        </thead>
        <tbody>{filas_top}</tbody>
      </table>
    </div>

    <footer>
      *Nota censal: El total nacional del Excel D1 INE 2024 es 18.480.432 hab. (346 comunas); la capa vectorial <code>Comunal_CPV24</code> del INE cubre 345 comunas (18.480.372 hab.), excluyendo el polígono de la comuna de Antártica (60 hab., sin depósitos de relaves).<br>
      <b>Fuentes oficiales:</b> Sernageomin 2026 (Catastro Nacional de Depósitos de Relaves y Registro Geoquímico, excluyendo 11 depósitos <code>ELIMINADO</code>), INE Chile (Censo 2024) y MOP (Red Hidrográfica DGA, APR/DOH y SNASPE). Distancias calculadas en UTM 19S (<code>EPSG:32719</code>) y UTM 18S (<code>EPSG:32718</code>) sin doble conteo e incluyendo depósitos de regiones vecinas dentro de 10 km.
    </footer>
  </div>
</body>
</html>
"""
    out_comp = BASE_DIR / "comparativa.html"
    out_comp.write_text(page_html, encoding="utf-8")
    print(f"[COMPARATIVA NACIONAL GUARDADA] {out_comp} ({out_comp.stat().st_size / 1e3:.1f} KB)")


if __name__ == "__main__":
    generar_nacional()
