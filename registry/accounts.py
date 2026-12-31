"""Synthetic publisher sessions for the local registry rehearsal.

No passwords, tokens or network. The fixture host supplies single-use, verified
sign-in events for exact actions. This is not a sign-in endpoint.
"""
from dataclasses import dataclass
from math import isfinite
from uuid import uuid4

from preview import check, packages


@dataclass(frozen=True)
class Verified:
    issuer: str
    subject: str
    method: str
    checked_at: float
    factor: str = ""
    recovered: bool = False


@dataclass(frozen=True)
class Session:
    actor: str
    device: str
    namespace: str
    expires: float


class PublisherPreview:
    """One synthetic organization owns each test namespace. No credential leaves the host."""

    def __init__(self, registry, consume, *, clock, issuers, lifetime, freshness):
        check(0 < freshness <= lifetime and isfinite(lifetime), "Choose a test session policy.")
        self.registry = registry
        self.consume, self.now = consume, clock
        self.lifetime, self.freshness = lifetime, freshness
        self.issuers = frozenset(issuers)
        check(self.issuers and all(issuer and method in ("social", "passkey") for issuer, method in self.issuers),
              "Choose simulated sign-in methods.")
        self._accounts = {}
        self._owners = {}
        self._factors = {}
        self._reset = {}
        self._sessions = {}

    def seed(self, actor, issuer, subject, *, owns=()):
        """Setup only. Display names and email addresses are not identity keys."""
        with self.registry.lock:
            packages.match(actor)
            check(any(key == issuer for key, _ in self.issuers) and type(subject) is str and subject.strip(), "Unknown identity.")
            check((issuer, subject) not in self._accounts and actor not in self._accounts.values(),
                  "Account already exists.")
            owns = tuple(owns)
            for name in owns:
                packages.match(name)
                check(name not in self._owners, "Namespace already belongs to an organization.")
            self._accounts[issuer, subject] = actor
            self._owners.update({name: actor for name in owns})

    def _proof(self, receipt, purpose):
        event = self.consume(receipt, (self.registry.origin, *purpose))
        check(type(event) is Verified and type(event.issuer) is str and type(event.method) is str
              and (event.issuer, event.method) in self.issuers
              and type(event.checked_at) in (int, float) and type(event.recovered) is bool
              and type(event.subject) is str and event.subject.strip()
              and 0 <= self.now() - event.checked_at < self.freshness,
              "Obtain a fresh verification for this action.")
        return event

    def _check(self, receipt, purpose, expected=None):
        event = self._proof(receipt, purpose)
        actor = self._accounts.get((event.issuer, event.subject))
        check(actor and (expected is None or actor == expected) and event.recovered is False,
              "Verify the linked publisher identity.")
        check(event.checked_at > self._reset.get(actor, float("-inf")), "Sign in again after recovery.")
        if actor in self._factors:
            check(event.factor == self._factors[actor], "Confirm the enrolled factor.")
        return actor

    def _session(self, key, *, web=False):
        session = self._sessions.get(key)
        check(session and session.expires > self.now(), "Sign in again.")
        check(not web or not session.namespace, "Use the account dashboard for this change.")
        return session

    def sign_in(self, receipt, *, namespace=""):
        """An empty namespace selects the dashboard. Studio names one workspace."""
        with self.registry.lock:
            check(type(namespace) is str, "Select a sign-in destination.")
            actor = self._check(receipt, ("sign-in", namespace))
            if namespace:
                packages.match(namespace)
                check(self.registry._role(namespace, actor) in ("maintainer", "contributor"),
                      "Check publishing access for this namespace.")
            key = object()
            self._sessions[key] = Session(actor, uuid4().hex, namespace, self.now() + self.lifetime)
            return key

    def devices(self, key):
        with self.registry.lock:
            owner = self._session(key, web=True).actor
            return [dict(device=s.device, namespace=s.namespace, current=k is key, expires=s.expires)
                    for k, s in self._sessions.items() if s.actor == owner and self.now() < s.expires]

    def sign_out(self, key):
        with self.registry.lock:
            self._sessions.pop(key, None)

    def _confirm(self, key, receipt, *purpose):
        s = self._session(key)
        self._check(receipt, (s.device, *purpose), s.actor)
        return self._session(key)

    def revoke(self, key, device, receipt):
        with self.registry.lock:
            s = self._session(key, web=True)
            target = next((k for k, d in self._sessions.items()
                           if d.actor == s.actor and d.device == device), None)
            check(target is not None, "Select one of your devices.")
            self._confirm(key, receipt, "revoke", device)
            self.sign_out(target)

    def link(self, key, receipt, new_login):
        with self.registry.lock:
            s = self._session(key, web=True)
            new = self._proof(new_login, (s.device, "add-method"))
            check(new.checked_at > self._reset.get(s.actor, float("-inf")), "Check the new sign-in again.")
            subject = (new.issuer, new.subject)
            check(not new.recovered and subject not in self._accounts, "Cannot link this sign-in.")
            self._confirm(key, receipt, "link", *subject)
            self._accounts[subject] = s.actor

    def _reset_sessions(self, actor, factor):
        self._reset[actor] = self.now()
        self._factors[actor] = factor
        self._sessions = {k: s for k, s in self._sessions.items() if s.actor != actor}

    def enroll(self, key, factor, receipt):
        """Factor is the fixture issuer's verified enrollment reference, never a secret."""
        with self.registry.lock:
            self._session(key, web=True)
            packages.match(factor)
            s = self._confirm(key, receipt, "enroll", factor)
            self._reset_sessions(s.actor, factor)

    def recover(self, receipt):
        with self.registry.lock:
            event = self._proof(receipt, ("recover",))
            actor = self._accounts.get((event.issuer, event.subject))
            check(actor in self._factors and event.recovered is True and event.factor
                  and event.factor != self._factors[actor] and event.checked_at > self._reset[actor],
                  "Verify recovery and a replacement factor independently.")
            packages.match(event.factor)
            self._reset_sessions(actor, event.factor)

    def change_member(self, key, namespace, member, role, receipt):
        with self.registry.lock:
            s = self._session(key, web=True)
            check(self._owners.get(namespace) == s.actor and member in self._accounts.values()
                  and s.actor != member and role in ("maintainer", "contributor", None),
                  "Check the organization and member.")
            previous = self.registry._role(namespace, member)
            check(previous != "reviewer", "Keep the review independent.")
            self._confirm(key, receipt, "member", namespace, member, role)
            if previous == role:
                return
            self.registry.set_fixture_role(namespace, member, role)
            self._sessions = {k: d for k, d in self._sessions.items()
                              if d.actor != member or d.namespace != namespace}

    def identity(self, key):
        with self.registry.lock:
            s = self._session(key)
            return dict(actor=s.actor, device=s.device, namespace=s.namespace,
                        origin=self.registry.origin, expires=s.expires)

    def _member(self, session, namespace, *, submit=False):
        check(not session.namespace or session.namespace == namespace, "Check Studio's selected namespace.")
        role = self.registry._role(namespace, session.actor)
        check(role == "maintainer" or (not submit and role == "contributor"),
              "Check the current membership.")

    def preview(self, key, raw, visibility):
        with self.registry.lock:
            s = self._session(key)
            proposal = self.registry.preview(s.actor, raw, visibility)
            self._member(s, proposal["release"]["identity"]["namespace"])
            return proposal

    def status(self, key, operation):
        with self.registry.lock:
            s = self._session(key)
            packages.match(operation)
            namespace = self.registry.submission_scope(s.actor, operation)
            if namespace is None:
                return None
            self._member(s, namespace)
            return self.registry.status(s.actor, operation)

    def my_packages(self, key):
        with self.registry.lock:
            s = self._session(key)
            return self.registry.submissions(s.actor, s.namespace)

    def submit(self, key, operation, raw, visibility, review, receipt, *, rights):
        with self.registry.lock:
            s = self._session(key)
            packages.match(operation)
            check(rights is True, "Confirm redistribution rights.")
            prior = self.status(key, operation)
            if prior is not None:
                # The existing registry checks the original bytes, visibility and review
                # before returning an existing result. It never repeats the submission.
                self._member(s, self.registry.submission_scope(s.actor, operation), submit=True)
            else:
                view = self.preview(key, raw, visibility)
                check(view["maySubmit"] and view["review"] == review, "Review the exact release again.")
            self._confirm(key, receipt, "submit", operation, review)
            return self.registry.submit(s.actor, operation, raw, visibility, review, rights=rights)

    def decide(self, key, actor, operation, review, receipt, *, accept):
        with self.registry.lock:
            self._session(key, web=True)
            check(type(accept) is bool, "Choose accept or reject.")
            s = self._confirm(key, receipt, "decide", actor, operation, review, accept)
            return self.registry.decide(s.actor, actor, operation, review, accept=accept)

    def retire(self, key, digest, action, receipt):
        with self.registry.lock:
            self._session(key, web=True)
            s = self._confirm(key, receipt, "retire", digest, action)
            return self.registry.retire(s.actor, digest, action)
