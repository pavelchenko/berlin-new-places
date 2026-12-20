#!/bin/bash
# Щоденний запуск: сканування Мітте -> коміт бази -> push на GitHub (там Actions перевикладають сайт).
# Запускається планувальником macOS (launchd), див. README.
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p logs
exec >>logs/daily.log 2>&1
echo "=== $(date '+%F %T') ==="

# Ключ сканера: з .env, а якщо його немає -- зі сховища ключів macOS (Keychain).
if ! grep -q '^GOOGLE_MAPS_API_KEY=' .env 2>/dev/null; then
  KEY="$(security find-generic-password -s berlin-new-places -a GOOGLE_MAPS_API_KEY -w 2>/dev/null)"
  [ -n "$KEY" ] && export GOOGLE_MAPS_API_KEY="$KEY"
fi

/usr/bin/python3 scanner.py || { echo "Сканування не вдалось"; exit 1; }

git add data/places.json
if git diff --cached --quiet; then
  echo "База без змін"
else
  git commit -q -m "Скан $(date '+%F')" && echo "Закомічено"
fi
if git remote get-url origin >/dev/null 2>&1; then
  git push -q origin HEAD:main && echo "Відправлено на GitHub" || echo "Push не вдався"
fi
