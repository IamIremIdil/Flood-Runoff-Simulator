"""Creates a site YAML from a centre point and a size."""
from __future__ import annotations

import logging
import math
import re
import unicodedata

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .config import SiteConfig, get_config_dir
from .data_pipeline import load_site_dataset

router = APIRouter()
logger = logging.getLogger(__name__)


class NewSite(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    lat: float = Field(..., ge=-80.0, le=80.0)
    lon: float = Field(..., ge=-179.0, le=179.0)
    size_km: float = Field(..., ge=0.5, le=5.0)


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.replace("ı", "i")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


@router.post("/api/sites")
def create_site(req: NewSite) -> dict[str, str]:
    site_id = _slug(req.name)
    if not site_id:
        raise HTTPException(400, "Use some letters or numbers in the name.")
    path = get_config_dir() / f"{site_id}.yaml"
    if path.exists():
        raise HTTPException(409, "A site with this name already exists.")

    half_lat = req.size_km / 2 / 111.32
    half_lon = half_lat / math.cos(math.radians(req.lat))
    data = {
        "site_id": site_id,
        "name": req.name,
        "description": f"{req.size_km} km area around {req.lat}, {req.lon}",
        "bbox": {
            "west": round(req.lon - half_lon, 6),
            "south": round(req.lat - half_lat, 6),
            "east": round(req.lon + half_lon, 6),
            "north": round(req.lat + half_lat, 6),
        },
        "grid": {"resolution_m": 30.0, "max_dim": 170},
        # Fail loudly instead of saving made-up terrain under a real place name
        "data_sources": {"dem_source": "copernicus_glo30", "allow_synthetic_fallback": False},
    }

    try:
        load_site_dataset(SiteConfig(**data), force_refresh=True)
    except Exception as exc:
        logger.warning("Could not create '%s': %s", site_id, exc)
        raise HTTPException(502, f"Download failed: {exc}")

    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return {"site_id": site_id}

class Rename(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


@router.patch("/api/sites/{site_id}")
def rename_site(site_id: str, req: Rename) -> dict[str, str]:
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Enter a name.")
    for path in get_config_dir().glob("*.y*ml"):
        text = path.read_text(encoding="utf-8")
        if yaml.safe_load(text).get("site_id") == site_id:
            line = yaml.safe_dump({"name": name}, allow_unicode=True, width=1000).strip()
            # Only the name line changes, so comments and the cache id stay
            path.write_text(re.sub(r"(?m)^name:.*$", lambda _: line, text, count=1), encoding="utf-8")
            return {"site_id": site_id, "name": name}
    raise HTTPException(404, "Site not found.")
