"""In-memory registry rehearsal. No network listener, credentials or provider integration.

The host supplies a synthetic principal and verified roles on each call. A database
per origin prevents selection of an alternative destination during submission.
"""
from pathlib import Path
import sqlite3
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "contracts" / "packages"))
import clauck_release as packages


class Refused(ValueError):
    pass


def check(test, why):
    if not test:
        raise Refused(why)


class Registry:
    def __init__(self, origin, *, screen, validate):
        packages.origin(origin)
        self.origin, self.screen, self.validate = origin, screen, validate
        self.lock = threading.RLock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.executescript("""
          CREATE TABLE authority (
            namespace TEXT, actor TEXT, role TEXT,
            PRIMARY KEY(namespace, actor)
          );
          CREATE TABLE submissions (
            actor TEXT, operation TEXT, digest TEXT, scope TEXT, name TEXT,
            visibility TEXT, body BLOB, state TEXT, review TEXT,
            PRIMARY KEY(actor, operation)
          );
          CREATE TABLE releases (
            scope TEXT, name TEXT, kind TEXT, version TEXT, digest TEXT UNIQUE,
            visibility TEXT, state TEXT, body BLOB, reviewer TEXT,
            PRIMARY KEY(scope, name, version)
          );
          CREATE TABLE reports (
            actor TEXT, digest TEXT, reason TEXT, PRIMARY KEY(actor, digest)
          );
        """)

    def close(self):
        self.db.close()

    def set_fixture_role(self, scope, actor, role):
        """Only the isolated test host can seed or revoke an identity."""
        packages.match(scope)
        packages.match(actor)
        check(role in ("contributor", "maintainer", "reviewer", None), "Invalid role.")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO authority VALUES(?,?,?)", (scope, actor, role))

    def _role(self, scope, actor):
        row = self.db.execute("SELECT role FROM authority WHERE namespace=? AND actor=?", (scope, actor)).fetchone()
        return row[0] if row else None

    def _record(self, digest):
        return self.db.execute("SELECT visibility,state,body FROM releases WHERE digest=?", (digest,)).fetchone()

    def _inspect(self, actor, raw, visibility, *, review_only=False):
        check(visibility in ("public", "private"), "Specify one destination.")
        doc, _ = packages.read(raw, validate=self.validate)
        self.screen(doc)
        root = doc["root"]
        current = doc["members"][root]
        source, scope, name, kind, version = packages.key(current["identity"])
        check(source == self.origin, "Review the selected registry.")
        role = self._role(scope, actor)
        check(role == "maintainer" or (review_only and role == "contributor"), "Verify the publisher again.")
        prior = self.db.execute(
            "SELECT kind,version,digest,visibility FROM releases WHERE scope=? AND name=? ORDER BY rowid DESC",
            (scope, name)).fetchall()
        for old_kind, old_version, _, old_visibility in prior:
            check(old_kind == kind, "The name already belongs to another package.")
            check(old_version != version, "An accepted version is immutable.")
            check(old_visibility == visibility, "Use an explicitly reviewed fork to change visibility.")
        for ref, child in doc["members"].items():
            if ref == root:
                continue
            dep = self._record(ref)
            check(dep and dep[1] == "available" and dep[2] == packages.subset(doc, ref),
                  "A dependency is missing, different or withdrawn.")
            check(dep[0] == "public" or (visibility == "private" and child["identity"]["namespace"] == scope),
                  "The dependency cannot be distributed here.")
        # No private values, credentials, grants, skill text or inferred rights are inputs to the reader.
        display = dict(release=packages.report(doc), sha256=packages.sha(raw), bytes=len(raw),
                       target=visibility, actor=actor, source=source, maySubmit=role == "maintainer",
                       previous=prior[0][2] if prior else None,
                       contents=[dict(digest=k, identity=m["identity"], license=m["license"],
                                      graph=m["graph"], locks=m["locks"], needs=m["needs"],
                                      ports=m["ports"], runtime=m["runtime"])
                                 for k, m in sorted(doc["members"].items())])
        return dict(display, review=packages.pin(display))

    def preview(self, actor, raw, visibility):
        with self.lock:
            return self._inspect(actor, raw, visibility, review_only=True)

    def submission_scope(self, actor, operation):
        """Check a device's current access before showing the submission."""
        with self.lock:
            row = self.db.execute("SELECT scope FROM submissions WHERE actor=? AND operation=?",
                                  (actor, operation)).fetchone()
            return row[0] if row else None

    def submissions(self, actor, namespace):
        """Read only the publisher's own receipts in current memberships."""
        with self.lock:
            rows = self.db.execute("""
                SELECT s.operation, s.body, a.role
                FROM submissions s JOIN authority a ON s.scope=a.namespace AND s.actor=a.actor
                WHERE s.actor=? AND (?='' OR s.scope=?) AND a.role IN ('maintainer','contributor')
                ORDER BY s.rowid DESC
            """, (actor, namespace, namespace)).fetchall()
            items = []
            for operation, raw, role in rows:
                receipt = self.status(actor, operation)
                doc, _ = packages.read(raw, expected=receipt["digest"])
                identity = doc["members"][receipt["digest"]]["identity"]
                readable = (receipt["state"] == "accepted"
                            and self._retrievable(receipt["digest"], actor) is not None)
                items.append(dict(receipt, identity=identity, role=role, canDownload=readable))
            return items

    def status(self, actor, operation):
        with self.lock:
            row = self.db.execute("SELECT digest,state,visibility,review FROM submissions WHERE actor=? AND operation=?",
                                  (actor, operation)).fetchone()
            if row is None:
                return None
            digest, state, visibility, review = row
            release = self._record(digest) if state == "accepted" else None
            return dict(operation=operation, state=state, source=self.origin, digest=digest,
                        visibility=visibility, review=review, availability=release[1] if release else None)

    def submit(self, actor, operation, raw, visibility, review, *, rights):
        packages.match(operation)
        check(rights is True, "Review the exact material and redistribution rights.")
        with self.lock, self.db:
            previous = self.status(actor, operation)
            if previous:
                row = self.db.execute("SELECT body FROM submissions WHERE actor=? AND operation=?",
                                      (actor, operation)).fetchone()
                check(previous["visibility"] == visibility and previous["review"] == review
                      and row[0] == raw, "Operation already used. Reconcile the original submission.")
                return previous
            proposal = self._inspect(actor, raw, visibility)
            check(proposal["review"] == review, "The submission changed. Review again.")
            item = proposal["release"]
            scope, name = item["identity"]["namespace"], item["identity"]["name"]
            self.db.execute("INSERT INTO submissions VALUES(?,?,?,?,?,?,?,?,?)",
                            (actor, operation, item["digest"], scope, name, visibility, raw, "pending", review))
            return self.status(actor, operation)

    def decide(self, reviewer, actor, operation, review, *, accept):
        with self.lock, self.db:
            row = self.db.execute("SELECT scope,body,state,review,visibility FROM submissions "
                                  "WHERE actor=? AND operation=?", (actor, operation)).fetchone()
            check(row is not None and row[3] == review, "Check the exact pending submission.")
            scope, body, state, _, visibility = row
            check(self._role(scope, reviewer) == "reviewer" and actor != reviewer, "Independent review required.")
            check(type(accept) is bool, "A decision is required.")
            expected = "accepted" if accept else "rejected"
            if state != "pending":
                check(state == expected, "The decision is already recorded.")
                return self.status(actor, operation)
            if accept:
                proposal = self._inspect(actor, body, visibility)
                check(proposal["review"] == review, "Recheck ownership, versions and permissions.")
                item = proposal["release"]
                _, scope, name, kind, version = packages.key(item["identity"])
                self.db.execute("INSERT INTO releases VALUES(?,?,?,?,?,?,?,?,?)",
                                (scope, name, kind, version, item["digest"], visibility, "available", body, reviewer))
                check(self._record(item["digest"]) == (visibility, "available", body), "Storage did not match.")
            self.db.execute("UPDATE submissions SET state=? WHERE actor=? AND operation=?",
                            (expected, actor, operation))
            return self.status(actor, operation)

    def _retrievable(self, digest, actor):
        record = self._record(digest)
        if not record or record[1] in ("withdrawn", "revoked"):
            return None
        doc, _ = packages.read(record[2], expected=digest)
        for pin, item in doc["members"].items():
            state = self._record(pin)
            if not state or state[1] in ("withdrawn", "revoked") or state[2] != packages.subset(doc, pin):
                return None
            if state[0] != "public" and not self._role(item["identity"]["namespace"], actor):
                return None
        return record

    def retrieve(self, digest, *, actor=None):
        with self.lock:
            row = self._retrievable(digest, actor)
            check(row, "No accessible package at this pin.")
            return row[2]

    def public_index(self):
        with self.lock:
            items = []
            for ref, state in self.db.execute("SELECT digest,state FROM releases WHERE visibility='public' "
                                              "ORDER BY scope,name,version"):
                record = self._retrievable(ref, None)
                if record:
                    doc, _ = packages.read(record[2], expected=ref)
                    items.append(dict(packages.report(doc), state=state, sha256=packages.sha(record[2])))
            return items

    def retire(self, reviewer, digest, action):
        transitions = {"available": {"deprecated", "withdrawn", "revoked"},
                       "deprecated": {"withdrawn", "revoked"}, "withdrawn": {"revoked"}}
        with self.lock, self.db:
            row = self.db.execute("SELECT scope,state FROM releases WHERE digest=?", (digest,)).fetchone()
            check(row and self._role(row[0], reviewer) == "reviewer", "Review permission required.")
            check(action in transitions.get(row[1], set()), "A retired version cannot be replaced or restored.")
            self.db.execute("UPDATE releases SET state=? WHERE digest=?", (action, digest))

    def report(self, actor, digest, reason):
        packages.match(actor)
        check(reason in ("license", "harmful", "misleading"), "Choose a supported reason.")
        with self.lock, self.db:
            check(self._retrievable(digest, actor), "No accessible package at this pin.")
            self.db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)", (actor, digest, reason))
