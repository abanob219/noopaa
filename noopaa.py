"""Noopaa local dispatch simulator. All prices are integer cents."""
import json
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "rides.sqlite3"
PLACES = {
    "North Station": [5, 1], "Back Bay": [2, 6], "South Station": [7, 5],
    "Fenway Park": [1, 5], "Seaport": [9, 6], "Boston Common": [4, 4],
    "North End": [7, 2], "Copley Square": [3, 5], "West End": [3, 2]
}
CLASSES = {"City": (4, 100), "Comfort": (4, 132), "XL": (6, 165)}
FLEET = [
    ("Maya", "Blue Corolla", "City", 4, 2),
    ("Sam", "Silver Civic", "City", 8, 5),
    ("Alex", "Black Camry", "Comfort", 3, 4),
    ("Jo", "White Sienna", "XL", 6, 6),
]
NEXT = {"requested": "accepted", "accepted": "arrived", "arrived": "riding",
        "riding": "completed"}


def distance(a, b):
    return sum(abs(x-y) for x, y in zip(a, b))


def quote(origin, destination, kind):
    if origin not in PLACES or destination not in PLACES or origin == destination:
        raise ValueError("Choose two different stops.")
    if kind not in CLASSES:
        raise ValueError("Unknown ride type.")
    blocks = distance(PLACES[origin], PLACES[destination])
    minutes = 3 + blocks * 2
    base = 275 + blocks * 98 + minutes * 24
    return {"minutes": minutes, "miles": round(blocks * 0.42, 1),
            "fare": (base * CLASSES[kind][1] + 50) // 100}


class Dispatch:
    def __init__(self, connection):
        self.db = connection
        self.db.row_factory = sqlite3.Row

    def setup(self):
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS drivers(
            name TEXT PRIMARY KEY, car TEXT, kind TEXT, x INTEGER, y INTEGER);
        CREATE TABLE IF NOT EXISTS rides(
            id INTEGER PRIMARY KEY, origin TEXT, destination TEXT, kind TEXT,
            driver TEXT REFERENCES drivers(name), fare INTEGER, status TEXT,
            created INTEGER, rating INTEGER CHECK(rating BETWEEN 1 AND 5));
        CREATE UNIQUE INDEX IF NOT EXISTS one_active ON rides((1))
            WHERE status NOT IN ('completed','cancelled');
        CREATE TABLE IF NOT EXISTS events(
            ride INTEGER, status TEXT, at INTEGER, PRIMARY KEY(ride,status));
        """)
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO drivers VALUES(?,?,?,?,?)", FLEET)

    def active(self):
        return self.db.execute("SELECT * FROM rides WHERE status NOT IN ('completed','cancelled')").fetchone()

    def nearest(self, origin, kind):
        drivers = self.db.execute("SELECT * FROM drivers WHERE kind=?", (kind,))
        return min(drivers, key=lambda d: (distance(PLACES[origin], (d["x"], d["y"])), d["name"]))

    def options(self, origin, destination):
        options = []
        for kind, (seats, _) in CLASSES.items():
            price = quote(origin, destination, kind)
            driver = self.nearest(origin, kind)
            eta = 1 + distance(PLACES[origin], (driver["x"], driver["y"])) * 2
            options.append(dict(price, kind=kind, seats=seats, eta=eta))
        return options

    def change(self, data):
        # Serialize competing browser tabs before checking the current state.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            ride = self.active()
            action = data.get("action")
            now = int(time.time())
            if action == "rate":
                rating = data.get("rating")
                if type(rating) is not int or not 1 <= rating <= 5:
                    raise ValueError("Select 1–5 stars.")
                updated = self.db.execute("""UPDATE rides SET rating=?
                    WHERE id=? AND status='completed'""", (rating, data.get("id")))
                if not updated.rowcount:
                    raise ValueError("Only completed trips can be rated.")
                return
            if action == "request":
                if ride:
                    raise ValueError("A ride is already active.")
                a, b, kind = data.get("origin"), data.get("destination"), data.get("kind")
                price = quote(a, b, kind)
                driver = self.nearest(a, kind)
                status = "requested"
                ride_id = self.db.execute("""INSERT INTO rides
                    (origin,destination,kind,driver,fare,status,created) VALUES(?,?,?,?,?,?,?)""",
                    (a, b, kind, driver["name"], price["fare"], status, now)).lastrowid
            else:
                if not ride or ride["id"] != data.get("id") or ride["status"] != data.get("status"):
                    raise ValueError("Trip changed. Refresh and try again.")
                ride_id = ride["id"]
                if action == "cancel" and ride["status"] != "riding":
                    status = "cancelled"
                elif action == "advance":
                    status = NEXT[ride["status"]]
                else:
                    raise ValueError("Action unavailable.")
                self.db.execute("UPDATE rides SET status=? WHERE id=?", (status, ride_id))
                if status == "completed":
                    self.db.execute("UPDATE drivers SET x=?,y=? WHERE name=?",
                                    (*PLACES[ride["destination"]], ride["driver"]))
            self.db.execute("INSERT INTO events VALUES(?,?,?)", (ride_id, status, now))

    def state(self):
        self.db.execute("BEGIN")
        try:
            rides = [dict(r) for r in self.db.execute("""SELECT rides.*,car,x,y FROM rides
                JOIN drivers ON driver=name ORDER BY id DESC LIMIT 50""")]
            total, count = self.db.execute("""SELECT coalesce(sum(fare),0),count(*)
                FROM rides WHERE status='completed'""").fetchone()
            active = self.active()
            events = [] if not active else [dict(r) for r in self.db.execute(
                "SELECT * FROM events WHERE ride=? ORDER BY rowid", (active["id"],))]
            return dict(places=PLACES, rides=rides, events=events, total=total, count=count)
        finally:
            self.db.rollback()


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.send((ROOT / "index.html").read_bytes(), "text/html")
        elif self.path == "/state":
            with closing(sqlite3.connect(DB)) as db:
                self.send(Dispatch(db).state())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("Origin") not in (None, "http://127.0.0.1:8765", "http://localhost:8765"):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 4096:
                raise ValueError("Expected a small JSON request.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or any(type(v) not in (str, int) for v in data.values()):
                raise ValueError("Invalid fields.")
            with closing(sqlite3.connect(DB)) as db:
                service = Dispatch(db)
                if self.path == "/quote":
                    return self.send(service.options(data.get("origin"), data.get("destination")))
                if self.path != "/rides":
                    return self.send_error(404)
                service.change(data)
                self.send(service.state())
        except (ValueError, OverflowError) as error:
            self.send({"error": str(error)}, status=400)


if __name__ == "__main__":
    with closing(sqlite3.connect(DB)) as connection:
        Dispatch(connection).setup()
    print("Noopaa is ready at http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
