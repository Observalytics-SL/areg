#!/usr/bin/env python3
"""
Tests for registry entries: the conformance fixtures, the examples, the
definition digest and the signatures (SPECIFICATION §D, §F).

    python tools/test_entries.py

Signature checks need the `cryptography` package and are skipped without it.
"""
from __future__ import annotations

import base64
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from areg import check_entry, document_digest, generate_key, schema_errors, sign_definition  # noqa: E402
from areg.entries import consistency_errors  # noqa: E402
from areg.jcs import canonical_json, full_payload, signing_payload  # noqa: E402
from areg.signing import accepted, keys_from_bytes, verify_entry  # noqa: E402

try:
    import cryptography  # noqa: F401
    CRYPTO = True
except ImportError:
    CRYPTO = False

passed = failed = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed, failed
    if condition:
        passed += 1
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


# ── fixtures ───────────────────────────────────────────────────────────────

fixtures = ROOT / "tests" / "conformance"
for path in sorted((fixtures / "valid").glob("*.json")):
    document = load(path)
    check(f"valid/{path.name} passes the schema", not schema_errors(document), str(schema_errors(document)))
    check(f"valid/{path.name} is consistent", not consistency_errors(document)[0], str(consistency_errors(document)[0]))
for path in sorted((fixtures / "invalid").glob("*.json")):
    check(f"invalid/{path.name} fails the schema", bool(schema_errors(load(path))))
for path in sorted((fixtures / "invalid-semantic").glob("*.json")):
    document = load(path)
    check(f"invalid-semantic/{path.name} passes the schema", not schema_errors(document), str(schema_errors(document)))
    check(f"invalid-semantic/{path.name} is rejected", not check_entry(document).ok)
check("fixtures were found", len(list(fixtures.glob("*/*.json"))) >= 20)

# ── canonical JSON ─────────────────────────────────────────────────────────

check("JCS sorts keys and drops whitespace",
      canonical_json({"b": 1, "a": [True, None, "x"]}) == '{"a":[true,null,"x"],"b":1}')
check("JCS numbers", canonical_json([1.0, 0.1, 1e21, 1e-7, -0.0, 100]) == "[1,0.1,1e+21,1e-7,0,100]")
check("JCS keeps non-ASCII text as it is", canonical_json({"é": "ü"}) == '{"é":"ü"}')
check("JCS sorts by UTF-16 code units", canonical_json({"\U0001F600": 1, "￿": 2}) == '{"\U0001F600":1,"￿":2}')

# ── digest ─────────────────────────────────────────────────────────────────

definitions = ROOT / "tests" / "definitions"
triage = load(ROOT / "examples" / "definitions" / "ticket-triage.json")
plain = copy.deepcopy(triage)
del plain["provenance"]["signatures"]
check("signing a definition does not change its digest", document_digest(triage) == document_digest(plain))
only_signature = {"agent_id": "x", "provenance": {"signatures": ["a..b"]}}
check("provenance that held only signatures is left out", signing_payload(only_signature) == b'{"agent_id":"x"}')
check("the 0.1 payload is the whole document", b"signatures" in full_payload(only_signature))
changed = copy.deepcopy(triage)
changed["agent"]["instructions"] += " Reply to the customer."
check("a changed definition has another digest", document_digest(changed) != document_digest(triage))

# ── examples against their definitions ─────────────────────────────────────

SUMMARY_URL = "https://raw.githubusercontent.com/Observalytics-SL/adef/v3.5.0/examples/outcome-summary.json"
examples = ROOT / "examples"
invoice_entry = load(examples / "invoice-chaser-entry.json")
invoice = load(definitions / "invoice-chaser.json")
summary = load(definitions / "outcome-summary.json")
report = check_entry(invoice_entry, invoice, summaries={SUMMARY_URL: summary})
check("invoice chaser entry matches its definition and summary", report.ok, str(report.errors))
report = check_entry(load(examples / "research-summarizer-entry.json"), load(definitions / "research-summarizer.json"))
check("research summarizer entry matches its definition", report.ok and not report.warnings,
      str(report.errors + report.warnings))
triage_entry = load(examples / "ticket-triage-entry.json")
check("signed example passes without keys", check_entry(triage_entry, triage).ok)
check("the entry carries the definition's own signature",
      triage_entry["signatures"] == triage["provenance"]["signatures"])
