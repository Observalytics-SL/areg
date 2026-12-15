# SC-013 · AREG — Agent Registry — Specification

- **Standard:** SC-013 · **Acronym:** AREG · **Version:** 0.2.0 (Proposed) · **License:** CC BY 4.0

---

## Conventions & terminology

The key words **MUST**, **MUST NOT**, **REQUIRED**, **SHALL**, **SHALL NOT**, **SHOULD**, **SHOULD NOT**, **RECOMMENDED**, **MAY**, and **OPTIONAL** in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/info/bcp14) ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals, as shown here.

| Term | Definition |
|------|------------|
| **Definition** | The agent definition a registry entry points at: a document in ADEF, the Agent Definition and Exchange Format (SC-006). Until version 3.5 that format was called AAIF. |
| **Registry entry** | A JSON instance conforming to `registry-entry.schema.json`. Describes one published version of one agent. |
| **Registry** | A server that stores and serves registry entries via the AREG REST API. |
| **Registry description** | A JSON instance conforming to `registry-description.schema.json`, served by a registry to say who runs it and what it checks. |
| **Publisher** | The party that submits a registry entry to a registry. |
| **Account** | The identity a registry authenticates a publisher as. How accounts are created is up to the registry. |
| **Consumer** | Software that queries a registry to discover, resolve, or verify agents. |
| **Agent ID** | The `agent_id` UUID carried in both the definition and the registry entry. Stable across versions. |
| **Registry ID** | The `registry_id` UUID assigned by a registry to one specific `(agent_id, agent_version)` entry. |
| **Yanked** | An entry that has been retracted — it remains in the registry but MUST NOT be used for new deployments. |
| **Canonical JSON** | The deterministic byte representation produced by RFC 8785 (JCS) applied to a JSON value. |
| **Definition digest** | `sha256:` followed by the lower-case hex SHA-256 of the canonical JSON of the definition without its signature fields (§F). |
| **Conformance level** | One of the cumulative levels in §I that a registry implementation claims. |

This document is normative. Examples and tables marked *informative* are not.

---

## A. Purpose & scope

AREG defines the **registry entry format** and the **REST API** for publishing, discovering, and resolving AI agent definitions written in ADEF (SC-006). Together these two things answer the question "where do I find agent X, and is this the document that was published?" across implementations without bespoke per-vendor integration.

**In scope:** the registry entry document format; the REST API for publishing, reading, updating and yanking entries; the digest that pins an entry to one document; the signing model for verifying who vouches for that document; versioning and yanking semantics; the registry description; conformance requirements for registry implementations; the media type.

**Out of scope:** the content of the definition pointed to by `adef_url` (that is SC-006's domain); capability declaration of the agent or registry server (that is SC-014's domain); the execution of an agent once discovered; transport-layer security (TLS is REQUIRED but its configuration is out of scope); how a registry creates accounts, reviews entries or bills for them.

---

## B. Design principles

1. **Entry, not copy** — a registry entry is a pointer and metadata record; the authoritative definition lives at `adef_url`. The registry does not re-host agent definitions.
2. **Immutable versions** — once a `(agent_id, agent_version)` entry is published, its `adef_url`, `definition_digest`, signatures and `published_at` MUST NOT change, and the pair can never be published a second time. Corrections require a new version. This makes entries auditable and cacheable.
3. **Soft deletes only** — yanking sets `yanked: true` but preserves the entry in the registry. Consumers can audit what was retracted and why; the record of a version's existence is never erased.
4. **Integrity without keys, authorship with keys** — the digest lets any consumer see that the document it fetched is the one that was registered. A signature adds who vouches for it. Not every publisher will sign; every publisher can state a digest.
5. **One signature for the definition and the entry** — an entry is signed over the same bytes ADEF signs, so the signature a definition already carries can be copied into the entry unchanged, and the same keys and tools serve both.
6. **Public reads, gated writes** — discovery is a public good. All GET endpoints MUST be accessible without authentication. Mutating endpoints REQUIRE authentication whose exact scheme is registry-defined.
7. **One owner per agent** — the account that publishes the first version of an `agent_id` is the only one that can publish later versions of it in that registry.
8. **Minimal search surface** — the REST API mandates a small, interoperable set of filter parameters. Richer full-text or semantic search is a registry extension, not a conformance requirement.

---

## C. Object model

```
RegistryEntry (root)
├── sc_standard        "SC-013" (required)
├── sc_version         string (semver, required)
├── registry_id        UUID — assigned by registry, stable for this (agent_id, agent_version)
├── agent_id           UUID — from the definition (required)
├── agent_version      string (semver) — from the definition (required)
├── published_at       date-time — set by registry on POST
├── updated_at         date-time — set by registry on PATCH and on yank
├── publisher
│   ├── name           string (required)
│   ├── url            URI (required)
│   ├── public_key_url URI — JWK Set for signature verification
│   └── contact        string — abuse/security contact
├── adef_url           URI — where to fetch the definition (required; `aaif_url` is the deprecated name)
├── definition_digest  "sha256:…" — pins the entry to one document (0.2)
├── signatures[]       compact detached JWS over the definition, one per signer (0.2)
├── signature          string | null — deprecated single signature of 0.1
├── tags[]             string[] — free-form topic tags
├── conformance_level  enum — highest ADEF level the definition uses, as the publisher states it
├── required_capabilities[] — copy of agent.required_capabilities[] of the definition
├── acpm_profile_url   URI | null — optional ACPM profile for the agent
├── outcome_summaries[] — pointers to ADEF outcome summaries: the published track record (0.2)
│   ├── url            URI (required)
│   ├── digest         "sha256:…"
│   └── contract_id    string
├── yanked             boolean (default false)
├── yank_reason        string | null
├── license            string — SPDX ID for the definition itself
└── x-*                extension keys (0.2)
```

