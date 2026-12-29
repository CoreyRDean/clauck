"""Reduce Codex errors to local codes. Never retain provider text or retry a call."""

_REVIEW = "Check the run and allowance before you decide whether to retry."
SERVICE_MESSAGES = {
    "service_error": "Codex reported an error. Studio could not identify the cause. " + _REVIEW,
    "rpc": "The exchange with the Codex app server failed. Check the Codex version. " + _REVIEW,
    "account": "Check your personal ChatGPT sign-in and Codex access before you retry.",
    "allowance": "Check your Codex usage and limits before you retry.",
    "size": "The request or reply exceeded a size limit. Reduce the supplied text before you retry.",
    "service_busy": "Codex reported limited availability. Wait before you try again. " + _REVIEW,
    "service_model": "Codex could not find the requested model. Check model availability before you retry.",
    "service_policy": "A Codex policy blocked the request. Do not repeat the blocked request.",
    "service_hook": "An inference hook denied the request. Check which hook blocked it before you continue.",
    "service_internal": "Codex reported a server error. " + _REVIEW,
    "service_request": "Codex rejected the request. Check the request format and Codex version before you retry.",
    "service_sandbox": "Codex reported a sandbox error. Keep the protections in place. Check the Codex installation before you retry.",
    "service_connection": "Codex could not connect. Check the connection. " + _REVIEW,
    "service_stream": "The Codex response stream disconnected. " + _REVIEW,
    "service_retries": "Codex reached its limit for response attempts. " + _REVIEW,
    "service_forbidden": "Codex reported a denial. Check access before you retry.",
    "service_turn": "Codex reported a problem with the turn or thread. " + _REVIEW,
}
SERVICE_CODES = frozenset(SERVICE_MESSAGES)

# v2 TurnError.codexErrorInfo. Unknown variants and "other" carry no usable cause.
_INFO = {
    "contextWindowExceeded": "size",
    "sessionBudgetExceeded": "allowance",
    "usageLimitExceeded": "allowance",
    "apiKeySpendLimitExceeded": "allowance",
    "projectSpendLimitExceeded": "allowance",
    "organizationSpendLimitExceeded": "allowance",
    "gatewaySpendLimitExceeded": "allowance",
    "rateLimitExceeded": "allowance",
    "unauthorized": "account",
    "flexUnavailable": "service_busy",
    "serverOverloaded": "service_busy",
    "policyCapacityUnavailable": "service_busy",
    "modelNotFound": "service_model",
    "cyberPolicy": "service_policy",
    "bioPolicy": "service_policy",
    "misalignmentPolicyViolation": "service_policy",
    "tooManyDenials": "service_forbidden",
    "inferenceHookDenied": "service_hook",
    "internalServerError": "service_internal",
    "badRequest": "service_request",
    "threadRollbackFailed": "service_turn",
    "sandboxError": "service_sandbox",
}
_TRANSPORT = {
    "httpConnectionFailed": "service_connection",
    "responseStreamConnectionFailed": "service_connection",
    "responseStreamDisconnected": "service_stream",
    "responseTooManyFailedAttempts": "service_retries",
}
_HTTP = {
    400: "service_request", 401: "account", 403: "service_forbidden",
    413: "size", 422: "service_request", 429: "allowance",
    500: "service_internal", 502: "service_internal", 503: "service_internal",
    504: "service_internal",
}


def service_code(error):
    """Classify a TurnError from an error notification or a failed turn."""
    info = error.get("codexErrorInfo") if type(error) is dict else None
    if type(info) is str:
        return _INFO.get(info, "service_error")
    if type(info) is not dict or len(info) != 1:
        return "service_error"
    variant, detail = next(iter(info.items()))
    if type(detail) is not dict:
        return "service_error"
    if variant == "activeTurnNotSteerable" and detail.get("turnKind") in ("review", "compact"):
        return "service_turn"
    if variant not in _TRANSPORT:
        return "service_error"
    status = detail.get("httpStatusCode")
    if type(status) is int and status in _HTTP:
        return _HTTP[status]
    return _TRANSPORT[variant]


def rpc_code(error):
    """Use only standard JSON-RPC codes. The protocol leaves data untyped."""
    code = error.get("code") if type(error) is dict else None
    if type(code) is int:
        if code in (-32700, -32600, -32601, -32602):
            return "service_request"
        if code == -32603:
            return "service_internal"
    return "rpc"


def service_message(code):
    """Never substitute an unrecognized value into a message."""
    if type(code) is str and code in SERVICE_CODES:
        return SERVICE_MESSAGES[code]
    return SERVICE_MESSAGES["service_error"]


def transport_class(error):
    """Never persist numeric provider codes, URLs, message text or request IDs."""
    info = error.get('codexErrorInfo') if type(error) is dict else None
    if type(info) is not dict or len(info) != 1:
        return None
    name, detail = next(iter(info.items()))
    if name not in _TRANSPORT or type(detail) is not dict:
        return None
    number = detail.get('httpStatusCode')
    if type(number) is int and 400 <= number < 600:
        return '4xx' if number < 500 else '5xx'
    return None


def failure_proof(code, phase, attempted, audit, http_class):
    """A hint is never permission to repeat a turn."""
    if code in ('service_policy', 'service_hook', 'service_forbidden', 'service_sandbox',
                'account', 'balance_changed', 'trial_storage', 'provider_changed'):
        retry = 'stop'
    elif attempted or code in ('prior_attempt', 'trial_stopped'):
        retry = 'review'
    elif code in ('busy', 'reserve', 'allowance', 'service_busy'):
        retry = 'wait'
    else:
        retry = 'unknown'
    proof = dict(phase=phase, audit=audit, retry=retry)
    if http_class in ('4xx', '5xx'):
        proof['httpClass'] = http_class
    return proof
