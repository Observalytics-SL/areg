#!/usr/bin/env python3
"""
Tests for the reference registry: every endpoint and status code of the REST
API (SPECIFICATION §E), the publish-time checks (§F) and one round trip over
HTTP on the loopback interface.

    python tools/test_registry.py

Checks that need signatures are skipped without the `cryptography` package.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import uuid
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from areg import Registry, document_digest, make_server, schema_errors  # noqa: E402
from areg.fetch import FetchError, check_url  # noqa: E402

try:
    import cryptography  # noqa: F401
    CRYPTO = True
except ImportError:
    CRYPTO = False

passed = failed = 0


def check(name: str, condition: bool, detail: object = "") -> None:
    global passed, failed
    if condition:
        passed += 1
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


TRIAGE = load(ROOT / "examples" / "definitions" / "ticket-triage.json")
TRIAGE_ENTRY = load(ROOT / "examples" / "ticket-triage-entry.json")
KEYS = load(ROOT / "examples" / "keys" / "acme-agents.jwks.json")
INVOICE = load(ROOT / "tests" / "definitions" / "invoice-chaser.json")
ACME = {"Authorization": "Bearer acme-token", "Content-Type": "application/areg+json"}
OTHER = {"Authorization": "Bearer other-token", "Content-Type": "application/areg+json"}
ticks = iter(f"2026-12-14T10:{minute:02d}:00Z" for minute in range(60))


def web(pages: dict):
    def fetch(url: str) -> bytes:
        if url not in pages:
            raise OSError("404")
        page = pages[url]
        return page if isinstance(page, bytes) else json.dumps(page).encode()
    return fetch


def submission(entry: dict, **changes) -> dict:
    body = {k: v for k, v in entry.items() if k not in ("_comment", "registry_id", "published_at")}
    body.update(changes)
    return {k: v for k, v in body.items() if v is not ...}


def version(number: str, **changes) -> tuple[dict, dict]:
    """A copy of the triage definition at another version, and the entry for it."""
    definition = copy.deepcopy(TRIAGE)
    definition["agent"]["version"] = number
    definition["provenance"].pop("signatures", None)
    url = f"https://agents.acme.example/agents/ticket-triage/{number}/definition.json"
    PAGES[url] = definition
    entry = submission(TRIAGE_ENTRY, agent_version=number, adef_url=url, signatures=...,
                       definition_digest=document_digest(definition), **changes)
    entry["publisher"] = {k: v for k, v in entry["publisher"].items() if k != "public_key_url"}
    return definition, entry


def post(registry, entry, headers=ACME):
    return registry.handle("POST", "/v1/entries", None, headers, json.dumps(entry).encode())


PAGES: dict = {TRIAGE_ENTRY["adef_url"]: TRIAGE, TRIAGE_ENTRY["publisher"]["public_key_url"]: KEYS}
registry = Registry(tokens={"acme-token": "acme", "other-token": "other"}, fetch=web(PAGES),
                    base_url="https://registry.example.org/v1", clock=lambda: next(ticks))

# ── description ────────────────────────────────────────────────────────────

status, body = registry.handle("GET", "/v1/registry")
check("GET /v1/registry", status == 200 and body["conformance_level"] == "Full", body)
check("the description is valid", not schema_errors(body, "registry-description"), schema_errors(body, "registry-description"))
check("a registry that does not fetch claims Publish",
      Registry().description()["conformance_level"] == "Publish")

# ── publish ────────────────────────────────────────────────────────────────

check("POST without a token is 401", post(registry, submission(TRIAGE_ENTRY), {"Content-Type": "application/areg+json"})[0] == 401)
check("POST with an unknown token is 401",
      post(registry, submission(TRIAGE_ENTRY), {**ACME, "Authorization": "Bearer nope"})[0] == 401)
check("POST with another media type is 415",
      post(registry, submission(TRIAGE_ENTRY), {**ACME, "Content-Type": "text/plain"})[0] == 415)
check("POST of broken JSON is 400",
      registry.handle("POST", "/v1/entries", None, ACME, b"{")[0] == 400)
status, body = post(registry, submission(TRIAGE_ENTRY, adef_url=..., aaif_url=...))
check("POST without a definition URL is 400", status == 400 and body["error"] == "invalid_entry", body)
check("POST of an already yanked entry is 400", post(registry, submission(TRIAGE_ENTRY, yanked=True, yank_reason="x"))[0] == 400)

if CRYPTO:
    status, body = post(registry, submission(TRIAGE_ENTRY, registry_id="00000000-0000-4000-8000-000000000000",
                                             published_at="2020-01-01T00:00:00Z"))
    check("POST of a signed entry is 201", status == 201 and set(body) == {"registry_id", "published_at"}, body)
    signed_id = body["registry_id"]
    check("the registry assigns registry_id and published_at itself",
          signed_id != "00000000-0000-4000-8000-000000000000" and body["published_at"].startswith("2026-12-14"))
    stored = registry.handle("GET", f"/v1/entries/{signed_id}")[1]
    check("the stored entry is valid", not schema_errors(stored), schema_errors(stored))
    check("POST of the same agent and version is 409", post(registry, submission(TRIAGE_ENTRY))[0] == 409)

    bad_definition = copy.deepcopy(TRIAGE)
    bad_definition["agent"]["version"] = "2.1.1"
    bad_definition["agent"]["goal"] = "Something else."
    PAGES["https://agents.acme.example/tampered.json"] = bad_definition
    status, body = post(registry, submission(TRIAGE_ENTRY, agent_version="2.1.1", definition_digest=...,
                                             adef_url="https://agents.acme.example/tampered.json"))
    check("a signature that does not verify is 422", status == 422 and body["error"] == "signature_invalid", body)
    status, body = post(registry, submission(TRIAGE_ENTRY, agent_version="2.1.1", definition_digest=...,
                                             adef_url="https://agents.acme.example/tampered.json",
                                             publisher={**TRIAGE_ENTRY["publisher"],
                                                        "public_key_url": "https://keys.elsewhere.example/jwks.json"}))
    check("keys on another origin than the publisher are 422", status == 422 and body["error"] == "key_origin", body)
    status, body = post(registry, submission(TRIAGE_ENTRY, agent_version="2.1.1", definition_digest=...,
                                             adef_url="https://agents.acme.example/tampered.json",
                                             publisher={**TRIAGE_ENTRY["publisher"],
                                                        "public_key_url": "https://agents.acme.example/missing.json"}))
    check("keys that cannot be fetched are 422", status == 422 and body["error"] == "keys_unavailable", body)
else:
    print("  (signed publish skipped: the cryptography package is not installed)")
    _, unsigned_entry = version("2.1.0")
    signed_id = post(registry, unsigned_entry)[1]["registry_id"]

definition_220, entry_220 = version("2.2.0", tags=["support", "triage"])
status, body = post(registry, entry_220)
check("POST of an unsigned entry is 201", status == 201, body)
id_220 = body["registry_id"]

_, entry = version("2.3.0")
status, body = post(registry, {**entry, "agent_version": "2.3.1"})
check("a version that differs from the definition is 422", status == 422 and body["error"] == "definition_mismatch", body)
status, body = post(registry, {**entry, "definition_digest": "sha256:" + "0" * 64})
check("a digest that differs from the definition is 422", status == 422 and body["error"] == "digest_mismatch", body)
status, body = post(registry, {**entry, "required_capabilities": ["tool.mcp"]})
check("capabilities that differ from the definition are 422", status == 422 and body["error"] == "definition_mismatch", body)
status, body = post(registry, {**entry, "adef_url": "https://agents.acme.example/nowhere.json"})
check("a definition that cannot be fetched is 422", status == 422 and body["error"] == "definition_unavailable", body)
without = {k: v for k, v in entry.items() if k != "definition_digest"}
status, body = post(registry, without)
id_230 = body.get("registry_id")
check("the registry records the digest when the publisher left it out",
      status == 201 and registry.entries[id_230]["definition_digest"] == document_digest(PAGES[entry["adef_url"]]), body)

status, body = post(registry, version("3.0.0")[1], OTHER)
check("another account cannot publish a version of this agent", status == 403, body)
foreign = copy.deepcopy(INVOICE)
PAGES["https://other.example/invoice.json"] = foreign
impostor = {"sc_standard": "SC-013", "sc_version": "0.2.0", "agent_id": foreign["agent_id"],
            "agent_version": foreign["agent"]["version"], "adef_url": "https://other.example/invoice.json",
            "publisher": {"name": "Acme Agents", "url": "https://agents.acme.example"}}
status, body = post(registry, impostor, OTHER)
check("another account cannot publish under this publisher URL", status == 403, body)
status, body = post(registry, {**impostor, "publisher": {"name": "Other", "url": "https://other.example"},
                               "tags": ["finance"], "conformance_level": "Enterprise"}, OTHER)
check("the other account publishes its own agent", status == 201, body)
invoice_id = body["registry_id"]

strict = Registry(tokens={"acme-token": "acme"}, fetch=web(PAGES), signatures_required=True)
status, body = post(strict, entry_220)
check("a registry that requires signatures rejects an unsigned entry", status == 422 and body["error"] == "signature_required", body)
strict = Registry(tokens={"acme-token": "acme"}, digest_required=True)
status, body = post(strict, without)
check("a registry that requires the digest rejects an entry without it", status == 422 and body["error"] == "digest_required", body)
plain = Registry(tokens={"acme-token": "acme"})
check("a registry that does not fetch accepts the entry as given", post(plain, without)[0] == 201)
old = submission(load(ROOT / "tests" / "conformance" / "valid" / "v010-invoice-chaser-entry.json"))
check("a registry accepts a 0.1 entry with aaif_url", post(plain, old)[0] == 201)

# ── read ───────────────────────────────────────────────────────────────────

status, body = registry.handle("GET", "/v1/entries")
check("GET /v1/entries lists everything", status == 200 and body["total"] == 4 and body["page"] == 1 and body["per_page"] == 20, body)
dates = [entry["published_at"] for entry in body["entries"]]
check("the list is ordered newest first", dates == sorted(dates, reverse=True), dates)
check("GET needs no token", registry.handle("GET", "/v1/entries", None, {})[0] == 200)


def total(**query) -> int:
    status, body = registry.handle("GET", "/v1/entries", {k: v if isinstance(v, list) else [v] for k, v in query.items()})
    return body["total"] if status == 200 else -status


check("tag is an OR filter", total(tag=["finance", "mcp"]) == 3 and total(tag="nothing") == 0)
check("capability is an AND filter", total(capability=["tool.mcp", "compliance.audit_log"]) == 3
      and total(capability=["tool.mcp", "memory.redis"]) == 0)
check("conformance_level filters", total(conformance_level="Enterprise") == 1)
check("publisher_url filters", total(publisher_url="https://other.example") == 1)
check("agent_id lists all versions of an agent", total(agent_id=TRIAGE["agent_id"]) == 3)
check("definition_digest finds the entry for a document", total(definition_digest=document_digest(definition_220)) == 1)
check("signed filters", total(signed="true") == (1 if CRYPTO else 0) and total(signed="false") == (3 if CRYPTO else 4))
status, body = registry.handle("GET", "/v1/entries", {"per_page": ["3"], "page": ["2"]})
check("pagination", status == 200 and len(body["entries"]) == 1 and body["total"] == 4 and body["page"] == 2, body)
first = registry.handle("GET", "/v1/entries", {"per_page": ["3"]})[1]["entries"]
check("pages do not overlap", body["entries"][0]["registry_id"] not in [e["registry_id"] for e in first])
for name, value in (("per_page", "0"), ("per_page", "101"), ("per_page", "many"), ("page", "0"),
                    ("signed", "maybe"), ("colour", "blue")):
    check(f"{name}={value} is 400", total(**{name: value}) == -400)

check("GET /v1/entries/{id}", registry.handle("GET", f"/v1/entries/{id_220}")[1]["agent_version"] == "2.2.0")
check("GET of an unknown id is 404", registry.handle("GET", "/v1/entries/00000000-0000-4000-8000-000000000000")[0] == 404)
status, body = registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}")
check("resolve returns the highest version", status == 200 and body["agent_version"] == "2.3.0", body)
check("resolve reads the agent_id in any letter case",
      registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id'].upper()}")[0] == 200)
check("resolve of a version", registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}/2.2.0")[1]["registry_id"] == id_220)
check("resolve of an unknown agent is 404", registry.handle("GET", "/v1/resolve/00000000-0000-4000-8000-000000000000")[0] == 404)
check("resolve of an unknown version is 404", registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}/9.9.9")[0] == 404)
check("an unknown path is 404", registry.handle("GET", "/v1/nothing")[0] == 404 and registry.handle("GET", "/entries")[0] == 404)
status, body = registry.handle("PUT", f"/v1/entries/{id_220}", None, ACME, b"{}")
check("a method that is not defined is 405", status == 405 and "PATCH" in body["allow"], body)

# ── update ─────────────────────────────────────────────────────────────────


def patch(registry_id, change, headers=ACME):
    return registry.handle("PATCH", f"/v1/entries/{registry_id}", None, headers, json.dumps(change).encode())


SUMMARY = {"url": "https://agents.acme.example/outcomes/2026-12.json", "digest": "sha256:" + "ab" * 32}
status, body = patch(id_220, {"tags": ["support"], "acpm_profile_url": "https://agents.acme.example/profile.json",
                              "outcome_summaries": [SUMMARY], "publisher": {"contact": "new@agents.acme.example"}})
check("PATCH changes the mutable fields", status == 200 and body["tags"] == ["support"]
      and body["outcome_summaries"] == [SUMMARY] and body["publisher"]["contact"] == "new@agents.acme.example"
      and body["updated_at"] > body["published_at"], body)
check("the patched entry is valid", not schema_errors(body), schema_errors(body))
status, body = patch(id_220, {"acpm_profile_url": None, "publisher": {"contact": None}})
check("PATCH with null removes a field", status == 200 and "acpm_profile_url" not in body and "contact" not in body["publisher"], body)
for field, value in (("adef_url", "https://agents.acme.example/other.json"), ("agent_version", "9.9.9"),
                     ("definition_digest", "sha256:" + "1" * 64), ("signatures", ["a..b"]),
                     ("published_at", "2020-01-01T00:00:00Z"), ("yanked", True),
                     ("publisher", {"url": "https://evil.example"}), ("publisher", {"name": "Evil"}),
                     ("publisher", {"public_key_url": "https://agents.acme.example/other-keys.json"})):
    status, body = patch(id_220, {field: value})
    check(f"PATCH of {field} {list(value) if isinstance(value, dict) else ''} is 422",
          status == 422 and body["error"] == "immutable_field", body)
check("PATCH that repeats an immutable value is accepted", patch(id_220, {"agent_version": "2.2.0", "tags": ["a"]})[0] == 200)
check("PATCH that breaks the schema is 400", patch(id_220, {"tags": "support"})[0] == 400)
check("PATCH by another account is 403", patch(id_220, {"tags": ["x"]}, OTHER)[0] == 403)
check("PATCH without a token is 401", patch(id_220, {"tags": ["x"]}, {"Content-Type": "application/json"})[0] == 401)
check("PATCH of an unknown id is 404", patch("00000000-0000-4000-8000-000000000000", {"tags": ["x"]})[0] == 404)

# ── yank ───────────────────────────────────────────────────────────────────


def yank(registry_id, reason, headers=ACME):
    body = json.dumps({"yank_reason": reason} if reason is not None else {}).encode()
    return registry.handle("DELETE", f"/v1/entries/{registry_id}", None, headers, body)


check("yank without a reason is 400", yank(id_230, None)[0] == 400 and yank(id_230, "  ")[0] == 400)
check("yank by another account is 403", yank(id_230, "mine now", OTHER)[0] == 403)
status, body = yank(id_230, "Routes billing tickets to the wrong queue.")
check("yank marks the entry", status == 200 and body["yanked"] is True and body["yank_reason"].startswith("Routes")
      and "updated_at" in body and not schema_errors(body), body)
check("yank twice is 409", yank(id_230, "again")[0] == 409)
check("PATCH of a yanked entry is 409", patch(id_230, {"tags": ["x"]})[0] == 409)
check("a yanked entry can still be fetched", registry.handle("GET", f"/v1/entries/{id_230}")[1]["yanked"] is True)
status, body = registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}/2.3.0")
check("resolve of a yanked version is 410 with the reason", status == 410 and body["yank_reason"].startswith("Routes"), body)
check("resolve skips the yanked version", registry.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}")[1]["agent_version"] == "2.2.0")
check("the list leaves yanked entries out", total() == 3 and total(include_yanked="true") == 4)
status, body = post(registry, entry)
check("a yanked version cannot be published again", status == 409, body)
yank(invoice_id, "Withdrawn.", OTHER)
check("resolve is 404 when every version is yanked", registry.handle("GET", f"/v1/resolve/{INVOICE['agent_id']}")[0] == 404)

# ── persistence ────────────────────────────────────────────────────────────

with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "registry.json")
    first = Registry(tokens={"acme-token": "acme", "other-token": "other"}, store=path)
    kept = post(first, without)[1]["registry_id"]
    second = Registry(tokens={"acme-token": "acme", "other-token": "other"}, store=path)
    check("entries survive a restart", second.handle("GET", f"/v1/entries/{kept}")[0] == 200)
    check("so does ownership", second.handle("DELETE", f"/v1/entries/{kept}", None, OTHER, b'{"yank_reason":"x"}')[0] == 403)

# ── fetch guard ────────────────────────────────────────────────────────────

for url in ("http://example.org/a.json", "file:///etc/passwd", "https://127.0.0.1/a.json",
            "https://10.0.0.8/a.json", "https://169.254.169.254/latest/meta-data", "https://[::1]/a.json",
            "https://192.168.1.1/a.json", "https://user:secret@example.org/a.json", "https://localhost/a.json"):
    try:
        check_url(url)
        check(f"the registry does not fetch {url}", False)
    except FetchError:
        check(f"the registry does not fetch {url}", True)

# ── found in review ────────────────────────────────────────────────────────

import time  # noqa: E402
from areg.fetch import _CheckedRedirects  # noqa: E402

review = Registry(tokens={"acme-token": "acme", "other-token": "other"}, fetch=web(PAGES))
_, base_entry = version("5.0.0")
base_url = base_entry["adef_url"]
for label, page in (("NaN", b'{"x": NaN}'), ("Infinity", b'{"x": 1e999}'), ("a 400-digit integer", b'{"x": ' + b"9" * 400 + b"}"),
                    ("a lone surrogate", b'{"x": "\\ud800"}'), ("deep nesting", b"[" * 2000 + b"]" * 2000),
                    ("invalid UTF-8", b"\xff"), ("a duplicate member", b'{"agent_id": "a", "agent_id": "b"}')):
    PAGES["https://agents.acme.example/hostile.json"] = page
    status, body = post(review, {**{k: v for k, v in base_entry.items() if k != "definition_digest"},
                                 "adef_url": "https://agents.acme.example/hostile.json"})
    check(f"a fetched definition with {label} is 422", status == 422 and body["error"] == "definition_invalid", body)
for value in ([{}], 5, [1, "a"]):
    hostile = copy.deepcopy(PAGES[base_url])
    hostile["agent"]["required_capabilities"] = value
    PAGES["https://agents.acme.example/hostile.json"] = hostile
    status, body = post(review, {**{k: v for k, v in base_entry.items() if k != "definition_digest"},
                                 "adef_url": "https://agents.acme.example/hostile.json"})
    check(f"required_capabilities of {value!r} in the definition is 422", status == 422, body)
for label, raw in (("NaN", b'{"x-n": NaN}'), ("deep nesting", b"[" * 200000), ("a lone surrogate", b'{"x": "\\udc00"}')):
    raw_body = raw if label != "NaN" else json.dumps(base_entry).encode()[:-1] + b', "x-n": NaN}'
    status, body = review.handle("POST", "/v1/entries", None, ACME, raw_body)
    check(f"a POST body with {label} is 400", status == 400, body)
check("nothing hostile was stored, so the list is strict JSON",
      json.dumps(review.handle("GET", "/v1/entries", {"include_yanked": ["true"]})[1], allow_nan=False) is not None)
status, body = post(review, {**base_entry, "adef_url": "https://[x"})
check("an unparseable URL is 400", status == 400, body)
status, body = post(review, base_entry)
check("the plain entry is published", status == 201, body)
for spelling in ("05.0.0", "5.0.0\n", "\u0665.0.0", "5.0.00"):
    status, body = post(review, {**base_entry, "agent_version": spelling})
    check(f"version {spelling!r} cannot be published next to 5.0.0", status == 400, body)
status, body = post(review, {**base_entry, "agent_version": "9" * 5000 + ".0.0"})
check("an absurdly long version is 400", status == 400, body)
check("resolve still works", review.handle("GET", f"/v1/resolve/{TRIAGE['agent_id']}")[0] == 200)
for spelling in ("https://agents.acme.example/", "https://AGENTS.acme.example", "https://agents.acme.example:443"):
    foreign = copy.deepcopy(INVOICE)
    foreign["agent_id"] = str(uuid.uuid4())
    PAGES["https://other.example/x.json"] = foreign
    status, body = post(review, {"sc_standard": "SC-013", "sc_version": "0.2.0", "agent_id": foreign["agent_id"],
                                 "agent_version": foreign["agent"]["version"], "adef_url": "https://other.example/x.json",
                                 "publisher": {"name": "Acme Agents", "url": spelling}}, OTHER)
    check(f"another account cannot take publisher.url spelled {spelling}", status == 403, body)

upper_definition = copy.deepcopy(INVOICE)
upper_definition["agent_id"] = "ABCDEF01-2345-4678-89AB-CDEF01234567"
PAGES["https://agents.acme.example/upper.json"] = upper_definition
status, body = post(review, {"sc_standard": "SC-013", "sc_version": "0.2.0", "agent_id": upper_definition["agent_id"],
                             "agent_version": upper_definition["agent"]["version"], "adef_url": "https://agents.acme.example/upper.json",
                             "publisher": {"name": "Acme Agents", "url": "https://agents.acme.example"}})
check("an upper-case agent_id that matches its definition is published", status == 201, body)
check("and resolves in either case", review.handle("GET", f"/v1/resolve/{upper_definition['agent_id'].lower()}")[0] == 200
      and review.handle("GET", f"/v1/resolve/{upper_definition['agent_id']}")[0] == 200)
status, body = post(review, {"sc_standard": "SC-013", "sc_version": "0.2.0", "agent_id": upper_definition["agent_id"].lower(),
                             "agent_version": upper_definition["agent"]["version"], "adef_url": "https://agents.acme.example/upper.json",
                             "publisher": {"name": "Acme Agents", "url": "https://agents.acme.example"}})
check("the same agent_id in lower case is the same version", status == 409, body)

if CRYPTO:
    from areg.signing import _b64
    small_keys = {"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "small", "x": _b64(bytes([1]) + bytes(31))}]}
    PAGES["https://agents.acme.example/small.json"] = small_keys
    forged_jws = f"{_b64(json.dumps({'alg': 'EdDSA', 'kid': 'small'}).encode())}..{_b64(bytes([1]) + bytes(63))}"
    _, small_entry = version("5.1.0")
    small_entry["signatures"] = [forged_jws]
    small_entry["publisher"] = {**small_entry["publisher"], "public_key_url": "https://agents.acme.example/small.json"}
    status, body = post(review, small_entry)
    check("a signature under a small-order key is 422", status == 422 and body["error"] == "signature_invalid", body)


def slow(url: str) -> bytes:
    time.sleep(1.5)
    return web(PAGES)(url)


slow_registry = Registry(tokens={"acme-token": "acme"}, fetch=slow)
_, slow_entry = version("6.0.0")
worker = threading.Thread(target=post, args=(slow_registry, slow_entry))
worker.start()
time.sleep(0.2)
started = time.monotonic()
slow_registry.handle("GET", "/v1/entries")
slow_registry.handle("GET", "/v1/registry")
check("reads are not blocked while a publish fetches", time.monotonic() - started < 0.5, time.monotonic() - started)
worker.join()
check("the slow publish completed", slow_registry.handle("GET", "/v1/entries")[1]["total"] == 1)


class FakeRequest:
    def __init__(self, url):
        self.full_url = url


for target in ("https://evil.example/keys.json", "http://agents.acme.example/keys.json", "https://agents.acme.example:8443/k"):
    try:
        _CheckedRedirects().redirect_request(FakeRequest("https://agents.acme.example/keys.json"), None, 302, "", {}, target)
        check(f"a redirect to {target} is refused", False)
    except FetchError:
        check(f"a redirect to {target} is refused", True)
for url in ("https://%31%32%37.0.0.1/a.json", "https://a%2eb.example/", "https://[64:ff9b::a9fe:a9fe]/", "https://[::a00:1]/",
            "https://[2002:7f00:1::]/", "https://[2001::1]/", "https://[x/", "https://ex\u00e4mple.org/"):
    try:
        check_url(url)
        check(f"the registry does not fetch {url}", False)
    except FetchError:
        check(f"the registry does not fetch {url}", True)

# ── over HTTP ──────────────────────────────────────────────────────────────

try:
    server = make_server(registry, "127.0.0.1", 0)
except OSError as error:
    server = None
    print(f"  (HTTP round trip skipped: {error})")
if server:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(method, path, body=None, headers=None):
        request = urllib.request.Request(base + path, method=method, headers=headers or {},
                                         data=json.dumps(body).encode() if body is not None else None)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=10) as response:
                return response.status, response.headers, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, error.headers, json.loads(error.read())

    status, headers, body = call("GET", "/v1/entries?tag=support&per_page=5")
    check("HTTP: list", status == 200 and body["total"] == 1 and headers["Content-Type"] == "application/areg+json", body)
    status, headers, body = call("POST", "/v1/entries", version("2.4.0")[1], {"Content-Type": "application/areg+json"})
    check("HTTP: POST without a token is 401 with a challenge", status == 401 and headers["WWW-Authenticate"] == "Bearer", body)
    status, headers, body = call("POST", "/v1/entries", version("2.4.0")[1], ACME)
    check("HTTP: publish", status == 201, body)
    status, headers, body = call("GET", f"/v1/resolve/{TRIAGE['agent_id']}")
    check("HTTP: resolve", status == 200 and body["agent_version"] == "2.4.0", body)
    status, headers, body = call("DELETE", f"/v1/entries/{body['registry_id']}", {"yank_reason": "test"}, ACME)
    check("HTTP: yank", status == 200 and body["yanked"] is True, body)
    status, headers, body = call("PUT", "/v1/registry", {}, ACME)
    check("HTTP: 405 names the allowed methods", status == 405 and headers["Allow"] == "GET", body)
    status, headers, body = call("OPTIONS", "/v1/entries")
    check("HTTP: OPTIONS is 405", status == 405, body)
    request = urllib.request.Request(base + "/v1/entries", method="HEAD")
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10)
        head = 200
    except urllib.error.HTTPError as error:
        head = error.code
    check("HTTP: HEAD is 405", head == 405)
    server.shutdown()
    server.server_close()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