---

## D. Field dictionary

### Root

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `sc_standard` | `"SC-013"` | ✓ | Literal. Identifies this document as an AREG registry entry. |
| `sc_version` | string (semver) | ✓ | AREG schema version. Current: `0.2.0`. |
| `registry_id` | string (uuid) | ✓ | Stable UUID assigned by the registry at publish time. Never changes. |
| `agent_id` | string (uuid) | ✓ | The `agent_id` of the definition at `adef_url`. MUST match. |
| `agent_version` | string (semver) | ✓ | The `agent.version` of the definition. MUST match. MUST be `MAJOR.MINOR.PATCH` as SemVer 2.0.0 defines it: ASCII digits, no leading zeros. A registry MAY reject a part longer than 18 digits. |
| `published_at` | string (date-time) | ✓ | ISO 8601 UTC timestamp of first publication. Set by the registry; a value in a POST body is ignored. |
| `updated_at` | string (date-time) | | ISO 8601 UTC timestamp of the most recent metadata update or yank. Set by the registry. |

Keys that begin with `x-` are accepted at the root of an entry and of a registry description, in an `outcome_summaries[]` item, and in the `policies` of a registry description. A consumer MUST ignore an `x-` key it does not know. `_comment`, a string, is accepted at the root of both documents and carries no meaning. No other unknown key is valid.

Every AREG document, and every definition a registry digests or verifies, MUST be I-JSON [RFC 7493]: UTF-8, no member name twice in one object, no unpaired surrogates, and numbers that a double holds exactly. Other JSON has no canonical form [RFC 8785], so two implementations could compute different digests for it. A registry rejects such a request body with 400 and such a definition with 422.

The schemas write their patterns as JSON Schema defines them (ECMA-262). Validators that use another regular-expression dialect can accept values the patterns exclude, such as `1.0.0` followed by a newline; an implementation MUST apply the patterns with ECMA-262 semantics, or check those values again.

### publisher

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `publisher.name` | string | ✓ | Human-readable publisher name. |
| `publisher.url` | string (uri) | ✓ | Publisher's canonical URL. |
| `publisher.public_key_url` | string (uri) | | URL of the publisher's JWK Set ([RFC 7517]) with the public keys for `signatures[]`. REQUIRED when the entry is signed. SHOULD have the same origin as `publisher.url`. A PEM public key is accepted only for the deprecated `signature`. |
| `publisher.contact` | string | | Contact email or URI for abuse and security reports. |

### Core resolution fields

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `adef_url` | string (uri) | ✓ (or `aaif_url`) | Resolvable URL of the ADEF agent definition. MUST return a document with matching `agent_id` and `agent.version`. SHOULD be a URL whose content does not change, such as one that contains the version or a tag. |
| `aaif_url` | string (uri) | | **Deprecated** name of `adef_url`, from 0.1. An entry MUST carry `adef_url`, `aaif_url`, or both with the same value. A consumer reads `adef_url` and falls back to `aaif_url`. Producers SHOULD write `adef_url`, and MAY add `aaif_url` for consumers that know only 0.1. |
| `definition_digest` | string | | The definition digest (§F). RECOMMENDED. |
| `signatures[]` | array of string | | Signatures over the definition, each a compact JWS with detached payload (§F). Left out when there is none. |
| `signature` | string or null | | **Deprecated**; use `signatures[]`. The single signature of 0.1, over the canonical JSON of the whole document. Null for unsigned entries. See §F.6. |

### Discovery metadata

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `tags[]` | array of string | | Free-form topic tags. Lowercase hyphenated RECOMMENDED. Used as an OR-filter in `GET /v1/entries?tag=`. |
| `conformance_level` | enum | | The highest ADEF conformance level whose features the definition uses (`Core`, `Tooled`, `Portable`, `Multi-agent`, `Observable`, `Enterprise`, `Stateful`), as stated by the publisher. The definition does not carry this value and a registry does not check it. |
| `required_capabilities[]` | array of string | | Copy of `agent.required_capabilities[]` of the definition, so that a consumer can filter without fetching every definition. When present it MUST hold the same values as the definition. |
| `acpm_profile_url` | string (uri) or null | | URL to an ACPM (SC-014) profile that describes what this agent offers. Null or absent if none is published. |
| `outcome_summaries[]` | array of object | | The published track record of this version: pointers to ADEF outcome summaries (SC-006 §AD). Each has a `url` (required), a `digest` of the summary computed like the definition digest, and the `contract_id` the summary counts. The publisher adds a pointer when a new summary is issued. |

### Lifecycle

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `yanked` | boolean | | If `true`, this entry has been retracted. Consumers MUST NOT use yanked entries for new deployments. Default: `false`. |
| `yank_reason` | string or null | | Human-readable reason for yanking. REQUIRED when `yanked` is `true`; null or absent otherwise. |
| `license` | string | | SPDX identifier for the definition (not the registry entry). SHOULD equal `provenance.license` of the definition when that is set. |

