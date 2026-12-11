"""Flask aplikace: jedna stránka s poledními menu okolních restaurací."""
from __future__ import annotations

import datetime as dt
import json
import logging
import time
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, url_for

from .config import Config, load_config
from .scraper import TZ, scrape

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("obedy")


def _nacti_cache(cfg: Config) -> dict | None:
    try:
        return json.loads(cfg.cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _uloz_cache(cfg: Config, payload: dict) -> None:
    try:
        cfg.cache_dir.mkdir(parents=True, exist_ok=True)
        cfg.cache_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    except OSError as exc:
        logger.warning("Cache nelze zapsat: %s", exc)


def _cache_je_cerstva(payload: dict | None, cfg: Config) -> bool:
    if not payload:
        return False
    if payload.get("datum") != dt.datetime.now(TZ).date().isoformat():
        return False
    stazeno = payload.get("_stazeno_ts")
    if stazeno is None:
        return False
    return (time.time() - stazeno) < cfg.cache_ttl_s


def ziskej_data(cfg: Config, *, force: bool = False) -> dict:
    """Vrátí payload z cache, nebo stáhne čerstvá data.

    Při chybě stahování se pokusí vrátit poslední (byť starší) cache.
    """
    cache = _nacti_cache(cfg)
    if not force and _cache_je_cerstva(cache, cfg):
        cache["_z_cache"] = True
        return cache

    try:
        payload = scrape(cfg)
        payload["_stazeno_ts"] = time.time()
        payload["_z_cache"] = False
        payload["_chyba"] = None
        _uloz_cache(cfg, payload)
        return payload
    except Exception as exc:  # noqa: BLE001 – chceme přežít výpadek menicka.cz
        logger.exception("Stažení z menicka.cz selhalo")
        if cache:
            cache["_z_cache"] = True
            cache["_chyba"] = f"{type(exc).__name__}: {exc}"
            return cache
        return {
            "datum": dt.datetime.now(TZ).date().isoformat(),
            "datum_cz": "",
            "aktualizovano": None,
            "restaurace": [],
            "pocet_s_menu": 0,
            "pocet_celkem": len(cfg.restaurace),
            "stred": {"nazev": cfg.stred_nazev},
            "polomer_m": cfg.polomer_m,
            "_z_cache": False,
            "_chyba": f"{type(exc).__name__}: {exc}",
        }


def create_app(cfg: Config | None = None) -> Flask:
    cfg = cfg or load_config()
    app = Flask(__name__)
    app.config["OBEDY"] = cfg

    @app.get("/")
    def index():
        payload = ziskej_data(cfg)
        return render_template("index.html", d=payload, cfg=cfg)

    @app.route("/refresh", methods=["GET", "POST"])
    def refresh():
        ziskej_data(cfg, force=True)
        return redirect(url_for("index"))

    @app.get("/api/menu.json")
    def api_menu():
        payload = ziskej_data(cfg, force=request.args.get("force") == "1")
        verejne = {k: v for k, v in payload.items() if not k.startswith("_")}
        return jsonify(verejne)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()


def main() -> None:
    cfg = load_config()
    application = create_app(cfg)
    try:
        from waitress import serve

        logger.info("Obedy běží na http://%s:%s", cfg.host, cfg.port)
        serve(application, host=cfg.host, port=cfg.port)
    except ImportError:
        logger.info("waitress není k dispozici, spouštím Flask dev server")
        application.run(host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()
