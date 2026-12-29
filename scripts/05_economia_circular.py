"""Módulo de Economía Circular Minera: Minería Secundaria y Doble Dividendo en Relaves (Chile).

Integra los 828 depósitos vigentes del Catastro Nacional Sernageomin 2026 con:
  1. Registro Geoquímico Sernageomin 2026 (2.131 muestras): Cobre (Cu), Cobalto (Co),
     Tierras Raras + Y + Sc (REY), Vanadio (V), Molibdeno (Mo), Plata (Ag), Hierro (Fe2O3)
     y matriz silícea (SiO2), usando mediana por depósito y percentiles nacionales (p75, p90).
  2. Exposición territorial individual por depósito (en UTM 19S/18S): población censada
     a <= 1 km y <= 5 km del depósito (INE Censo 2024), sistemas APR a <= 5 km (MOP/DOH),
     cercanía <= 500 m a Red Hidrográfica (MOP/DGA) y método constructivo "aguas arriba".

Genera:
  - output/chile_economia_circular_relaves.csv (828 depósitos)
  - output/chile_economia_circular_resumen.json (umbrales p75/p90 y métricas)
  - economia_circular.html (mapa web interactivo nacional con filtros y Top 10 clickeable)

Uso:
    python scripts/05_economia_circular.py
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config_regiones import (
    BASE_DIR,
    DATA_RAW_DIR,
    ESTADOS_EXCLUIDOS,
    FUENTES_OFICIALES,
    OUTPUT_DIR,
    REGIONES_CHILE,
)

REGIONES_CON_RELAVES = [1, 2, 3, 4, 5, 13, 6, 7, 11]

REE14_COLS = [
    "CON_LA", "CON_CE", "CON_PR", "CON_ND", "CON_SM", "CON_EU", "CON_GD",
    "CON_TB", "CON_DY", "CON_HO", "CON_ER", "CON_TM", "CON_YB", "CON_LU",
]

MINERALES_CRITICOS = [
    ("cu", "cu_med_gt", "Cobre (Cu)", "g/T"),
    ("co", "co_med_gt", "Cobalto (Co)", "g/T"),
    ("rey", "rey_med_gt", "Tierras Raras + Y + Sc (REY)", "g/T"),
    ("v", "v_med_gt", "Vanadio (V)", "g/T"),
    ("mo", "mo_med_gt", "Molibdeno (Mo)", "g/T"),
    ("ag", "ag_med_gt", "Plata (Ag)", "g/T"),
    ("fe", "fe2o3_med_pct", "Hierro (Fe₂O₃)", "%"),
]

NOMBRES_CORTOS = {
    1: "Tarapacá", 2: "Antofagasta", 3: "Atacama", 4: "Coquimbo",
    5: "Valparaíso", 13: "Metropolitana", 6: "O'Higgins", 7: "Maule", 11: "Aysén",
}

MACROZONAS_EC = [
    {"id": "todas", "label": "Todo Chile (9)", "regiones": REGIONES_CON_RELAVES},
    {"id": "norte_grande", "label": "Norte Grande", "regiones": [1, 2]},
    {"id": "norte_chico", "label": "Norte Chico", "regiones": [3, 4]},
    {"id": "central", "label": "Zona Central", "regiones": [5, 13, 6, 7]},
    {"id": "austral", "label": "Aysén", "regiones": [11]},
]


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


def calcular_exposicion_por_deposito(rel_pol_wgs: gpd.GeoDataFrame) -> pd.DataFrame:
    """Calcula pob. a <=1 km, pob. a <=5 km y sistemas APR a <=5 km alrededor de cada depósito."""
    pob1_map: dict[str, int] = {rid: 0 for rid in rel_pol_wgs["ID"]}
    pob5_map: dict[str, int] = {rid: 0 for rid in rel_pol_wgs["ID"]}
    apr5_map: dict[str, int] = {rid: 0 for rid in rel_pol_wgs["ID"]}

    for cod in REGIONES_CON_RELAVES:
        p_manz = DATA_RAW_DIR / FUENTES_OFICIALES["manzanas_entidades"]["archivo_tpl"].format(cod=cod)
        p_apr = DATA_RAW_DIR / FUENTES_OFICIALES["apr_doh"]["archivo_tpl"].format(cod=cod)
        p_com = DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod)
        if not p_manz.exists() or not p_com.exists():
            continue

        crs_m = REGIONES_CHILE[cod]["crs_metrico"]
        com_m = gpd.read_file(p_com).to_crs(crs_m)
        reg_env = com_m.geometry.make_valid().union_all().buffer(6000)

        rel_m = rel_pol_wgs.to_crs(crs_m)
        rel_sub = rel_m[rel_m.geometry.intersects(reg_env)].copy()
        if len(rel_sub) == 0:
            continue

        manz_m = gpd.read_file(p_manz).to_crs(crs_m)
        manz_m["n_per"] = manz_m["n_per"].fillna(0).astype(int)
        manz_hab = manz_m[manz_m["n_per"] > 0].copy()
        rep_pts = gpd.GeoDataFrame(
            {"n_per": manz_hab["n_per"].values},
            geometry=manz_hab.geometry.representative_point().values,
            crs=crs_m,
        )

        # Población a <= 1 km y <= 5 km por depósito (sjoin con buffers)
        b1 = gpd.GeoDataFrame({"ID": rel_sub["ID"].values}, geometry=rel_sub.geometry.buffer(1000).values, crs=crs_m)
        b5 = gpd.GeoDataFrame({"ID": rel_sub["ID"].values}, geometry=rel_sub.geometry.buffer(5000).values, crs=crs_m)

        j1 = gpd.sjoin(b1, rep_pts, how="inner", predicate="intersects")
        for rid, val in j1.groupby("ID")["n_per"].sum().items():
            pob1_map[rid] = pob1_map.get(rid, 0) + int(val)

        j5 = gpd.sjoin(b5, rep_pts, how="inner", predicate="intersects")
        for rid, val in j5.groupby("ID")["n_per"].sum().items():
            pob5_map[rid] = pob5_map.get(rid, 0) + int(val)

        if p_apr.exists():
            apr_m = gpd.read_file(p_apr).to_crs(crs_m)
            if len(apr_m):
                apr_in = gpd.sjoin(apr_m[["OBJECTID", "geometry"]], com_m[["CUT", "geometry"]], how="inner", predicate="within")
                if len(apr_in):
                    j_apr = gpd.sjoin(b5, apr_in[["OBJECTID", "geometry"]], how="inner", predicate="intersects")
                    for rid, cnt in j_apr.groupby("ID")["OBJECTID"].nunique().items():
                        apr5_map[rid] = apr5_map.get(rid, 0) + int(cnt)

        print(f"  Exposición individual calculada para región {cod} ({len(rel_sub)} depósitos evaluados)")

    return pd.DataFrame({
        "ID": list(pob1_map.keys()),
        "pob_1km_dep": list(pob1_map.values()),
        "pob_5km_dep": list(pob5_map.values()),
        "n_apr_5km_dep": list(apr5_map.values()),
    })


def generar_economia_circular() -> None:
    print("=== Generando módulo de Economía Circular Minera (Minería Secundaria + Doble Dividendo) ===")
    p_rel_enr = OUTPUT_DIR / "consolidado_relaves_enriquecidos_fase1.csv"
    p_rel_pol = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_poligonos"]["archivo"]
    p_gq = DATA_RAW_DIR / FUENTES_OFICIALES["relaves_geoquimica"]["archivo"]
    p_com_simp = DATA_RAW_DIR / "ine_censo2024_comunas_chile_simp.geojson"

    for p in (p_rel_enr, p_rel_pol, p_gq, p_com_simp):
        if not p.exists():
            raise FileNotFoundError(f"Falta archivo requerido: {p}")

    df_rel = pd.read_csv(p_rel_enr)
    rel_pol = gpd.read_file(p_rel_pol)
    rel_pol = rel_pol[~rel_pol["ESTADO_INSTALACION_2026"].astype(str).str.upper().isin(ESTADOS_EXCLUIDOS)].copy()
    rel_pol["geometry"] = rel_pol.geometry.make_valid()

    # 1. Geoquímica completa de minerales críticos y Tierras Raras (2.131 muestras -> 828 depósitos, <=500 m)
    gq = gpd.read_file(p_gq)
    for c in REE14_COLS + ["CON_Y", "CON_SC", "CON_CU", "CON_CO", "CON_V", "CON_MO", "CON_AG", "CON_AU", "CON_ZN", "CON_NI", "POR_FE2O3", "POR_SIO2", "POR_AL2O3", "POR_S", "CON_AS"]:
        if c in gq.columns:
            gq[c] = pd.to_numeric(gq[c], errors="coerce")

    gq["REE14"] = gq[REE14_COLS].sum(axis=1, min_count=1)
    gq["REY"] = gq[REE14_COLS + ["CON_Y", "CON_SC"]].sum(axis=1, min_count=1)

    # Enlace espacial en UTM 19S para norte/centro y 18S para sur (Aysén/Maule)
    joins = []
    for zona_crs, reg_filter in [
        ("EPSG:32719", rel_pol["CUT_REG"].isin(["15", "01", "02", "03", "04", "05", "13", "06"])),
        ("EPSG:32718", ~rel_pol["CUT_REG"].isin(["15", "01", "02", "03", "04", "05", "13", "06"])),
    ]:
        rp_z = rel_pol[reg_filter].to_crs(zona_crs)
        if len(rp_z) == 0:
            continue
        gq_z = gq.drop(columns=["ID"], errors="ignore").to_crs(zona_crs)
        j = gpd.sjoin_nearest(
            gq_z,
            rp_z[["ID", "geometry"]],
            how="inner",
            max_distance=500.0,
            distance_col="dist_gq_m",
        )
        joins.append(pd.DataFrame(j.drop(columns=["geometry"])))
    gq_joined = pd.concat(joins, ignore_index=True).sort_values("dist_gq_m").drop_duplicates(subset=["OBJECTID"])

    gq_agg = (
        gq_joined.groupby("ID")
        .agg(
            n_muestras_ec=("OBJECTID", "count"),
            cu_med_gt=("CON_CU", "median"),
            cu_max_gt=("CON_CU", "max"),
            co_med_gt=("CON_CO", "median"),
            co_max_gt=("CON_CO", "max"),
            ree14_med_gt=("REE14", "median"),
            rey_med_gt=("REY", "median"),
            rey_max_gt=("REY", "max"),
            v_med_gt=("CON_V", "median"),
            mo_med_gt=("CON_MO", "median"),
            ag_med_gt=("CON_AG", "median"),
            au_med_gt=("CON_AU", "median"),
            zn_med_gt=("CON_ZN", "median"),
            fe2o3_med_pct=("POR_FE2O3", "median"),
            sio2_med_pct=("POR_SIO2", "median"),
            al2o3_med_pct=("POR_AL2O3", "median"),
            s_med_pct=("POR_S", "median"),
        )
        .reset_index()
    )
    gq_agg["cu_med_pct"] = (gq_agg["cu_med_gt"] / 10000.0).round(4)

    # 2. Exposición individual por depósito (pob <=1 km, pob <=5 km, APR <=5 km)
    df_exp = calcular_exposicion_por_deposito(rel_pol)

    # 3. Integrar tabla maestra de Economía Circular (828 depósitos)
    df = df_rel.merge(gq_agg, on="ID", how="left").merge(df_exp, on="ID", how="left")
    df["n_muestras_ec"] = df["n_muestras_ec"].fillna(0).astype(int)
    df["pob_1km_dep"] = df["pob_1km_dep"].fillna(0).astype(int)
    df["pob_5km_dep"] = df["pob_5km_dep"].fillna(0).astype(int)
    df["n_apr_5km_dep"] = df["n_apr_5km_dep"].fillna(0).astype(int)
    df["cod_region"] = df["CUT_REG"].astype(int)

    # Percentiles nacionales (p75 y p90) sobre depósitos con muestra geoquímica
    umbrales = {}
    for key, col, nombre, unidad in MINERALES_CRITICOS:
        s = df[col].dropna()
        p50 = float(s.quantile(0.50))
        p75 = float(s.quantile(0.75))
        p90 = float(s.quantile(0.90))
        vmax = float(s.max())
        umbrales[key] = {
            "col": col,
            "nombre": nombre,
            "unidad": unidad,
            "n_dep": int(len(s)),
            "p50": round(p50, 2),
            "p75": round(p75, 2),
            "p90": round(p90, 2),
            "max": round(vmax, 2),
        }

    # Clasificación transparente de Doble Dividendo (sin pesos arbitrarios)
    top10_list = []
    top25_list = []
    cats = []
    es_pasivo_list = []
    presion_list = []

    for _, row in df.iterrows():
        est = str(row["ESTADO_INSTALACION_2026"]).upper()
        es_pasivo = est in ("ABANDONADO", "INACTIVO")
        presion = bool(
            (row["pob_5km_dep"] > 0)
            or bool(row["muro_aguas_arriba"])
            or bool(row["cerca_cauce_500m"])
            or (row["n_apr_5km_dep"] > 0)
        )
        es_pasivo_list.append(es_pasivo)
        presion_list.append(presion)

        if row["n_muestras_ec"] == 0:
            top10_list.append("")
            top25_list.append("")
            cats.append("Sin muestra geoquímica")
            continue

        m10, m25 = [], []
        for key, col, _, _ in MINERALES_CRITICOS:
            val = row[col]
            if pd.notna(val):
                if val >= umbrales[key]["p90"]:
                    m10.append(key.upper())
                if val >= umbrales[key]["p75"]:
                    m25.append(key.upper())
        top10_list.append(", ".join(m10))
        top25_list.append(", ".join(m25))

        if es_pasivo and presion and len(m10) > 0:
            cats.append("Doble Dividendo Prioritario")
        elif es_pasivo and presion and len(m25) > 0:
            cats.append("Doble Dividendo Potencial")
        elif len(m25) > 0:
            cats.append("Potencial Minero (Top 25 %)")
        else:
            cats.append("Geoquímica bajo p75")

    df["es_pasivo"] = es_pasivo_list
    df["tiene_presion_territorial"] = presion_list
    df["minerales_top10_p90"] = top10_list
    df["minerales_top25_p75"] = top25_list
    df["categoria_doble_dividendo"] = cats

    # Guardar CSV y resumen JSON
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUTPUT_DIR / "chile_economia_circular_relaves.csv"
    df.sort_values(["cod_region", "categoria_doble_dividendo", "pob_5km_dep"], ascending=[True, True, False]).to_csv(
        out_csv, index=False, encoding="utf-8-sig"
    )
    print(f"[CSV ECONOMÍA CIRCULAR GUARDADO] {out_csv} ({len(df)} depósitos)")

    cat_counts = df["categoria_doble_dividendo"].value_counts().to_dict()
    resumen_ec = {
        "total_depositos": int(len(df)),
        "depositos_con_geoquimica": int((df["n_muestras_ec"] > 0).sum()),
        "categorias": cat_counts,
        "umbrales_nacionales": umbrales,
    }
    out_json = OUTPUT_DIR / "chile_economia_circular_resumen.json"
    out_json.write_text(json.dumps(resumen_ec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[RESUMEN EC GUARDADO] {out_json}")
    print("Categorías Doble Dividendo:", cat_counts)
    print("Umbrales nacionales p75 / p90:")
    for k, u in umbrales.items():
        print(f"  {u['nombre']:30s}: p50={u['p50']} | p75={u['p75']} | p90={u['p90']} | max={u['max']} {u['unidad']}")

    # 4. Construir mapa web interactivo economia_circular.html
    construir_mapa_economia_circular(df, umbrales, p_com_simp)


def construir_mapa_economia_circular(df: pd.DataFrame, umbrales: dict, p_com_simp: Path) -> None:
    # Contornos regionales ligeros para contexto geográfico y bounds continentales
    com_g = gpd.read_file(p_com_simp)
    reg_bounds = {}
    reg_polys = []
    for cod in REGIONES_CON_RELAVES:
        sub = com_g[com_g["COD_REGION"] == cod]
        sub_cont = sub[sub.geometry.bounds["maxx"] > -76.5]
        b = (sub_cont if len(sub_cont) else sub).total_bounds
        reg_bounds[str(cod)] = [round(float(b[1]), 4), round(float(b[0]), 4), round(float(b[3]), 4), round(float(b[2]), 4)]
        # Disolver límites regionales simplificados (~1 km) solo como referencia visual liviana
        geom_u = sub.geometry.make_valid().union_all().simplify(0.01, preserve_topology=True)
        reg_polys.append({"cod_region": cod, "nombre": NOMBRES_CORTOS[cod], "geometry": geom_u})

    reg_gdf = gpd.GeoDataFrame(reg_polys, crs="EPSG:4326")
    reg_json = redondear_coords(json.loads(reg_gdf.to_json()), ndigits=3)

    # Registros compactos de los 828 depósitos para renderizado Canvas y filtros instantáneos
    recs = []
    for _, r in df.iterrows():
        recs.append({
            "id": str(r["ID"]),
            "reg": int(r["cod_region"]),
            "rnom": NOMBRES_CORTOS.get(int(r["cod_region"]), str(r["REGION"])),
            "com": str(r["COMUNA"]),
            "emp": str(r["NOMBRE_EMPRESA_O_PRODUCTOR_MINE"]) if pd.notna(r["NOMBRE_EMPRESA_O_PRODUCTOR_MINE"]) else "—",
            "fae": str(r["NOMBRE_FAENA"]) if pd.notna(r["NOMBRE_FAENA"]) else "—",
            "ins": str(r["NOMBRE_INSTALACION"]) if pd.notna(r["NOMBRE_INSTALACION"]) else "—",
            "est": str(r["ESTADO_INSTALACION_2026"]),
            "pas": bool(r["es_pasivo"]),
            "aa": bool(r["muro_aguas_arriba"]),
            "cauce": bool(r["cerca_cauce_500m"]),
            "dc": round(float(r["dist_cauce_m"]), 0) if pd.notna(r["dist_cauce_m"]) else None,
            "ton": int(r["TONELAJE_AUTORIZADO"]) if pd.notna(r["TONELAJE_AUTORIZADO"]) and r["TONELAJE_AUTORIZADO"] > 0 else 0,
            "p1": int(r["pob_1km_dep"]),
            "p5": int(r["pob_5km_dep"]),
            "apr5": int(r["n_apr_5km_dep"]),
            "ngq": int(r["n_muestras_ec"]),
            "cu": round(float(r["cu_med_gt"]), 1) if pd.notna(r["cu_med_gt"]) else None,
            "cu_max": round(float(r["cu_max_gt"]), 1) if pd.notna(r["cu_max_gt"]) else None,
            "co": round(float(r["co_med_gt"]), 1) if pd.notna(r["co_med_gt"]) else None,
            "rey": round(float(r["rey_med_gt"]), 1) if pd.notna(r["rey_med_gt"]) else None,
            "v": round(float(r["v_med_gt"]), 1) if pd.notna(r["v_med_gt"]) else None,
            "mo": round(float(r["mo_med_gt"]), 1) if pd.notna(r["mo_med_gt"]) else None,
            "ag": round(float(r["ag_med_gt"]), 1) if pd.notna(r["ag_med_gt"]) else None,
            "fe": round(float(r["fe2o3_med_pct"]), 2) if pd.notna(r["fe2o3_med_pct"]) else None,
            "sio2": round(float(r["sio2_med_pct"]), 1) if pd.notna(r["sio2_med_pct"]) else None,
            "as": round(float(r["as_max_mgkg"]), 1) if pd.notna(r["as_max_mgkg"]) else None,
            "s": round(float(r["s_med_pct"]), 2) if pd.notna(r["s_med_pct"]) else None,
            "m10": str(r["minerales_top10_p90"]) if pd.notna(r["minerales_top10_p90"]) else "",
            "m25": str(r["minerales_top25_p75"]) if pd.notna(r["minerales_top25_p75"]) else "",
            "cat": str(r["categoria_doble_dividendo"]),
            "lat": round(float(r["LATITUD"]), 5),
            "lon": round(float(r["LONGITUD"]), 5),
        })

    m = folium.Map(location=[-30.5, -70.8], zoom_start=6, tiles=None, control_scale=True, prefer_canvas=True)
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

    reg_gj = folium.GeoJson(
        data=reg_json,
        name="Regiones",
        style_function=lambda _f: {"fillColor": "#CBD5E1", "color": "#64748B", "weight": 1.1, "fillOpacity": 0.08},
        interactive=False,
    )
    reg_gj.add_to(m)

    map_var = m.get_name()
    reg_var = reg_gj.get_name()

    macro_btns = "".join(
        f"<button id='mz-{mz['id']}' class='mz-btn{' active' if mz['id']=='todas' else ''}' onclick=\"selectMacro('{mz['id']}')\">{html.escape(mz['label'])}</button>"
        for mz in MACROZONAS_EC
    )
    reg_chks = ""
    for cod in REGIONES_CON_RELAVES:
        cnt = int((df["cod_region"] == cod).sum())
        reg_chks += (
            f"<label class='reg-lbl'><input type='checkbox' class='reg-chk' value='{cod}' checked onchange='onRegToggle()' />"
            f"<span>{html.escape(NOMBRES_CORTOS[cod])}</span><span class='chk-cnt'>{cnt}</span></label>"
        )

    ui_html = f"""
    <style>
      html, body {{ margin:0; padding:0; height:100%; width:100%; font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
      .caution-banner {{
        position:fixed; top:10px; left:50%; transform:translateX(-50%); z-index:1200;
        background:#ECFDF5; color:#065F46; border:1.5px solid #059669; border-radius:999px;
        padding:6px 14px; font-size:12.5px; font-weight:700; box-shadow:0 3px 12px rgba(15,23,42,.15);
        display:flex; align-items:center; gap:6px; white-space:nowrap; max-width:calc(100vw - 20px);
      }}
      .caution-banner small {{ font-weight:400; color:#047857; font-size:11px; }}
      .panel-toggle-btn {{
        display:none; position:fixed; bottom:16px; left:12px; z-index:1250;
        background:#0F172A; color:#FFF; border:none; border-radius:999px;
        padding:10px 16px; font-size:13px; font-weight:700; box-shadow:0 4px 14px rgba(15,23,42,.3); cursor:pointer;
      }}
      .control-panel {{
        position:fixed; top:52px; left:12px; z-index:1150; width:332px; max-height:calc(100vh - 70px);
        overflow-y:auto; background:rgba(255,255,255,.97); backdrop-filter:blur(6px);
        border:1px solid #CBD5E1; border-radius:12px; padding:12px 14px;
        box-shadow:0 6px 20px rgba(15,23,42,.14); color:#0F172A;
      }}
      .panel-title {{ font-size:15px; font-weight:800; margin:0 0 2px; }}
      .panel-sub {{ font-size:11px; color:#475569; margin:0 0 8px; }}
      .sec-label {{
        font-size:10.5px; font-weight:700; text-transform:uppercase; letter-spacing:.04em;
        color:#475569; margin:9px 0 5px; display:flex; justify-content:space-between; align-items:center;
      }}
      .ind-select {{
        width:100%; padding:7px 8px; border-radius:8px; border:1.5px solid #CBD5E1;
        background:#F8FAFC; color:#0F172A; font-size:12.2px; font-weight:700; cursor:pointer;
      }}
      .mz-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:4px; margin-bottom:5px; }}
      .mz-btn {{
        border:1px solid #CBD5E1; background:#F8FAFC; color:#1E293B; border-radius:7px;
        padding:5px 4px; font-size:10.8px; font-weight:700; cursor:pointer;
      }}
      .mz-btn.active {{ background:#065F46; color:#FFF; border-color:#065F46; }}
      details.box-det {{
        border:1px solid #E2E8F0; border-radius:8px; padding:5px 8px; background:#F8FAFC; margin-bottom:6px;
      }}
      details.box-det summary {{
        font-size:11.5px; font-weight:700; color:#065F46; cursor:pointer; user-select:none;
        list-style:none; display:flex; justify-content:space-between;
      }}
      .reg-list {{ margin-top:5px; display:grid; grid-template-columns:1fr 1fr; gap:3px 6px; border-top:1px solid #E2E8F0; padding-top:5px; }}
      .reg-lbl {{ display:flex; align-items:center; gap:4px; font-size:11px; cursor:pointer; }}
      .reg-lbl span:first-of-type {{ flex:1; }}
      .chk-row {{ display:flex; align-items:center; gap:6px; font-size:11.8px; padding:2.5px 0; cursor:pointer; user-select:none; }}
      .chk-row input {{ width:15px; height:15px; accent-color:#065F46; cursor:pointer; }}
      .chk-cnt {{ font-size:10px; font-weight:700; color:#334155; background:#E2E8F0; border-radius:999px; padding:1px 6px; }}
      .kpi-box {{
        margin-top:7px; background:#F0FDF4; border-radius:8px; padding:7px 9px;
        border-left:4px solid #059669; font-size:11.5px;
      }}
      .kpi-main {{ font-size:14px; font-weight:800; color:#064E3B; }}
      .kpi-sub {{ font-size:10.5px; color:#334155; margin-top:2px; }}
      .leg-box {{ display:flex; flex-direction:column; gap:4px; font-size:11px; }}
      .leg-item {{ display:flex; align-items:center; gap:6px; color:#334155; }}
      .dot-sw {{ width:11px; height:11px; border-radius:50%; border:1.5px solid #1F2937; flex-shrink:0; }}
      .top-list {{ margin-top:6px; max-height:190px; overflow-y:auto; border-top:1px solid #E2E8F0; padding-top:4px; }}
      .top-item {{
        padding:4px 5px; border-bottom:1px solid #E2E8F0; font-size:11px; cursor:pointer; border-radius:4px;
      }}
      .top-item:hover {{ background:#E0F2FE; }}
      .mini-btn {{ font-size:10.5px; font-weight:700; padding:2px 7px; border-radius:6px; border:1px solid #CBD5E1; background:#FFF; cursor:pointer; }}
      .panel-foot {{ margin-top:8px; padding-top:7px; border-top:1px solid #E2E8F0; font-size:10px; color:#64748B; line-height:1.35; }}
      .leaflet-control-zoom {{ top:52px !important; }}
      @media (max-width: 720px) {{
        .caution-banner {{ top:8px; padding:5px 10px; font-size:11px; }}
        .caution-banner small {{ display:none; }}
        .panel-toggle-btn {{ display:block; }}
        .control-panel {{ top:auto; bottom:62px; left:10px; right:10px; width:auto; max-height:66vh; display:none; }}
        .control-panel.open {{ display:block; }}
        .leaflet-control-zoom {{ top:46px !important; }}
      }}
    </style>

    <div class="caution-banner" role="note">
      <span>&#9851;&#65039; Potencial geoquímico preliminar &ne; viabilidad económica</span>
      <small>&middot; Tamizaje territorial de economía circular minera (no es reserva explotable)</small>
    </div>

    <button id="panelToggleBtn" class="panel-toggle-btn" onclick="toggleMobilePanel()">&#9776; Economía Circular</button>

    <aside id="controlPanel" class="control-panel">
      <h1 class="panel-title">&#9851;&#65039; Economía Circular en Relaves</h1>
      <p class="panel-sub">
        <a href="index.html" style="color:#1D356B;font-weight:700;text-decoration:none;">&#128506;&#65039; Mapa Cercanía</a> &middot;
        <a href="comparativa.html" style="color:#1D356B;font-weight:700;text-decoration:none;">&#128202; Tabla Nacional</a>
      </p>

      <div class="sec-label">Enfoque / Mineral crítico</div>
      <select id="viewSelect" class="ind-select" onchange="setVista(this.value)">
        <option value="doble" selected>&#9851;&#65039; Doble Dividendo (Remediación + Valorización)</option>
        <option value="cu">Cobre (Cu — mediana g/T)</option>
        <option value="co">Cobalto (Co — mediana g/T)</option>
        <option value="rey">Tierras Raras + Y + Sc (REY — mediana g/T)</option>
        <option value="v">Vanadio (V — mediana g/T)</option>
        <option value="mo">Molibdeno (Mo — mediana g/T)</option>
        <option value="ag">Plata (Ag — mediana g/T)</option>
        <option value="fe">Hierro (Fe₂O₃ — mediana %)</option>
      </select>

      <div class="sec-label">
        <span>Regiones o macrozona</span>
        <button class="mini-btn" onclick="fitSelected()">&#127919; Enfocar</button>
      </div>
      <div class="mz-grid">{macro_btns}</div>
      <details class="box-det">
        <summary><span>Selección libre (<span id="selCnt">9</span> de 9 reg. con relaves)</span><span>&#9662;</span></summary>
        <div class="reg-list">{reg_chks}</div>
      </details>

      <div class="sec-label">Filtros rápidos</div>
      <label class="chk-row"><input type="checkbox" id="fPasivos" onchange="refresh()" /><span>Solo pasivos (Abandonado / Inactivo)</span></label>
      <label class="chk-row"><input type="checkbox" id="fPob5" onchange="refresh()" /><span>Solo con población a &le; 5 km</span></label>
      <label class="chk-row"><input type="checkbox" id="fAA" onchange="refresh()" /><span>Solo muro &laquo;aguas arriba&raquo;</span></label>
      <label class="chk-row"><input type="checkbox" id="fConGq" checked onchange="refresh()" /><span>Ocultar depósitos sin dato geoquímico</span></label>
      <label class="chk-row"><input type="checkbox" id="fSizeTon" checked onchange="refresh()" /><span>Tamaño proporcional a tonelaje autorizado</span></label>

      <div class="kpi-box">
        <div class="kpi-main" id="kpiMain">—</div>
        <div class="kpi-sub" id="kpiSub">—</div>
      </div>

      <details class="box-det" style="margin-top:7px;">
        <summary><span>&#127942; Top 10 en vista actual (clic para ubicar)</span><span>&#9662;</span></summary>
        <div id="topList" class="top-list"></div>
      </details>

      <div class="sec-label">Leyenda</div>
      <div id="legBox" class="leg-box"></div>

      <div class="panel-foot">
        <div style="margin-bottom:4px;">
          <a href="output/chile_economia_circular_relaves.csv" download style="color:#065F46;font-weight:700;text-decoration:none;">&#11015;&#65039; Descargar CSV Economía Circular (828 dep.)</a>
        </div>
        <b>Fuentes:</b> Sernageomin 2026 (Catastro + Registro Geoquímico, 2.131 muestras), INE Censo 2024 y MOP (DGA/DOH). Percentiles p75/p90 calculados sobre los depósitos muestreados de Chile.
      </div>
    </aside>

    <script>
      (function() {{
        const DATA = {json.dumps(recs, ensure_ascii=False)};
        const UMBRALES = {json.dumps(umbrales, ensure_ascii=False)};
        const REG_BOUNDS = {json.dumps(reg_bounds)};
        const MACROS = {json.dumps({mz["id"]: mz["regiones"] for mz in MACROZONAS_EC})};
        const MAP_NAME = "{map_var}";
        const REG_LAYER_NAME = "{reg_var}";

        const DOBLE_STYLE = {{
          "Doble Dividendo Prioritario": {{ fill: "#D55E00", stroke: "#FFFFFF", z: 5, desc: "Pasivo + presión territorial + mineral en Top 10 % nacional (≥p90)" }},
          "Doble Dividendo Potencial":   {{ fill: "#E69F00", stroke: "#1F2937", z: 4, desc: "Pasivo + presión territorial + mineral en Top 25 % nacional (≥p75)" }},
          "Potencial Minero (Top 25 %)": {{ fill: "#0072B2", stroke: "#FFFFFF", z: 3, desc: "Mineral crítico ≥p75 (activo o pasivo remoto)" }},
          "Geoquímica bajo p75":         {{ fill: "#009E73", stroke: "#FFFFFF", z: 2, desc: "Con muestra geoquímica, por debajo de p75 nacional" }},
          "Sin muestra geoquímica":      {{ fill: "#94A3B8", stroke: "#475569", z: 1, desc: "Sin muestras (≤500 m) en Registro Geoquímico" }}
        }};

        // Paleta secuencial Viridis/Cividis apta para daltonismo para concentraciones minerales
        function colorMineral(val, u) {{
          if (val === null || val === undefined) return {{ fill: "#CBD5E1", stroke: "#64748B" }};
          if (val >= u.p90) return {{ fill: "#D55E00", stroke: "#FFFFFF" }}; // Top 10%
          if (val >= u.p75) return {{ fill: "#E69F00", stroke: "#1F2937" }}; // p75-p90
          if (val >= u.p50) return {{ fill: "#0072B2", stroke: "#FFFFFF" }}; // p50-p75
          return {{ fill: "#56B4E9", stroke: "#1E293B" }};                   // <p50
        }}

        let activeVista = "doble";
        let selectedRegs = new Set({json.dumps(REGIONES_CON_RELAVES)});
        let layerGroup = null;
        let canvasRenderer = null;
        let markerById = {{}};

        function getMap() {{ return window[MAP_NAME]; }}
        function esc(s) {{ return String(s || "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c])); }}
        function fmtInt(n) {{ return (n === null || n === undefined || isNaN(n)) ? "—" : Math.round(n).toString().replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, "."); }}
        function fmtTon(t) {{
          if (!t) return "Sin dato";
          if (t >= 1e6) return (t / 1e6).toFixed(1).replace(".", ",") + " Mt";
          if (t >= 1e3) return Math.round(t / 1e3) + " kt";
          return fmtInt(t) + " t";
        }}

        function radiusForTon(t, scaleOn) {{
          if (!scaleOn) return 5.5;
          if (!t || t <= 0) return 4.2;
          return Math.max(4.5, Math.min(13.5, 2.2 + Math.log10(t) * 1.15));
        }}

        function buildPopup(r) {{
          const cuPct = r.cu !== null ? ` (${{(r.cu / 10000).toFixed(2).replace(".", ",")}} %)` : "";
          const badgeCat = `<span style='display:inline-block;background:${{(DOBLE_STYLE[r.cat]||{{fill:"#64748b"}}).fill}};color:#fff;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;text-shadow:0 1px 1px rgba(0,0,0,.3);'>${{esc(r.cat)}}</span>`;
          const aaB = r.aa ? " <span style='background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;'>AGUAS ARRIBA</span>" : "";
          const gqBlock = r.ngq > 0 ? `<div style='margin-top:6px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:5px 7px;font-size:11px;'>
            <div style='font-weight:700;margin-bottom:2px;'>Minerales críticos (mediana, n=${{r.ngq}})</div>
            <div style='display:grid;grid-template-columns:1fr 1fr;gap:2px 6px;'>
              <div><b>Cu:</b> ${{r.cu ?? "—"}} g/T${{cuPct}}</div>
              <div><b>Co:</b> ${{r.co ?? "—"}} g/T</div>
              <div><b>REY (REE+Y+Sc):</b> ${{r.rey ?? "—"}} g/T</div>
              <div><b>Vanadio (V):</b> ${{r.v ?? "—"}} g/T</div>
              <div><b>Molibdeno (Mo):</b> ${{r.mo ?? "—"}} g/T</div>
              <div><b>Plata (Ag):</b> ${{r.ag ?? "—"}} g/T</div>
              <div><b>Hierro (Fe₂O₃):</b> ${{r.fe ?? "—"}} %</div>
              <div><b>Sílice (SiO₂):</b> ${{r.sio2 ?? "—"}} %</div>
            </div>
            <div style='margin-top:3px;font-size:10.2px;color:#475569;'>
              <b>Destaca ≥p90:</b> ${{r.m10 || "Ninguno"}} &middot; <b>≥p75:</b> ${{r.m25 || "Ninguno"}}<br>
              As máx.: ${{r.as ?? "—"}} mg/kg &middot; Azufre S med.: ${{r.s ?? "—"}} %
            </div>
          </div>` : `<div style='margin-top:5px;font-size:10.5px;color:#64748b;font-style:italic;'>Sin muestra en Registro Geoquímico Sernageomin.</div>`;

          return `<div style='font-family:system-ui,sans-serif;width:272px;max-width:78vw;font-size:11.5px;line-height:1.33;color:#0f172a;'>
            <div style='font-size:13.5px;font-weight:800;'>${{esc(r.ins)}}</div>
            <div style='font-size:10.8px;color:#475569;margin-bottom:5px;'>Faena: ${{esc(r.fae)}} &middot; ID ${{esc(r.id)}}</div>
            <div style='margin-bottom:5px;'>${{badgeCat}}${{aaB}}</div>
            <div><b>Estado 2026:</b> ${{esc(r.est)}} &middot; <b>Tonelaje aut.:</b> ${{fmtTon(r.ton)}}</div>
            <div><b>Ubicación:</b> ${{esc(r.com)}}, ${{esc(r.rnom)}}</div>
            <div style='margin-top:5px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:4px 6px;font-size:10.8px;color:#78350f;'>
              <b>Exposición territorial del depósito:</b><br>
              Pob. &le;1 km: <b>${{fmtInt(r.p1)}}</b> &middot; Pob. &le;5 km: <b>${{fmtInt(r.p5)}}</b><br>
              APR &le;5 km: <b>${{r.apr5}}</b> &middot; Dist. cauce DGA: <b>${{r.dc !== null ? fmtInt(r.dc)+" m" : "—"}}</b>
            </div>
            ${{gqBlock}}
            <div style='font-size:9.6px;color:#64748b;margin-top:4px;'>Tamizaje preliminar; no implica factibilidad económica ni reserva explotable.</div>
          </div>`;
        }}

        function updateLegend() {{
          const lb = document.getElementById("legBox");
          if (activeVista === "doble") {{
            lb.innerHTML = Object.entries(DOBLE_STYLE).map(([k, s]) =>
              `<div class='leg-item'><span class='dot-sw' style='background:${{s.fill}};border-color:${{s.stroke}};'></span><span><b>${{k}}</b><br><span style='font-size:10px;color:#64748b;'>${{s.desc}}</span></span></div>`
            ).join("");
          }} else {{
            const u = UMBRALES[activeVista];
            lb.innerHTML = `
              <div class='leg-item'><span class='dot-sw' style='background:#D55E00;border-color:#FFF;'></span><span><b>Top 10 % nacional</b> (&ge; ${{u.p90}} ${{u.unidad}})</span></div>
              <div class='leg-item'><span class='dot-sw' style='background:#E69F00;border-color:#1F2937;'></span><span><b>Percentil 75–90</b> (${{u.p75}} – ${{u.p90}} ${{u.unidad}})</span></div>
              <div class='leg-item'><span class='dot-sw' style='background:#0072B2;border-color:#FFF;'></span><span><b>Percentil 50–75</b> (${{u.p50}} – ${{u.p75}} ${{u.unidad}})</span></div>
              <div class='leg-item'><span class='dot-sw' style='background:#56B4E9;border-color:#1E293B;'></span><span><b>Bajo mediana</b> (&lt; ${{u.p50}} ${{u.unidad}})</span></div>
              <div class='leg-item'><span class='dot-sw' style='background:#CBD5E1;border-color:#64748B;'></span><span>Sin muestra geoquímica</span></div>
            `;
          }}
        }}

        window.focusDep = function(id) {{
          const mk = markerById[id];
          const map = getMap();
          if (mk && map) {{
            map.setView(mk.getLatLng(), 12);
            mk.openPopup();
          }}
        }};

        window.refresh = function() {{
          const map = getMap();
          if (!map) return;
          if (!canvasRenderer) canvasRenderer = L.canvas({{ padding: 0.5 }});
          if (!layerGroup) layerGroup = L.layerGroup().addTo(map);
          layerGroup.clearLayers();
          markerById = {{}};

          const onlyPas = document.getElementById("fPasivos").checked;
          const onlyPob5 = document.getElementById("fPob5").checked;
          const onlyAA = document.getElementById("fAA").checked;
          const hideNoGq = document.getElementById("fConGq").checked;
          const scaleTon = document.getElementById("fSizeTon").checked;

          // Actualizar estilo de contornos regionales
          const rLyr = window[REG_LAYER_NAME];
          if (rLyr) {{
            rLyr.eachLayer(sub => {{
              const inS = selectedRegs.has(sub.feature.properties.cod_region);
              sub.setStyle({{
                fillColor: inS ? "#CBD5E1" : "#F1F5F9",
                color: inS ? "#475569" : "#CBD5E1",
                weight: inS ? 1.3 : 0.6,
                fillOpacity: inS ? 0.12 : 0.03
              }});
            }});
          }}

          let filtered = DATA.filter(r => {{
            if (!selectedRegs.has(r.reg)) return false;
            if (onlyPas && !r.pas) return false;
            if (onlyPob5 && r.p5 <= 0) return false;
            if (onlyAA && !r.aa) return false;
            if (hideNoGq && r.ngq === 0) return false;
            return true;
          }});

          // Ordenar para que los prioritarios/mayores valores queden encima en el canvas
          filtered.sort((a, b) => {{
            if (activeVista === "doble") {{
              return ((DOBLE_STYLE[a.cat]||{{z:0}}).z - (DOBLE_STYLE[b.cat]||{{z:0}}).z) || (a.p5 - b.p5);
            }}
            return ((a[activeVista] ?? -1) - (b[activeVista] ?? -1));
          }});

          let cntPrio = 0, cntPot = 0, cntTop10 = 0, tonSum = 0;
          const u = activeVista !== "doble" ? UMBRALES[activeVista] : null;

          filtered.forEach(r => {{
            tonSum += (r.ton || 0);
            if (r.cat === "Doble Dividendo Prioritario") cntPrio++;
            if (r.cat === "Doble Dividendo Potencial") cntPot++;
            if (u && r[activeVista] !== null && r[activeVista] >= u.p90) cntTop10++;

            const sty = activeVista === "doble"
              ? (DOBLE_STYLE[r.cat] || {{ fill: "#94A3B8", stroke: "#475569" }})
              : colorMineral(r[activeVista], u);

            const mk = L.circleMarker([r.lat, r.lon], {{
              renderer: canvasRenderer,
              radius: radiusForTon(r.ton, scaleTon),
              color: sty.stroke,
              weight: 1.2,
              fillColor: sty.fill,
              fillOpacity: 0.90
            }});
            const tipExtra = activeVista === "doble"
              ? `${{r.cat}} · Pob.≤5km: ${{fmtInt(r.p5)}}`
              : `${{u.nombre}}: ${{r[activeVista] ?? "s/d"}} ${{u.unidad}}`;
            mk.bindTooltip(`<b>${{esc(r.ins)}}</b> (${{esc(r.com)}})<br>${{tipExtra}}`);
            mk.bindPopup(() => buildPopup(r), {{ maxWidth: 295 }});
            layerGroup.addLayer(mk);
            markerById[r.id] = mk;
          }});

          // KPIs en vivo
          if (activeVista === "doble") {{
            document.getElementById("kpiMain").textContent = `${{cntPrio}} prioritarios · ${{cntPot}} potenciales`;
            document.getElementById("kpiSub").textContent = `${{filtered.length}} depósitos mostrados en ${{selectedRegs.size}} reg. · Tonelaje aut. conjunto: ${{fmtTon(tonSum)}}`;
          }} else {{
            document.getElementById("kpiMain").textContent = `${{cntTop10}} depósitos en Top 10 % (${{u.nombre}})`;
            document.getElementById("kpiSub").textContent = `Umbral p90: ≥ ${{u.p90}} ${{u.unidad}} · p75: ≥ ${{u.p75}} ${{u.unidad}} · ${{filtered.length}} dep. mostrados`;
          }}
          document.getElementById("selCnt").textContent = String(selectedRegs.size);

          // Top 10 clickeable
          let topItems = [...filtered];
          if (activeVista === "doble") {{
            topItems.sort((a, b) => ((DOBLE_STYLE[b.cat]||{{z:0}}).z - (DOBLE_STYLE[a.cat]||{{z:0}}).z) || (b.p5 - a.p5) || (b.ton - a.ton));
          }} else {{
            topItems.sort((a, b) => ((b[activeVista] ?? -1) - (a[activeVista] ?? -1)));
          }}
          const topHtml = topItems.slice(0, 10).map((r, i) => {{
            const metricTxt = activeVista === "doble"
              ? `${{r.m10 || r.m25 || "s/d"}} · Pob.≤5km: ${{fmtInt(r.p5)}}`
              : `<b>${{r[activeVista] ?? "s/d"}} ${{u.unidad}}</b> · ${{fmtTon(r.ton)}}`;
            return `<div class='top-item' onclick="focusDep('${{r.id}}')"><b>${{i+1}}. ${{esc(r.ins)}}</b> <span style='color:#64748b;'>(${{esc(r.com)}})</span><br><span style='font-size:10.3px;color:#065F46;'>${{metricTxt}}</span></div>`;
          }}).join("");
          document.getElementById("topList").innerHTML = topHtml || "<div style='font-size:11px;color:#64748b;padding:4px;'>Sin depósitos con estos filtros.</div>";
          updateLegend();
        }};

        window.fitSelected = function() {{
          const map = getMap();
          if (!map || selectedRegs.size === 0) return;
          let minLat = 90, minLon = 180, maxLat = -90, maxLon = -180;
          selectedRegs.forEach(c => {{
            const b = REG_BOUNDS[String(c)];
            if (!b) return;
            minLat = Math.min(minLat, b[0]); minLon = Math.min(minLon, b[1]);
            maxLat = Math.max(maxLat, b[2]); maxLon = Math.max(maxLon, b[3]);
          }});
          if (minLat < maxLat) map.fitBounds([[minLat, minLon], [maxLat, maxLon]], {{ padding: [24, 24] }});
        }};

        window.selectMacro = function(id) {{
          selectedRegs = new Set(MACROS[id] || []);
          document.querySelectorAll(".reg-chk").forEach(el => el.checked = selectedRegs.has(Number(el.value)));
          document.querySelectorAll(".mz-btn").forEach(b => b.classList.remove("active"));
          document.getElementById("mz-" + id)?.classList.add("active");
          window.refresh();
          window.fitSelected();
        }};

        window.onRegToggle = function() {{
          const s = new Set();
          document.querySelectorAll(".reg-chk").forEach(el => {{ if (el.checked) s.add(Number(el.value)); }});
          selectedRegs = s;
          document.querySelectorAll(".mz-btn").forEach(b => b.classList.remove("active"));
          window.refresh();
        }};

        window.setVista = function(v) {{ activeVista = v; window.refresh(); }};
        window.toggleMobilePanel = function() {{
          const p = document.getElementById("controlPanel");
          const btn = document.getElementById("panelToggleBtn");
          const open = p.classList.toggle("open");
          btn.innerHTML = open ? "&#10005; Cerrar controles" : "&#9776; Economía Circular";
        }};

        window.addEventListener("load", function() {{ window.refresh(); window.fitSelected(); }});
      }})();
    </script>
    """

    m.get_root().header.add_child(
        folium.Element(
            "<title>Economía Circular en Relaves de Chile — Minería Secundaria y Doble Dividendo</title>"
            "<meta name='description' content='Mapa interactivo de potencial geoquímico de minerales críticos (Cu, Co, Tierras Raras, V, Mo, Ag, Fe) y candidatos a Doble Dividendo en depósitos de relaves de Chile.'>"
        )
    )
    m.get_root().html.add_child(folium.Element(ui_html))

    out_html = BASE_DIR / "economia_circular.html"
    m.save(str(out_html))
    print(f"[MAPA ECONOMÍA CIRCULAR GUARDADO] {out_html} ({out_html.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    generar_economia_circular()
