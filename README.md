# Digitální šatník

Webová aplikace v Pythonu, která automaticky třídí fotky oblečení pomocí modelu počítačového vidění (**Fashion-CLIP** + **OpenCV**) a navrhuje outfity podle aktuální předpovědi počasí z **Open-Meteo API**.

**Autorka:** Darja Daško  
**Licence:** MIT

---

## Hlavní funkce

- **Automatické třídění oblečení pomocí počítačového vidění (`app/cv/`)**
  - Předtrénovaný model `patrickjohncyh/fashion-clip` (zero-shot klasifikace s automatickým využitím GPU / CUDA nebo CPU).
  - Rozpoznání hlavní kategorie (*Vrchní díl*, *Spodní díl*, *Svrchní vrstva*, *Šaty a overaly*, *Obuv*, *Doplňky*), přesného typu (*Džíny*, *Svetr*, *Kožená bunda*, *Zimní bunda*, *Tílko*, *Tepláky* aj.), sezóny, hřejivosti (1–5), stylu i odolnosti vůči dešti a větru.
  - Automatická segmentace popředí v OpenCV, tvorba čistých výřezů s průhledným pozadím a jednotných studiových karet.
  - Extrakce dominantní barvy v CIE LAB prostoru výhradně z pixelů oblečení a automatické české pojmenování kusů.
  - Možnost kdykoliv zkontrolovat míru jistoty modelu (top-3 predikce) a štítky ručně upravit.

- **Živé počasí z API a simulátor (`app/services/weather.py`)**
  - Napojení na bezplatné **Open-Meteo Geocoding & Forecast API** (bez nutnosti API klíče) s našeptávačem měst, 10minutovou cache a offline fallbackem.
  - Přepínač **Dnes / Zítra**, hodinový vývoj teplot (včetně nočních ikon), pocitová teplota, srážky, vítr a praktická rada k vrstvení.
  - 6 vestavěných scénářů počasí (*Aktuální*, *Zima -3 °C*, *Déšť 9 °C*, *Ráno 4° → 17°*, *Jaro 18 °C*, *Léto 29 °C*) pro vyzkoušení outfitů v různých podmínkách.

- **Chytrý návrhář outfitů (`app/services/outfit_engine.py`)**
  - Skládá 3 různorodé kombinace seřazené podle celkové shody (`Vhodnost k počasí`, `Barevná harmonie`, `Styl k příležitosti`).
  - Respektuje zvolenou příležitost (*Běžný den*, *Do práce / školy*, *Do města*, *Volný čas / pohodlí*, *Večer / rande*).
  - Podporuje **uzamčení konkrétního kusu** („Chci dnes nosit tento kus“), rychlou výměnu jednotlivých kusů, vyřazení věcí označených jako **V prádle** a ukládání oblíbených kombinací do záložky **Uložené outfity**.

- **Responzivní webové rozhraní v češtině (`app/templates/`, `app/static/`)**
  - Přehledné zobrazení pro desktop, tablet i mobil.
  - Nahrávání jednotlivých fotek, hromadných `.zip` archivů i vzorového šatníku (20 připravených fotek ve složce `sample_photos/`).

---

## Použité technologie

- **Backend:** Python 3.10+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, SQLite, HTTPX
- **Počítačové vidění:** PyTorch, Hugging Face Transformers (`patrickjohncyh/fashion-clip`), OpenCV, Pillow, NumPy
- **Počasí:** Open-Meteo Geocoding API & Forecast API
- **Frontend:** HTML5, CSS3, Vanilla ES6 JavaScript (bez nutnosti samostatného JS buildu)
- **Testování:** Pytest

---

## Struktura projektu

```text
digitalni-satnik/
├── app/
│   ├── api/                # REST API endpointy (wardrobe, weather, outfits)
│   ├── cv/                 # Fashion-CLIP klasifikace, OpenCV výřezy a extrakce barev
│   ├── db/                 # SQLAlchemy modely a inicializace SQLite databáze
│   ├── services/           # Open-Meteo klient a algoritmus doporučování outfitů
│   ├── static/             # CSS styly a klientský ES6 JavaScript
│   ├── templates/          # HTML šablona aplikace
│   ├── config.py           # Konfigurace a české popisky kategorií
│   ├── main.py             # Vstupní bod FastAPI aplikace
│   └── schemas.py          # Pydantic datové modely
├── sample_photos/          # 20 vzorových produktových fotek oblečení
├── tests/                  # Automatické testy CV pipeline a REST API
├── requirements.txt        # Seznam Python závislostí
├── run.py                  # Spouštěcí skript serveru
├── LICENSE                 # MIT licence
└── README.md
```

---

## Instalace a spuštění

1. **Naklonujte repozitář a přejděte do složky projektu:**
   ```bash
   git clone https://github.com/<vase-uzivatelske-jmeno>/digitalni-satnik.git
   cd digitalni-satnik
   ```

2. **Vytvořte a aktivujte virtuální prostředí (doporučeno):**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```

3. **Nainstalujte závislosti:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Spusťte aplikaci:**
   ```bash
   python run.py
   ```
   Aplikace se spustí na adrese **`http://127.0.0.1:8000`**.

   > **Poznámka:** Při prvním spuštění se automaticky stáhne předtrénovaný model `patrickjohncyh/fashion-clip` a roztřídí se 20 vzorových fotek ze složky `sample_photos/` (databáze a zpracované náhledy se vytvoří lokálně ve složce `data/`). Pokud chcete začít s prázdným šatníkem, spusťte aplikaci s proměnnou prostředí `AUTO_SEED_DEMO=0`.

---

## Spuštění testů

```bash
pytest -v
```

Testovací sada ověřuje jak modul počítačového vidění (`tests/test_cv.py`), tak REST API, integraci počasí a algoritmus návrhu outfitů (`tests/test_api.py`).

---

## Přehled API endpointů

| Metoda | Endpoint | Popis |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Stav aplikace, databáze a modelu počítačového vidění |
| `GET` | `/api/wardrobe` | Seznam oblečení s filtrováním (kategorie, sezóna, styl, barva, hledání) |
| `POST` | `/api/wardrobe/upload` | Nahrání jedné nebo více fotek a automatická AI klasifikace |
| `POST` | `/api/wardrobe/upload-zip` | Hromadný import fotek ze `.zip` archivu |
| `POST` | `/api/wardrobe/import-demo` | Import vzorových fotek ze složky `sample_photos/` |
| `PATCH` | `/api/wardrobe/{id}` | Ruční úprava štítků, oblíbených nebo stavu „V prádle“ |
| `POST` | `/api/wardrobe/{id}/reanalyze` | Opětovné spuštění AI klasifikace nad vybranou fotkou |
| `DELETE` | `/api/wardrobe/{id}` | Odstranění kusu ze šatníku |
| `GET` | `/api/weather/cities?q=...` | Vyhledávání měst přes Open-Meteo Geocoding API |
| `GET` | `/api/weather/presets` | Seznam testovacích scénářů počasí |
| `GET` | `/api/weather/current` | Aktuální nebo zítřejší předpověď počasí (`day_offset=0\|1`) |
| `POST` | `/api/outfits/recommend` | Výpočet 3 nejvhodnějších outfitů pro počasí a příležitost |
| `GET` / `POST` / `DELETE` | `/api/outfits/saved` | Správa uložených outfitů |

---

## Autorka

**Darja Daško** — projekt v Pythonu (*Digitální šatník*).
