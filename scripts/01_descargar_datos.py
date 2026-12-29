"""Descarga reproducible de fuentes oficiales (Sernageomin 2026, INE Censo 2024 y MOP/DGA/DOH).

Uso:
    python scripts/01_descargar_datos.py --region 4
    python scripts/01_descargar_datos.py --region 4 --force
"""

from __future__ import annotations

import argparse
import datetime
import json
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config_regiones import DATA_RAW_DIR, FUENTES_OFICIALES, REGIONES_CHILE

SSL_CTX = ssl.create_default_context()
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MapaRelavesChile/2.0)"}

CAMPOS_MANZANAS = [
    "OBJECTID", "CUT", "COD_REGION", "REGION", "COD_PROVINCIA", "PROVINCIA",
    "COMUNA", "AREA_C", "MANZENT", "DISTRITO", "COD_DISTRITO", "COD_LOCALIDAD",
    "LOCALIDAD", "COD_ZONA", "COD_ENTIDAD", "ENTIDAD", "COD_MANZANA", "TIPO_MZ",
    "COD_CATEGORIA", "CATEGORIA", "MZ_BASE_CENSO",
    "n_per", "n_hombres", "n_mujeres", "n_hog",
    "n_edad_0_5", "n_edad_6_13", "n_edad_60_mas",
    "denominador_fuente_agua", "n_fuente_agua_publica",
    "n_fuente_agua_pozo", "n_fuente_agua_camion", "n_fuente_agua_rio",
    "Shape__Area", "Shape__Length",
]

CAMPOS_COMUNAS = [
    "OBJECTID", "CUT", "COD_REGION", "REGION", "COD_PROVINCIA", "PROVINCIA",
    "COMUNA", "n_per", "n_hombres", "n_mujeres", "n_hog",
    "n_edad_0_5", "n_edad_6_13", "n_edad_60_mas",
    "denominador_fuente_agua", "n_fuente_agua_publica",
    "n_fuente_agua_pozo", "n_fuente_agua_camion", "n_fuente_agua_rio",
    "Shape__Area", "Shape__Length",
]

CAMPOS_RELAVES_POLIGONOS = [
    "OBJECTID", "ID", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "CUT_REG",
    "CUT_COM", "REGION", "COMUNA", "ESTADO_INSTALACION_2026", "Shape__Area",
]

CAMPOS_GEOQUIMICA = [
    "OBJECTID", "ID", "NOMBRE_EMP", "NOMBRE_FAE", "NOMBRE_INS", "ESTADO_INS",
    "ORIGEN", "REGION", "COMUNA", "UTM_NORTE", "UTM_ESTE",
    "CON_AS", "CON_PB", "CON_CD", "CON_HG", "CON_CU", "CON_ZN", "CON_CR",
    "CON_NI", "CON_SB", "CON_CO", "CON_V", "CON_MO", "CON_AG", "CON_AU",
    "CON_SC", "CON_Y",
    "CON_LA", "CON_CE", "CON_PR", "CON_ND", "CON_SM", "CON_EU", "CON_GD",
    "CON_TB", "CON_DY", "CON_HO", "CON_ER", "CON_TM", "CON_YB", "CON_LU",
    "POR_S", "POR_FE2O3", "POR_SIO2", "POR_AL2O3",
]

CAMPOS_RED_HIDRO = ["OBJECTID", "ID", "NOMBRE", "TIPO", "ESCALA", "region"]
CAMPOS_APR = ["OBJECTID", "ID_IDE", "REGION", "PROVINCIA", "COMUNA", "NOMBRE_SSR", "TIPO_ORG", "CANT_ARR", "BENEF_EST"]
CAMPOS_SNASPE = ["OBJECTID", "ID_AREA", "TIPO", "NOMBRE", "REGION", "PROVINCIA", "COMUNA", "DECRETO", "ADMINISTRA"]


def fetch_bytes(url: str, data: dict | None = None, timeout: int = 90, retries: int = 4) -> bytes:
    encoded = urllib.parse.urlencode(data).encode("utf-8") if data else None
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=encoded, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read()
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                wait_s = 2 ** attempt
                print(f"  [reintento {attempt}/{retries - 1} en {wait_s}s] {url[:90]} -> {exc}", flush=True)
                time.sleep(wait_s)
    raise RuntimeError(f"Falló descarga tras {retries} intentos ({url}): {last_err}") from last_err


