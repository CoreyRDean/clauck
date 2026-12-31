"""Local, synthetic profile decisions. No token storage, model or network."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clauck_setup as setup
import clauck_release as release
import fixtures as fx


class Connections(unittest.TestCase):
    def setUp(self):
        self.cog = fx.cog(True, connected=True)
        self.doc, _ = release.read(fx.encode(fx.pair(self.cog)))
        uses = {p: setup.Use("user", "copy", self.doc["root"], p, ref)
                for p, ref, _ in release.uses(self.doc)}
        self.use, self.other = uses["seed"], uses["harvest"]
        needs = self.cog["needs"]
        self.req = needs["connections"][0]
        item = self.req["tools"][0]
        self.read = item["name"], item["digest"], item["effect"]
        self.tools = frozenset({self.read})
        self.server = setup.Server("feed-reader", "https://feeds.example.invalid", "server-v1",
                                   "garden", self.tools)
        self.first = setup.Profile("a", "personal", "garden", self.server.origin, "server-v1",
                                   1, 500, self.tools)
        self.second = replace(self.first, key="b", principal="team")
        self.both = [self.first, self.second]

    def choose(self, profiles, **opts):
        return setup.choose(self.use, self.req, self.server, profiles, 400, **opts)

    def test_zero_one_two_revoked(self):
        with self.assertRaisesRegex(setup.NeedsSetup, "Connect"):
            self.choose([])
        with self.assertRaisesRegex(setup.NeedsSetup, "Choose"):
            self.choose([self.first])
        a = self.choose([self.first], reuse=True)
        self.assertEqual(a.principal, "personal")
        with self.assertRaisesRegex(setup.NeedsSetup, "Choose"):
            self.choose(self.both, reuse=True)
        self.assertEqual(self.choose(self.both, selected="a"), a)
        b = setup.choose(self.other, self.req, self.server, self.both, 400, selected="b")
        revoked = [replace(self.first, active=False), self.second]
        with self.assertRaisesRegex(setup.NeedsSetup, "Connect"):
            self.choose(revoked, selected="a", reuse=True)
        self.assertEqual(setup.choose(self.other, self.req, self.server, revoked, 400, selected="b"), b)
        self.assertNotEqual(a.use, b.use)
        fresh = replace(self.use, workspace="other")
        self.assertEqual(setup.choose(fresh, self.req, self.server, [self.first], 400,
                                      reuse=True).profile, "a")

    def test_exact_destination_tenant_and_tool(self):
        for change in [dict(origin=self.server.origin + ".example.invalid"), dict(tenant="alternate"),
                       dict(registration="new"), dict(expiry=400), dict(tools=frozenset()),
                       dict(tools=frozenset({("list_items", "different", "read")})),
                       dict(tools=frozenset({("list_items", self.read[1], "write")}))]:
            with self.subTest(change=change), self.assertRaises(setup.NeedsSetup):
                self.choose([replace(self.first, **change)], reuse=True)
        with self.assertRaises(setup.NeedsSetup):
            self.choose([self.first, replace(self.first, principal="changed")], selected="a")
        custom = replace(self.server, origin="https://custom.example.invalid", registration="server-v2")
        custom_profile = replace(self.first, origin=custom.origin, registration=custom.registration)
        result = setup.choose(self.use, self.req, custom, [custom_profile], 400, reuse=True)
        self.assertEqual(result.server.origin, custom.origin)

    def test_independent_operation_approval(self):
        binding = self.choose(self.both, selected="a")
        approved = setup.Approval(binding, "run-a", "read-2", self.read, "body-v1", 480)
        data = dict(use=self.use, run="run-a", operation="read-2", request_digest="body-v1",
                    tool=self.read, requirement=self.req, server=self.server, profiles=self.both,
                    now=400, budget_available=True, outstanding=False)
        self.assertEqual(setup.recheck(approved, **data), binding)
        with self.assertRaises(setup.NeedsSetup):
            setup.recheck(None, **data)
        for change in [dict(run="x"), dict(use=self.other), dict(operation="another"), dict(now=480),
                       dict(request_digest="other"), dict(tool=("delete", "x", "write")),
                       dict(use=replace(self.use, installation="fork")), dict(outstanding=True),
                       dict(use=replace(self.use, package="next")), dict(budget_available=False),
                       dict(profiles=[replace(self.first, revision=2)]),
                       dict(profiles=[replace(self.first, principal="other")])]:
            with self.subTest(change=change), self.assertRaises(setup.NeedsSetup):
                setup.recheck(approved, **dict(data, **change))

    def test_secret_status_stays_local_and_per_use(self):
        binding = self.choose(self.both, selected="a")
        decl = dict(name="FEED_KEY", purpose="Read the chosen feed", use="when-used", consumer="feed")
        cog = self.cog
        cog["needs"]["secrets"] = [decl]
        cog["needs"]["effects"].append("secret")
        release.read(fx.encode(fx.pair(cog)))
        item = setup.SecretStatus(binding, decl["name"], "available", 4)
        self.assertEqual(setup.secret_state(decl, binding, None, used=False), "unused")
        self.assertEqual(setup.secret_state(dict(decl, use="required"), binding, None, used=False), "missing")
        for ref, status in [(item, "available"), (replace(item, revision=5), "stale"),
                            (replace(item, status="revoked"), "revoked"), (None, "missing")]:
            self.assertEqual(setup.secret_state(decl, binding, ref, used=True, expected_revision=4), status)
        for other in [replace(binding, use=self.other), replace(binding, profile="b"),
                      replace(binding, use=replace(self.use, member="revised"))]:
            self.assertEqual(setup.secret_state(decl, other, item, used=True), "missing")
        for field in ("secret", "file", "value", "token", "credential", "env"):
            cog["needs"]["secrets"] = [dict(decl, **{field: "private"})]
            with self.assertRaises(release.InvalidPackage):
                release.read(fx.encode(fx.pair(cog)))


class Pins(unittest.TestCase):
    def test_separate_skill_revisions_and_offline_retention(self):
        old = fx.cog(True)["needs"]["skills"][0]
        new = fx.cog(True, "1.1.0")["needs"]["skills"][0]
        one, two = setup.skill_key(old), setup.skill_key(new)
        trusted = {one, two}
        saved = setup.retain_skill(old, fx.SKILL.encode(), trusted=trusted, permitted=True, revoked=set())
        local = dict(trusted=trusted, snapshots=dict([saved]), sources={}, revoked=set())
        for contents in [None, fx.UPDATE.encode()]:
            if contents:
                local["sources"][one[:3]] = contents
            self.assertEqual(setup.skill_plan([old], **local), (one,))
            with self.assertRaises(setup.NeedsSetup):
                setup.skill_plan([old], **dict(local, snapshots={}))
        local["sources"][two[:3]] = fx.UPDATE.encode()
        self.assertEqual(setup.skill_plan([new], **local), (two,))
        self.assertEqual(setup.skill_plan([old], **local), (one,))
        for update in [dict(revoked={one}), dict(trusted={two}), dict(snapshots={one:b"changed"})]:
            with self.assertRaises(setup.NeedsSetup):
                setup.skill_plan([old], **dict(local, **update))
        with self.assertRaises(setup.NeedsSetup):
            setup.retain_skill(old, fx.SKILL.encode(), trusted=trusted, permitted=False, revoked=set())
        with self.assertRaises(setup.NeedsSetup):
            setup.skill_plan([dict(old, dependencies=["studio/private"])], **local)

    def test_model_capabilities_and_billing_are_not_inferred(self):
        base = setup.Model("codex", "a", "demo", "direct", "self", frozenset({"structured", "text"}),
                           4096, True, False, True)
        alternate = replace(base, provider="claude", model="b")
        local = replace(base, provider="local", destination="device", local=True)
        route = replace(base, provider="router", destination="third-party", included=False)
        inventory = [base, alternate, local, route]
        def plan(override=None, *, needs=None, local_only=False, budget=True):
            return setup.model_plan(needs or fx.cog(True)["needs"]["model"], base, override, inventory,
                                    local_only=local_only, budget_available=budget)
        self.assertEqual(plan(), base)
        self.assertEqual(plan(alternate), alternate)
        self.assertEqual(plan(local, local_only=True), local)
        for item in [dict(override=route), dict(local_only=True), dict(override=replace(base, model="x")),
                     dict(needs=fx.cog(True, connected=True)["needs"]["model"]),
                     dict(needs=dict(context=8192, features=["text"])),
                     dict(needs=dict(context=128, features=["image"])), dict(budget=False)]:
            with self.assertRaises(setup.NeedsSetup):
                plan(**item)
        inventory[1] = replace(alternate, entitled=False)
        with self.assertRaises(setup.NeedsSetup):
            plan(inventory[1])
        self.assertEqual(plan(), base)


if __name__ == "__main__":
    unittest.main()
