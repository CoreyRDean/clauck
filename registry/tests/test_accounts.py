"""Exercise the verified-identity seam with synthetic people and opaque, one-use events."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import PublisherPreview, Verified
from preview import Registry, Refused, check
import fixtures as fx


ORG = "seed-library"
SOCIAL = "social.example.invalid"
KEYS = "keys.example.invalid"


class Provider:
    """Fixture outcomes only. No browser, key, token, password or address input."""
    def __init__(self):
        self.now = 1
        self.pending = {}
        self.blocked = False

    def event(self, issuer, sub, purpose, *, method="social", **extra):
        reference = object()
        self.pending[reference] = (purpose, Verified(issuer, sub, method, self.now, **extra))
        return reference

    def consume(self, reference, purpose):
        row = self.pending.pop(reference, None)
        check(not self.blocked and row is not None and row[0] == purpose, "Obtain another check.")
        return row[1]


class Publishers(unittest.TestCase):
    def setUp(self):
        self.db = Registry(fx.SOURCE, screen=lambda doc: None, validate=lambda g: None)
        self.addCleanup(self.db.close)
        self.host = Provider()
        self.a = PublisherPreview(self.db, self.host.consume, clock=lambda: self.host.now,
                                  issuers=[(SOCIAL, "social"), (KEYS, "passkey")],
                                  lifetime=20, freshness=4)
        self.a.seed("owner", SOCIAL, "subject-o", owns=(ORG,))
        self.a.seed("author", SOCIAL, "subject-a")
        self.a.seed("curator", SOCIAL, "subject-r")
        self.a.seed("different", KEYS, "subject-a")
        self.db.set_fixture_role(ORG, "author", "maintainer")
        self.db.set_fixture_role(ORG, "curator", "reviewer")
        self.owner = self.login("o")
        self.web = self.login("a")
        self.studio = self.login("a", ORG)
        self.review = self.login("r")
        self.body = fx.encode(fx.bundle(fx.cog(True)))

    def proof(self, name, *purpose, **kwargs):
        return self.host.event(SOCIAL, "subject-" + name, (fx.SOURCE, *purpose), **kwargs)

    def login(self, person, namespace="", **kw):
        return self.a.sign_in(self.proof(person, "sign-in", namespace, **kw), namespace=namespace)

    def authorize(self, session, person, *purpose, **kw):
        return self.proof(person, self.a.identity(session)["device"], *purpose, **kw)

    def member(self, role):
        proof = self.authorize(self.owner, "o", "member", ORG, "author", role)
        self.a.change_member(self.owner, ORG, "author", role, proof)

    def post(self, key, op="one", raw=None):
        raw = raw or self.body
        view = self.a.preview(key, raw, "public")
        receipt = self.authorize(key, "a", "submit", op, view["review"])
        return self.a.submit(key, op, raw, "public", view["review"], receipt, rights=True)

    def accept(self, current):
        op, pin = current["operation"], current["review"]
        proof = self.authorize(self.review, "r", "decide", "author", op, pin, True)
        return self.a.decide(self.review, "author", op, pin, proof, accept=True)

    def test_same_subject_another_issuer_or_source_account_never_claims_the_namespace(self):
        scope = (fx.SOURCE, "sign-in", "")
        other = self.a.sign_in(self.host.event(KEYS, "subject-a", scope, method="passkey"))
        self.assertEqual(self.a.identity(other)["actor"], "different")
        with self.assertRaises(Refused):
            self.a.preview(other, self.body, "public")
        for issuer, method in [("source.example.invalid", "social"), (KEYS, "social")]:
            with self.assertRaises(Refused):
                self.a.sign_in(self.host.event(issuer, "subject-a", scope, method=method))
        with self.assertRaises(Refused):
            self.a.seed("other-owner", SOCIAL, "another", owns=(ORG,))
        self.assertIsNone(self.a.status(other, "one"))

    def test_add_method_needs_both_checks_and_cannot_steal_a_link(self):
        def link(sub, who):
            new = self.host.event(KEYS, sub, (fx.SOURCE, self.a.identity(self.web)["device"], "add-method"),
                                  method="passkey")
            self.a.link(self.web, self.authorize(self.web, who, "link", KEYS, sub), new)
        with self.assertRaises(Refused):
            link("subject-a", "a")
        with self.assertRaises(Refused):
            link("new-key", "o")
        link("new-key", "a")
        device = self.a.sign_in(self.host.event(KEYS, "new-key", (fx.SOURCE, "sign-in", ORG),
                                                 method="passkey"), namespace=ORG)
        self.assertEqual(self.a.preview(device, self.body, "public"), self.a.preview(self.web, self.body, "public"))

    def test_limit_stale_replay_cross_session_and_wrong_purpose(self):
        proof = self.proof("a", "sign-in", "")
        self.host.blocked = True
        with self.assertRaises(Refused):
            self.a.sign_in(proof)
        self.host.blocked = False
        with self.assertRaises(Refused):
            self.a.sign_in(proof)
        with self.assertRaises(Refused):
            self.a.sign_in(self.proof("a", "sign-in", ORG))
        view = self.a.preview(self.web, self.body, "public")
        pin = view["review"]
        def confirm():
            return self.authorize(self.web, "a", "submit", "one", pin)
        stale = confirm()
        self.host.now += 4
        for key, op, receipt in [(self.web, "one", stale), (self.studio, "one", confirm()),
                                 (self.web, "other", confirm()), (self.web, "one", None)]:
            with self.assertRaises(Refused):
                self.a.submit(key, op, self.body, "public", pin, receipt, rights=True)
        self.assertIsNone(self.a.status(self.web, "one"))
        self.host.now += 16
        with self.assertRaises(Refused):
            self.a.preview(self.web, self.body, "public")

    def test_recovery_rotates_factor_and_ends_existing_sessions(self):
        self.a.enroll(self.web, "first", self.authorize(self.web, "a", "enroll", "first"))
        self.host.now += 1
        for old in (self.studio, self.web):
            with self.assertRaises(Refused):
                self.a.identity(old)
        with self.assertRaises(Refused):
            self.login("a")
        new = self.login("a", factor="first")
        studio = self.login("a", ORG, factor="first")
        pending = self.proof("a", "sign-in", "", factor="second")
        for factor, verified in (("second", False), ("first", True)):
            with self.assertRaises(Refused):
                self.a.recover(self.proof("a", "recover", factor=factor, recovered=verified))
        self.assertEqual(len(self.a.devices(new)), 2)
        self.a.recover(self.proof("a", "recover", factor="second", recovered=True))
        self.host.now += 1
        for key in (new, studio):
            with self.assertRaises(Refused):
                self.a.identity(key)
        with self.assertRaises(Refused):
            self.a.sign_in(pending)
        with self.assertRaises(Refused):
            self.login("a", factor="first")
        restored = self.login("a", factor="second")
        self.assertEqual(self.a.identity(restored)["actor"], "author")
        self.assertEqual(len(self.a.devices(self.owner)), 1)

    def test_studio_to_web_receipt_lost_reply_and_anonymous_read(self):
        view = self.a.preview(self.studio, self.body, "public")
        self.assertEqual(view, self.a.preview(self.web, self.body, "public"))
        self.assertEqual(view["sha256"], fx.sha(self.body))
        self.assertIsNone(view["previous"])
        pending = self.post(self.studio)
        self.assertEqual(pending["state"], "pending")
        self.assertEqual(self.db.public_index(), [])
        self.assertEqual(pending, self.a.status(self.web, "one"))
        self.assertIsNone(self.a.status(self.review, "one"))
        self.assertEqual(pending, self.post(self.web))
        accepted = self.accept(pending)
        self.assertEqual(accepted["availability"], "available")
        self.assertEqual(accepted, self.a.status(self.studio, "one"))
        repeat = self.authorize(self.web, "a", "submit", "one", view["review"])
        self.assertEqual(accepted, self.a.submit(self.web, "one", self.body, "public",
                                                view["review"], repeat, rights=True))
        another = fx.encode(fx.bundle(fx.cog(True, version="1.1.0")))
        update = self.a.preview(self.web, another, "public")
        self.assertEqual(update["previous"], pending["digest"])
        with self.assertRaises(Refused):
            self.post(self.studio, raw=another)
        self.assertEqual(self.a.status(self.web, "one"), accepted)
        self.a.sign_out(self.web)
        self.a.sign_out(self.studio)
        self.assertEqual(self.db.retrieve(pending["digest"]), self.body)
        self.assertEqual(len(self.db.public_index()), 1)
        self.assertEqual(fx.sha(self.body), view["sha256"])

    def test_changed_review_requires_fresh_authority_and_redistribution_consent(self):
        view = self.a.preview(self.web, self.body, "public")
        alt = fx.encode(fx.bundle(fx.cog(True, version="1.1.0")))
        for raw, target, rights in ((self.body, "public", False), (self.body, "public", 1),
                                    (self.body, "private", True), (alt, "public", True)):
            proof = self.authorize(self.web, "a", "submit", "two", view["review"])
            with self.assertRaises(Refused):
                self.a.submit(self.web, "two", raw, target, view["review"], proof, rights=rights)
        for other in (self.studio, self.review):
            proof = self.authorize(other, "a", "submit", "two", view["review"])
            with self.assertRaises(Refused):
                self.a.submit(self.web, "two", self.body, "public", view["review"], proof, rights=True)
        self.assertIsNone(self.a.status(self.web, "two"))
        self.assertEqual(self.db.public_index(), [])

    def test_role_changes_cancel_studio_and_prevent_approval_under_old_authority(self):
        prior = self.post(self.studio)
        self.member("contributor")
        with self.assertRaises(Refused):
            self.a.identity(self.studio)
        self.assertEqual(prior, self.a.status(self.web, "one"))
        view = self.a.preview(self.web, self.body, "public")
        self.assertFalse(view["maySubmit"])
        with self.assertRaises(Refused):
            self.post(self.web, "two")
        with self.assertRaises(Refused):
            self.accept(prior)
        self.member(None)
        with self.assertRaises(Refused):
            self.a.status(self.web, "one")
        with self.assertRaises(Refused):
            self.login("a", ORG)
        proof = self.authorize(self.review, "r", "decide", "author", "one", prior["review"], False)
        final = self.a.decide(self.review, "author", "one", prior["review"], proof, accept=False)
        self.assertEqual(final["state"], "rejected")
        self.member("maintainer")
        self.assertEqual(final, self.a.status(self.web, "one"))
        with self.assertRaises(Refused):
            self.accept(prior)
        self.assertEqual(self.db.public_index(), [])

    def test_separate_namespace_and_distinct_devices(self):
        other = "independent"
        self.db.set_fixture_role(other, "author", "maintainer")
        cog = fx.cog(True)
        cog["identity"]["namespace"] = other
        raw = fx.encode(fx.bundle(cog))
        with self.assertRaises(Refused):
            self.a.preview(self.studio, raw, "public")
        pending = self.post(self.web, raw=raw)
        with self.assertRaises(Refused):
            self.a.status(self.studio, "one")
        second = self.login("a", other)
        self.assertEqual(self.a.status(second, "one"), pending)
        self.assertEqual(self.a.my_packages(self.studio), [])
        self.assertEqual(len(self.a.my_packages(second)), 1)
        device = self.a.identity(second)["device"]
        wrong = self.authorize(self.owner, "o", "revoke", device)
        with self.assertRaises(Refused):
            self.a.revoke(self.owner, device, wrong)
        self.assertEqual(len(self.a.devices(self.web)), 3)
        proof = self.authorize(self.web, "a", "revoke", device)
        self.a.revoke(self.web, device, proof)
        self.assertEqual(len(self.a.devices(self.web)), 2)
        with self.assertRaises(Refused):
            self.a.identity(second)
        self.assertEqual(self.a.identity(self.studio)["namespace"], ORG)
        self.assertEqual(self.a.status(self.web, "one"), pending)

    def test_only_reviewer_can_decide_or_retire_exact_release(self):
        item = self.post(self.web)
        pin = item["review"]
        for key, sub in ((self.studio, "a"), (self.web, "a"), (self.owner, "o")):
            proof = self.authorize(key, sub, "decide", "author", "one", pin, True)
            with self.assertRaises(Refused):
                self.a.decide(key, "author", "one", pin, proof, accept=True)
        current = self.accept(item)
        ref = current["digest"]
        proof = self.authorize(self.review, "r", "retire", ref, "withdrawn")
        with self.assertRaises(Refused):
            self.a.retire(self.review, ref, "revoked", proof)
        self.assertEqual(self.a.status(self.web, "one")["availability"], "available")
        for who, key in (("a", self.web), ("o", self.owner)):
            proof = self.authorize(key, who, "retire", ref, "withdrawn")
            with self.assertRaises(Refused):
                self.a.retire(key, ref, "withdrawn", proof)
        for state in ("deprecated", "withdrawn", "revoked"):
            proof = self.authorize(self.review, "r", "retire", ref, state)
            self.a.retire(self.review, ref, state, proof)
            self.assertEqual(self.a.status(self.studio, "one")["availability"], state)
        self.assertEqual(self.db.public_index(), [])

    def test_namespace_owner_cannot_grant_review_or_take_over_another_organization(self):
        for key, sub, ns, member, role in ((self.web, "a", ORG, "different", "maintainer"),
                (self.studio, "a", ORG, "different", "contributor"),
                (self.owner, "o", ORG, "author", "reviewer"),
                (self.owner, "o", ORG, "curator", "maintainer"),
                (self.owner, "o", "another", "author", "maintainer"),
                (self.owner, "o", ORG, "owner", "maintainer")):
            proof = self.authorize(key, sub, "member", ns, member, role)
            with self.assertRaises(Refused):
                self.a.change_member(key, ns, member, role, proof)
        self.assertEqual(self.db._role(ORG, "curator"), "reviewer")
        self.assertIsNone(self.db._role(ORG, "different"))

    def test_my_packages_respects_private_dependencies_and_current_membership(self):
        child = fx.cog(True)
        pair = fx.encode(fx.pair(child))
        def private(op, raw, key):
            pin = self.a.preview(key, raw, "private")["review"]
            proof = self.authorize(key, "a", "submit", op, pin)
            return self.a.submit(key, op, raw, "private", pin, proof, rights=True)
        with self.assertRaises(Refused):
            private("pair", pair, self.web)
        prep = private("heading", self.body, self.studio)
        self.assertFalse(self.a.my_packages(self.web)[0]["canDownload"])
        current = self.accept(prep)
        cycle = self.accept(private("pair", pair, self.web))
        self.assertEqual(self.a.my_packages(self.review), [])
        self.assertEqual(self.a.my_packages(self.owner), [])
        self.assertEqual(self.db.public_index(), [])
        self.assertEqual(self.a.my_packages(self.web), self.a.my_packages(self.studio))
        with self.assertRaises(Refused):
            self.db.retrieve(cycle["digest"])
        self.assertEqual(self.db.retrieve(cycle["digest"], actor="author"), pair)
        items = self.a.my_packages(self.web)
        self.assertEqual([x["operation"] for x in items], ["pair", "heading"])
        self.assertEqual([x["identity"]["kind"] for x in items], ["cycle", "cog"])
        self.assertTrue(all(x["canDownload"] and x["visibility"] == "private" for x in items))
        self.assertNotIn("graph", repr(items))
        self.assertNotIn("skills", repr(items))
        ref = current["digest"]
        proof = self.authorize(self.review, "r", "retire", ref, "withdrawn")
        self.a.retire(self.review, ref, "withdrawn", proof)
        self.assertEqual(self.a.status(self.web, "pair")["state"], "accepted")
        self.assertFalse(any(x["canDownload"] for x in self.a.my_packages(self.web)))
        self.member("contributor")
        self.assertTrue(all(x["role"] == "contributor" for x in self.a.my_packages(self.web)))
        self.member(None)
        self.assertEqual(self.a.my_packages(self.web), [])
        with self.assertRaises(Refused):
            self.a.my_packages(self.studio)

    def test_two_clients_racing_one_operation_have_one_receipt(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.post, (self.studio, self.web)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(self.a.my_packages(self.web)), 1)
        self.assertEqual(self.db.public_index(), [])

    def test_no_change_keeps_studio_usable_and_a_denied_confirmation_changes_nothing(self):
        self.member("maintainer")
        self.host.blocked = True
        with self.assertRaises(Refused):
            self.member(None)
        self.assertEqual(self.db._role(ORG, "author"), "maintainer")
        self.host.blocked = False
        self.assertTrue(self.a.preview(self.studio, self.body, "private")["maySubmit"])

    def test_verification_cannot_cross_registry(self):
        outside = Registry("https://other.example.invalid", screen=lambda doc: None, validate=lambda g: None)
        self.addCleanup(outside.close)
        portal = PublisherPreview(outside, self.host.consume, clock=lambda: self.host.now,
                                  issuers=[(SOCIAL, "social")], lifetime=20, freshness=4)
        portal.seed("author", SOCIAL, "subject-a")
        outside.set_fixture_role(ORG, "author", "maintainer")
        with self.assertRaises(Refused):
            portal.sign_in(self.proof("a", "sign-in", ORG), namespace=ORG)
        with self.assertRaises(Refused):
            portal.identity(self.studio)
        login = self.host.event(SOCIAL, "subject-a", (outside.origin, "sign-in", ORG))
        session = portal.sign_in(login, namespace=ORG)
        with self.assertRaises(Refused):
            portal.preview(session, self.body, "private")
        release = fx.cog(True)
        release["identity"]["source"] = outside.origin
        raw = fx.encode(fx.bundle(release))
        view = portal.preview(session, raw, "private")
        shared = self.authorize(self.studio, "a", "submit", "one", view["review"])
        with self.assertRaises(Refused):
            portal.submit(session, "one", raw, "private", view["review"], shared, rights=True)
        self.assertEqual(portal.my_packages(session), [])
        self.assertEqual(outside.public_index(), [])
