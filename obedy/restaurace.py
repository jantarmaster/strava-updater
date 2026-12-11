"""Kurátorovaný seznam restaurací v okolí a číselník alergenů.

`DEFAULT_RESTAURACE` definuje, které restaurace se považují za „v okolí".
Appka stahuje dnešní menu všech brněnských restaurací z menicka.cz a pak
z nich vybere jen ty, jejichž menicka.cz ID je zde uvedené.

Jak přidat restauraci:
  1. Najdi ji na https://www.menicka.cz (vyhledej podle názvu v Brně).
  2. Z adresy její stránky opiš ID – např. u
     https://www.menicka.cz/6863-pooll-grill.html je ID "6863".
  3. Přidej sem nový `Restaurace(...)` řádek (lat/lon jsou nepovinné,
     slouží jen k výpočtu a seřazení podle vzdálenosti).

Seznam lze přepsat i bez úpravy kódu – viz proměnná prostředí
`OBEDY_RESTAURACE_JSON` v `config.py`.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Restaurace:
    """Jedna restaurace v okolí.

    `id` je číselné ID ze stránky menicka.cz (část URL před názvem).
    `lat`/`lon` jsou nepovinné GPS souřadnice pro výpočet vzdálenosti.
    `presne` = False znamená, že poloha je jen přibližná (ověř adresu).
    """

    id: str
    nazev: str
    adresa: str = ""
    lat: float | None = None
    lon: float | None = None
    presne: bool = True
    web: str = ""


# Výchozí bod, od kterého se počítá vzdálenost (Halasovo náměstí, Brno-Lesná).
VYCHOZI_STRED_NAZEV = "Halasovo náměstí, Brno-Lesná"
VYCHOZI_STRED_LAT = 49.2237
VYCHOZI_STRED_LON = 16.6262

# Informativní poloměr „okolí" v metrech (zobrazuje se v hlavičce stránky).
VYCHOZI_POLOMER_M = 1000


# Restaurace do ~1 km od Halasova náměstí, které mají denní menu na menicka.cz.
# Ověřeno proti aktuálnímu výpisu menicka.cz/brno.html.
DEFAULT_RESTAURACE: list[Restaurace] = [
    Restaurace(
        id="6863",
        nazev="Pooll Grill",
        adresa="Halasovo náměstí 826/7, Brno-Lesná",
        lat=49.2235,
        lon=16.6256,
        presne=True,
        web="https://www.poolgrill.cz/",
    ),
    Restaurace(
        id="6712",
        nazev="Dukát",
        adresa="Loosova 262/1, Brno-Lesná",
        lat=49.2247,
        lon=16.6248,
        presne=True,
        web="https://www.restauracedukat.cz/",
    ),
    Restaurace(
        id="6468",
        nazev="Divá Bára",
        adresa="Brno-Lesná (adresu si ověř)",
        lat=49.2262,
        lon=16.6285,
        presne=False,
        web="",
    ),
]


# Standardní číselník alergenů EU (1–14) v češtině pro tooltipy.
ALERGENY: dict[str, str] = {
    "1": "Obiloviny obsahující lepek",
    "2": "Korýši",
    "3": "Vejce",
    "4": "Ryby",
    "5": "Arašídy (podzemnice olejná)",
    "6": "Sójové boby",
    "7": "Mléko",
    "8": "Skořápkové plody (ořechy)",
    "9": "Celer",
    "10": "Hořčice",
    "11": "Sezamová semena",
    "12": "Oxid siřičitý a siřičitany",
    "13": "Vlčí bob (lupina)",
    "14": "Měkkýši",
}


def popis_alergenu(kod: str) -> str:
    """Vrátí český popis alergenu podle kódu (např. '1a' -> lepek)."""
    import re

    zaklad = re.match(r"\d+", kod)
    if zaklad and zaklad.group() in ALERGENY:
        return ALERGENY[zaklad.group()]
    return "Alergen"
