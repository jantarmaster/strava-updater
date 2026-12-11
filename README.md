# strava-updater

Malý lokální Python skript pro bezpečné automatické pojmenování a doplnění popisu posledních aktivit na Stravě.

Výchozí režim je `DRY_RUN=true`: skript pouze vypíše starý a navržený nový název a neodesílá žádný update do Stravy.

## Instalace

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Pro lokální spouštění testů nainstaluj dev závislosti:

```bash
pip install -r requirements-dev.txt
```

V `.env` vyplň:

```bash
STRAVA_CLIENT_ID=
STRAVA_CLIENT_SECRET=
STRAVA_REFRESH_TOKEN=
DRY_RUN=true
PER_PAGE=20
DB_PATH=strava_auto.sqlite3
```

## Spuštění

```bash
python strava_auto.py
```

## Docker

Build image:

```bash
docker build -t strava-updater .
```

Spuštění jednoho dry-run běhu:

```bash
docker run --rm --env-file .env -v strava_auto_data:/data -e DB_PATH=/data/strava_auto.sqlite3 strava-updater
```

Nebo přes Docker Compose:

```bash
docker compose run --rm strava-auto
```

Compose ukládá SQLite databázi do Docker volume `strava_data`, takže evidence zpracovaných aktivit přežije další spuštění kontejneru.

Lokálně můžeš použít `stack.env` takto:

```bash
docker compose --env-file stack.env run --rm strava-auto
```

## Portainer

Pro Portainer použij `docker-compose.yml` jako stack soubor a hodnoty vlož do sekce Environment variables ve stacku:

```bash
STRAVA_CLIENT_ID=...
STRAVA_CLIENT_SECRET=...
STRAVA_REFRESH_TOKEN=...
DRY_RUN=true
PER_PAGE=20
DB_PATH=/data/strava_auto.sqlite3
```

Nepoužívej v Portaineru `env_file: stack.env`, pokud ten soubor fyzicky neleží na serveru v cestě stacku. `stack.env` je v `.gitignore`, protože po vyplnění obsahuje tajné tokeny. První spuštění nech s `DRY_RUN=true`; až po kontrole logů přepni na `DRY_RUN=false`.

Skript:

- obnoví Strava access token přes refresh token,
- načte poslední aktivity přes `/athlete/activities`,
- pro každou aktivitu načte detail přes `/activities/{id}`,
- přeskočí aktivity evidované v SQLite, aktivity s markerem `strava-auto-summary-v1`, indoor/virtual aktivity a názvy se skip keywords,
- v dry-run režimu vypíše návrh bez zápisu do Stravy,
- v ostrém režimu odešle `PUT /activities/{id}` s novým názvem a description.

Pokud Strava při refreshi vrátí nový refresh token, skript na to upozorní v logu. Token se z bezpečnostních důvodů automaticky nezapisuje do repozitáře.

## SQLite evidence

Lokální databáze `strava_auto.sqlite3` obsahuje tabulku `processed_activities`:

- `activity_id`
- `original_name`
- `new_name`
- `processed_at`
- `dry_run`

Dry-run návrhy se ukládají s `dry_run=1`. Při `DRY_RUN=false` skript blokuje znovuzpracování aktivit, které už byly skutečně zapsané (`dry_run=0`), a vždy také kontroluje marker v description.

## Přepnutí na ostrý režim

Teprve po ověření dry-run výstupu nastav:

```bash
DRY_RUN=false
```

Skript pak začne posílat update do Stravy.

---

# Obedy – polední menu okolních restaurací

Webová aplikace (`obedy/`), která na **jedné přehledné stránce** zobrazí dnešní
polední menu restaurací v okolí zvoleného bodu. Výchozí bod je **Halasovo
náměstí, Brno-Lesná** a okruh **1 km**.

Data se stahují živě z [menicka.cz](https://www.menicka.cz) a filtrují se na
kurátorovaný seznam okolních restaurací (`obedy/restaurace.py`). Karty jsou
seřazené podle vzdálenosti, u každého jídla je cena, alergeny (číselník EU 1–14)
a zvýrazněná polévka. Stránka funguje na mobilu i pro tisk a má světlý/tmavý režim.

Ve výchozím nastavení jsou zahrnuty restaurace v Lesné s denním menu na
menicka.cz: **Pooll Grill**, **Dukát**, **Divá Bára**.

## Spuštění lokálně

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r obedy/requirements.txt
python -m obedy
```

Aplikace poběží na `http://localhost:8080`. Stažená menu se cachují (výchozí 30
minut), tlačítko **Aktualizovat** vynutí nové stažení.

## Docker / Portainer

```bash
docker compose up -d --build obedy
```

Služba `obedy` naslouchá na portu `8080` (lze změnit přes `OBEDY_PORT`) a cache
si drží v Docker volume `obedy_data`. V Portaineru použij `docker-compose.yml`
jako stack; obě služby (`strava-auto` i `obedy`) jsou v jednom souboru.

## Konfigurace (proměnné prostředí)

| Proměnná | Výchozí | Význam |
|---|---|---|
| `OBEDY_PORT` | `8080` | Port webu |
| `OBEDY_CACHE_TTL` | `1800` | Platnost cache v sekundách |
| `OBEDY_STRED_NAZEV` | `Halasovo náměstí, Brno-Lesná` | Popisek výchozího bodu |
| `OBEDY_STRED_LAT` / `OBEDY_STRED_LON` | `49.2237` / `16.6262` | Souřadnice výchozího bodu |
| `OBEDY_POLOMER_M` | `1000` | Informativní poloměr okolí (m) |
| `OBEDY_RESTAURACE_JSON` | – | Cesta k vlastnímu JSON seznamu restaurací |
| `OBEDY_MAX_PAGES` | `15` | Kolik stránek výpisu menicka.cz projít |

## Úprava seznamu restaurací

Seznam je v `obedy/restaurace.py`. Přidání restaurace:

1. Najdi ji na menicka.cz (vyhledej podle názvu v Brně).
2. Z adresy stránky opiš ID – např. u
   `https://www.menicka.cz/6863-pooll-grill.html` je ID `6863`.
3. Přidej řádek `Restaurace(id="…", nazev="…", adresa="…", lat=…, lon=…)`.

Bez úpravy kódu lze seznam přepsat externím souborem přes
`OBEDY_RESTAURACE_JSON` (formát: pole objektů s klíči `id`, `nazev`, `adresa`,
`lat`, `lon`, případně `presne`, `web`).

## API a kontrola stavu

- `GET /` – hlavní stránka
- `GET /api/menu.json` – stejná data jako JSON
- `GET /health` – healthcheck

## Poznámky ke scrapování

Aplikace se chová ohleduplně: posílá vlastní `User-Agent`, mezi stránkami čeká
a výsledky cachuje, takže na menicka.cz míří jen pár požadavků denně. Pokud
menicka.cz změní strukturu HTML, parser vyhodí srozumitelnou chybu a stránka
zobrazí poslední známá data.

---

## Další fáze

- GPS streamy `latlng`, `altitude`, `distance`.
- Rozpoznání domov/práce podle start/end souřadnic.
- Rozpoznání opakujících se tras.
- Rozlišení les/asfalt/trail/město přes map matching nebo externí mapová data.
- Spouštění přes cron každých 15 až 30 minut.
