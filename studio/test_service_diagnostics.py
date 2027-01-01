"""Synthetic protocol errors only."""

import contextlib
import io
import unittest

from service_diagnostics import SERVICE_CODES, rpc_code, service_code, service_message


_PRIVATE = "private-marker /private-marker/folder private-marker@example.invalid"


def turn_error(info):
    return {"message": _PRIVATE, "additionalDetails": _PRIVATE,
            "misalignment": {"steer": {"message": _PRIVATE}}, "codexErrorInfo": info}


class DiagnosticsTest(unittest.TestCase):
    def test_turn_causes(self):
        cases = {
            "size": "contextWindowExceeded",
            "allowance": ("sessionBudgetExceeded usageLimitExceeded apiKeySpendLimitExceeded "
                          "projectSpendLimitExceeded organizationSpendLimitExceeded "
                          "gatewaySpendLimitExceeded rateLimitExceeded"),
            "account": "unauthorized",
            "service_busy": "flexUnavailable serverOverloaded policyCapacityUnavailable",
            "service_policy": "cyberPolicy bioPolicy misalignmentPolicyViolation",
            "service_hook": "inferenceHookDenied",
            "service_forbidden": "tooManyDenials",
            "service_internal": "internalServerError",
            "service_model": "modelNotFound",
            "service_request": "badRequest",
            "service_turn": "threadRollbackFailed",
            "service_sandbox": "sandboxError",
            "service_error": "other",
        }
        for code, variants in cases.items():
            for variant in variants.split():
                with self.subTest(variant=variant):
                    self.assertEqual(service_code(turn_error(variant)), code)
                    self.assertIn(code, SERVICE_CODES)
        for kind in ("review", "compact"):
            info = {"activeTurnNotSteerable": {"turnKind": kind}}
            self.assertEqual(service_code(turn_error(info)), "service_turn")

    def test_transport_and_typed_status_only(self):
        for variant, fallback in (
            ("httpConnectionFailed", "service_connection"),
            ("responseStreamConnectionFailed", "service_connection"),
            ("responseStreamDisconnected", "service_stream"),
            ("responseTooManyFailedAttempts", "service_retries"),
        ):
            for status, code in (
                (400, "service_request"), (401, "account"), (403, "service_forbidden"),
                (413, "size"), (422, "service_request"), (429, "allowance"),
                (500, "service_internal"), (502, "service_internal"),
                (503, "service_internal"), (504, "service_internal"),
                (404, fallback), (None, fallback), (True, fallback), (429.0, fallback),
                ("429", fallback), ([], fallback), ({}, fallback),
            ):
                with self.subTest(variant=variant, status=status):
                    info = {variant: {"httpStatusCode": status, "message": _PRIVATE}}
                    self.assertEqual(service_code(turn_error(info)), code)
                    self.assertIn(code, SERVICE_CODES)
            self.assertEqual(service_code(turn_error({variant: {}})), fallback)

    def test_unknown_or_ambiguous_never_infers_from_text(self):
        for info in (None, False, [], {}, 401, "unauthorized ", "BADREQUEST", "other",
                     {"future": {"httpStatusCode": 403}}, {"httpStatusCode": 401},
                     {"activeTurnNotSteerable": {}}, {"httpConnectionFailed": None},
                     {"httpConnectionFailed": {}, "responseStreamDisconnected": {}}):
            error = turn_error(info)
            error.update(message="unauthorized usageLimitExceeded", code=429, httpStatusCode=401)
            self.assertEqual(service_code(error), "service_error")
        for error in (None, [], {}, 403, "badRequest"):
            self.assertEqual(service_code(error), "service_error")
            self.assertEqual(rpc_code(error), "rpc")

    def test_rpc_code_has_separate_namespace(self):
        for value, expected in ((-32700, "service_request"), (-32600, "service_request"),
                                (-32601, "service_request"), (-32602, "service_request"),
                                (-32603, "service_internal"), (-32000, "rpc"),
                                (-32603.0, "rpc"), ("-32602", "rpc"), (429, "rpc"), ([], "rpc")):
            error = {"code": value, "message": _PRIVATE, "data": turn_error("unauthorized")}
            self.assertEqual(rpc_code(error), expected)
            self.assertEqual(service_code(error), "service_error")

    def test_no_provider_text_in_output_or_diagnostics(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            for info in (_PRIVATE, "badRequest", {_PRIVATE: {}}, {"httpConnectionFailed": {"url": _PRIVATE}}):
                code = service_code(turn_error(info))
                self.assertNotIn("private-marker", code + service_message(code))
            for unknown in (None, [], {}, _PRIVATE):
                self.assertEqual(service_message(unknown), service_message("service_error"))
            for code in SERVICE_CODES:
                message = service_message(code)
                self.assertNotIn("private-marker", message)
                self.assertTrue(message.endswith("."))
        self.assertEqual(stream.getvalue(), "")
        self.assertIn("could not identify", service_message("service_error"))
        self.assertIn("allowance", service_message("service_stream"))
        self.assertIn("Do not repeat", service_message("service_policy"))