### Registry description

The document a registry serves at `GET /v1/registry`. It conforms to `registry-description.schema.json`.

| Field | Type | Req | Description |
|-------|------|-----|-------------|
| `sc_standard` | `"SC-013"` | ✓ | Literal. |
| `sc_version` | string (semver) | ✓ | The AREG version the registry implements. |
| `name` | string | ✓ | Human-readable name of the registry. |
| `base_url` | string (uri) | ✓ | The base URL of the API, ending in `/v1`. |
| `operator` | object | | `name` (required), `url`, and `contact` for reports about the registry itself. |
| `conformance_level` | enum | ✓ | The highest level of §I the registry claims: `Discover`, `Publish`, `Signed` or `Full`. Self-certified. |
| `signature_algorithms[]` | array of string | | The JWS algorithms the registry verifies when an entry is published. |
| `policies.definition_fetched` | boolean | | The registry fetches the definition at publish time and checks it against the entry. |
| `policies.digest_required` | boolean | | An entry without `definition_digest` is rejected. |
| `policies.signatures_required` | boolean | | An unsigned entry is rejected. |
| `policies.key_origin_checked` | boolean | | `publisher.public_key_url` must have the same origin as `publisher.url`. |
| `authentication_url` | string (uri) | | Where the registry documents how publishers authenticate. |
| `terms_url` | string (uri) | | Terms of use and the registry's policy on review and abuse reports. |

---

## E. REST API

### Base URL

A registry server MUST expose the following endpoints under a stable base URL. This specification uses `{server}` as a placeholder; a registry MUST document its base URL. All paths are relative to `{server}/v1`.

### Content type

All request and response bodies are JSON. Requests that include a body MUST send `Content-Type: application/areg+json` (see §K). A registry MUST accept that type, MAY also accept `application/json`, and answers any other with 415. Responses carry `Content-Type: application/areg+json`.

### Error format

All error responses use:

```json
{ "error": "short_code", "detail": "human-readable explanation" }
```

A registry MAY add members. A registry MUST answer 404 to a path it does not serve and 405 to a method that is not defined for a path.

### Authentication

All GET endpoints MUST be accessible without authentication. Mutating endpoints (POST, PATCH, DELETE) REQUIRE authentication, and a request without valid credentials is answered with 401. The exact authentication mechanism (Bearer token, API key, OAuth 2.0) is registry-defined and out of scope of this specification. A registry MUST document its authentication requirement, and SHOULD give the location of that documentation in `authentication_url` of its registry description.

### GET /v1/registry — the registry description

Returns the registry description (§D): who runs the registry, the conformance level it claims and what it checks when an entry is published. A consumer that queries several registries uses it to decide how much weight an entry from each one carries.

**Response 200:** the registry description object.

### GET /v1/entries — list and search

Returns a paginated list of registry entries. Yanked entries are excluded by default. Entries are ordered by `published_at`, newest first, and by `registry_id` where that is equal, so that pages do not overlap.

**Query parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `tag` | string (repeatable) | Include entries that carry **any** of the supplied tags (OR logic). |
| `capability` | string (repeatable) | Include only entries whose `required_capabilities[]` contains **all** supplied values (AND logic). |
| `conformance_level` | string | Exact match against `conformance_level`. |
| `publisher_url` | string | Exact match against `publisher.url`. |
| `agent_id` | string (uuid) | Every version of one agent. *(0.2)* |
| `definition_digest` | string | The entries that were registered for one exact document. Answers "is this file I have a published agent, and whose?" *(0.2)* |
| `signed` | boolean | `true`: only entries that carry a signature. `false`: only entries that carry none. *(0.2)* |
| `include_yanked` | boolean | If `true`, include yanked entries. Default: `false`. |
| `page` | integer | 1-based page number. Default: `1`. |
| `per_page` | integer | Results per page. Default: `20`. Maximum: `100`. |

**Response 200:**

```json
{
  "entries": [ /* array of registry entry objects */ ],
  "total": 42,
  "page": 1,
  "per_page": 20
}
```

**Response 400:** a value that cannot be used (`per_page` above 100, a page below 1, a boolean that is neither `true` nor `false`), or a parameter the registry does not support.

A registry MAY define further query parameters, for example for full-text search. It MUST answer 400 to a parameter it does not support instead of ignoring it: an ignored filter returns entries the consumer asked to leave out.

### GET /v1/entries/{registry_id} — fetch one entry

Returns a single registry entry by its `registry_id`.

**Response 200:** the registry entry object.
**Response 404:** `{ "error": "not_found", "detail": "..." }`

### GET /v1/resolve/{agent_id} — resolve latest version

Returns the latest non-yanked entry for the given `agent_id`, ordered by `agent_version` (SemVer descending).

**Response 200:** the registry entry object.
**Response 404:** no non-yanked entry exists for this `agent_id`.

### GET /v1/resolve/{agent_id}/{version} — resolve specific version

Returns the entry for a specific `(agent_id, agent_version)` pair.

**Response 200:** the registry entry object.
**Response 404:** no entry exists for this pair.
**Response 410 Gone:** the entry exists but is yanked. Body includes `yank_reason`.

