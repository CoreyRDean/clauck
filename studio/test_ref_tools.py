"""Synthetic reference tool tests. No provider or filesystem access."""
import concurrent.futures
import hashlib
import io
import json
import unittest
import zipfile
from unittest.mock import patch

import privacy
from ref_archive import inspect_zip, read_zip
from ref_tools import Reader


ID = "S1/reports/Study.md"
DATA = "🌳\nOrchard survey\r\n海".encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Tools(unittest.TestCase):
    def test_last_decode_preserves_exact_source(self):
        # Four nested JSON encodings of a literal Unicode escape.
        text = r'Example: \u2603'
        for _ in range(4):
            text = json.dumps(text)
        data = text.encode()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as writer:
            writer.writestr('example.json', data)
        raw = archive.getvalue()
        self.assertEqual(inspect_zip(raw)[0]['reason'], '')
        source = read_zip(raw, 'example.json')
        reader = Reader({'S1/example.json': source})
        result = json.loads(reader.call('read_source', {'id': 'S1/example.json'}))
        self.assertEqual(result['text'].encode(), data)

    def test_limit_and_final_decoy(self):
        for count in (1, 2, 4, 8, 16, 32):
            with self.subTest(count=count):
                escape = '\\' * count
                with self.assertRaises(privacy.Sensitive):
                    Reader({'S1/example.md': (escape + 'u0070assword=synthetic').encode()})
                text = escape + 'u2603'
                if count <= 16:
                    privacy.screen(text)
                else:
                    with self.assertRaises(privacy.Sensitive):
                        privacy.screen(text)

    def test_retry_after_rejected_query(self):
        text = '\\' * 16 + 'u2603'
        reader = Reader({'S1/example.md': b'Example'})
        denied = reader.call('search_sources', {'query': '\\' * 32 + 'u2603'})
        self.assertIn('error', json.loads(denied))
        self.assertEqual(json.loads(reader.call('search_sources', {'query': text})), {'results': []})

    def test_scope_pagination_and_evidence(self):
        docs = {"S2/B.txt": b"Other", ID: DATA}
        reader = Reader(docs)
        docs[ID] = b"changed"
        docs["S3/X.txt"] = b"never selected"
        self.assertEqual({t["name"] for t in reader.tools},
                         {"list_sources", "search_sources", "read_source"})
        for spec in reader.tools:
            self.assertEqual(spec["type"], "function")
            self.assertFalse(spec["inputSchema"]["additionalProperties"])
        page = json.loads(reader.call("list_sources", dict(limit=1)))
        self.assertEqual(page, dict(total=2, next=1, sources=[dict(id=ID, bytes=len(DATA))]))
        last = json.loads(reader.call("list_sources", dict(offset=page["next"])))
        self.assertIsNone(last["next"])
        self.assertEqual(last["sources"], [dict(id="S2/B.txt", bytes=5)])
        self.assertEqual(reader.evidence[0]["results"], page["sources"])
        raw = reader.call("search_sources", dict(query="Orchard"))
        hit, = json.loads(raw)["results"]
        self.assertEqual(hit["id"], ID)
        self.assertEqual(hit["text"].encode(), DATA[hit["start"]:hit["end"]])
        self.assertIn("Orchard", hit["text"])
        self.assertEqual(reader.evidence[-1]["query_sha256"], sha(b"Orchard"))
        self.assertEqual(reader.evidence[-1]["sha256"], sha(raw.encode()))
        first = json.loads(reader.call("read_source", dict(id=ID, limit=5)))
        self.assertEqual(first, dict(id=ID, text="🌳\n", total=len(DATA), start=0, end=5))
        rest = json.loads(reader.call("read_source", dict(id=ID, start=first["end"])))
        self.assertEqual((first["text"] + rest["text"]).encode(), DATA)
        for record, row in zip(reader.evidence[2:], [hit, first, rest]):
            self.assertEqual(record["results"], [dict(id=ID, start=row["start"], end=row["end"],
                                                      sha256=sha(row["text"].encode()))])
        self.assertNotIn("Orchard", json.dumps(reader.evidence))
        reader.evidence.clear()
        self.assertEqual(len(reader.evidence), 5)

    def test_reject_invalid_bindings_before_search(self):
        for key in ("/tmp/a", "S0/a", "S1/..", "S1/a/../b", "S1//read", "S1/./b",
                    "S1/a\\b", "S1/a\nb", "S1/C:/a", "S1/file://local", "S1/"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Reader({key: DATA})
        for value in (bytearray(DATA), b"\xff", "text"):
            with self.assertRaises(ValueError):
                Reader({ID: value})
        for docs in ({ID: b"password=synthetic"}, {"S1/password=synthetic": DATA}):
            with self.assertRaises(privacy.Sensitive):
                Reader(docs)

    def test_no_rejected_payload(self):
        for name, cases in (
            ("read_source", [None, [], {}, dict(id=ID, path="/tmp/private"), dict(id=ID, start=2),
                             dict(id=ID, start=True), dict(id=ID, start=-1), dict(id=ID, limit=8193),
                             dict(id="/tmp/private"), dict(id="S2/private"), dict(id=ID, limit=0)]),
            ("list_sources", [dict(offset=-1), dict(offset=9), dict(limit=17), dict(limit=1.0)]),
            ("search_sources", [dict(query=q) for q in ("", " ", 7, "\ud800", "海"*86,
                                                       "password=synthetic", "x\0")]),
            ("private_shell", [{}]), ([], [{}]),
        ):
            reader = Reader({ID: DATA})
            for args in cases:
                with self.subTest(tool=name, args=args):
                    reply = reader.call(name, args)
                    self.assertEqual(json.loads(reply), dict(error="Source request rejected."))
                    self.assertNotIn("private", json.dumps(reader.evidence))
                    self.assertNotIn("synthetic", json.dumps(reader.evidence))
                    self.assertNotIn("results", reader.evidence[-1])

    def test_output_screen_and_failure_hide_data(self):
        reader = Reader({ID: DATA})
        with patch.object(privacy, "screen", side_effect=privacy.Sensitive()):
            reply = reader.call("read_source", dict(id=ID))
        with patch("ref_tools.Search.query", side_effect=RuntimeError("Orchard")):
            other = reader.call("search_sources", dict(query="Orchard"))
        self.assertEqual(json.loads(reply), dict(error="Source request rejected."))
        self.assertEqual(reply, other)
        self.assertNotIn("Orchard", json.dumps(reader.evidence))

    def test_byte_budget_counts_utf8_serialized_json_and_errors(self):
        reader = Reader({ID: ("海\n" * 2048).encode()})
        replies = [reader.call("read_source", dict(id=ID, limit=8192)) for _ in range(4)]
        for reply in replies[:3]:
            self.assertEqual(json.loads(reply)["end"], 8192)
        self.assertIn("error", json.loads(replies[-1]))
        self.assertNotIn("results", reader.evidence[-1])
        replies.append(reader.call("read_source", dict(id=ID, limit=64)))
        self.assertEqual(json.loads(replies[-1])["end"], 64)
        sizes = [len(reply.encode()) for reply in replies]
        self.assertEqual(sizes, [row["bytes"] for row in reader.evidence])
        self.assertLessEqual(sum(sizes), 32768)

    def test_no_room_for_an_error(self):
        reader = Reader({ID: b"a" * 8192})
        used = sum(len(reader.call("read_source", dict(id=ID, limit=8192))) for _ in range(3))
        # Four-digit limits keep the serialized metadata size constant.
        overhead = len(json.dumps(dict(id=ID, text="", total=8192, start=0, end=8000),
                                  separators=(",", ":")))
        reader.call("read_source", dict(id=ID, limit=32768 - used - overhead - 1))
        self.assertEqual(sum(r["bytes"] for r in reader.evidence), 32767)
        with self.assertRaisesRegex(ValueError, "budget exhausted"):
            reader.call("list_sources", {})
        self.assertEqual(reader.evidence[-1]["bytes"], 0)
        self.assertNotIn("results", reader.evidence[-1])

    def test_large_source_late_match(self):
        raw = b"orchard sample. " * 200000 + b"needle at end"
        reader = Reader({ID: raw})
        reply = reader.call("search_sources", {"query": "needle"})
        row, = json.loads(reply)["results"]
        self.assertEqual(row["end"], len(raw))
        self.assertEqual(row["text"].encode(), raw[row["start"]:])
        self.assertIn("needle", row["text"])
        self.assertLess(len(reply.encode()), 1024)

    def test_concurrent_calls_cannot_reset_attempt(self):
        reader = Reader({ID: DATA})

        def invoke(i):
            try:
                return reader.call("list_sources", {} if i % 2 else {"limit": False})
            except ValueError as exc:
                self.assertEqual(str(exc), "Reference tool budget exhausted.")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(invoke, range(25)))
        self.assertEqual(len(reader.evidence), 12)
        self.assertEqual(results.count(None), 13)
        self.assertTrue(any("error" in row for row in reader.evidence))
        self.assertEqual(len(Reader({ID: DATA}).evidence), 0)
