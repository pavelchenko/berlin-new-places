#!/usr/bin/env python3
"""
Сканер нових закладів у Google Maps навколо точки в Берліні.

Як працює:
  1. Ділить район на сітку квадратів.
  2. Для кожного квадрата й кожного типу закладу робить Text Search (New)
     з маскою полів лише на ID місць -- це SKU "Text Search Essentials (IDs Only)",
     який Google не тарифікує.
  3. Якщо квадрат повернув максимум (60), ділить його на 4 менші й шукає знову.
  4. Порівнює знайдені ID з тими, що вже бачили. Нові ID = нові місця.

Зберігаємо лише place ID і дати (Google дозволяє зберігати ID без обмежень).
Назви, адреси тощо сторінка бере в Google наживо під час показу.

Використання:
  python3 scanner.py --dry-run      # показати сітку, без запитів
  python3 scanner.py                # сканувати (потрібен ключ у .env)
"""
import argparse, json, math, os, re, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "places.json")

# Auguststraße, Mitte
CENTER = (52.5268, 13.3975)
RADIUS_KM = 2.5
CELL_KM = 0.5          # стартовий розмір квадрата
MIN_CELL_KM = 0.08     # менше не ділимо

# тип Google -> текст запиту
TYPES = {
    "cafe": "cafe",
    "coffee_shop": "coffee shop",
    "bakery": "bakery",
    "restaurant": "restaurant",
    "bar": "bar",
}

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/"

# Фільтр хибних «нових»
REVIEWS_ESTABLISHED = 25   # у день першої появи справді новий заклад майже не має відгуків
FOOD_TYPES = re.compile(r"cafe|coffee|tea|bakery|pastry|confection|dessert|ice_cream|bar|pub|brewery|winery|"
                        r"restaurant|food|bistro|diner|meal|pizza|sandwich|deli|brunch|breakfast|canteen")
MAX_ENRICH = 30            # перевірок відгуків за запуск (поле платне понад 1000/міс, 30×30 днів = 900)
MISSED_FOR_STATUS = 3
WARMUP_SCANS = 5           # усе знайдене в перших N скануваннях -- базовий знімок: пошук Google щоразу
                           # повертає трохи різні набори, і перші запуски дозбирують «хвіст» давніх місць      # після стількох сканувань без місця перевіряємо, чи воно зачинене
FIELD_MASK = "places.id,nextPageToken"   # лише ID -> безкоштовний SKU


def load_env():
    path = os.path.join(HERE, ".env")
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v.strip().strip('"'))


def km_to_deg(lat):
    return 1 / 111.32, 1 / (111.32 * math.cos(math.radians(lat)))


def initial_cells():
    dlat, dlon = km_to_deg(CENTER[0])
    n = math.ceil(RADIUS_KM / CELL_KM)
    cells = []
    for i in range(-n, n):
        for j in range(-n, n):
            # центр квадрата в км від центру
            cx, cy = (j + .5) * CELL_KM, (i + .5) * CELL_KM
            # беремо квадрат, якщо він хоч частково в колі
            nearest = math.hypot(max(abs(cx) - CELL_KM / 2, 0), max(abs(cy) - CELL_KM / 2, 0))
            if nearest > RADIUS_KM:
                continue
            lo = (CENTER[0] + i * CELL_KM * dlat, CENTER[1] + j * CELL_KM * dlon)
            hi = (lo[0] + CELL_KM * dlat, lo[1] + CELL_KM * dlon)
            cells.append((lo, hi, CELL_KM))
    return cells


def split(cell):
    (la0, lo0), (la1, lo1), size = cell
    mla, mlo = (la0 + la1) / 2, (lo0 + lo1) / 2
    h = size / 2
    return [((la0, lo0), (mla, mlo), h), ((la0, mlo), (mla, lo1), h),
            ((mla, lo0), (la1, mlo), h), ((mla, mlo), (la1, lo1), h)]