def fetch_json(url: str, data: dict | None = None, timeout: int = 90) -> dict:
    return json.loads(fetch_bytes(url, data=data, timeout=timeout).decode("utf-8"))


def ms_to_iso(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC"
    )


def geojson_tiene_campos(path: Path, requeridos: list[str]) -> bool:
    if not path.exists():
        return False
    try:
        with path.open("r", encoding="utf-8") as fh:
            fc = json.load(fh)
        feats = fc.get("features", [])
        if not feats:
            return False
        props = feats[0].get("properties", {})
        return all(k in props for k in requeridos)
    except Exception:
        return False


def calcular_bbox_geojson(path: Path, pad_deg: float = 0.15, solo_continental: bool = True) -> tuple[float, float, float, float]:
    with path.open("r", encoding="utf-8") as fh:
        fc = json.load(fh)
    xs, ys = [], []

    def walk(c):
        if isinstance(c[0], (int, float)):
            lon, lat = c[0], c[1]
            if (not solo_continental) or (-76.5 <= lon <= -66.0):
                xs.append(lon)
                ys.append(lat)
        else:
            for sub in c:
                walk(sub)

    for ft in fc.get("features", []):
        g = ft.get("geometry")
        if g and g.get("coordinates"):
            walk(g["coordinates"])
    if not xs:
        return calcular_bbox_geojson(path, pad_deg=pad_deg, solo_continental=False)
    return (min(xs) - pad_deg, min(ys) - pad_deg, max(xs) + pad_deg, max(ys) + pad_deg)


def esri_geom_to_geojson(geom: dict | None, gtype: str) -> dict | None:
    if not geom:
        return None
    if gtype == "esriGeometryPoint" and "x" in geom and "y" in geom:
        return {"type": "Point", "coordinates": [geom["x"], geom["y"]]}
    if gtype == "esriGeometryPolyline" and "paths" in geom:
        paths = geom["paths"]
        if len(paths) == 1:
            return {"type": "LineString", "coordinates": paths[0]}
        return {"type": "MultiLineString", "coordinates": paths}
    if gtype == "esriGeometryPolygon" and "rings" in geom:
        return {"type": "Polygon", "coordinates": geom["rings"]}
    return None