### POST /v1/entries — publish a new entry

Publishes a new registry entry. The publisher MUST supply all required fields except `registry_id`, `published_at`, and `updated_at`. The registry assigns those three and MUST NOT take their values from the request.

The registry MUST validate the entry against `registry-entry.schema.json` before accepting it, and MUST reject an entry that is submitted as yanked.

**Ownership.** The account that publishes the first entry for an `agent_id` owns that agent in the registry. The registry MUST reject a POST for that `agent_id` from any other account with 403. Without this rule anyone could publish a higher version of someone else's agent and have `GET /v1/resolve/{agent_id}` return it. A registry SHOULD tie `publisher.url` to an account in the same way.

**One entry per version.** The registry MUST reject a POST for a `(agent_id, agent_version)` pair that already has an entry, yanked or not, with 409. A yanked version is not free to be used again (§G).

**Checks against the definition.** The registry SHOULD, and at the Signed level MUST, fetch the definition at publish time and reject the request with 422 when:

- the document cannot be fetched or is not JSON;
- its `agent_id` or `agent.version` differs from the entry;
- the entry has a `definition_digest` and it is not the digest of the document;
- the entry has `required_capabilities[]` and it does not hold the same values as `agent.required_capabilities[]` of the document;
- the entry is signed and the signatures are not accepted (§F.4).

A registry that fetched the definition MAY record its digest in `definition_digest` when the publisher left it out. A registry MAY require a digest or a signature from every entry, and says so in its registry description. §J sets limits on the requests a registry makes to publisher-supplied URLs.

**Request body:** a registry entry object (omitting `registry_id`, `published_at`, `updated_at`).
**Response 201:** `{ "registry_id": "...", "published_at": "..." }`
**Response 400:** schema validation failure.
**Response 401:** no valid credentials.
**Response 403:** the `agent_id` belongs to another account.
**Response 409:** an entry for this `(agent_id, agent_version)` already exists.
**Response 422:** the entry does not match the definition, a signature is not accepted, or the registry requires a digest or signature that is missing.

### PATCH /v1/entries/{registry_id} — update metadata

Updates mutable metadata on an existing, non-yanked entry. The body is a JSON object holding the fields to change; a field set to `null` is removed. The following fields MAY be updated: `tags`, `acpm_profile_url`, `outcome_summaries`, `publisher.contact`. Every other field is immutable: in particular `agent_id`, `agent_version`, `adef_url`, `aaif_url`, `definition_digest`, `signatures`, `signature`, `publisher.name`, `publisher.url`, `publisher.public_key_url`, `published_at`. The registry MUST reject a PATCH that attempts to modify an immutable field with 422, sets `updated_at`, and validates the result against the schema.

**Response 200:** the updated registry entry object.
**Response 400:** the result is not a valid entry.
**Response 403:** the requester does not own this entry.
**Response 404:** entry not found.
**Response 409:** entry is yanked; updating a yanked entry is not permitted.
**Response 422:** attempt to modify an immutable field.

### DELETE /v1/entries/{registry_id} — yank

Marks an entry as yanked. The entry is not removed; `yanked` is set to `true`, `yank_reason` is recorded and `updated_at` is set.

**Request body:** `{ "yank_reason": "string" }` — REQUIRED.
**Response 200:** the updated registry entry object (with `yanked: true`).
**Response 400:** no `yank_reason`.
**Response 403:** the requester does not own this entry.
**Response 404:** entry not found.
**Response 409:** entry is already yanked.

---

## F. Digest and signing model

An entry points at a document it does not contain. Two fields tie the two together. `definition_digest` says *which* document was registered. `signatures[]` says *who vouches* for it. Both are OPTIONAL and fully specified; both are taken over the same bytes.

### F.1 The signing payload

The **signing payload** of a definition is the RFC 8785 canonical JSON of the document without its signature fields: `signature` and `signatures` at the root and in `provenance`. If that leaves `provenance` empty, `provenance` is left out as well. This is the payload ADEF defines for its own signatures (SC-006 §AC), so the values below are the same ones ADEF tooling computes.

### F.2 definition_digest

`definition_digest` is `sha256:` followed by the lower-case hexadecimal SHA-256 of the signing payload. It is the value ADEF calls `agent_definition_digest`.

- Because signature fields are left out, a publisher can sign a definition, or add a second signature, after it was registered without changing the digest.
- A consumer that fetches the document at `adef_url` SHOULD compute the digest and compare it with the entry. If they differ, the document is not the one that was registered and MUST NOT be used as that version.
- The digest needs no key. It shows that a document is unchanged since registration. It does not show who wrote it; that is what a signature and the registry's authentication of the publisher are for.

### F.3 signatures[]

Each value in `signatures[]` is a JSON Web Signature [RFC 7515] in compact serialization with a detached payload: `<protected header>..<signature>`, both parts base64url without padding, and nothing between the two dots.