class Api:
    def __init__(self, key):
        self.key, self.requests, self.detail_requests = key, 0, 0

    def search(self, gtype, query, lo, hi):
        """Повертає (список ID, чи досягнуто ліміт 60)."""
        ids, token = [], None
        for _ in range(3):
            body = {
                "textQuery": query,
                "includedType": gtype,
                "strictTypeFiltering": True,
                "pageSize": 20,
                "locationRestriction": {"rectangle": {
                    "low": {"latitude": lo[0], "longitude": lo[1]},
                    "high": {"latitude": hi[0], "longitude": hi[1]}}},
            }
            if token:
                body["pageToken"] = token
            res = self._post(body)
            ids += [p["id"] for p in res.get("places", [])]
            token = res.get("nextPageToken")
            if not token:
                break
            time.sleep(0.3)
        # Google віддає максимум 60 результатів на запит: 60 означає, що могли бути ще.
        return ids, len(ids) >= 60

    def details(self, pid, fields):
        """Place Details. Повертає dict, або None якщо ID більше не існує (NOT_FOUND).
        fields=["id"] -- безкоштовна перевірка (Essentials IDs Only)."""
        req = urllib.request.Request(DETAILS_URL + pid, headers={
            "X-Goog-Api-Key": self.key, "X-Goog-FieldMask": ",".join(fields)})
        for attempt in range(4):
            try:
                self.detail_requests += 1
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                msg = e.read().decode(errors="replace")
                if e.code in (429, 500, 503) and attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                if e.code == 400 and "INVALID" in msg:
                    return None
                sys.exit(f"Помилка Google API {e.code}: {msg[:500]}")

    def _post(self, body, tries=4):
        req = urllib.request.Request(SEARCH_URL, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.key,
            "X-Goog-FieldMask": FIELD_MASK,
        })
        for attempt in range(tries):
            try:
                self.requests += 1
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")
                if e.code in (429, 500, 503) and attempt < tries - 1:
                    time.sleep(2 ** attempt * 2)
                    continue
                sys.exit(f"Помилка Google API {e.code}: {msg[:500]}")


def scan(api, dry_run=False):
    found = {}       # id -> set(types)
    stats = {"cells": 0, "splits": 0}
    for gtype, query in TYPES.items():
        queue = initial_cells()
        while queue:
            cell = queue.pop()
            stats["cells"] += 1
            if dry_run:
                continue
            ids, saturated = api.search(gtype, query, cell[0], cell[1])
            for i in ids:
                found.setdefault(i, set()).add(gtype)
            if saturated and cell[2] / 2 >= MIN_CELL_KM:
                stats["splits"] += 1
                queue += split(cell)
            time.sleep(0.1)
        if not dry_run:
            print(f"  {gtype}: всього унікальних місць поки {len(found)}", flush=True)
    return found, stats


