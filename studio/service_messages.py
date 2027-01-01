"""Local failure codes and messages shared by online and offline tools."""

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
