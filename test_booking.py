import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import agent
import booking
from web_app import WebSession


class Appointments(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.db = booking.connect(self.path)
        self.addCleanup(self.db.close)
        booking.initialize(self.db)
        self.state = WebSession("test-owner")
        _, self.state.pending = agent.propose(self.db, "pesan A besok 09:00")
        self.args = self.state.pending["parts"][1:]
        self.request = dict(id=self.state.pending["id"], approve=True)

    def test_decline_no_write(self):
        agent.apply(self.db, self.state, dict(self.request, approve=False))
        self.assertEqual(self.db.execute("select count(*) from bookings").fetchone()[0], 0)

    def test_no_replay(self):
        agent.apply(self.db, self.state, self.request)
        with self.assertRaises(ValueError):
            agent.apply(self.db, self.state, self.request)

    def test_ownership(self):
        code = booking.reserve(self.db, "a", *self.args)
        with self.assertRaises(ValueError):
            booking.cancel(self.db, "b", code)
        booking.cancel(self.db, "a", code)
        self.assertIn("09:00", booking.slots(self.db, self.args[1]))

    def test_race(self):
        def attempt(owner):
            with closing(booking.connect(self.path)) as db:
                try:
                    booking.reserve(db, owner, *self.args)
                    return True
                except ValueError:
                    return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt, ["first", "second"])), 1)

    @patch("agent.interpret", return_value="pesan B besok 10:00")
    def test_model_only_proposes(self, mock):
        _, pending = agent.propose(self.db, "reserve tomorrow", "stub")
        self.assertIn("Follow-up", pending["summary"])
        self.assertEqual(self.db.execute("select count(*) from bookings").fetchone()[0], 0)

    def test_invalid_inputs(self):
        for value in ("pesan A besok 23:00", "slot 2001-01-01", "pesan X besok 10:00",
                      "batal BK-1234567890 owner"):
            with self.assertRaises(ValueError):
                agent.propose(self.db, value)
