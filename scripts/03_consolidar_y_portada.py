"""Consolida resultados multi-región (CSV + vista comparativa web).

Genera:
  - output/consolidado_relaves_poblacion_comunal.csv
  - output/consolidado_relaves_enriquecidos_fase1.csv
  - comparativa.html (página responsiva en español con tabla regional, ranking comunal y descargas)

Uso:
    python scripts/03_consolidar_y_portada.py --regiones 3,4,5
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config_regiones import BASE_DIR, OUTPUT_DIR, REGIONES_CHILE


def fmt_int(n: float | int) -> str:
    if pd.isna(n):
        return "0"
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_pct(x: float) -> str:
    if pd.isna(x):
        return "0,00 %"
    return f"{float(x):.2f} %".replace(".", ",")


def archivo_html_region(cod_region: int) -> str:
    return "index.html" if cod_region == 4 else f"{REGIONES_CHILE[cod_region]['slug']}.html"


def consolidar(regiones: list[int]) -> None:
    dfs_com = []
    dfs_rel = []
    resumenes = []

    for cod in regiones:
        if cod not in REGIONES_CHILE:
            raise ValueError(f"Código de región inválido: {cod}")
        slug = REGIONES_CHILE[cod]["slug"]
        p_com = OUTPUT_DIR / f"{slug}_relaves_poblacion_comunal.csv"
        p_rel = OUTPUT_DIR / f"{slug}_relaves_enriquecidos_fase1.csv"
        p_aud = OUTPUT_DIR / f"{slug}_verificacion_y_sensibilidad.json"
        if not p_com.exists() or not p_aud.exists():
            raise FileNotFoundError(f"Faltan resultados de región {cod} ({slug}). Ejecuta primero 02_procesar_y_generar_mapa.py --region {cod}")

        df_c = pd.read_csv(p_com)
        df_c.insert(0, "cod_region", cod)
        dfs_com.append(df_c)

        if p_rel.exists():
            df_r = pd.read_csv(p_rel)
            # En el consolidado de depósitos conservamos los depósitos propios de cada región para evitar duplicar fronterizos
            df_r_prop = df_r[df_r["es_region_vecina"] == False].copy()  # noqa: E712
            dfs_rel.append(df_r_prop)

        aud = json.loads(p_aud.read_text(encoding="utf-8"))
        resumenes.append(aud["resumen_regional"])

    df_com_all = pd.concat(dfs_com, ignore_index=True)
    df_rel_all = pd.concat(dfs_rel, ignore_index=True).drop_duplicates(subset=["ID"]) if dfs_rel else pd.DataFrame()

    out_com = OUTPUT_DIR / "consolidado_relaves_poblacion_comunal.csv"
    out_rel = OUTPUT_DIR / "consolidado_relaves_enriquecidos_fase1.csv"
    df_com_all.to_csv(out_com, index=False, encoding="utf-8-sig")
    if len(df_rel_all):
        df_rel_all.to_csv(out_rel, index=False, encoding="utf-8-sig")

    print(f"[CONSOLIDADO COMUNAL] {out_com} ({len(df_com_all)} comunas)")
    print(f"[CONSOLIDADO RELAVES] {out_rel} ({len(df_rel_all)} depósitos únicos)")

    # Totales agregados de las regiones incluidas
    tot_pob = sum(r["poblacion_total_ine"] for r in resumenes)
    tot_vuln = sum(r["pob_vuln_total_ine"] for r in resumenes)
    tot_rel = sum(r["n_relaves_en_region"] for r in resumenes)
    tot_aa = sum(r["n_relaves_aguas_arriba"] for r in resumenes)
    tot_p1 = sum(r["pob_cercana_1km"] for r in resumenes)
    tot_p5 = sum(r["pob_cercana_5km"] for r in resumenes)
    tot_p10 = sum(r["pob_cercana_10km"] for r in resumenes)
    tot_v5 = sum(r["pob_vuln_cercana_5km"] for r in resumenes)
    tot_apr5 = sum(r["n_apr_cercanos_5km"] for r in resumenes)
    tot_apr = sum(r["n_apr_region"] for r in resumenes)
    pct_nacional_relaves = tot_rel / (839 - 11) * 100.0  # sobre 828 depósitos vigentes nacionales

    # Filas tabla comparativa regional
    filas_reg_html = ""
    for r in resumenes:
        cod = r["cod_region"]
        slug = REGIONES_CHILE[cod]["slug"]
        href = archivo_html_region(cod)
        filas_reg_html += (
            f"<tr>"
            f"<td><a class='map-link' href='{href}'><b>{html.escape(r['region'])}</b> &rarr;</a></td>"
            f"<td class='num'>{fmt_int(r['poblacion_total_ine'])}</td>"
            f"<td class='num'><b>{fmt_int(r['n_relaves_en_region'])}</b><br><span class='sub'>Ag. arriba: {r['n_relaves_aguas_arriba']}</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_1km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_1km'])} hab.</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_5km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_5km'])} hab.</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_cercana_10km'])}</b><br><span class='sub'>{fmt_int(r['pob_cercana_10km'])} hab.</span></td>"
            f"<td class='num'><b>{fmt_pct(r['pct_aguas_arriba_1km'])}</b><br><span class='sub'>{fmt_int(r['pob_aguas_arriba_1km'])} hab.</span></td>"
            f"<td class='num'>{r['n_apr_cercanos_5km']} / {r['n_apr_region']}</td>"
            f"<td class='num'><a class='dl-mini' href='output/{slug}_relaves_poblacion_comunal.csv' download>CSV</a></td>"
            f"</tr>"
        )

    filas_reg_html += (
        f"<tr class='tot-row'>"
        f"<td><b>Total ({len(resumenes)} regiones · {len(df_com_all)} comunas)</b></td>"
        f"<td class='num'><b>{fmt_int(tot_pob)}</b></td>"
        f"<td class='num'><b>{fmt_int(tot_rel)}</b><br><span class='sub'>Ag. arriba: {tot_aa}</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p1 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p1)} hab.</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p5 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p5)} hab.</span></td>"
        f"<td class='num'><b>{fmt_pct(tot_p10 / tot_pob * 100)}</b><br><span class='sub'>{fmt_int(tot_p10)} hab.</span></td>"
        f"<td class='num'><b>{fmt_pct(sum(r['pob_aguas_arriba_1km'] for r in resumenes) / tot_pob * 100)}</b></td>"
        f"<td class='num'><b>{tot_apr5} / {tot_apr}</b></td>"
        f"<td class='num'><a class='dl-mini' href='output/consolidado_relaves_poblacion_comunal.csv' download>Todo</a></td>"
        f"</tr>"
    )

    # Top 20 comunas ordenadas por % a <= 1 km
    top_df = df_com_all.sort_values(["pct_cercana_1km", "pob_cercana_1km"], ascending=False).head(20)
    filas_top_html = ""
    for rank, (_, row) in enumerate(top_df.iterrows(), start=1):
        cod = int(row["cod_region"])
        href = archivo_html_region(cod)
        com_tit = html.escape(str(row["comuna"]).title())
        reg_corta = html.escape(str(row["region"]).replace("Región de ", ""))
        filas_top_html += (
            f"<tr>"
            f"<td class='num'>{rank}</td>"
            f"<td><a class='map-link' href='{href}'><b>{com_tit}</b></a> <span class='tag'>{reg_corta}</span></td>"
            f"<td class='num'>{fmt_int(row['poblacion_total_ine'])}</td>"
            f"<td class='num'>{int(row['n_relaves_en_comuna'])} <span class='sub'>({int(row['n_relaves_aguas_arriba'])} AA)</span></td>"
            f"<td class='num'><b>{fmt_pct(row['pct_cercana_1km'])}</b><br><span class='sub'>{fmt_int(row['pob_cercana_1km'])}</span></td>"
            f"<td class='num'>{fmt_pct(row['pct_cercana_5km'])}<br><span class='sub'>{fmt_int(row['pob_cercana_5km'])}</span></td>"
            f"<td class='num'>{fmt_pct(row['pct_vuln_cercana_1km'])}</td>"
            f"<td class='num'>{fmt_pct(row['pct_aguas_arriba_1km'])}</td>"
            f"<td class='num'>{int(row['n_apr_cercanos_5km'])}</td>"
            f"</tr>"
        )

    nav_btns = "".join(
        f"<a class='nav-pill' href='{archivo_html_region(r['cod_region'])}'>&#128506;&#65039; {html.escape(r['region'].replace('Región de ', ''))}</a>"
        for r in resumenes
    )

    page_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Comparativa Regional — Relaves y población en Chile</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: #F8FAFC; color: #0F172A; line-height: 1.45;
    }}
    .banner {{
      background: #FFFBEB; color: #78350F; border-bottom: 1.5px solid #D97706;
      padding: 8px 16px; text-align: center; font-size: 13px; font-weight: 700;
    }}
    .banner span {{ font-weight: 400; color: #92400E; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; padding: 20px 16px 40px; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px; margin-bottom: 18px; }}
    h1 {{ margin: 0 0 4px; font-size: 24px; color: #0F172A; }}
    .lead {{ margin: 0; color: #475569; font-size: 14px; }}
    .nav-row {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .nav-pill {{
      display: inline-block; background: #1D356B; color: #FFFFFF; text-decoration: none;
      padding: 8px 14px; border-radius: 999px; font-size: 13px; font-weight: 700;
    }}
    .nav-pill:hover {{ background: #14264E; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 20px; }}
    .card {{
      background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px;
      padding: 14px 16px; box-shadow: 0 2px 8px rgba(15,23,42,0.04);
      border-top: 4px solid #1D356B;
    }}
    .card-k {{ font-size: 11.5px; text-transform: uppercase; font-weight: 700; color: #475569; }}
    .card-v {{ font-size: 24px; font-weight: 800; margin: 4px 0 2px; color: #0F172A; }}
    .card-s {{ font-size: 12px; color: #64748B; }}
    .dl-bar {{
      display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 20px;
      background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 10px; padding: 12px 14px;
      align-items: center;
    }}
    .dl-btn {{
      display: inline-block; background: #0F172A; color: #FFFFFF; text-decoration: none;
      padding: 7px 12px; border-radius: 8px; font-size: 12.5px; font-weight: 700;
    }}
    .dl-btn.sec {{ background: #E2E8F0; color: #0F172A; }}
    h2 {{ font-size: 17px; margin: 22px 0 10px; color: #0F172A; }}
    .tbl-wrap {{
      overflow-x: auto; background: #FFFFFF; border: 1px solid #E2E8F0;
      border-radius: 12px; box-shadow: 0 2px 8px rgba(15,23,42,0.04);
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid #E2E8F0; text-align: left; }}
    th {{ background: #F1F5F9; color: #334155; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.03em; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .sub {{ font-size: 11px; color: #64748B; font-weight: 400; }}
    .tot-row td {{ background: #F8FAFC; border-top: 2px solid #94A3B8; }}
    .map-link {{ color: #1D356B; text-decoration: none; }}
    .map-link:hover {{ text-decoration: underline; }}
    .dl-mini {{
      display: inline-block; background: #E0ECF4; color: #1D356B; font-weight: 700;
      padding: 3px 8px; border-radius: 6px; text-decoration: none; font-size: 11.5px;
    }}
    .tag {{
      display: inline-block; background: #E2E8F0; color: #334155; font-size: 10.5px;
      padding: 1px 6px; border-radius: 999px; margin-left: 4px; font-weight: 600;
    }}
    footer {{ margin-top: 26px; font-size: 12px; color: #64748B; border-top: 1px solid #E2E8F0; padding-top: 14px; }}
  </style>
</head>
<body>
  <div class="banner">
    &#9888;&#65039; Cercanía no equivale a riesgo
    <span>&middot; Susceptibilidad potencial (Fase 1) &ne; contaminación ni riesgo geotécnico comprobado</span>
  </div>
  <div class="wrap">
    <header>
      <div>
        <h1>Relaves y población en Chile — Comparativa Regional</h1>
        <p class="lead">Cobertura actual: <b>Atacama, Coquimbo y Valparaíso</b> ({fmt_int(tot_rel)} depósitos vigentes = <b>{fmt_pct(pct_nacional_relaves)}</b> del Catastro Nacional Sernageomin 2026).</p>
      </div>
      <div class="nav-row">{nav_btns}</div>
    </header>

    <section class="cards">
      <div class="card">
        <div class="card-k">Población oficial (INE 2024)</div>
        <div class="card-v">{fmt_int(tot_pob)}</div>
        <div class="card-s">{len(df_com_all)} comunas en {len(resumenes)} regiones</div>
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
        <div class="card-k">Sistemas APR a &le; 5 km</div>
        <div class="card-v">{tot_apr5} de {tot_apr}</div>
        <div class="card-s">Pob. vulnerable (0–13 y 60+) a &le;5 km: {fmt_int(tot_v5)} hab. ({fmt_pct(tot_v5 / tot_vuln * 100)})</div>
      </div>
    </section>

    <section class="dl-bar">
      <strong style="font-size:13px;">Descarga directa de datos (CSV UTF-8):</strong>
      <a class="dl-btn" href="output/consolidado_relaves_poblacion_comunal.csv" download>&#11015;&#65039; Tabla comunal consolidada ({len(df_com_all)} comunas)</a>
      <a class="dl-btn sec" href="output/consolidado_relaves_enriquecidos_fase1.csv" download>&#11015;&#65039; Depósitos enriquecidos + geoquímica ({len(df_rel_all)} relaves)</a>
    </section>

    <h2>1. Resumen por región</h2>
    <div class="tbl-wrap">
      <table>
        <thead>
          <tr>
            <th>Región (ir al mapa)</th>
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
        <tbody>{filas_reg_html}</tbody>
      </table>
    </div>

    <h2>2. Top 20 comunas por % de población a &le; 1 km de algún depósito</h2>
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
        <tbody>{filas_top_html}</tbody>
      </table>
    </div>

    <footer>
      <b>Fuentes oficiales:</b> Sernageomin (Catastro Nacional de Depósitos de Relaves 2026 y Registro Geoquímico, excluyendo depósitos <code>ELIMINADO</code>), INE Chile (Censo de Población y Vivienda 2024: <code>Manzanas_Entidades_CPV24</code>, <code>Comunal_CPV24</code> y Tabla oficial D1) y MOP (Red Hidrográfica DGA, APR/DOH y SNASPE). Cálculo métrico en <code>EPSG:32719</code> sin doble conteo, incluyendo depósitos de regiones vecinas dentro de 10 km.
    </footer>
  </div>
</body>
</html>
"""
    out_html = BASE_DIR / "comparativa.html"
    out_html.write_text(page_html, encoding="utf-8")
    print(f"[COMPARATIVA GUARDADA] {out_html} ({out_html.stat().st_size / 1e3:.1f} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Consolida CSVs y genera comparativa.html.")
    parser.add_argument("--regiones", type=str, default="3,4,5", help="Códigos de región separados por coma")
    args = parser.parse_args()
    regs = [int(x.strip()) for x in args.regiones.split(",") if x.strip()]
    consolidar(regs)


if __name__ == "__main__":
    main()