- The payload is the signing payload (F.1). It is not transmitted; the verifier computes it from the document it fetched.
- The protected header MUST contain `alg` and `kid`. It MUST NOT contain `crit` or `b64`.
- Implementations that verify MUST support `alg` `EdDSA` with Ed25519 [RFC 8037] and `ES256` [RFC 7518], and SHOULD support `RS256`, with keys of at least 2048 bits. Implementations that sign SHOULD use `EdDSA`. An implementation MUST NOT accept `none` or a symmetric algorithm.
- A verifier MUST reject an Ed25519 public key of small order (one of the eight points whose multiple by 8 is the neutral element, in any encoding). Under such a key a signature can be made without a private key and verifies for every document; RFC 8032 does not require verifiers to refuse it.
- The publisher publishes the public keys as a JWK Set [RFC 7517] at `publisher.public_key_url`, each key with a `kid`. The URL MUST remain resolvable for as long as the entry is in use.

No signature covers another, so several parties can sign the same definition and each signature stands alone. A definition that carries signatures in its own `provenance.signatures[]` can have them copied into the entry unchanged. The entry then records, immutably, which signatures were presented at publication.

```bash
python -m adef sign   definition.json --key key.jwk          # ADEF tooling: signs the definition
python -m areg sign   definition.json --key key.jwk          # or: prints one signatures[] value
python -m areg check  entry.json --definition definition.json --jwks keys.json
```

### F.4 Verification

1. Fetch the definition from `adef_url` (or `aaif_url`) and compute the signing payload.
2. If the entry has a `definition_digest`, compare it. Stop if it differs.
3. Obtain the publisher's keys (F.5).
4. For each value in `signatures[]`, read `kid` from the protected header, find that key, and verify the JWS over `<protected header>.<base64url(payload)>`.

The signatures are **accepted** when at least one verifies and none fails. A signature whose key is not among the publisher's keys is neither: it may be from a third party whose keys the verifier does not have. A signature that is malformed, or that names a key the verifier has and does not verify under it, fails.

A registry at the Signed level applies this at publish time with the keys at `publisher.public_key_url`, and rejects the entry with 422 when the signatures are not accepted. An unsigned entry is not affected unless the registry requires signatures.

If verification fails, the definition MUST be treated as untrusted regardless of other metadata in the registry entry.

### F.5 Which keys to trust

`publisher.public_key_url` is a statement by whoever held the publisher's account at the registry. A consumer decides whether that is enough:

- A consumer MUST NOT treat a key as the publisher's only because an entry points at it. It SHOULD accept the URL when it has the same origin as a `publisher.url` it already associates with that publisher, or use keys it obtained from the publisher out of band.
- A registry at the Signed level SHOULD reject an entry whose `publisher.public_key_url` does not have the same origin as `publisher.url`, and states in `policies.key_origin_checked` whether it does. Origins are compared after scheme and host are put in lower case and a default port is left out. A registry that checks the origin MUST NOT follow a redirect for the keys to another origin.
- A consumer MUST NOT cache keys indefinitely; it SHOULD re-fetch them at an interval appropriate to its security policy (for example once per day).

### F.6 The single signature of 0.1

AREG 0.1 defined one `signature`: a compact detached JWS over the canonical JSON of the **whole** document at the definition URL, with `ES256` recommended, no required `kid`, and a key published as a JWK Set or as a PEM file. It is deprecated. Implementations that verify MUST still verify it as 0.1 defined it: over the whole document, with the algorithms of F.3. A key matches when it has the `kid` the header names, or when the header or the key names no `kid` and the key fits the algorithm. A PEM key never has a `kid`. Producers SHOULD write `signatures[]`.

The two payloads are the same bytes for a definition that carries no signature fields of its own, which was the usual case under 0.1.

### F.7 Normative constraints

- A registry MUST NOT modify `adef_url`, `aaif_url`, `definition_digest`, `signatures` or `signature` after an entry is published.
- A consumer that requires signed entries MUST reject entries that carry no signature.
- A signature shows that the holder of a key signed exactly these bytes. It does not show that the agent is safe to run.

---

## G. Versioning and yanking semantics

### Versioning

A registry entry identifies one `(agent_id, agent_version)` pair. When an agent is updated:

- A new entry MUST be submitted with the new `agent_version` value, by the account that owns the agent (§E).
- The new entry receives a new `registry_id` assigned by the registry.
- The previous entry (previous `agent_version`) remains in the registry unchanged.
- The `GET /v1/resolve/{agent_id}` endpoint returns the latest non-yanked version (SemVer descending).

The registry_id is the registry's own stable key for one specific entry — it does not change even if metadata is updated via PATCH.

### Yanking

Yanking retracts a specific `(agent_id, agent_version)` entry. It MUST be used when:

- A security vulnerability has been found in the agent definition.
- The document at `adef_url` has been changed in a way that invalidates the registry entry, for example so that it no longer has the registered digest.
- The publisher has withdrawn the version for any reason.

Yanking MUST NOT be reversed by un-setting `yanked`, and a yanked version MUST NOT be published again: the pair would then name two different documents. If a version is inadvertently yanked, the publisher SHOULD publish the definition under a new `agent_version` with a corrective note, or contact the registry operator.

A registry MUST preserve yanked entries. Consumers who store a reference to a specific `registry_id` MUST be able to retrieve it (including its `yank_reason`) for audit purposes.

---

## H. Relationship to SC-006 and SC-014

AREG does not replace either standard:

