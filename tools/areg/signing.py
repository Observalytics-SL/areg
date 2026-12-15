"""
areg.signing — signatures carried by a registry entry (SPECIFICATION §F).

`signatures[]` holds JSON Web Signatures (RFC 7515) in compact form with a
detached payload, `<protected header>..<signature>`. The payload is the
canonical JSON of the agent definition without its signature fields: the same
bytes ADEF signs, so a signature made with ADEF tooling can be copied into an
entry unchanged. The deprecated single `signature` of AREG 0.1 covers the
whole document instead and is still verified.

Verification supports EdDSA with Ed25519, ES256 and RS256. Signing is EdDSA
only. Both need the `cryptography` package; nothing else in `areg` does.

A valid signature shows that the holder of a key signed these bytes. Whether
that key belongs to the publisher is decided by where the key came from.
"""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from .jcs import canonical_json, full_payload, signing_payload

ALGORITHMS = ("EdDSA", "ES256", "RS256")
MAX_HEADER = 4096          # bytes of a decoded protected header
_B64URL = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")

# Encodings of the Ed25519 points of small order, with the sign bit cleared.
# A signature under such a key can be made without the private key, and then
# verifies for every document. RFC 8032 verifiers may accept these keys, so
# they are refused here, as libsodium does.
_SMALL_ORDER = {bytes.fromhex(h) for h in (
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0100000000000000000000000000000000000000000000000000000000000000",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
    "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
    "eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f")}


def weak_ed25519(point: bytes) -> bool:
    """True if *point* is not a usable Ed25519 public key: wrong length or of small order."""
    return len(point) != 32 or point[:31] + bytes([point[31] & 0x7F]) in _SMALL_ORDER


class SigningError(ValueError):
    """A key or document that cannot be used for signing or verifying."""


def _crypto():
    try:
        import cryptography  # noqa: F401
    except ImportError as error:
        raise SigningError("signing and verifying need the 'cryptography' package: "
                           "pip install cryptography") from error


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: Any) -> bytes:
    if not isinstance(text, str) or not text or set(text) - _B64URL:
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _uint(text: Any) -> int:
    return int.from_bytes(_unb64(text), "big")


