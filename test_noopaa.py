import sqlite3
import unittest
from noopaa import Dispatch, quote


class Trips(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.service = Dispatch(db)
        self.service.setup()
        self.request = dict(action="request", origin="North Station",
                            destination="Seaport", kind="City", fare=1)
        self.service.change(self.request)

    def act(self, action="advance"):
        self.service.change(dict(self.service.active(), action=action))

    def test_complete(self):
        for expected in ("accepted", "arrived", "riding", "completed"):
            self.act()
            self.assertEqual(self.service.state()["rides"][0]["status"], expected)
        self.service.change(dict(action="rate", id=1, rating=5))
        state = self.service.state()
        self.assertEqual(state["total"], quote("North Station", "Seaport", "City")["fare"])
        self.assertEqual(state["rides"][0]["rating"], 5)
        self.assertEqual(state["rides"][0]["x"], 9)

    def test_races(self):
        with self.assertRaises(ValueError):
            self.service.change(self.request)
        stale = dict(self.service.active(), action="advance")
        self.act()
        with self.assertRaises(ValueError):
            self.service.change(stale)
        self.assertEqual(len(self.service.state()["events"]), 2)

    def test_cancel(self):
        self.act("cancel")
        self.assertEqual(self.service.state()["total"], 0)
        self.service.change(self.request)
        for _ in range(3):
            self.act()
        with self.assertRaises(ValueError):
            self.act("cancel")

    def test_validation(self):
        for args in [("Seaport", "Seaport", "City"), ("X", "Seaport", "XL"),
                     ("North End", "Seaport", "X")]:
            with self.assertRaises(ValueError):
                quote(*args)
        for rating in [0, 3, 6]:
            with self.assertRaises(ValueError):
                self.service.change(dict(action="rate", id=1, rating=rating))

    def test_quotes(self):
        options = self.service.options("North Station", "Seaport")
        self.assertEqual([o["seats"] for o in options], [4, 4, 6])
        self.assertEqual(self.service.active()["driver"], "Maya")
        self.assertTrue(options[0]["fare"] < options[1]["fare"] < options[2]["fare"])


if __name__ == "__main__":
    unittest.main()