- **SC-006 (ADEF)**, called AAIF until version 3.5, defines the content of the agent definition that `adef_url` points to. An AREG registry entry carries the `agent_id` and `required_capabilities[]` of the definition to enable search without fetching every definition. AREG takes its digest and its signature format from ADEF §AC, so that one digest and one signature serve the definition, its outcome records and its registry entry. An entry's `outcome_summaries[]` point at ADEF outcome summaries (§AD).
- **SC-014 (ACPM)** provides a capability profile that `acpm_profile_url` MAY point to. ACPM profiles give consumers richer capability, trust, cost, and SLA information than the minimal `conformance_level` and `required_capabilities[]` in the registry entry. An ACPM profile lists the same outcome summaries in its `track_record[]`, with the same digest. Neither AREG nor ACPM requires the other.

```
ADEF (SC-006)         — definition   → What is this agent?
AREG (SC-013)         — registry     → Where do I find it, and is this the document?
ACPM (SC-014)         — profile      → What does it offer?

A registry entry links all three:
  agent_id            ──→  agent_id of the definition
  adef_url            ──→  ADEF definition (SC-006)
  definition_digest   ──→  the same value as ADEF agent_definition_digest
  signatures[]        ──→  the same strings as ADEF provenance.signatures[]
  outcome_summaries[] ──→  ADEF outcome summaries (SC-006 §AD) [optional]
  acpm_profile_url    ──→  ACPM profile (SC-014) [optional]
```

---

## I. Conformance levels (registry implementations)

These levels apply to software that implements an AREG registry server, not to registry entries themselves.

| Level | Requirements |
|-------|-------------|
| **Discover** | Implements `GET /v1/registry`, `GET /v1/entries`, `GET /v1/entries/{id}`, `GET /v1/resolve/{agent_id}`, and `GET /v1/resolve/{agent_id}/{version}`. Serves only entries that are valid against the schema. Returns correct `Content-Type`. Reads `aaif_url` where an entry has no `adef_url`. |
| **Publish** | Discover + implements `POST /v1/entries`, `PATCH /v1/entries/{id}`, `DELETE /v1/entries/{id}`. Enforces authentication on mutating endpoints. Assigns `registry_id` and `published_at` server-side. Enforces one owner per `agent_id` and one entry per `(agent_id, agent_version)`. |
| **Signed** | Publish + fetches the definition on POST and applies every check of §E against it, including the digest. Verifies `signatures[]` and the deprecated `signature` as §F defines, with `EdDSA` and `ES256` at least, and rejects entries whose signatures are not accepted. Follows the limits of §J on the requests it makes. |
| **Full** | Signed + supports all query parameters for `GET /v1/entries` (tag, capability, conformance_level, publisher_url, agent_id, definition_digest, signed, include_yanked, page, per_page). Returns correct pagination metadata in a stable order. |

Levels are cumulative. A **Full** registry satisfies every requirement of **Discover** through **Signed**. Conformance is self-certified; there is no central certifying authority. A registry states its level in its registry description.

The reference registry in `tools/areg/` implements the Full level and is exercised by `tools/test_registry.py`.

---

## J. Security considerations

### Unsigned entries

A registry entry without a signature provides no cryptographic assurance of who wrote the definition. With a `definition_digest` it still shows that the document is the one that was registered; without one it shows nothing. Consumers operating in high-trust environments MUST require a signature and verify it before deploying or executing an agent. Unsigned entries are appropriate for development, experimentation, and low-trust contexts.

### Publisher impersonation and agent takeover

AREG does not define a mechanism for verifying the identity of a publisher beyond what the registry's own authentication provides. A compromised publisher account can publish malicious entries, including a higher version of an agent that consumers resolve by `agent_id`. The ownership rule of §E stops other accounts from doing so; it does not stop the owner's account when it is compromised. Registries SHOULD implement rate limiting, review workflows, and abuse reporting, and consumers that deploy automatically SHOULD resolve a specific version and digest instead of "latest".

### URL redirection and definition mutation

Because AREG entries point to `adef_url` rather than embedding the definition, a publisher who controls the server at that URL can silently substitute a different document after the entry is published. `definition_digest` detects this without any key, and a signature detects it as well. An entry with neither gives no protection, and registries that accept such entries SHOULD document this risk prominently.

### Trust in keys

A signature is worth as much as the verifier's reason to believe the key is the publisher's (§F.5). A key fetched from a URL named in the entry shows only that the signer and the publisher's registry account agree. A registry that checks the origin of `publisher.public_key_url` raises the cost of an attack from taking over an account to also taking over the publisher's web origin.

### Key revocation

AREG does not define a key revocation mechanism beyond the publisher updating the JWK Set at `public_key_url`. A consumer that caches public keys indefinitely is vulnerable to continued reliance on a compromised key. Consumers MUST re-fetch keys at an appropriate interval and MUST NOT trust a signature verified against a key that the publisher has subsequently removed from their JWK Set.

### Algorithm confusion

A verifier MUST take the algorithm from the header only to select among the algorithms it supports, MUST check that the key is of the type that algorithm needs, and MUST NOT accept `none` or an HMAC algorithm, which would let anyone who knows a public key forge a signature.

### Requests made by the registry

A registry that checks a definition at publish time requests URLs chosen by the publisher: `adef_url` and `publisher.public_key_url`. Without limits this lets a publisher make the registry reach hosts inside the registry's own network. A registry that makes such requests MUST accept only `https` URLs, MUST NOT send them to loopback, private, link-local or otherwise non-public addresses, MUST apply the same test to every redirect, and MUST limit the size of the response and the total time it waits for it. It MUST NOT send its own credentials with these requests. Two details matter in practice:

