"""Konfigurace webové aplikace Obedy (načítá se z proměnných prostředí)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .restaurace import (
    DEFAULT_RESTAURACE,
    VYCHOZI_POLOMER_M,
    VYCHOZI_STRED_LAT,
    VYCHOZI_STRED_LON,
    VYCHOZI_STRED_NAZEV,
    Restaurace,
)

BASE_URL = "https://www.menicka.cz/"
LIST_URL = BASE_URL + "brno.html"
DEFAULT_USER_AGENT = (
    "obedy-lesna/0.1 (osobni prehled polednich menu, par pozadavku denne)"
)


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 8080
    cache_dir: Path = Path("cache")
    cache_ttl_s: int = 1800  # jak dlouho se drží stažená data (30 min)
    request_delay_s: float = 2.0  # pauza mezi stránkami menicka.cz
    request_timeout_s: int = 30
    max_pages: int = 15  # kolik stránek výpisu menicka.cz projít
    user_agent: str = DEFAULT_USER_AGENT
    list_url: str = LIST_URL
    stred_nazev: str = VYCHOZI_STRED_NAZEV
    stred_lat: float = VYCHOZI_STRED_LAT
    stred_lon: float = VYCHOZI_STRED_LON
    polomer_m: int = VYCHOZI_POLOMER_M
    restaurace: list[Restaurace] = field(default_factory=lambda: list(DEFAULT_RESTAURACE))

    @property
    def cache_file(self) -> Path:
        return self.cache_dir / "dnes.json"


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _nacti_restaurace_z_json(cesta: str) -> list[Restaurace] | None:
    """Volitelný externí seznam restaurací (např. připojený do kontejneru)."""
    p = Path(cesta).expanduser()
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    polozky = data["restaurace"] if isinstance(data, dict) else data
    out: list[Restaurace] = []
    for r in polozky:
        out.append(
            Restaurace(
                id=str(r["id"]),
                nazev=str(r.get("nazev") or r.get("name") or r["id"]),
                adresa=str(r.get("adresa") or r.get("address") or ""),
                lat=r.get("lat"),
                lon=r.get("lon"),
                presne=bool(r.get("presne", True)),
                web=str(r.get("web") or ""),
            )
        )
    return out or None


def load_config() -> Config:
    restaurace = list(DEFAULT_RESTAURACE)
    json_path = os.getenv("OBEDY_RESTAURACE_JSON", "").strip()
    if json_path:
        nactene = _nacti_restaurace_z_json(json_path)
        if nactene:
            restaurace = nactene

    return Config(
        host=os.getenv("OBEDY_HOST", "0.0.0.0").strip() or "0.0.0.0",
        port=_int("OBEDY_PORT", 8080),
        cache_dir=Path(os.getenv("OBEDY_CACHE_DIR", "cache").strip() or "cache"),
        cache_ttl_s=_int("OBEDY_CACHE_TTL", 1800),
        request_delay_s=_float("OBEDY_REQUEST_DELAY", 2.0),
        request_timeout_s=_int("OBEDY_REQUEST_TIMEOUT", 30),
        max_pages=_int("OBEDY_MAX_PAGES", 15),
        user_agent=os.getenv("OBEDY_USER_AGENT", DEFAULT_USER_AGENT).strip()
        or DEFAULT_USER_AGENT,
        list_url=os.getenv("OBEDY_LIST_URL", LIST_URL).strip() or LIST_URL,
        stred_nazev=os.getenv("OBEDY_STRED_NAZEV", VYCHOZI_STRED_NAZEV).strip()
        or VYCHOZI_STRED_NAZEV,
        stred_lat=_float("OBEDY_STRED_LAT", VYCHOZI_STRED_LAT),
        stred_lon=_float("OBEDY_STRED_LON", VYCHOZI_STRED_LON),
        polomer_m=_int("OBEDY_POLOMER_M", VYCHOZI_POLOMER_M),
        restaurace=restaurace,
    )
