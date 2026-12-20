# Нове в Мітте

Показує нові заклади (кав'ярні, ресторани, бари, пекарні) у радіусі 2,5 км від Auguststraße, Берлін.

## Як працює

- `scanner.py` щодня ділить район на сітку й шукає заклади в Google Places, беручи лише ID місць
  (безкоштовний тариф «IDs Only»). Нові ID порівнюються з базою `data/places.json`.
- Хибні «нові» відсіюються: той самий заклад з новим ID Google, а також давні заклади з багатьма відгуками,
  які раніше просто не потрапили у видачу. «Зниклі» — лише ті, про які Google підтвердив, що ID більше
  не існує або заклад зачинено.
- `index.html` — сторінка з картою Google (mobile first). Назви й адреси беруться в Google наживо, не зберігаються.
- `osm.html` — ранній прототип на даних OpenStreetMap.
- `map-style.json` — стиль карти (Map ID у Google Cloud, проєкт `berlin-new-places`).

## Локально

```bash
echo "GOOGLE_MAPS_API_KEY=..." > .env
python3 scanner.py            # сканування; створює config.js для сторінки
python3 -m http.server 8765   # відкрити http://localhost:8765
```

`index.html?demo` — демо-режим: кілька реальних закладів позначаються як нові, щоб побачити дизайн.

## GitHub

Секрети репозиторію:
- `GOOGLE_MAPS_API_KEY` — ключ для сканера (лише Places API).
- `GOOGLE_MAPS_BROWSER_KEY` — ключ для сторінки (Maps JavaScript API + Places API, обмежений адресою сайту).

Workflow `.github/workflows/scan.yml` щоранку сканує, комітить базу й викладає сайт на GitHub Pages.