- The name that is checked must be the name that is connected to. A registry SHOULD refuse host names that are not plain ASCII letters, digits, dots and hyphens (no percent-encoding, no user information), because URL libraries do not agree on how to decode them.
- IPv6 addresses can carry an IPv4 address (NAT64 `64:ff9b::/96`, IPv4-compatible `::/96`, 6to4, Teredo). A registry MUST treat those by the IPv4 address they carry, or refuse them.

A registry SHOULD NOT hold a lock that other requests need while it waits for such a request.

### Squatting a publisher URL

The ownership rule protects an `agent_id` and, where the registry applies it, a `publisher.url` from other accounts once they are published. Whoever publishes first wins: an account can register a publisher URL that is not its own before its owner arrives. A registry SHOULD offer a way to settle such a claim, for example by asking the claimant to serve a token from the publisher's origin.

### Track record claims

`outcome_summaries[]` are pointers supplied by the publisher. A registry does not verify them. A summary counts the outcome records its issuer chose to count, and SC-006 §AD.3 lists what a summary does not show. A consumer SHOULD check the digest, the issuer and the signature of a summary before giving it weight.

### Yanked entry misuse

A consumer that caches registry entries locally MUST periodically re-check the live entry to detect yanking. Using a yanked entry for a new deployment after the `yanked` flag has been set is a misuse. Consumers SHOULD treat a 410 Gone response from `GET /v1/resolve/{agent_id}/{version}` as an immediate signal to halt any pending deployment of that version.

### Transport security

All registry endpoints MUST be served over HTTPS (TLS 1.2 or higher). Registries MUST NOT serve entries over plain HTTP. Consumers MUST NOT fetch `adef_url` or `publisher.public_key_url` over plain HTTP when performing verification.

---

## K. IANA considerations

### Media type: application/areg+json

The REST API uses the media type `application/areg+json`. Registration in the standards tree needs the approval of the IESG or of a recognised standards organisation ([RFC 6838], Section 3.1). Until that is given the type is in use by this specification without being registered. The registration that is asked for is:

| Field | Value |
|-------|-------|
| Type name | application |
| Subtype name | areg+json |
| Required parameters | None |
| Optional parameters | None |
| Encoding considerations | Binary (UTF-8 JSON) |
| Security considerations | See §J |
| Interoperability considerations | Instances MUST validate against registry-entry.schema.json v0.1.0 or later |
| Published specification | This document |
| Applications that use this media type | AREG registry clients and servers |
| Fragment identifier considerations | None |
| Additional information | Magic number: none; file extension: `.areg.json`; Macintosh file type code: none |
| Intended usage | COMMON |
| Restrictions on usage | None |
| Author | Bob van Bussel, info@observalytics.com |
| Change controller | Schema Commons (schemacommons.org) |

---

## L. Related work

### A2A Agent Cards

The Agent2Agent (A2A) Protocol, now under Linux Foundation governance, defines an Agent Card — a small JSON structure that an agent server exposes at a well-known URL to advertise its capabilities. Agent Cards are designed for runtime service discovery (connect to this URL and learn what the agent can do right now), whereas AREG registry entries are designed for catalog discovery (search a registry to find agents by capability, publisher, or tag before connecting). The two are complementary: an AREG entry MAY carry the `adef_url` of a definition whose ACPM profile names the agent's A2A Agent Card in `subject.identifiers[]`.

### npm and crates.io registry semantics

AREG's versioning and yanking semantics are directly inspired by the npm and crates.io package registries. Both use the same model: published versions are immutable records; yanking marks a version as retracted without removing it; a "latest" resolution endpoint returns the latest non-yanked version; a name belongs to the account that first published it. AREG adapts this model for AI agent definitions rather than software packages.

### MCP Server Cards and the MCP Registry

MCP Server Cards (SEP-2127) are a static JSON document that describes an MCP server's identity, endpoints and supported protocol versions, found at `<streamable-http-url>/server-card` or through an AI Catalog. They leave out tools, resources and prompts on purpose, because those can differ per user. The MCP Registry is a catalogue of MCP servers, described by a `server.json` document; its documentation describes it as a preview at the time of writing (December 2026).

Both describe and locate **MCP servers**: the tools an agent may use. AREG locates **agent definitions**: the portable description of the agent itself, with its instructions, model requirements, tools and constraints. An agent definition that uses MCP tools names those servers in its own `agent.tools[]`; an ACPM profile of the agent can name a Server Card in `subject.identifiers[]`. The two registries therefore sit side by side, and nothing in AREG duplicates what they hold.

---

## M. Versioning & changelog

| Version | Date | Change |
|---------|------|--------|
| 0.2.0 | 2026-12-15 | Documents must be I-JSON. Small-order Ed25519 keys are refused. SC-006 is now called ADEF: `adef_url`, with `aaif_url` as a deprecated alias. `definition_digest`. `signatures[]`, signed over the same bytes as ADEF and with `EdDSA`; the single `signature` is deprecated. `outcome_summaries[]`. Extension keys. Registry description and `GET /v1/registry`. Filters `agent_id`, `definition_digest`, `signed`; a defined list order. One owner per `agent_id`; a yanked version cannot be published again. Limits on requests a registry makes. A reference registry. Every 0.1.0 entry remains valid. |
| 0.1.0 | 2026-06-25 | Initial proposed standard. Registry entry schema, REST API, signing model (JWS/JCS/JWK), versioning and yanking semantics, conformance levels, IANA media type. |

