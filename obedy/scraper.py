"""Stahování a parsování denních menu z menicka.cz.

Struktura stránky menicka.cz/brno.html (ověřeno proti živému výpisu):

    <div class="menicka_detail">
      <div class="nazev"><a href="/6863-pooll-grill.html">Pooll Grill</a></div>
      <div class="menicka">
        <div class="nadpis">Pátek 11.12.2026</div>
        <div class="nabidka_1"><i></i>Polévka: Kuřecí vývar<em title="lepek">1</em></div>
        <div class="cena">35 Kč</div>
        <div class="nabidka_2">Svíčková na smetaně, knedlík<em>1</em><em>3</em></div>
        <div class="cena">169 Kč</div>
        ...
      </div>
    </div>

Jídla a ceny jsou sourozenci v pořadí: nabidka_N, cena, nabidka_N, cena, ...
Výpis je stránkovaný (odkaz „další" / rel=next).
"""
from __future__ import annotations

import datetime as dt
import math
import re
import time
from dataclasses import asdict, dataclass
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup, Tag

from .config import Config
from .restaurace import Restaurace, popis_alergenu

TZ = ZoneInfo("Europe/Prague")

# Cena na konci textu: "145 Kč", "145,- Kč", "145Kč"
_PRICE_RE = re.compile(r"\s*\d+\s*(?:,-|,–|\.-)?\s*Kč\s*$", re.I)
# Alergeny vepsané do textu na konci: "(1, 3)", "1 3 7", "A - 6, 9", "/1a,"
_ALLERGEN_RE = re.compile(
    r"""(?P<prefix>\(\s*(?:(?:A|Alerg[eé]ny)\s*[:.\-–]?\s*)?
                  |\b(?:A|Al|Alerg[eé]ny)\s*[:.\-–]?\s*
                  |/\s*)?
        (?<![^\W\d_])(?P<list>\d{1,2}[a-h]?(?:(?:\s*[,;/]\s*|\s+)\d{1,2}[a-h]?)*)
        \s*[,;]?\s*\)?\s*$""",
    re.X | re.I,
)
_TOKEN_SPLIT_RE = re.compile(r"\s*[,;/]\s*|\s+")
_NO_MENU_RE = re.compile(r"nebylo zadáno|není k dispozici|zavřeno|dovolená", re.I)


class ParseError(RuntimeError):
    pass


def slug_id(url: str | None) -> str | None:
    """Z URL restaurace vytáhne číselné ID (…/6863-pooll-grill.html -> '6863')."""
    if not url:
        return None
    m = re.search(r"/(\d+)-", url)
    return m.group(1) if m else None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Vzdálenost dvou GPS bodů v metrech."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _text(el: Tag | None) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


def _parse_allergens_from_text(text: str) -> tuple[str, list[str]]:
    """Vrátí (název bez ceny a alergenů, seznam alergenů z textu)."""
    t = _PRICE_RE.sub("", " ".join(text.split())).strip().rstrip(" •·*")
    m = _ALLERGEN_RE.search(t)
    if not m:
        return t, []
    tokens = [x.lower() for x in _TOKEN_SPLIT_RE.split(m.group("list")) if x]
    if not all(1 <= int(re.match(r"\d+", x).group()) <= 14 for x in tokens):
        return t, []
    # Osamocené číslo bez závorky/prefixu je nejednoznačné ("Menu 2").
    if len(tokens) == 1 and not m.group("prefix") and tokens[0] not in ("1", "1a"):
        return t, []
    name = t[: m.start()].strip(" -–,:|/")
    return name, list(dict.fromkeys(tokens))


@dataclass
class Jidlo:
    nazev: str
    cena: str | None
    cena_kc: int | None
    alergeny: list[str]
    alergeny_popis: dict[str, str]
    polevka: bool


def _cena_na_cislo(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"\d+", text.replace("\xa0", " "))
    return int(m.group()) if m else None