check("registry description example is valid", not schema_errors(load(examples / "registry-description.json")))

for field, value, word in (("agent_id", "00000000-0000-4000-8000-000000000000", "agent_id"),
                           ("agent_version", "9.9.9", "agent_version"),
                           ("definition_digest", "sha256:" + "0" * 64, "definition_digest"),
                           ("required_capabilities", ["tool.mcp"], "required_capabilities")):
    wrong = {**triage_entry, field: value}
    errors = check_entry(wrong, triage).errors
    check(f"a wrong {field} is found", any(error.startswith(word) for error in errors), str(errors))
check("a changed definition is found by the digest",
      any(e.startswith("definition_digest") for e in check_entry(triage_entry, changed).errors))
check("a licence that differs from the definition is a warning",
      any(w.startswith("license") for w in check_entry({**triage_entry, "license": "MIT"}, triage).warnings))
other = copy.deepcopy(summary)
other["runs_total"] += 1
check("a changed summary is found by its digest",
      not check_entry(invoice_entry, invoice, summaries={SUMMARY_URL: other}).ok)
other = {**summary, "agent_id": triage["agent_id"]}
check("a summary about another agent is found",
      any("about agent" in e for e in check_entry(invoice_entry, invoice, summaries={SUMMARY_URL: other}).errors))
old = load(fixtures / "valid" / "v010-invoice-chaser-entry.json")
check("a 0.1 entry is still a valid entry", check_entry(old).ok and not check_entry(old).warnings,
      str(check_entry(old).errors + check_entry(old).warnings))

# ── signatures ─────────────────────────────────────────────────────────────

