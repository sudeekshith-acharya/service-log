"""Storage for a small vehicle service log, on top of sqlite3 from the standard library.

Every function takes an open connection, so the same code works with a file on
disk and with an in-memory database in a test.
"""

import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicles (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    reg_no      TEXT,
    odometer_km INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS services (
    id          INTEGER PRIMARY KEY,
    vehicle_id  INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    date        TEXT    NOT NULL,
    odometer_km INTEGER NOT NULL,
    cost        REAL    NOT NULL,
    notes       TEXT    NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS services_by_vehicle ON services(vehicle_id, odometer_km);
"""

DEFAULT_SERVICE_INTERVAL_KM = 3000


class InvalidInput(ValueError):
    """A value the caller sent cannot be stored as given."""


class NotFound(LookupError):
    """The row the caller asked for is not there."""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _text(value, field, required=True, limit=120):
    if value is None:
        if required:
            raise InvalidInput(f"{field} is required")
        return ""
    if not isinstance(value, str):
        raise InvalidInput(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise InvalidInput(f"{field} cannot be empty")
    if len(value) > limit:
        raise InvalidInput(f"{field} is longer than {limit} characters")
    return value


def _whole(value, field, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidInput(f"{field} must be a number")
    if value != int(value):
        raise InvalidInput(f"{field} must be a whole number")
    value = int(value)
    if value < minimum:
        raise InvalidInput(f"{field} must be at least {minimum}")
    return value


def _money(value, field="cost"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidInput(f"{field} must be a number")
    if value < 0:
        raise InvalidInput(f"{field} cannot be negative")
    return round(float(value), 2)


def _iso_date(value, field="date"):
    text = _text(value, field, limit=10)
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise InvalidInput(f"{field} must be a real date written as YYYY-MM-DD") from None


def add_vehicle(conn, name, reg_no=None, odometer_km=0):
    """Add a vehicle and return its id."""
    row = (
        _text(name, "name"),
        _text(reg_no, "reg_no", required=False, limit=20),
        _whole(odometer_km, "odometer_km"),
    )
    with conn:
        cur = conn.execute("INSERT INTO vehicles (name, reg_no, odometer_km) VALUES (?, ?, ?)", row)
    return cur.lastrowid


def get_vehicle(conn, vehicle_id):
    row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (_whole(vehicle_id, "vehicle_id", 1),)).fetchone()
    if row is None:
        raise NotFound(f"no vehicle with id {vehicle_id}")
    return dict(row)


def list_vehicles(conn):
    rows = conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def add_service(conn, vehicle_id, when, odometer_km, cost, notes=""):
    """Record one service and return its id.

    The odometer has to move forward, and the vehicle's own odometer follows the
    latest service, so a service log can never leave the bike older than it was.
    """
    vehicle = get_vehicle(conn, vehicle_id)
    entry = (
        vehicle["id"],
        _iso_date(when),
        _whole(odometer_km, "odometer_km"),
        _money(cost),
        _text(notes, "notes", required=False, limit=500),
    )
    if entry[2] < vehicle["odometer_km"]:
        raise InvalidInput(
            f"odometer_km {entry[2]} is behind the vehicle's {vehicle['odometer_km']}"
        )
    with conn:
        cur = conn.execute(
            "INSERT INTO services (vehicle_id, date, odometer_km, cost, notes) VALUES (?, ?, ?, ?, ?)",
            entry,
        )
        conn.execute(
            "UPDATE vehicles SET odometer_km = ? WHERE id = ? AND odometer_km < ?",
            (entry[2], vehicle["id"], entry[2]),
        )
    return cur.lastrowid


def list_services(conn, vehicle_id):
    get_vehicle(conn, vehicle_id)
    rows = conn.execute(
        "SELECT * FROM services WHERE vehicle_id = ? ORDER BY odometer_km, id", (vehicle_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def summary(conn, vehicle_id, interval_km=DEFAULT_SERVICE_INTERVAL_KM):
    """Costs and distance for one vehicle, and when the next service is due."""
    vehicle = get_vehicle(conn, vehicle_id)
    rows = list_services(conn, vehicle_id)
    interval = _whole(interval_km, "interval_km", 1)

    total_cost = round(sum(row["cost"] for row in rows), 2)
    if rows:
        distance = rows[-1]["odometer_km"] - rows[0]["odometer_km"]
        last = rows[-1]
        next_due = last["odometer_km"] + interval
    else:
        distance = 0
        last = None
        next_due = vehicle["odometer_km"] + interval

    return {
        "vehicle": vehicle,
        "services": len(rows),
        "total_cost": total_cost,
        "distance_km": distance,
        "cost_per_km": round(total_cost / distance, 3) if distance > 0 else None,
        "last_service": {"date": last["date"], "odometer_km": last["odometer_km"]} if last else None,
        "next_due_km": next_due,
    }