def _parse_dish(el: Tag) -> Jidlo | None:
    em_alergeny = [e.get_text(strip=True).lower() for e in el.find_all("em")]
    em_alergeny = [a for a in em_alergeny if re.fullmatch(r"\d{1,2}[a-h]?", a)]
    je_polevka = el.find("i") is not None
    trida = " ".join(el.get("class", []))
    if "polevka" in trida.lower():
        je_polevka = True
    for junk in el.find_all(["em", "a", "i"]):
        junk.extract()
    nazev, text_alergeny = _parse_allergens_from_text(_text(el))
    alergeny = list(dict.fromkeys(em_alergeny)) or text_alergeny
    if not nazev or _NO_MENU_RE.search(nazev):
        return None
    if nazev.lower().startswith("polévka") or nazev.lower().startswith("polevka"):
        je_polevka = True
    return Jidlo(
        nazev=nazev,
        cena=None,
        cena_kc=None,
        alergeny=alergeny,
        alergeny_popis={a: popis_alergenu(a) for a in alergeny},
        polevka=je_polevka,
    )


def _parse_menicka_blok(menu: Tag) -> list[Jidlo]:
    jidla: list[Jidlo] = []
    for child in menu.find_all("div", recursive=False):
        classes = child.get("class", [])
        if any(c.startswith("nabidka") for c in classes):
            jidlo = _parse_dish(child)
            if jidlo:
                jidla.append(jidlo)
        elif "cena" in classes and jidla and jidla[-1].cena is None:
            jidla[-1].cena = _text(child) or None
            jidla[-1].cena_kc = _cena_na_cislo(jidla[-1].cena)
    # Fallback pro variantu se seznamem <li> (starší/jiná struktura).
    if not jidla:
        for li in menu.find_all("li"):
            polozka = li.select_one(".polozka") or li
            jidlo = _parse_dish(polozka)
            if not jidlo:
                continue
            cena = li.select_one(".cena")
            if cena is not None:
                jidlo.cena = _text(cena) or None
                jidlo.cena_kc = _cena_na_cislo(jidlo.cena)
            jidla.append(jidlo)
    return jidla


def parse_list_page(html: bytes, page_url: str) -> list[dict]:
    """Rozparsuje jednu stránku výpisu na seznam restaurací s jídly."""
    soup = BeautifulSoup(html, "html.parser")
    blocks = soup.select("div.menicka_detail")
    if not blocks:
        raise ParseError(
            "Nenašel jsem bloky restaurací (div.menicka_detail). "
            "Struktura menicka.cz se nejspíš změnila."
        )
    restaurace: list[dict] = []
    for block in blocks:
        name_el = block.select_one(".nazev a") or block.select_one(".nazev")
        if name_el is None:
            continue
        link = name_el if name_el.name == "a" else name_el.find("a")
        url = urljoin(page_url, link["href"]) if link and link.get("href") else None
        menu = block.select_one("div.menicka")
        jidla = _parse_menicka_blok(menu) if menu else []
        restaurace.append(
            {
                "nazev": _text(name_el),
                "url": url,
                "id": slug_id(url),
                "jidla": [asdict(j) for j in jidla],
            }
        )
    return restaurace


