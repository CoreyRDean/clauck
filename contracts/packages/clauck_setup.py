"""Pure setup checks. Inputs come from the local policy, never from the publisher.

This module neither acquires nor uses credentials. Results are for local inspection.
Runtime adapters must still enforce their own approvals at the point of use.
"""
from dataclasses import dataclass
import hashlib


class NeedsSetup(ValueError):
    pass


def check(ok, message):
    if not ok:
        raise NeedsSetup(message)


@dataclass(frozen=True)
class Use:
    workspace: str
    installation: str
    package: str
    path: str
    member: str


@dataclass(frozen=True)
class Server:
    capability: str
    origin: str
    registration: str
    tenant: str
    # (name, schema digest, effect) from independent trusted local inspection.
    tools: frozenset


@dataclass(frozen=True)
class Profile:
    key: str
    principal: str
    tenant: str
    origin: str
    registration: str
    revision: int
    expiry: int
    tools: frozenset
    active: bool = True


@dataclass(frozen=True)
class Connection:
    use: Use
    slot: str
    server: Server
    profile: str
    principal: str
    revision: int
    requested: frozenset


def choose(use, requirement, server, profiles, now, *, selected=None, reuse=False):
    """Never fall back from a recorded choice. No display name participates."""
    check(server and server.capability == requirement["capability"], "Set up a trusted server.")
    tools = frozenset((r["name"], r["digest"], r["effect"]) for r in requirement["tools"])
    check(tools and tools <= server.tools, "Review the changed tool, schema or access.")
    candidates = []
    seen = set()
    for profile in profiles:
        check(profile.key not in seen, "Resolve duplicate account identifiers.")
        seen.add(profile.key)
        if selected is not None and profile.key != selected:
            continue
        if (profile.active and profile.expiry > now and profile.tenant == server.tenant
                and profile.origin == server.origin and profile.registration == server.registration
                and profile.principal and tools <= profile.tools):
            candidates.append(profile)
    check(candidates, "Connect or renew an account for this server and tenant.")
    check(len(candidates) == 1 and (selected is not None or reuse), "Choose a compatible account.")
    profile = candidates[0]
    return Connection(use, requirement["slot"], server, profile.key, profile.principal,
                      profile.revision, tools)


@dataclass(frozen=True)
class Approval:
    binding: Connection
    run: str
    operation: str
    tool: tuple
    request_digest: str
    expires: int


def recheck(approval, *, use, run, operation, request_digest, tool, requirement, server, profiles,
            now, budget_available, outstanding):
    """A static policy decision. Does not spend a budget, store a grant or run a tool."""
    check(approval and approval.expires > now and approval.run == run and approval.operation == operation
          and approval.request_digest == request_digest, "Review this operation again.")
    check(not outstanding, "Reconcile the earlier attempt first.")
    check(budget_available, "Review the operation budget.")
    expected = approval.binding
    current = choose(use, requirement, server, profiles, now, selected=expected.profile)
    check(current == expected, "The connection or consumer changed. Review again.")
    check(tool == approval.tool and tool in current.requested, "Review the exact tool before use.")
    return current


def skill_key(pin):
    return (pin["origin"], pin["id"], pin["version"], pin["digest"])


def skill_plan(pins, *, trusted, snapshots, sources, revoked):
    """Return exact pin evidence. Never include text in this result."""
    keys = []
    for pin in pins:
        key = skill_key(pin)
        check(key not in revoked, "This skill was revoked. Keep the original pin for review.")
        check(key in trusted, "Review this skill and origin locally.")
        check(set(pin["dependencies"]) <= {k[1] for k in keys}, "Restore missing skill dependencies.")
        text = snapshots.get(key, sources.get(key[:3]))
        check(type(text) is bytes and text and hashlib.sha256(text).hexdigest() == key[-1],
              "Restore the pinned skill or choose an explicit update.")
        keys.append(key)
    return tuple(keys)


def retain_skill(pin, data, *, trusted, permitted, revoked):
    key = skill_key(pin)
    check(permitted and key in trusted and key not in revoked, "This skill cannot be kept locally.")
    check(type(data) is bytes and data and hashlib.sha256(data).hexdigest() == key[-1],
          "The selected skill changed.")
    return key, data


@dataclass(frozen=True)
class SecretStatus:
    binding: Connection
    slot: str
    status: str
    revision: int


def secret_state(declaration, binding, reference, *, used, expected_revision=None):
    if not used and declaration["use"] == "when-used":
        return "unused"
    if (not binding or binding.slot != declaration["consumer"] or not reference or
            reference.slot != declaration["name"] or reference.binding != binding):
        return "missing"
    if reference.status == "revoked":
        return "revoked"
    if reference.status != "available" or (expected_revision is not None and
                                            reference.revision != expected_revision):
        return "stale"
    return "available"


@dataclass(frozen=True)
class Model:
    provider: str
    model: str
    account: str
    destination: str
    payer: str
    capabilities: frozenset
    context: int
    entitled: bool
    local: bool
    included: bool


def model_plan(requirements, default, override, inventory, *, local_only, budget_available,
               included_only=True):
    """Select only a fully matching, previously reviewed account, model and route."""
    chosen = override if override is not None else default
    check(chosen is not None and chosen in inventory and chosen.entitled,
          "Review this model, account, destination and entitlement.")
    check(chosen.included or not included_only, "Choose an included model.")
    check(chosen.local or not local_only, "Keep these inputs on this device.")
    check(budget_available, "Review the model budget.")
    check(chosen.capabilities.issuperset(requirements["features"]),
          "Choose a model that supports the required output, tools and media.")
    check(chosen.context >= requirements["context"], "Choose a larger context or narrow the input.")
    return chosen
