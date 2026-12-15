# AREG Conformance & Self-Certification

> **How a registry server (or a consumer relying on one) proves it "speaks AREG."** Conformance is per-level and self-certified — the same model SC-006 ADEF and SC-014 ACPM use. There is no gatekeeper; credibility comes from the claim being checkable against this document, the schemas and the test suite. Normative level definitions are in [SPECIFICATION §I](SPECIFICATION.md).

Unlike ADEF and ACPM, AREG conformance levels apply to **registry server implementations**, not to the JSON documents they serve. A registry entry is either valid or it isn't; a *registry* claims a conformance level based on which endpoints and behaviors it implements.

## 1. Pick a level

**Levels** (cumulative — see [§I](SPECIFICATION.md)): `Discover` → `Publish` → `Signed` → `Full`.

| Level | A conforming registry MUST satisfy… |
|-------|-------------------------------------|
| Discover | Implements `GET /v1/registry`, `GET /v1/entries`, `GET /v1/entries/{id}`, `GET /v1/resolve/{agent_id}`, `GET /v1/resolve/{agent_id}/{version}`. Serves only entries that are valid against `registry-entry.schema.json`. Returns `Content-Type: application/areg+json`. Reads `aaif_url` where an entry has no `adef_url`. |
| Publish | Discover + implements `POST /v1/entries`, `PATCH /v1/entries/{id}`, `DELETE /v1/entries/{id}`. Enforces authentication on mutating endpoints. Assigns `registry_id` and `published_at` server-side. Enforces one owner per `agent_id` and one entry per `(agent_id, agent_version)`, yanked or not. |
| Signed | Publish + fetches the definition on POST and checks `agent_id`, `agent.version`, `required_capabilities[]` and `definition_digest` against it. Verifies `signatures[]` (and the deprecated `signature`) with `EdDSA` and `ES256` at least, refusing small-order Ed25519 keys, and rejects entries whose signatures are not accepted. Keeps to the limits of §J on the requests it makes. |
| Full | Signed + supports every `GET /v1/entries` query parameter (`tag`, `capability`, `conformance_level`, `publisher_url`, `agent_id`, `definition_digest`, `signed`, `include_yanked`, `page`, `per_page`) with correct pagination metadata in a stable order. |

Most first implementations should target **Discover** or **Publish**. **Signed** and **Full** require committing to the verification and search requirements in full — don't claim them speculatively.

## 2. Check the entries you serve

```bash
python tools/validate.py                    # the examples against the schemas
python tools/validate.py my-entry.json      # your own documents
python tools/test_entries.py                # fixtures, digest and signature checks
```

Every entry a conforming registry stores or returns MUST validate, independent of the server's own conformance level. [tests/conformance/](tests/conformance/) holds entries to test your own validator with:

| Folder | What an implementation must do |
|--------|--------------------------------|
| `valid/` | Accept. Includes two entries exactly as AREG 0.1.0 published them. |
| `invalid/` | Reject: the schema does not allow them. |
| `invalid-semantic/` | Reject: the schema allows them, the specification does not (for example a signed entry without a key URL). |

For the checks a schema cannot express, against the definition an entry points at:

```bash
cd tools
python -m areg check entry.json --definition definition.json --jwks publisher-keys.json
```

## 3. Check your registry against the reference

[tools/areg/registry.py](tools/areg/registry.py) is a reference registry that implements the Full level. [tools/test_registry.py](tools/test_registry.py) exercises every endpoint, status code and publish-time check of the specification against it, and is the most precise statement of the expected behaviour short of the specification itself.

```bash
python tools/test_registry.py
cd tools && python -m areg serve --port 8013
```

The test suite drives the reference registry in-process. To test another implementation, read the cases as a checklist: each `check(...)` line names one behaviour and the response that is expected.

## 4. State your level

A registry states its level in its registry description, served at `GET /v1/registry` (schema: [registry-description.schema.json](schema/registry-description.schema.json), example: [examples/registry-description.json](examples/registry-description.json)). The description also says what the registry checks at publish time, so a consumer can tell a registry that verifies digests and signatures from one that stores what it is given.

Then add a row to [ADOPTERS.md](ADOPTERS.md). Listing is self-service and free.

## 5. What's not there yet

Being honest about the current state, not a hidden roadmap:

- **No test runner for a remote registry.** The suite tests the reference registry in-process. A runner that takes the URL of any registry and reports the level it meets is the next increment.
- **No cursor-based pagination.** §E defines `page` and `per_page` only.
- **No federation between registries.** Ownership of an `agent_id` is per registry.
- **Not planned (by design):** any AREG-defined mechanism for verifying publisher *identity* beyond what the registry's authentication and a signature under a key the consumer trusts provide (see [SECURITY.md](SECURITY.md) and SPECIFICATION §F.5 and §J).

## What self-certification is and isn't

- **Is:** a public, reproducible statement that can be checked against SPECIFICATION §I and §E, by hand or with the test cases, and that the registry repeats in machine-readable form in its registry description.
- **Isn't:** a guarantee that entries stored in the registry are trustworthy. Conformance to AREG means the *registry* correctly implements the endpoints and semantics this specification defines — it says nothing about whether the definition at any entry's `adef_url`, its `publisher` identity, or its signatures should be trusted. See SPECIFICATION §J (Security considerations) for what AREG does and does not verify.

## Conformance changes between versions

A registry entry's `sc_version` names the AREG schema version it targets. A MINOR version never invalidates an existing valid entry: every 0.1.0 entry is a valid 0.2.0 entry.

A registry's claim names the version it was made for, in `sc_version` of its registry description. A claim made for 0.1.0 remains true of 0.1.0. Version 0.2.0 asks more of a registry at each level (the registry description, ownership of an `agent_id`, no second publication of a yanked version, the digest, three more filters), so a registry that claims a level for 0.2.0 has to meet those as well.