Entries stay valid across MINOR versions. A registry's conformance claim names the version it was made for: a claim made for 0.1.0 remains true of 0.1.0, and a registry that claims a level for 0.2.0 also meets what 0.2.0 adds at that level (the registry description, ownership, no second publication of a yanked version, the digest, three more filters).

---

## N. FAQ

**Does AREG require ADEF?**
In practice, yes. A registry checks that `agent_id` and `agent.version` of the document match the entry, and the digest and signatures are defined over an ADEF document. A registry does not validate the rest of the document against the ADEF schema.

**My entries say `aaif_url`. Do I have to change them?**
No. An entry with `aaif_url` remains valid, and consumers read it. New entries should use `adef_url`.

**Do I need to sign?**
No. State a `definition_digest` in any case: it costs nothing and lets every consumer see that the document has not changed. Sign when consumers need to know who vouches for the definition.

**I already signed my definition with the ADEF tooling. Do I sign again for the registry?**
No. Copy the strings from `provenance.signatures[]` of the definition into `signatures[]` of the entry.

**Can there be multiple registries?**
Yes. AREG defines no central registry. Any party can run a conforming AREG registry. Consumers can query multiple registries, read each one's registry description, and merge results. Ownership of an `agent_id` is per registry. Future versions of this specification may define a cross-registry federation protocol.

**How do I update a published agent?**
Increment `agent_version` and submit a new POST. The previous version remains in the registry. The `GET /v1/resolve/{agent_id}` endpoint returns the new version as "latest".

**Can I delete an entry entirely?**
No. AREG defines only yanking (soft delete). A hard delete would break consumer caches and audit trails. Registries MAY implement administrative hard deletion as a non-conforming extension, but MUST NOT expose it as the standard DELETE endpoint.

**What algorithm should I use for signing?**
`EdDSA` with Ed25519. Every implementation that verifies supports it, keys and signatures are short, and it is what the ADEF and ACPM tooling produce. `ES256` and `RS256` remain valid where existing key infrastructure requires them.

**Is there a registry I can run?**
`python -m areg serve` starts the reference registry from `tools/areg/`. It implements the whole API and is meant for tests and as a starting point, not for production.

---

## O. References

### Normative references

- **[RFC 2119]** Bradner, S., "Key words for use in RFCs to Indicate Requirement Levels", BCP 14, RFC 2119, 1997.
- **[RFC 8174]** Leiba, B., "Ambiguity of Uppercase vs Lowercase in RFC 2119 Key Words", BCP 14, RFC 8174, 2017.
- **[RFC 7515]** Jones, M., Bradley, J., and N. Sakimura, "JSON Web Signature (JWS)", RFC 7515, 2015.
- **[RFC 7517]** Jones, M., "JSON Web Key (JWK)", RFC 7517, 2015.
- **[RFC 7518]** Jones, M., "JSON Web Algorithms (JWA)", RFC 7518, 2015.
- **[RFC 8037]** Liusvaara, I., "CFRG Elliptic Curve Diffie-Hellman (ECDH) and Signatures in JSON Object Signing and Encryption (JOSE)", RFC 8037, 2017.
- **[RFC 8259]** Bray, T., "The JavaScript Object Notation (JSON) Data Interchange Format", STD 90, RFC 8259, 2017.
- **[RFC 7493]** Bray, T., "The I-JSON Message Format", RFC 7493, 2015.
- **[RFC 8785]** Rundgren, A., Jordan, B., and S. Erdtman, "JSON Canonicalization Scheme (JCS)", RFC 8785, 2020.
- **[RFC 9562]** Davis, K., Peabody, B., and P. Leach, "Universally Unique IDentifiers (UUIDs)", RFC 9562, 2024. (Obsoletes RFC 4122.)
- **[JSON-SCHEMA]** Wright, A., et al., "JSON Schema: A Media Type for Describing JSON Documents", Draft 2020-12.

### Informative references

- **[SC-006]** Schema Commons, "Agent Definition and Exchange Format (ADEF)", https://github.com/Observalytics-SL/adef. Called the Autonomous Agent Interchange Format (AAIF) until version 3.5.
- **[SC-014]** Schema Commons, "Agent Capability and Profile Model (ACPM)", https://github.com/Observalytics-SL/acpm.
- **[RFC 6838]** Freed, N., Klensin, J., and T. Hansen, "Media Type Specifications and Registration Procedures", BCP 13, RFC 6838, 2013.
- **[A2A]** Linux Foundation (Agent2Agent Project), "Agent2Agent Protocol", https://github.com/a2aproject/A2A.
- **[MCP-SERVER-CARD]** Model Context Protocol, "SEP-2127: MCP Server Cards", https://github.com/modelcontextprotocol/ext-server-card.
- **[MCP-REGISTRY]** Model Context Protocol, "The MCP Registry", https://modelcontextprotocol.io/registry/about.

### Author / editor

Edited under the Schema Commons governance model. Contributions are licensed CC BY 4.0 (specification) and Apache 2.0 (tooling, where applicable). To cite, see [CITATION.cff](CITATION.cff).

---
