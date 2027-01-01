# service-log

![tests](https://img.shields.io/github/actions/workflow/status/sudeekshith-acharya/service-log/tests.yml?branch=main&label=tests)

A small JSON API for keeping a record of what you spent on a vehicle: every service, its date, the odometer reading, the cost, and a note. It answers the two questions a service history is actually for: what has this bike cost me per kilometre, and when is the next service due.

Python standard library only. No framework, no database server, no dependencies to install: `http.server` and `sqlite3` are enough for something this size, and the whole thing runs with one command.

## Run it

```sh
python3 api.py service_log.sqlite3
# service log on http://127.0.0.1:8000 (database service_log.sqlite3)
```

Add a vehicle, then two services:

```sh
curl -X POST http://127.0.0.1:8000/vehicles \
  -d '{"name": "Honda Shine", "reg_no": "KA 15 EA 1234"}'

curl -X POST http://127.0.0.1:8000/vehicles/1/services \
  -d '{"date": "2026-12-01", "odometer_km": 12000, "cost": 850.5, "notes": "oil and filter"}'

curl -X POST http://127.0.0.1:8000/vehicles/1/services \
  -d '{"date": "2026-12-20", "odometer_km": 13500, "cost": 420, "notes": "chain and brake pads"}'
```

Ask what it adds up to:

```sh
curl http://127.0.0.1:8000/vehicles/1/summary
```

```json
{
  "vehicle": {"id": 1, "name": "Honda Shine", "reg_no": "KA 15 EA 1234", "odometer_km": 13500},
  "services": 2,
  "total_cost": 1270.5,
  "distance_km": 1500,
  "cost_per_km": 0.847,
  "last_service": {"date": "2026-12-20", "odometer_km": 13500},
  "next_due_km": 16500
}
```

## Routes

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | `{"ok": true}`, for a quick check that it is up |
| GET | `/vehicles` | every vehicle |
| POST | `/vehicles` | add one: `name` (required), `reg_no`, `odometer_km` |
| GET | `/vehicles/{id}` | one vehicle |
| GET | `/vehicles/{id}/services` | its service history, oldest odometer first |
| POST | `/vehicles/{id}/services` | add one: `date`, `odometer_km`, `cost`, `notes` |
| GET | `/vehicles/{id}/summary` | totals, cost per km, next service (`?interval_km=3000`) |

Errors are JSON with a sentence a person can act on, and the status code says what happened: 400 for a value that cannot be stored, 404 for a row or route that is not there, 405 for the wrong method.

```sh
curl -X POST http://127.0.0.1:8000/vehicles/1/services \
  -d '{"date": "01-12-2026", "odometer_km": 1000, "cost": 100}'
# 400 {"error": "date must be a real date written as YYYY-MM-DD"}
```

## The rules it enforces

- A date has to be a real date written as `YYYY-MM-DD`, not a guess at a format.
- The odometer has to move forward. A service recorded behind the vehicle's current reading is refused, so the history cannot contradict itself.
- The vehicle's own odometer follows the newest service, so you never update it by hand.
- Cost cannot be negative. Whole numbers stay whole: an odometer of `12000.5` is refused.
- Cost per kilometre is `null` when there is only one service, because there is no distance to divide by yet. That is a real answer, not a zero.

## Tests

25 tests, nothing to install:

```sh
python3 -m unittest discover -v
```

14 cover the storage layer (`test_store.py`) against an in-memory SQLite database: validation, the odometer rule, the summary maths. 11 cover the API (`test_api.py`): ten call the routes directly without sockets, and one makes a real HTTP round trip against a server on a random port, so the adapter is covered too.

## Files

| File | What it is |
|---|---|
| `store.py` | The SQLite schema and every rule, as plain functions that take a connection |
| `api.py` | Routing in `App.handle`, plus a thin `http.server` adapter around it |
| `test_store.py` | The storage tests |
| `test_api.py` | The route tests and one real HTTP test |

## What it does not do

- No authentication. It listens on `127.0.0.1` only; do not put it on a network as it stands.
- No migrations. The schema is created if missing; changing a column later means changing the file.
- No pagination or search. A personal service log has tens of rows, not millions.
- Money is a float rounded to two decimals. For a log of workshop bills that is fine; for accounting it would be paise as integers.

MIT licence.