if CRYPTO:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils

    keys = load(examples / "keys" / "acme-agents.jwks.json")
    results = verify_entry(triage_entry, triage, keys)
    check("the example signature verifies", accepted(results) and results[0]["status"] == "valid", str(results))
    report = check_entry(triage_entry, triage, keys)
    check("check_entry accepts the signed example", report.ok, str(report.errors))
    results = verify_entry(triage_entry, changed, keys)
    check("a changed definition fails the signature", results[0]["status"] == "invalid" and not accepted(results))
    check("check_entry rejects it", not check_entry({k: v for k, v in triage_entry.items() if k != "definition_digest"},
                                                   changed, keys).ok)

    private, public = generate_key("second-key")
    extra = sign_definition(triage, private)
    both = {**triage_entry, "signatures": triage_entry["signatures"] + [extra]}
    results = verify_entry(both, triage, keys)
    check("a signature by an unknown key is neither valid nor invalid",
          [r["status"] for r in results] == ["valid", "unknown_key"] and accepted(results), str(results))
    check("an entry signed only by unknown keys is not accepted",
          not accepted(verify_entry({**triage_entry, "signatures": [extra]}, triage, keys)))
    results = verify_entry(both, triage, {"keys": keys["keys"] + [public]})
    check("two parties can sign the same definition", [r["status"] for r in results] == ["valid", "valid"])
    stolen = {**public, "kid": keys["keys"][0]["kid"]}
    check("a signature under the wrong key is invalid",
          verify_entry(triage_entry, triage, [stolen])[0]["status"] == "invalid")

    def forged(header: dict, signature: bytes = b"x" * 64) -> str:
        return f"{b64(json.dumps(header).encode())}..{b64(signature)}"

    for name, jws, status in (
            ("alg none", forged({"alg": "none", "kid": public["kid"]}), "unsupported"),
            ("alg HS256", forged({"alg": "HS256", "kid": public["kid"]}), "unsupported"),
            ("a crit header", forged({"alg": "EdDSA", "kid": public["kid"], "crit": ["x"]}), "unsupported"),
            ("a b64 header", forged({"alg": "EdDSA", "kid": public["kid"], "b64": False}), "unsupported"),
            ("no kid", forged({"alg": "EdDSA"}), "malformed"),
            ("no alg", forged({"kid": public["kid"]}), "malformed"),
            ("a header that is not an object", f"{b64(b'[1]')}..{b64(b'x')}", "malformed"),
            ("an attached payload", f"{b64(b'{}')}.e30.{b64(b'x')}", "malformed"),
            ("an algorithm the key is not for", forged({"alg": "ES256", "kid": public["kid"]}), "invalid")):
        results = verify_entry({"signatures": [jws]}, triage, [public])
        check(f"{name} is {status}", results[0]["status"] == status and not accepted(results), str(results))
    check("an unsigned entry gives no results", verify_entry({"signature": None}, triage, [public]) == [])

    # ES256 and RS256, in signatures[] and as the single signature of 0.1
    ec_key = ec.generate_private_key(ec.SECP256R1())
    numbers = ec_key.public_key().public_numbers()
    ec_jwk = {"kty": "EC", "crv": "P-256", "kid": "ec-1",
              "x": b64(numbers.x.to_bytes(32, "big")), "y": b64(numbers.y.to_bytes(32, "big"))}
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = rsa_key.public_key().public_numbers()
    rsa_jwk = {"kty": "RSA", "kid": "rsa-1", "n": b64(numbers.n.to_bytes(256, "big")),
               "e": b64(numbers.e.to_bytes(3, "big"))}

    def es256(header: dict, payload: bytes) -> str:
        protected = b64(json.dumps(header).encode())
        r, s = utils.decode_dss_signature(ec_key.sign(f"{protected}.{b64(payload)}".encode(),
                                                      ec.ECDSA(hashes.SHA256())))
        return f"{protected}..{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"

    def rs256(header: dict, payload: bytes) -> str:
        protected = b64(json.dumps(header).encode())
        return f"{protected}..{b64(rsa_key.sign(f'{protected}.{b64(payload)}'.encode(), padding.PKCS1v15(), hashes.SHA256()))}"

    jwks = [ec_jwk, rsa_jwk]
    new_style = {"signatures": [es256({"alg": "ES256", "kid": "ec-1"}, signing_payload(triage)),
                                rs256({"alg": "RS256", "kid": "rsa-1"}, signing_payload(triage))]}
    check("ES256 and RS256 verify in signatures[]",
          [r["status"] for r in verify_entry(new_style, triage, jwks)] == ["valid", "valid"])
    legacy = {"signature": es256({"alg": "ES256"}, full_payload(triage))}
    results = verify_entry(legacy, triage, jwks)
    check("the single signature of 0.1 verifies over the whole document",
          results[0]["status"] == "valid" and results[0]["field"] == "signature", str(results))
    check("the 0.1 signature does not verify over the 0.2 payload",
          verify_entry({"signature": es256({"alg": "ES256"}, signing_payload(triage))}, triage, jwks)[0]["status"] == "invalid")
    bare = {k: v for k, v in triage.items() if k != "provenance"}
    check("a definition that carries no signature has one payload", signing_payload(bare) == full_payload(bare))
    pem = ec_key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo)
    check("a PEM key verifies the 0.1 signature",
          verify_entry(legacy, triage, keys_from_bytes(pem))[0]["status"] == "valid")
    check("a PEM key cannot verify signatures[], which names a key id",
          verify_entry(new_style, triage, keys_from_bytes(pem))[0]["status"] == "unknown_key")
    check("a JWK Set is read from bytes", keys_from_bytes(json.dumps({"keys": jwks}).encode()) == jwks)
    weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    numbers = weak.public_key().public_numbers()
    weak_jwk = {"kty": "RSA", "kid": "weak", "n": b64(numbers.n.to_bytes(128, "big")), "e": b64(numbers.e.to_bytes(3, "big"))}
    protected = b64(json.dumps({"alg": "RS256", "kid": "weak"}).encode())
    weak_jws = f"{protected}..{b64(weak.sign(f'{protected}.{b64(signing_payload(triage))}'.encode(), padding.PKCS1v15(), hashes.SHA256()))}"
    check("an RSA key under 2048 bits is not accepted",
          verify_entry({"signatures": [weak_jws]}, triage, [weak_jwk])[0]["status"] == "invalid")

    # found in review: small-order keys, the 0.1 signature with a kid, hostile headers and key sets
    small = {"kty": "OKP", "crv": "Ed25519", "kid": "small", "x": b64(bytes([1]) + bytes(31))}
    forged_jws = f"{b64(json.dumps({'alg': 'EdDSA', 'kid': 'small'}).encode())}..{b64(bytes([1]) + bytes(63))}"
    for name, definition in (("the definition", triage), ("a swapped definition", changed)):
        results = verify_entry({"signatures": [forged_jws]}, definition, [small])
        check(f"a small-order Ed25519 key does not verify {name}", results[0]["status"] == "invalid", str(results))
    for top in (0, 0x80):
        point = bytearray(bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"))
        point[31] |= top
        from areg.signing import weak_ed25519
        check(f"an order-8 point is refused (sign bit {top})", weak_ed25519(bytes(point)))
    check("a real key is not refused", not weak_ed25519(base64.urlsafe_b64decode(keys["keys"][0]["x"] + "=")))
    legacy_kid = {"signature": es256({"alg": "ES256", "kid": "ec-1"}, full_payload(triage))}
    check("a 0.1 signature with a kid verifies under a PEM key",
          verify_entry(legacy_kid, triage, keys_from_bytes(pem))[0]["status"] == "valid")
    no_kid = {k: v for k, v in ec_jwk.items() if k != "kid"}
    check("a 0.1 signature with a kid verifies under a JWK without one",
          verify_entry(legacy_kid, triage, [no_kid])[0]["status"] == "valid")
    check("a 0.1 signature with a kid uses the key with that kid",
          verify_entry(legacy_kid, triage, [rsa_jwk, ec_jwk])[0]["status"] == "valid")
    check("signatures[] still needs the kid to match",
          verify_entry({"signatures": [new_style["signatures"][0]]}, triage, [no_kid])[0]["status"] == "unknown_key")
    deep = f"{b64(b'[' * 150000)}..{b64(b'x')}"
    check("a deeply nested header is malformed, not a crash",
          verify_entry({"signatures": [deep]}, triage, keys)[0]["status"] == "malformed")
    for bad in (5, {"keys": 5}, None, "keys"):
        check(f"a key set of {bad!r} verifies nothing", verify_entry(triage_entry, triage, bad)[0]["status"] == "unknown_key")
else:
    print("  (signature checks skipped: the cryptography package is not installed)")

# ── found in review: hostile documents and spellings ───────────────────────

from areg.jcs import DocumentError, loads  # noqa: E402

for name, text in (("NaN", '{"x": NaN}'), ("Infinity", '{"x": 1e999}'), ("a 400-digit integer", '{"x": ' + "9" * 400 + "}"),
                   ("an integer beyond 2^53", '{"x": 9007199254740993}'), ("a duplicate member", '{"a": 1, "a": 2}'),
                   ("a lone surrogate", '{"x": "\\ud800"}'), ("deep nesting", "[" * 2000 + "]" * 2000),
                   ("65 levels", "[" * 66 + "]" * 66), ("invalid UTF-8", b'{"x": "\xff"}')):
    try:
        loads(text)
        check(f"loads refuses {name}", False)
    except DocumentError:
        check(f"loads refuses {name}", True)
check("loads accepts the largest safe integer", loads('{"x": -9007199254740991}') == {"x": -9007199254740991})
check("loads accepts 64 levels", loads("[" * 64 + "]" * 64) is not None)
for value, label in ((float("nan"), "NaN"), (10 ** 400, "a huge integer"), ("\ud800", "a lone surrogate")):
    hostile = {**triage, "x-hostile": value}
    report = check_entry(triage_entry, hostile)
    check(f"a definition with {label} is an error, not a crash", any(e.startswith("definition:") for e in report.errors), str(report.errors))
for value in ([{}], 5, [1, "a"]):
    hostile = copy.deepcopy(triage)
    hostile["agent"]["required_capabilities"] = value
    errors = check_entry(triage_entry, hostile).errors
    check(f"required_capabilities of {value!r} in the definition is an error", any(e.startswith("required_capabilities") for e in errors), str(errors))
for version in ("01.0.0", "1.0.0\n", "\u0661.0.0", "1.0.00", "9" * 19 + ".0.0"):
    errors = check_entry({**load(fixtures / "valid" / "minimal.json"), "agent_version": version}).errors
    check(f"agent_version {version!r} is rejected", bool(errors), str(errors))
errors = check_entry({**load(fixtures / "valid" / "digest.json"), "definition_digest": "sha256:" + "a" * 64 + "\n"}).errors
check("a digest with a trailing newline is rejected", bool(errors))
errors = check_entry({**load(fixtures / "valid" / "minimal.json"), "adef_url": "https://[x"}).errors
check("an unparseable URL is an error, not a crash", any(e.startswith("adef_url") for e in errors), str(errors))
upper = {**triage, "agent_id": triage["agent_id"].upper()}
check("agent_id is compared without regard to letter case", check_entry({**triage_entry, "definition_digest": document_digest(upper)}, upper).ok)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
