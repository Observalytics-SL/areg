"""
areg.jcs — canonical JSON (RFC 8785) and the definition digest.

The digest and the signatures of a registry entry are taken over the same
bytes that ADEF (SC-006, §AC) signs: the canonical JSON of the agent
definition without its own signature fields. A definition can therefore be
signed, or signed again, after it was registered without changing its digest.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

SIGNATURE_FIELDS = ("signature", "signatures")
MAX_DEPTH = 64
MAX_SAFE_INTEGER = 2**53 - 1


class DocumentError(ValueError):
    """A document that is not I-JSON (RFC 7493), so it has no canonical form."""


def _reject_constant(name: str) -> Any:
    raise DocumentError(f"{name} is not a JSON number")


def _float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise DocumentError(f"the number {text[:20]} is out of range")
    return value


def _int(text: str) -> int:
    if len(text) > 17 or abs(int(text)) > MAX_SAFE_INTEGER:
        raise DocumentError(f"the integer {text[:20]} is larger than I-JSON allows")
    return int(text)


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise DocumentError("an object has the same member name twice")
    return result


def _check(value: Any, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise DocumentError(f"nested more than {MAX_DEPTH} levels deep")
    if isinstance(value, str):
        value.encode("utf-8")          # a lone surrogate raises UnicodeEncodeError
    elif isinstance(value, list):
        for item in value:
            _check(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            _check(item, depth + 1)


def loads(data: bytes | str) -> Any:
    """
    Parse JSON that is also I-JSON (RFC 7493), the input RFC 8785 requires:
    UTF-8, no duplicate member names, no lone surrogates, numbers that are
    finite and integers that a double holds exactly. Raises DocumentError.
    """
    try:
        text = bytes(data).decode("utf-8") if isinstance(data, (bytes, bytearray)) else data
        value = json.loads(text, parse_constant=_reject_constant, parse_float=_float,
                           parse_int=_int, object_pairs_hook=_pairs)
        _check(value, 0)
    except DocumentError:
        raise
    except RecursionError as error:
        raise DocumentError(f"nested more than {MAX_DEPTH} levels deep") from error
    except UnicodeError as error:
        raise DocumentError("not UTF-8, or a string with a lone surrogate") from error
    except (ValueError, TypeError) as error:
        raise DocumentError(f"not JSON: {error}") from error
    return value


def _number(value: int | float) -> str:
    """Serialise a number the way ECMAScript (and so RFC 8785) does."""
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("NaN and Infinity are not valid JSON")
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    mantissa, _, exponent = repr(abs(value)).partition("e")
    whole, _, fraction = mantissa.partition(".")
    fraction = "" if fraction == "0" else fraction
    digits = (whole + fraction).lstrip("0")
    point = len(whole) + int(exponent or 0)
    if whole == "0":
        point -= len(whole + fraction) - len(digits)
    digits = digits.rstrip("0")
    if 0 < point <= 21:
        if len(digits) <= point:
            return sign + digits.ljust(point, "0")
        return f"{sign}{digits[:point]}.{digits[point:]}"
    if -6 < point <= 0:
        return f"{sign}0.{'0' * -point}{digits}"
    tail = f".{digits[1:]}" if len(digits) > 1 else ""
    return f"{sign}{digits[0]}{tail}e{'+' if point > 0 else '-'}{abs(point - 1)}"


def canonical_json(value: Any) -> str:
    """Serialise *value* as RFC 8785 (JCS) canonical JSON."""
    if value is None or isinstance(value, (bool, str)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(map(canonical_json, value)) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(f"{canonical_json(k)}:{canonical_json(value[k])}" for k in keys) + "}"
    raise TypeError(f"not a JSON value: {type(value).__name__}")


def unsigned(document: dict[str, Any]) -> dict[str, Any]:
    """
    The document as it is signed and digested: without `signature` and
    `signatures` at the root and in `provenance`, and without `provenance`
    if nothing else is left in it.
    """
    plain = {k: v for k, v in document.items() if k not in SIGNATURE_FIELDS}
    provenance = plain.get("provenance")
    if isinstance(provenance, dict) and any(k in provenance for k in SIGNATURE_FIELDS):
        rest = {k: v for k, v in provenance.items() if k not in SIGNATURE_FIELDS}
        if rest:
            plain["provenance"] = rest
        else:
            del plain["provenance"]
    return plain


def _encode(value: Any) -> bytes:
    try:
        return canonical_json(value).encode("utf-8")
    except (ValueError, OverflowError, RecursionError, TypeError) as error:
        raise DocumentError(f"the document has no canonical form: {error}") from error


def signing_payload(document: dict[str, Any]) -> bytes:
    """The bytes that `signatures[]` and `definition_digest` cover."""
    return _encode(unsigned(document))


def full_payload(document: dict[str, Any]) -> bytes:
    """The bytes the deprecated single `signature` of AREG 0.1 covers: the whole document."""
    return _encode(document)


def document_digest(document: dict[str, Any]) -> str:
    """`sha256:` and the hex SHA-256 of the signing payload."""
    return "sha256:" + hashlib.sha256(signing_payload(document)).hexdigest()