def generate_key(kid: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return a new Ed25519 key pair as (private JWK, public JWK)."""
    _crypto()
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    if not kid:
        raise SigningError("a key needs a key id (kid)")
    key = ed25519.Ed25519PrivateKey.generate()
    secret = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                               serialization.NoEncryption())
    point = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    public = {"kty": "OKP", "crv": "Ed25519", "kid": kid, "x": _b64(point)}
    return {**public, "d": _b64(secret)}, public


def sign_definition(definition: dict[str, Any], private_jwk: dict[str, Any]) -> str:
    """Return one `signatures[]` value for *definition*, made with an Ed25519 key."""
    _crypto()
    from cryptography.hazmat.primitives.asymmetric import ed25519

    if private_jwk.get("kty") != "OKP" or private_jwk.get("crv") != "Ed25519" or "d" not in private_jwk:
        raise SigningError("the key must be a private Ed25519 JWK (kty OKP, crv Ed25519, with d)")
    kid = private_jwk.get("kid")
    if not kid:
        raise SigningError("the key has no key id (kid)")
    try:
        key = ed25519.Ed25519PrivateKey.from_private_bytes(_unb64(private_jwk["d"]))
    except (ValueError, binascii.Error) as error:
        raise SigningError(f"the private key is not usable: {error}") from error
    protected = _b64(canonical_json({"alg": "EdDSA", "kid": kid}).encode("utf-8"))
    message = f"{protected}.{_b64(signing_payload(definition))}".encode("ascii")
    return f"{protected}..{_b64(key.sign(message))}"


def jwk_set(keys: Any) -> list[dict[str, Any]]:
    """Accept a JWK, a list of JWKs or a JWK Set; return the list of JWKs."""
    if isinstance(keys, dict):
        keys = keys.get("keys", [keys])
    if not isinstance(keys, list):
        return []
    return [key for key in keys if isinstance(key, dict)]


def keys_from_bytes(data: bytes) -> list[Any]:
    """
    Read what `publisher.public_key_url` returned: a JWK Set, or (for the
    deprecated `signature` only) one PEM public key.
    """
    text = data.decode("utf-8", errors="strict").strip()
    if text.startswith("-----BEGIN"):
        _crypto()
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        try:
            return [load_pem_public_key(text.encode("ascii"))]
        except (ValueError, TypeError) as error:
            raise SigningError(f"the PEM public key is not usable: {error}") from error
    try:
        return jwk_set(json.loads(text))
    except (ValueError, RecursionError) as error:
        raise SigningError("the key document is neither a JWK Set nor a PEM public key") from error


def _fits(alg: str, key: Any) -> bool:
    if isinstance(key, dict):
        if key.get("use") not in (None, "sig") or key.get("alg") not in (None, alg):
            return False
        return {"EdDSA": key.get("kty") == "OKP" and key.get("crv") == "Ed25519",
                "ES256": key.get("kty") == "EC" and key.get("crv") == "P-256",
                "RS256": key.get("kty") == "RSA"}[alg]
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
    return isinstance(key, {"EdDSA": ed25519.Ed25519PublicKey, "ES256": ec.EllipticCurvePublicKey,
                            "RS256": rsa.RSAPublicKey}[alg])


def _check(alg: str, key: Any, signature: bytes, message: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa, utils

    try:
        if alg == "EdDSA":
            from cryptography.hazmat.primitives import serialization
            public = key if not isinstance(key, dict) else \
                ed25519.Ed25519PublicKey.from_public_bytes(_unb64(key["x"]))
            if weak_ed25519(public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)):
                return False
            public.verify(signature, message)
        elif alg == "ES256":
            public = key if not isinstance(key, dict) else ec.EllipticCurvePublicNumbers(
                _uint(key["x"]), _uint(key["y"]), ec.SECP256R1()).public_key()
            if len(signature) != 64 or not isinstance(public.curve, ec.SECP256R1):
                return False
            der = utils.encode_dss_signature(int.from_bytes(signature[:32], "big"),
                                             int.from_bytes(signature[32:], "big"))
            public.verify(der, message, ec.ECDSA(hashes.SHA256()))
        else:
            public = key if not isinstance(key, dict) else rsa.RSAPublicNumbers(
                _uint(key["e"]), _uint(key["n"])).public_key()
            if public.key_size < 2048:
                return False
            public.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError, binascii.Error):
        return False


def _verify_one(jws: Any, payload: bytes, keys: list[Any], need_kid: bool) -> dict[str, Any]:
    result: dict[str, Any] = {"kid": None, "alg": None, "status": "malformed"}
    try:
        protected, middle, signature = jws.split(".")
        if middle or len(protected) > MAX_HEADER * 4 // 3 + 4:
            return result          # the payload is not detached, or the header is absurd
        header = json.loads(_unb64(protected))
        raw = _unb64(signature)
    except (ValueError, AttributeError, binascii.Error, RecursionError):
        return result
    if not isinstance(header, dict):
        return result
    result["kid"], result["alg"] = header.get("kid"), header.get("alg")
    if not isinstance(result["alg"], str) or (need_kid and not isinstance(result["kid"], str)) \
            or (result["kid"] is not None and not isinstance(result["kid"], str)):
        return result
    if result["alg"] not in ALGORITHMS or "crit" in header or "b64" in header:
        result["status"] = "unsupported"
        return result
    _crypto()
    kid, alg = result["kid"], result["alg"]
    if need_kid:
        candidates = [key for key in keys if isinstance(key, dict) and key.get("kid") == kid]
    else:
        # The single signature of 0.1 did not require a kid, and its keys could
        # be PEM: a key matches when it has the kid the header names, or when
        # one side names no kid and the key fits the algorithm.
        candidates = [key for key in keys
                      if (isinstance(key, dict) and kid is not None and key.get("kid") == kid)
                      or ((kid is None or not isinstance(key, dict) or "kid" not in key) and _fits(alg, key))]
    if not candidates:
        result["status"] = "unknown_key"
        return result
    message = f"{protected}.{_b64(payload)}".encode("ascii")
    good = any(_fits(result["alg"], key) and _check(result["alg"], key, raw, message)
               for key in candidates)
    result["status"] = "valid" if good else "invalid"
    return result


def verify_entry(entry: dict[str, Any], definition: dict[str, Any], keys: Any) -> list[dict[str, Any]]:
    """
    Check every signature the entry carries against *definition* and *keys*
    (a JWK Set, a list of keys, or the result of `keys_from_bytes`).

    Returns one ``{"field", "kid", "alg", "status"}`` per signature, with
    status ``valid``, ``invalid``, ``unknown_key``, ``unsupported`` or
    ``malformed``. An empty list means the entry is unsigned.
    """
    known = keys if isinstance(keys, list) else jwk_set(keys)
    results = []
    listed = entry.get("signatures")
    for jws in listed if isinstance(listed, list) else []:
        results.append({"field": "signatures",
                        **_verify_one(jws, signing_payload(definition), known, need_kid=True)})
    if entry.get("signature") is not None:
        results.append({"field": "signature",
                        **_verify_one(entry["signature"], full_payload(definition), known, need_kid=False)})
    return results


def accepted(results: list[dict[str, Any]]) -> bool:
    """At least one signature is valid and none is invalid or malformed."""
    statuses = [result["status"] for result in results]
    return "valid" in statuses and not {"invalid", "malformed"} & set(statuses)
