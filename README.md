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
python3 scanner.py            # одне сканування
python3 -m http.server 8765   # відкрити http://localhost:8765
```

`index.html?demo` — демо-режим: кілька реальних закладів позначаються як нові, щоб побачити дизайн.

## Щоденний запуск

Сканує сам Mac: `run-daily.sh` запускається щодня о 07:15 через launchd
(`~/Library/LaunchAgents/com.pavelchenko.berlin-new-places.plist`; якщо Mac спав, запуск відбудеться після
пробудження). Скрипт сканує, комітить `data/places.json` і пушить на GitHub. Лог: `logs/daily.log`.

Ключ сканера лежить у `.env` (не в git), запасна копія в Keychain (`berlin-new-places`). Він обмежений
лише Places API (New).

```bash
launchctl kickstart gui/$(id -u)/com.pavelchenko.berlin-new-places   # запустити зараз
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.pavelchenko.berlin-new-places.plist  # вимкнути
```

## Сайт (GitHub Pages)

Кожен push у `main` запускає `.github/workflows/scan.yml`, який викладає `index.html`, `config.js` і базу
на `https://pavelchenko.github.io/berlin-new-places/`.

`config.js` містить ключ сайту і лежить у git свідомо: ключ, який використовує браузер, однаково видно
кожному відвідувачу. Від чужого використання його захищають обмеження в Google Cloud: лише адреси
`https://pavelchenko.github.io/*` і `http://localhost:8765/*`, лише Maps JavaScript API і Places API (New).

Якщо додати в секрети репозиторію `GOOGLE_MAPS_API_KEY`, ручний запуск workflow з вкладки Actions
теж сканує (запасний варіант, коли Mac вимкнений довго).
