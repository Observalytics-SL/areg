# AREG Changelog

## Unreleased

### Documentation
- `README.md`: lists the Zenodo DOI of the earlier version, 0.1.0, next to the current one. Zenodo archived this release as a new record, so its page does not link to the earlier version.

## v0.2.0 — 2026-12-15

Every 0.1.0 entry is a valid 0.2.0 entry. SC-006, the format of the agent definitions AREG registers, was renamed from AAIF to ADEF (Agent Definition and Exchange Format) in its version 3.5.

### Added

- `adef_url`, the new name of `aaif_url`. An entry carries one of the two, or both with the same value.
- `definition_digest`: SHA-256 over the canonical JSON of the definition without its signature fields. The same value ADEF calls `agent_definition_digest`. A consumer can see that the document at `adef_url` is not the one that was registered, without any key.
- `signatures[]`: compact detached JWS over the same bytes ADEF signs, with `alg` and `kid` in the header and `EdDSA` (Ed25519) as the algorithm every verifier supports. A definition signed with the ADEF tooling needs no second signature for the registry.
- `outcome_summaries[]`: pointers, with digest, to ADEF outcome summaries. The published track record of an agent version.
- Extension keys (`x-…`) at the root of an entry.
- The registry description, `registry-description.schema.json`, served at `GET /v1/registry`: operator, conformance level, and what the registry checks when an entry is published.
- Filters on `GET /v1/entries`: `agent_id` (all versions of an agent), `definition_digest` (the entry for one exact document), `signed`. The list now has a defined order: newest first.
- Status codes the API left open: 401, 405, 415, and 400 for a parameter value that cannot be used or a yank without a reason.
- Reference tooling in `tools/areg/`: digest, signature verification (EdDSA, ES256, RS256), an entry checker, and a reference registry that implements the whole REST API at the Full level (`python -m areg serve`).
- `tests/conformance/`: valid, invalid and semantically invalid entries. `tools/test_entries.py` and `tools/test_registry.py`.
- A third example, signed, with the definition and public key it verifies against.
- `draft-schemacommons-areg-01`.

### Changed

- **AREG documents, and the definitions a registry digests, must be I-JSON** (RFC 7493): no `NaN` or `Infinity`, no duplicate member names, no unpaired surrogates, integers a double holds exactly. Other JSON has no canonical form, so two implementations could compute different digests.
- **Small-order Ed25519 keys are refused.** Under such a key a signature verifies for every document.
- `agent_version` must be SemVer as SemVer defines it: ASCII digits, no leading zeros. The schema patterns use `[0-9]`; implementations must apply them with ECMA-262 semantics, because other regular-expression dialects accept a trailing newline.
- Verifiers must support `ES256` as well as `EdDSA`, so that every signature valid under 0.1.0 can still be verified.
- **Ownership.** A registry MUST reject a new version of an `agent_id` from any account other than the one that published its first version. 0.1.0 did not say this, which left `GET /v1/resolve/{agent_id}` open to anyone publishing a higher version of someone else's agent.
- **A yanked version cannot be published again.** 0.1.0 answered 409 only while the earlier entry was not yanked, which let one `(agent_id, agent_version)` pair name two different documents.
- A registry at the Signed level fetches the definition and checks the entry against it; in 0.1.0 this was a recommendation.
- `PATCH` can change `outcome_summaries`; `null` removes a field. `publisher.public_key_url` is immutable. Yanking sets `updated_at`.
- Security considerations: trust in keys, algorithm confusion, and limits on the requests a registry makes to publisher-supplied URLs (server-side request forgery).
- Related work: MCP Server Cards are final (SEP-2127) and no longer described as planned; the MCP Registry is covered. The advice to describe MCP capabilities in ACPM `tools[]` is withdrawn, as ACPM 1.0.1 withdrew that mapping.
- `conformance_level` is described as what it is: the publisher's statement. An ADEF definition does not carry it.
- IANA considerations: says that `application/areg+json` is not registered and what registration requires.

### Deprecated

- `aaif_url`. Use `adef_url`.
- `signature`, the single string of 0.1.0, signed over the whole document and without a key id. Still verified. Use `signatures[]`.

### Fixed

- Both examples named an `agent_id` and version that did not match the definitions they point at, a licence the definition did not have, and capabilities the definition does not declare. They now match, carry the digest, point at a tagged URL, and are checked against copies of the definitions in CI.

## v0.1.0 — 2026-06-25 (Proposed)

Initial proposed release of the Agent Registry (AREG) standard, Schema Commons SC-013.

### What is defined

- `registry-entry.schema.json` — JSON Schema 2020-12 document format for a published AAIF agent registry entry. Fields: `sc_standard`, `sc_version`, `registry_id`, `agent_id`, `agent_version`, `published_at`, `updated_at`, `publisher` (name, url, public_key_url, contact), `aaif_url`, `signature` (JWS), `tags`, `conformance_level`, `required_capabilities`, `acpm_profile_url`, `yanked`, `yank_reason`, `license`.
- `context.jsonld` — JSON-LD context mapping AREG terms to `schema.org` and the `areg:` vocab namespace at `schemacommons.org/SC-013/vocab#`.
- Two validated examples: `invoice-chaser-entry.json`, `research-summarizer-entry.json`.
- `tools/validate.py` — Python 3 validator for examples against the schema.
- Full REST API in SPECIFICATION.md §E — seven endpoints (list/search, fetch entry, resolve latest, resolve specific version, publish, update metadata, yank), with error format, filter semantics, and pagination.
- Normative signing model in SPECIFICATION.md §F — detached-payload compact JWS (RFC 7515) over RFC 8785 canonical JSON of the AAIF document, ES256 recommended, verified against `publisher.public_key_url`.

### Known gaps (to be resolved before Draft)

- No reference registry implementation — nothing implements §E to run or fork; `tools/validate.py` validates entry documents only. *(Resolved in 0.2.0.)*
- No conformance self-certification report schema or `/.well-known` publication convention (see CONFORMANCE.md §3). *(0.2.0: the registry description at `GET /v1/registry` states the level.)*
- Cursor-based pagination not specified; §E defines `page`/`per_page` only.
- No external adopters — at least one publicly deployed registry must be tested against this schema before advancing to Draft.
