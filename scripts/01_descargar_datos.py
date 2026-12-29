"""Descarga reproducible de fuentes oficiales (Sernageomin 2026 e INE Censo 2024).

Uso:
    python scripts/01_descargar_datos.py --region 4
    python scripts/01_descargar_datos.py --region 3 --force
"""

from __future__ import annotations

import argparse
import datetime
import json
import ssl
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config_regiones import DATA_RAW_DIR, FUENTES_OFICIALES, REGIONES_CHILE

SSL_CTX = ssl.create_default_context()
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MapaRelavesChile/1.0)"}

CAMPOS_MANZANAS = [
    "OBJECTID", "CUT", "COD_REGION", "REGION", "COD_PROVINCIA", "PROVINCIA",
    "COMUNA", "AREA_C", "MANZENT", "DISTRITO", "COD_DISTRITO", "COD_LOCALIDAD",
    "LOCALIDAD", "COD_ZONA", "COD_ENTIDAD", "ENTIDAD", "COD_MANZANA", "TIPO_MZ",
    "COD_CATEGORIA", "CATEGORIA", "MZ_BASE_CENSO", "n_per", "n_hombres",
    "n_mujeres", "n_hog", "Shape__Area", "Shape__Length",
]

CAMPOS_COMUNAS = [
    "OBJECTID", "CUT", "COD_REGION", "REGION", "COD_PROVINCIA", "PROVINCIA",
    "COMUNA", "n_per", "n_hombres", "n_mujeres", "n_hog",
    "Shape__Area", "Shape__Length",
]

CAMPOS_RELAVES_POLIGONOS = [
    "OBJECTID", "ID", "NOMBRE_FAENA", "NOMBRE_INSTALACION", "CUT_REG",
    "CUT_COM", "REGION", "COMUNA", "ESTADO_INSTALACION_2026", "Shape__Area",
]


def fetch_bytes(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 90) -> dict:
    return json.loads(fetch_bytes(url, timeout=timeout).decode("utf-8"))


def ms_to_iso(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC"
    )


def download_arcgis_geojson(
    layer_url: str,
    out_path: Path,
    where: str = "1=1",
    out_fields: str = "*",
    batch_size: int = 1000,
    force: bool = False,
) -> None:
    if out_path.exists() and not force:
        print(f"[OK] Ya existe: {out_path.name} ({out_path.stat().st_size / 1e6:.2f} MB)")
        return

    meta = fetch_json(f"{layer_url}?f=json")
    max_rec = meta.get("maxRecordCount", 1000)
    step = min(batch_size, max_rec)
    total = fetch_json(
        f"{layer_url}/query?where={urllib.parse.quote(where)}&returnCountOnly=true&f=json"
    )["count"]
    print(f"Descargando {out_path.name}: {total} registros (lotes de {step})...")

    all_features = []
    offset = 0
    while offset < total:
        params = urllib.parse.urlencode(
            {
                "where": where,
                "outFields": out_fields,
                "outSR": "4326",
                "f": "geojson",
                "resultOffset": offset,
                "resultRecordCount": step,
                "orderByFields": "OBJECTID ASC",
            }
        )
        chunk = fetch_json(f"{layer_url}/query?{params}", timeout=120)
        feats = chunk.get("features", [])
        if not feats:
            break
        all_features.extend(feats)
        offset += len(feats)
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
    print(f"=== Descarga oficial para {reg['nombre']} (COD_REGION={cod_region}) ===")

    # 1. Relaves nacionales (completos, para incluir regiones vecinas)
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

    # 2. INE Censo 2024: Manzanas/Entidades y Comunas de la región
    where_reg = f"COD_REGION = {cod_region}"
    download_arcgis_geojson(
        FUENTES_OFICIALES["manzanas_entidades"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["manzanas_entidades"]["archivo_tpl"].format(cod=cod_region),
        where=where_reg,
        out_fields=",".join(CAMPOS_MANZANAS),
        batch_size=1000,
        force=force,
    )
    download_arcgis_geojson(
        FUENTES_OFICIALES["comunas"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["comunas"]["archivo_tpl"].format(cod=cod_region),
        where=where_reg,
        out_fields=",".join(CAMPOS_COMUNAS),
        batch_size=500,
        force=force,
    )

    # 3. Tabla oficial D1 (INE) para verificación cruzada de totales
    download_binary(
        FUENTES_OFICIALES["excel_d1"]["url"],
        DATA_RAW_DIR / FUENTES_OFICIALES["excel_d1"]["archivo"],
        force=force,
    )
    print("Descarga finalizada.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Descarga datos oficiales Sernageomin + INE Censo 2024.")
    parser.add_argument("--region", type=int, default=4, help="Código numérico de región INE (default: 4 = Coquimbo)")
    parser.add_argument("--force", action="store_true", help="Sobrescribir archivos existentes")
    args = parser.parse_args()
    descargar_region(args.region, force=args.force)


if __name__ == "__main__":
    main()