def download_arcgis_geojson(
    layer_url: str,
    out_path: Path,
    where: str = "1=1",
    out_fields: str = "*",
    batch_size: int = 1000,
    bbox_wgs84: tuple[float, float, float, float] | None = None,
    required_fields: list[str] | None = None,
    force: bool = False,
) -> None:
    if out_path.exists() and not force:
        if not required_fields or geojson_tiene_campos(out_path, required_fields):
            print(f"[OK] Ya existe: {out_path.name} ({out_path.stat().st_size / 1e6:.2f} MB)")
            return
        print(f"[ACTUALIZAR] {out_path.name} no contiene todos los campos de Fase 1; redescargando...")

    meta = fetch_json(f"{layer_url}?f=json")
    max_rec = meta.get("maxRecordCount", 1000)
    step = min(batch_size, max_rec)
    gtype = meta.get("geometryType", "")

    base_params = {"where": where}
    if bbox_wgs84:
        xmin, ymin, xmax, ymax = bbox_wgs84
        base_params.update(
            {
                "geometry": f"{xmin},{ymin},{xmax},{ymax}",
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
            }
        )

    oid_resp = fetch_json(f"{layer_url}/query", {**base_params, "returnIdsOnly": "true", "f": "json"})
    oids = sorted(oid_resp.get("objectIds") or [])
    total = len(oids)
    print(f"Descargando {out_path.name}: {total} registros (lotes de {step})...")

    all_features = []
    # Usar paginación por OBJECTID (funciona tanto en FeatureServer como en MapServer antiguos sin resultOffset)
    use_geojson = True
    for i in range(0, total, step):
        batch_ids = oids[i : i + step]
        q_params = {
            "objectIds": ",".join(str(x) for x in batch_ids),
            "outFields": out_fields,
            "outSR": "4326",
            "f": "geojson" if use_geojson else "json",
        }
        try:
            chunk = fetch_json(f"{layer_url}/query", q_params, timeout=120)
            if use_geojson and "error" in chunk:
                use_geojson = False
                q_params["f"] = "json"
                chunk = fetch_json(f"{layer_url}/query", q_params, timeout=120)
        except Exception:
            if use_geojson:
                use_geojson = False
                q_params["f"] = "json"
                chunk = fetch_json(f"{layer_url}/query", q_params, timeout=120)
            else:
                raise

        if use_geojson:
            feats = chunk.get("features", [])
        else:
            feats = []
            for f_esri in chunk.get("features", []):
                g = esri_geom_to_geojson(f_esri.get("geometry"), gtype)
                if g:
                    feats.append(
                        {
                            "type": "Feature",
                            "geometry": g,
                            "properties": f_esri.get("attributes", {}),
                        }
                    )
        all_features.extend(feats)
        print(f"  {len(all_features)}/{total}")

    edit_info = meta.get("editingInfo") or {}
    payload = {
        "type": "FeatureCollection",
        "name": meta.get("name"),
        "source_url": layer_url,
        "native_crs": meta.get("extent", {}).get("spatialReference"),
        "downloaded_crs": "EPSG:4326",
        "source_last_edit": ms_to_iso(
            edit_info.get("dataLastEditDate") or edit_info.get("lastEditDate")
        ),
        "download_date_utc": datetime.datetime.now(tz=datetime.timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"
        ),
        "features": all_features,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    print(f"[GUARDADO] {out_path} ({out_path.stat().st_size / 1e6:.2f} MB)")


def download_binary(url: str, out_path: Path, force: bool = False) -> None:
    if out_path.exists() and not force:
        print(f"[OK] Ya existe: {out_path.name} ({out_path.stat().st_size / 1e3:.1f} KB)")
        return
    print(f"Descargando {out_path.name}...")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(fetch_bytes(url, timeout=90))
    print(f"[GUARDADO] {out_path} ({out_path.stat().st_size / 1e3:.1f} KB)")


def descargar_region(cod_region: int, force: bool = False) -> None:
    if cod_region not in REGIONES_CHILE:
        raise ValueError(f"Código de región inválido: {cod_region}")
    reg = REGIONES_CHILE[cod_region]
    print(f"=== Descarga oficial (Piloto + Fase 1) para {reg['nombre']} (COD_REGION={cod_region}) ===")

    # 1. Sernageomin 2026: Relaves (puntos, polígonos y geoquímica nacional)
    download_arcgis_geojson(
        FUENTES_OFICIALES["relaves_puntos"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["relaves_puntos"]["archivo"],
        where="1=1",
        out_fields="*",
        batch_size=1000,
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["relaves_poligonos"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["relaves_poligonos"]["archivo"],
        where="1=1",
        out_fields=",".join(CAMPOS_RELAVES_POLIGONOS),
        batch_size=500,
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["relaves_geoquimica"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["relaves_geoquimica"]["archivo"],
        where="1=1",
        out_fields=",".join(CAMPOS_GEOQUIMICA),
        batch_size=1000,
        required_fields=["CON_CO", "CON_V", "CON_MO", "CON_LA", "CON_ND", "CON_Y", "POR_FE2O3", "POR_SIO2"],
        force=force,
    )

    # 2. INE Censo 2024: Manzanas/Entidades y Comunas (con variables de edad y fuente de agua)
    where_reg = f"COD_REGION = {cod_region}"
    com_path = DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod_region)
    download_arcgis_geojson(
        FUENTES_OFICIALES["comunas"]["url"],
        com_path,
        where=where_reg,
        out_fields=",".join(CAMPOS_COMUNAS),
        batch_size=500,
        required_fields=["n_edad_0_5", "n_edad_60_mas", "n_fuente_agua_pozo", "n_fuente_agua_rio"],
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["manzanas_entidades"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["manzanas_entidades"]["archivo_tpl"].format(cod=cod_region),
        where=where_reg,
        out_fields=",".join(CAMPOS_MANZANAS),
        batch_size=1000,
        required_fields=["n_edad_0_5", "n_edad_60_mas", "n_fuente_agua_pozo", "n_fuente_agua_rio"],
        force=force,
    )

    # 3. Tabla oficial D1 (INE) para verificación cruzada
    download_binary(
        FUENTES_OFICIALES["excel_d1"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["excel_d1"]["archivo"],
        force=force,
    )

    # 4. Capas ambientales oficiales MOP (filtradas espacialmente por bbox de la región + margen 0,15°)
    bbox_reg = calcular_bbox_geojson(com_path, pad_deg=0.15)
    print(f"BBox regional con margen (~15 km): {[round(x, 4) for x in bbox_reg]}")

    download_arcgis_geojson(
        FUENTES_OFICIALES["red_hidrografica"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["red_hidrografica"]["archivo_tpl"].format(cod=cod_region),
        where="1=1",
        out_fields=",".join(CAMPOS_RED_HIDRO),
        batch_size=500,
        bbox_wgs84=bbox_reg,
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["apr_doh"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["apr_doh"]["archivo_tpl"].format(cod=cod_region),
        where="1=1",
        out_fields=",".join(CAMPOS_APR),
        batch_size=500,
        bbox_wgs84=bbox_reg,
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["snaspe"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["snaspe"]["archivo_tpl"].format(cod=cod_region),
        where="1=1",
        out_fields=",".join(CAMPOS_SNASPE),
        batch_size=200,
        bbox_wgs84=bbox_reg,
        force=force,
    )
    print("Descarga finalizada.")


def descargar_comunas_chile_simplificado(force: bool = False) -> Path:
    """Construye la capa comunal nacional simplificada (345 comunas) en ~3 segundos.

    Combina geometrías simplificadas oficiales del INE (Limites_DPA_Censal_C17_2025/14)
    con los atributos censales completos de Comunal_CPV24 (returnGeometry=false).
    """
    out_path = DATA_RAW_DIR / "ine_censo2024_comunas_chile_simp.geojson"
    if out_path.exists() and not force and geojson_tiene_campos(out_path, ["n_edad_0_5", "n_fuente_agua_pozo"]):
        print(f"[OK] Ya existe: {out_path.name} ({out_path.stat().st_size / 1e6:.2f} MB)")
        return out_path
    print("Descargando atributos censales nacionales (345 comunas) + geometrías INE simplificadas...")
    # 1) Atributos censales exactos de Comunal_CPV24 (sin geometría -> instantáneo)
    attr_resp = fetch_json(
        FUENTES_OFICIALES["comunas"]["url"] + "/query",
        data={
            "where": "1=1",
            "outFields": ",".join(CAMPOS_COMUNAS),
            "returnGeometry": "false",
            "f": "json",
        },
        timeout=60,
    )
    attrs_by_cut = {int(ft["attributes"]["CUT"]): ft["attributes"] for ft in attr_resp.get("features", [])}

    # 2) Geometrías oficiales simplificadas de comunas INE (Comunas_Simp16R_Grs)
    geom_url = "https://services5.arcgis.com/hUyD8u3TeZLKPe4T/arcgis/rest/services/Limites_DPA_Censal_C17_2025/FeatureServer/14/query"
    geom_resp = fetch_json(
        geom_url,
        data={
            "where": "1=1",
            "outFields": "CUT,NOM_REGION,NOM_PROVINCIA,NOM_COMUNA",
            "outSR": "4326",
            "f": "geojson",
        },
        timeout=90,
    )
    merged_feats = []
    for ft in geom_resp.get("features", []):
        raw_cut = ft.get("properties", {}).get("CUT")
        if raw_cut is None:
            continue
        cut_int = int(str(raw_cut).strip())
        if cut_int in attrs_by_cut:
            merged_feats.append({
                "type": "Feature",
                "geometry": ft["geometry"],
                "properties": attrs_by_cut[cut_int],
            })

    payload = {
        "type": "FeatureCollection",
        "name": "Comunas_Chile_CPV24_Simp",
        "source_url": FUENTES_OFICIALES["comunas"]["url"],
        "downloaded_crs": "EPSG:4326",
        "download_date_utc": datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "features": merged_feats,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    print(f"[GUARDADO] {out_path} ({len(merged_feats)} comunas, {out_path.stat().st_size / 1e6:.2f} MB)")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Descarga datos oficiales Sernageomin + INE Censo 2024 + MOP.")
    parser.add_argument("--region", type=int, default=4, help="Código numérico de región INE (default: 4 = Coquimbo)")
    parser.add_argument("--nacional-comunas", action="store_true", help="Descargar también capa comunal nacional simplificada")
    parser.add_argument("--force", action="store_true", help="Sobrescribir archivos existentes")
    args = parser.parse_args()
    if args.nacional_comunas:
        descargar_comunas_chile_simplificado(force=args.force)
    descargar_region(args.region, force=args.force)


if __name__ == "__main__":
    main()