def classify(api, places, new_ids, missing, now):
    """Відсіює хибні «нові» та «зниклі». У базу пишемо лише ID і висновки, не дані Google."""
    st = {"reid": 0, "suspect": 0, "confirmed_new": 0, "gone": 0}
    new_set = set(new_ids)

    # 1. Зниклі: безкоштовно перевіряємо, чи ID ще живий. Перевіряємо при першому пропуску
    #    і коли пропусків набралось MISSED_FOR_STATUS.
    for pid in missing:
        p = places[pid]
        if p["missed"] not in (1, MISSED_FOR_STATUS):
            continue
        res = api.details(pid, ["id"])
        if res is None:                       # ID більше не існує: закрився або переїхав
            p.update(gone=True, gone_reason="not_found", gone_at=now); st["gone"] += 1
        elif res.get("id") and res["id"] != pid:   # Google видав новий ID тому самому місцю
            p["replaced_by"] = res["id"]
            if res["id"] in new_set:
                q = places[res["id"]]
                q.update(reid_of=pid, first_seen=p["first_seen"], baseline=p.get("baseline", False))
                st["reid"] += 1
        elif p["missed"] >= MISSED_FOR_STATUS:      # ID живий, але давно не видно: чи не зачинено?
            res = api.details(pid, ["id", "businessStatus"])
            status = (res or {}).get("businessStatus")
            if status in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
                p.update(gone=True, gone_reason=status.lower(), gone_at=now); st["gone"] += 1

    # 2. Нові: давній заклад, якого просто не було в попередніх видачах, має багато відгуків.
    todo = [pid for pid, q in places.items() if q.get("unchecked")]          # хвіст з минулого запуску
    todo += [pid for pid in new_ids if not places[pid].get("reid_of")]
    for i, pid in enumerate(todo):
        q = places[pid]
        if i >= MAX_ENRICH:
            q["unchecked"] = True               # перевіримо в наступному запуску
            continue
        q.pop("unchecked", None)
        # один запит: тариф рахується за найдорожче поле (userRatingCount), тип і статус -- без доплати
        res = api.details(pid, ["id", "userRatingCount", "businessStatus", "primaryType"]) or {}
        if res.get("businessStatus") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
            q["suspect"] = "closed"
        elif res.get("primaryType") and not FOOD_TYPES.search(res["primaryType"]):
            q["suspect"] = "off_topic"          # напр. книгарня з побічним типом «кафе»
        elif (res.get("userRatingCount") or 0) >= REVIEWS_ESTABLISHED:
            q["suspect"] = "established"
        if q.get("suspect"):
            st["suspect"] += 1
        else:
            st["confirmed_new"] += 1
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="лише порахувати сітку")
    args = ap.parse_args()
    load_env()

    if args.dry_run:
        _, st = scan(None, dry_run=True)
        per_type = len(initial_cells())
        print(f"Центр {CENTER}, радіус {RADIUS_KM} км, квадрати по {CELL_KM} км")
        print(f"{per_type} квадратів × {len(TYPES)} типів = {st['cells']} стартових пошуків")
        print(f"Максимум запитів без поділу: {st['cells'] * 3} (усі — безкоштовний SKU лише з ID)")
        return

    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not key:
        sys.exit("Немає ключа. Створи файл .env з рядком GOOGLE_MAPS_API_KEY=...")

    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    db = json.load(open(DATA)) if os.path.exists(DATA) else {"scans": [], "places": {}}
    first_run = not db["scans"]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    scan_no = len(db["scans"]) + 1
    warmup = scan_no <= WARMUP_SCANS

    print(f"Сканую {RADIUS_KM} км навколо Auguststraße…")
    api = Api(key)
    found, stats = scan(api)

    places = db["places"]
    new_ids = []
    for pid, types in found.items():
        p = places.get(pid)
        if p is None:
            places[pid] = {"first_seen": now, "last_seen": now, "last_scan": scan_no,
                           "types": sorted(types), "baseline": warmup, "missed": 0, "sightings": 1}
            if not warmup:
                new_ids.append(pid)
        else:
            p.update(last_seen=now, last_scan=scan_no, missed=0, sightings=p.get("sightings", 1) + 1)
            p["types"] = sorted(set(p["types"]) | types)
            p.pop("gone", None)

    missing = [pid for pid, p in places.items()
               if p.get("last_scan") != scan_no and not p.get("gone") and not p.get("replaced_by")]
    for pid in missing:
        places[pid]["missed"] = places[pid].get("missed", 0) + 1

    stats_extra = {"reid": 0, "suspect": 0, "confirmed_new": 0, "gone": 0}
    if not first_run:
        stats_extra = classify(api, places, new_ids, missing, now)   # під час розігріву new_ids порожній

    db["scans"].append({"at": now, "found": len(found), "new_raw": len(new_ids), "missing_raw": len(missing),
                        "requests": api.requests, "detail_requests": api.detail_requests, **stats, **stats_extra})
    json.dump(db, open(DATA, "w"), indent=1)

    print(f"Готово: {len(found)} місць, запитів {api.requests}, поділів квадратів {stats['splits']}")
    if warmup:
        print(f"Розігрів бази: сканування {scan_no} з {WARMUP_SCANS}. Знайдене додано до базового знімка; "
              f"нові місця показуватимуться після розігріву.")
    else:
        x = db["scans"][-1]
        print(f"Сирих нових ID: {x['new_raw']} -> справді нових: {x['confirmed_new']} "
              f"(той самий заклад з новим ID: {x['reid']}, давніх за відгуками: {x['suspect']})")
        print(f"Не знайдено цього разу: {x['missing_raw']} -> підтверджено зниклих: {x['gone']}")


if __name__ == "__main__":
    main()