def find_next_page(html: bytes, page_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    link = soup.find("a", rel="next")
    if link is None:
        link = soup.find("a", string=re.compile(r"^\s*(další|dalsi|»)", re.I))
    return urljoin(page_url, link["href"]) if link and link.get("href") else None


def _fetch(session: requests.Session, url: str, timeout: int) -> bytes:
    resp = session.get(url, timeout=timeout)
    resp.raise_for_status()
    return resp.content  # bytes: BeautifulSoup si kódování zjistí z <meta charset>


def _enrich(
    nalezene: dict[str, dict], cfg: Config
) -> list[dict]:
    """Doplní restaurace z konfigurace adresou, vzdáleností a seřadí je."""
    out: list[dict] = []
    for r in cfg.restaurace:
        data = nalezene.get(r.id)
        vzdalenost = None
        if r.lat is not None and r.lon is not None:
            vzdalenost = round(
                haversine_m(cfg.stred_lat, cfg.stred_lon, r.lat, r.lon)
            )
        jidla = (data or {}).get("jidla", [])
        ceny_hl = [j["cena_kc"] for j in jidla if j.get("cena_kc") and not j["polevka"]]
        ceny = ceny_hl or [j["cena_kc"] for j in jidla if j.get("cena_kc")]
        out.append(
            {
                "id": r.id,
                "nazev": r.nazev,
                "adresa": r.adresa,
                "web": r.web,
                "url": (data or {}).get("url")
                or f"https://www.menicka.cz/{r.id}-.html",
                "vzdalenost_m": vzdalenost,
                "poloha_presna": r.presne,
                "ma_menu": bool(jidla),
                "cena_min": min(ceny) if ceny else None,
                "cena_max": max(ceny) if ceny else None,
                "jidla": jidla,
            }
        )
    out.sort(
        key=lambda x: (
            x["vzdalenost_m"] is None,
            x["vzdalenost_m"] if x["vzdalenost_m"] is not None else 0,
            x["nazev"].lower(),
        )
    )
    return out


def postav_payload(restaurace: list[dict], cfg: Config, *, zdroj: str) -> dict:
    now = dt.datetime.now(TZ)
    return {
        "datum": now.date().isoformat(),
        "datum_cz": _cesky_datum(now),
        "aktualizovano": now.isoformat(timespec="seconds"),
        "zdroj": zdroj,
        "stred": {
            "nazev": cfg.stred_nazev,
            "lat": cfg.stred_lat,
            "lon": cfg.stred_lon,
        },
        "polomer_m": cfg.polomer_m,
        "restaurace": restaurace,
        "pocet_s_menu": sum(1 for r in restaurace if r["ma_menu"]),
        "pocet_celkem": len(restaurace),
    }


_DNY = ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"]
_MESICE = [
    "", "ledna", "února", "března", "dubna", "května", "června",
    "července", "srpna", "září", "října", "listopadu", "prosince",
]


def _cesky_datum(d: dt.datetime) -> str:
    return f"{_DNY[d.weekday()]} {d.day}. {_MESICE[d.month]} {d.year}"


def scrape(cfg: Config) -> dict:
    """Stáhne výpis z menicka.cz, vyfiltruje okolní restaurace a vrátí payload.

    Prochází stránky výpisu, dokud nenajde všechny hledané restaurace nebo
    nedojde na `max_pages`. Mezi požadavky čeká `request_delay_s`.
    """
    hledane = {r.id for r in cfg.restaurace}
    nalezene: dict[str, dict] = {}

    session = requests.Session()
    session.headers["User-Agent"] = cfg.user_agent

    url: str | None = cfg.list_url
    seen: set[str] = set()
    stran = 0
    while url and url not in seen and stran < cfg.max_pages:
        seen.add(url)
        html = _fetch(session, url, cfg.request_timeout_s)
        stran += 1
        for r in parse_list_page(html, url):
            if r["id"] in hledane and r["id"] not in nalezene:
                nalezene[r["id"]] = r
        if hledane <= set(nalezene):  # všechny hledané nalezeny
            break
        dalsi = find_next_page(html, url)
        url = dalsi
        if url:
            time.sleep(cfg.request_delay_s)

    restaurace = _enrich(nalezene, cfg)
    return postav_payload(restaurace, cfg, zdroj=cfg.list_url)


def parse_offline(html_soubory: list[bytes], cfg: Config) -> dict:
    """Jako scrape, ale parsuje předaná HTML (pro testy / lokální soubor)."""
    hledane = {r.id for r in cfg.restaurace}
    nalezene: dict[str, dict] = {}
    for html in html_soubory:
        for r in parse_list_page(html, cfg.list_url):
            if r["id"] in hledane and r["id"] not in nalezene:
                nalezene[r["id"]] = r
    restaurace = _enrich(nalezene, cfg)
    return postav_payload(restaurace, cfg, zdroj="offline")
