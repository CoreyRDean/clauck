"""Check explicit review, conflicts and isolation using only in-memory records."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preview import Registry, Refused
import clauck_release as release
import fixtures as fx


def screen(doc):
    if "simulated private value" in release.encode(doc).decode():
        raise Refused("Check outgoing material.")


class Submissions(unittest.TestCase):
    def registry(self, origin=fx.SOURCE):
        site = Registry(origin, screen=screen, validate=lambda g: None)
        self.addCleanup(site.close)
        for scope in ("seed-library", "another"):
            for person, role in (("artist","contributor"), ("studio","maintainer"),
                                 ("browser","maintainer"), ("curator","reviewer")):
                site.set_fixture_role(scope, person, role)
        return site

    def setUp(self):
        self.db = self.registry()
        self.agent = fx.cog(True)
        self.body = fx.encode(fx.bundle(self.agent))
        self.cycle = fx.encode(fx.pair(self.agent))

    def submit(self, raw, person="studio", op="initial", visibility="public", db=None):
        db = db or self.db
        preview = db.preview(person, raw, visibility)
        return db.submit(person, op, raw, visibility, preview["review"], rights=True)

    def publish(self, raw, person="studio", op="initial", visibility="public", db=None):
        db = db or self.db
        req = self.submit(raw, person, op, visibility, db)
        return db.decide("curator", person, op, req["review"], accept=True)

    def test_scope_and_cog_cycle_receipts(self):
        with self.assertRaises(Refused):
            self.submit(self.cycle)
        a = self.publish(self.body)
        b = self.publish(self.cycle, "browser")
        self.assertEqual(len(self.db.public_index()), 2)
        self.assertEqual(self.db.retrieve(a["digest"]), self.body)
        self.assertEqual(self.db.retrieve(b["digest"]), self.cycle)
        self.assertEqual({r["identity"]["kind"] for r in self.db.public_index()}, {"cycle","cog"})
        self.db.report("reader", a["digest"], "license")
        self.db.retire("curator", a["digest"], "deprecated")
        self.assertEqual(self.db.status("studio", "initial")["availability"], "deprecated")
        self.db.retire("curator", a["digest"], "withdrawn")
        self.assertEqual(self.db.public_index(), [])
        for ref in [a["digest"], b["digest"]]:
            with self.assertRaises(Refused):
                self.db.retrieve(ref)
        with self.assertRaises(Refused):
            self.submit(self.body, "browser", "replacement")
        self.db.retire("curator", a["digest"], "revoked")
        with self.assertRaises(Refused):
            self.db.retire("curator", a["digest"], "available")

    def test_two_origins_two_scopes(self):
        source = self.registry("https://other.example.invalid")
        first = self.publish(self.body)
        for db, scope in [(source, "seed-library"), (self.db, "another")]:
            item = fx.cog(True)
            item["identity"].update(source=db.origin, namespace=scope)
            raw = fx.encode(fx.bundle(item))
            self.assertNotEqual(self.publish(raw, op="other", db=db)["digest"], first["digest"])
        with self.assertRaises(Refused):
            self.submit(self.body, "browser", db=source)

    def test_private_never_in_index_or_public_parent(self):
        private = self.publish(self.body, visibility="private")
        self.assertFalse(self.db.public_index())
        with self.assertRaises(Refused):
            self.db.retrieve(private["digest"])
        self.assertEqual(self.db.retrieve(private["digest"], actor="browser"), self.body)
        with self.assertRaises(Refused):
            self.submit(self.cycle, "browser")
        self.publish(self.cycle, "browser", visibility="private")
        self.assertFalse(self.db.public_index())
        self.db.set_fixture_role("seed-library", "browser", None)
        with self.assertRaises(Refused):
            self.db.retrieve(private["digest"], actor="browser")

    def test_revocation_while_reviewing_or_awaiting_acceptance(self):
        self.assertFalse(self.db.preview("artist", self.body, "public")["maySubmit"])
        with self.assertRaises(Refused):
            self.submit(self.body, "artist")
        preview = self.db.preview("browser", self.body, "public")
        self.db.set_fixture_role("seed-library", "browser", None)
        with self.assertRaises(Refused):
            self.db.submit("browser", "request", self.body, "public", preview["review"], rights=True)
        pending = self.submit(self.body)
        self.db.set_fixture_role("seed-library", "studio", "contributor")
        with self.assertRaises(Refused):
            self.db.decide("curator", "studio", "initial", pending["review"], accept=True)
        self.assertEqual(self.db.status("studio","initial")["state"],"pending")
        self.assertFalse(self.db.public_index())
        self.db.decide("curator", "studio", "initial", pending["review"], accept=False)
        self.assertEqual(self.db.status("studio","initial")["state"],"rejected")

    def test_no_unreviewed_changes_or_rights(self):
        preview = self.db.preview("studio", self.body, "private")
        for data, visibility, rights in [(self.body, "public", True), (self.body, "private", False),
            (fx.encode(fx.bundle(fx.cog())), "private", True)]:
            with self.assertRaises(Refused):
                self.db.submit("studio", "request", data, visibility, preview["review"], rights=rights)
        bad = fx.cog(True)
        bad["graph"]["nodes"][1]["config"]["prompt"] = "simulated private value"
        with self.assertRaises(Refused):
            self.submit(fx.encode(fx.bundle(bad)))
        bad["license"]["notice"] = ""
        with self.assertRaises(release.InvalidPackage):
            self.submit(fx.encode(fx.bundle(bad)))
        self.assertFalse(self.db.public_index())

    def test_lost_response_does_not_duplicate(self):
        pending = self.submit(self.body)
        self.assertEqual(self.submit(self.body), pending)
        self.assertEqual(self.db.status("studio", "initial"), pending)
        self.assertFalse(self.db.public_index())
        self.assertIsNone(self.db.status("browser","initial"))
        with self.assertRaises(Refused):
            self.db.decide("studio", "studio", "initial", pending["review"], accept=True)
        receipt = self.db.decide("curator", "studio", "initial", pending["review"], accept=True)
        self.assertEqual(self.db.status("studio","initial"), receipt)
        self.assertEqual(self.db.submit("studio", "initial", self.body, "public",
                                        pending["review"], rights=True), receipt)
        with self.assertRaises(Refused):
            self.db.submit("studio", "initial", self.cycle, "public", pending["review"], rights=True)
        self.assertEqual(len(self.db.public_index()), 1)

    def test_first_claim_conflict_and_immutable_history(self):
        alt = fx.cog(True)
        alt["graph"]["name"] = "Alternative"
        first = self.submit(self.body)
        second = self.submit(fx.encode(fx.bundle(alt)), "browser")
        def accept(data):
            actor, row = data
            try:
                return self.db.decide("curator", actor, "initial", row["review"], accept=True)["state"]
            except Refused:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            states = list(pool.map(accept, [("studio",first), ("browser",second)]))
        self.assertCountEqual(states, ["accepted","conflict"])
        self.assertEqual(len(self.db.public_index()), 1)
        with self.assertRaises(Refused):
            self.submit(self.body, op="new")
        update = fx.encode(fx.bundle(fx.cog(True, "1.1.0")))
        received = self.publish(update, op="upgrade")
        self.assertEqual(self.db.retrieve(received["digest"]), update)
        self.assertEqual(len(self.db.public_index()), 2)


if __name__ == "__main__":
    unittest.main()
