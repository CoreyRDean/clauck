"""Portable closed JSON schema subset, independent of runtime and transport."""
import math

_TYPES = {"object": (dict,), "array": (list,), "integer": (int,),
          "number": (int, float), "string": (str,), "boolean": (bool,),
          "null": (type(None),)}


def finite(value):
    return type(value) is not float or math.isfinite(value)


def validate(node, depth=0):
    """Check every constraint before sending. Never silently skip a keyword."""
    def check(ok):
        if not ok:
            raise ValueError("Invalid closed schema")

    check(type(node) is dict and depth <= 16)
    allowed = {"type", "description", "title"}
    for key in ("title", "description"):
        check(type(node.get(key, "")) is str)
    kind = node.get("type")
    check(type(kind) is str and kind in _TYPES and (depth or kind == "object"))
    if kind == "object":
        allowed.update(("properties", "required", "additionalProperties"))
        props, keys = node.get("properties"), node.get("required")
        check(type(props) is dict and type(keys) is list and
              node.get("additionalProperties") is False)
        check(all(type(k) is str for k in keys) and len(keys) == len(props)
              and set(keys) == set(props))
        for child in props.values():
            validate(child, depth + 1)
    elif kind == "array":
        allowed.add("items")
        validate(node.get("items"), depth + 1)
    else:
        allowed.update(("enum", "const"))
        if "enum" in node:
            choices = node["enum"]
            check(type(choices) is list and choices and
                  all(type(v) in _TYPES[kind] and finite(v) for v in choices))
        if "const" in node:
            check(type(node["const"]) in _TYPES[kind] and finite(node["const"]))
    bounds = {"array": ("minItems", "maxItems"), "string": ("minLength", "maxLength"),
              "integer": ("minimum", "maximum"), "number": ("minimum", "maximum")}
    if kind in bounds:
        low, high = bounds[kind]
        allowed.update((low, high))
        for key in (low, high):
            if key in node:
                n = node[key]
                check(type(n) in (int, float) and finite(n) if kind in ("integer", "number")
                      else type(n) is int and n >= 0)
        check(node.get(low, -math.inf) <= node.get(high, math.inf))
    check(node.keys() <= allowed)
    if kind == 'integer':
        check(math.ceil(node.get('minimum', -9007199254740991)) <=
              math.floor(node.get('maximum', 9007199254740991)))
    if 'const' in node:
        check(matches(node['const'], node))
    elif 'enum' in node:
        bounds_only = dict(node)
        choices = bounds_only.pop('enum')
        check(any(matches(v, bounds_only) for v in choices))


def matches(value, node):
    if not finite(value):
        return False
    kind = node["type"]
    if type(value) not in _TYPES[kind] and not (kind == "integer" and type(value) is float and value.is_integer()):
        return False
    if "enum" in node and value not in node["enum"]:
        return False
    if "const" in node and value != node["const"]:
        return False
    if kind == "object":
        props = node["properties"]
        return value.keys() == props.keys() and all(
            matches(value[k], child) for k, child in props.items())
    if kind == "array":
        return (node.get("minItems", 0) <= len(value) <= node.get("maxItems", math.inf)
                and all(matches(v, node["items"]) for v in value))
    if kind == "string":
        return node.get("minLength", 0) <= len(value) <= node.get("maxLength", math.inf)
    if kind in ("integer", "number"):
        return node.get("minimum", -math.inf) <= value <= node.get("maximum", math.inf)
    return True


def problem(value, node, path="$"):
    """Give the first failing path without echoing rejected data."""
    if type(value) in (float, int) and (not finite(value) or abs(value) > 9007199254740991):
        return path + " requires a finite number in the safe range"
    kind = node["type"]
    if kind == "object" and type(value) is dict:
        props = node["properties"]
        for key in node["required"]:
            field = path + "." + key[:48]
            if key not in value:
                return field + " is missing"
            reason = problem(value[key], props[key], field)
            if reason:
                return reason
        if value.keys() != props.keys():
            return path + " has extra fields"
        return ""
    if kind == "array" and type(value) is list:
        if not node.get("minItems", 0) <= len(value) <= node.get("maxItems", math.inf):
            return path + " has the wrong number of items"
        for index, part in enumerate(value):
            reason = problem(part, node["items"], path + "[" + str(index) + "]")
            if reason:
                return reason
        return ""
    return "" if matches(value, node) else path + " does not match its " + kind + " constraints"


def compatible(a, b, *, partial=False):
    """Compare declarations. API selections and proposal inference can have open shapes."""
    if partial and a.get("nullable") and b["type"] == "null":
        return True
    if a["type"] != b["type"]:
        return {a["type"], b["type"]} == {"integer", "number"}
    if a.get("open") and a["type"] in ("array", "object"):
        # Internal declarations only. Closed contracts reject this keyword.
        # The downstream check still validates every value at execution.
        return True
    if a["type"] == "array":
        if partial and "items" not in a:
            return True
        return compatible(a["items"], b["items"], partial=partial)
    if a["type"] == "object":
        if partial and "properties" not in a:
            return True
        left, right = a["properties"], b["properties"]
        optional = a.get("optional", ()) if partial else ()
        if not (left.keys() - set(optional) <= right.keys() <= left.keys()):
            return False
        return all(compatible(left[k], v, partial=partial) for k, v in right.items())
    return True
