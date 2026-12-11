from __future__ import annotations

from pathlib import Path

import pytest

from obedy.config import Config
from obedy.restaurace import Restaurace
from obedy.scraper import (
    haversine_m,
    parse_list_page,
    parse_offline,
    slug_id,
)

FIXTURE = Path(__file__).parent / "fixtures" / "menicka_lesna.html"


@pytest.fixture
def cfg() -> Config:
    # Výchozí bod = Halasovo náměstí; tři okolní restaurace.
    return Config(
        stred_nazev="Halasovo náměstí",
        stred_lat=49.2237,
        stred_lon=16.6262,
        restaurace=[
            Restaurace("6863", "Pooll Grill", "Halasovo náměstí 826/7", 49.2235, 16.6256),
            Restaurace("6712", "Dukát", "Loosova 262/1", 49.2247, 16.6248),
            Restaurace("6468", "Divá Bára", "Lesná", 49.2262, 16.6285, presne=False),
        ],
    )


def test_slug_id():
    assert slug_id("https://www.menicka.cz/6863-pooll-grill.html") == "6863"
    assert slug_id("/6712-dukat.html") == "6712"
    assert slug_id(None) is None
    assert slug_id("https://www.menicka.cz/brno.html") is None


def test_haversine_je_rozumny():
    # ~0 m na stejném bodě
    assert haversine_m(49.2237, 16.6262, 49.2237, 16.6262) == pytest.approx(0, abs=1)
    # Pooll Grill je pár desítek metrů od středu
    d = haversine_m(49.2237, 16.6262, 49.2235, 16.6256)
    assert 20 < d < 120


def test_parse_list_page_vsechny_restaurace():
    rs = parse_list_page(FIXTURE.read_bytes(), "https://www.menicka.cz/brno.html")
    podle_id = {r["id"]: r for r in rs}
    assert set(podle_id) == {"6863", "6712", "2691", "6468"}
    assert podle_id["6863"]["url"] == "https://www.menicka.cz/6863-pooll-grill.html"


def test_polevka_a_alergeny_z_em():
    rs = parse_list_page(FIXTURE.read_bytes(), "https://www.menicka.cz/brno.html")
    pooll = next(r for r in rs if r["id"] == "6863")
    polevka = pooll["jidla"][0]
    assert polevka["polevka"] is True
    assert polevka["nazev"].startswith("Polévka: Kuřecí vývar")
    assert polevka["alergeny"] == ["1", "3", "9"]
    assert polevka["cena"] == "35 Kč"
    assert polevka["cena_kc"] == 35
    # popis alergenu je český
    assert polevka["alergeny_popis"]["1"] == "Obiloviny obsahující lepek"
    hlavni = pooll["jidla"][1]
    assert hlavni["polevka"] is False
    assert hlavni["alergeny"] == ["1", "3", "7", "9", "10"]
    assert hlavni["cena_kc"] == 169


def test_alergeny_z_textu():
    rs = parse_list_page(FIXTURE.read_bytes(), "https://www.menicka.cz/brno.html")
    dukat = next(r for r in rs if r["id"] == "6712")
    spiz = dukat["jidla"][0]
    assert spiz["nazev"] == "Pikantní kuřecí špíz, hranolky, americký dresink"
    assert spiz["alergeny"] == ["1", "3", "7", "10"]
    assert spiz["cena_kc"] == 144


def test_parse_offline_filtruje_a_radi(cfg):
    payload = parse_offline([FIXTURE.read_bytes()], cfg)
    ids = [r["id"] for r in payload["restaurace"]]
    # Jídelna Máj (2691) není v okolí -> vyfiltrována
    assert "2691" not in ids
    assert set(ids) == {"6863", "6712", "6468"}
    # Seřazeno podle vzdálenosti: Pooll Grill nejblíž
    assert ids[0] == "6863"
    # Divá Bára dnes nemá menu
    diva = next(r for r in payload["restaurace"] if r["id"] == "6468")
    assert diva["ma_menu"] is False
    assert diva["poloha_presna"] is False


def test_cenove_rozpeti(cfg):
    payload = parse_offline([FIXTURE.read_bytes()], cfg)
    pooll = next(r for r in payload["restaurace"] if r["id"] == "6863")
    # Hlavní jídla 169 a 149 (polévka 35 se do rozpětí hlavních nepočítá)
    assert pooll["cena_min"] == 149
    assert pooll["cena_max"] == 169


def test_pocty(cfg):
    payload = parse_offline([FIXTURE.read_bytes()], cfg)
    assert payload["pocet_celkem"] == 3
    assert payload["pocet_s_menu"] == 2  # Divá Bára bez menu
