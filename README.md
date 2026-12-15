# SC-013 · AREG — Agent Registry

[![Schema Commons Standard](assets/schema-commons-badge.svg)](https://github.com/Observalytics-SL) ![Status: Proposed](https://img.shields.io/badge/status-proposed-lightgrey) [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25232359.svg)](https://doi.org/10.5281/zenodo.25232359) [![Cite](https://img.shields.io/badge/cite-CITATION.cff-blue)](CITATION.cff) [![IETF I-D](https://img.shields.io/badge/IETF%20I--D-draft--schemacommons--areg-9cf)](https://datatracker.ietf.org/doc/draft-schemacommons-areg/) [![CI](https://github.com/Observalytics-SL/areg/actions/workflows/validate.yml/badge.svg)](https://github.com/Observalytics-SL/areg/actions/workflows/validate.yml)

> **Publish, discover, and resolve portable agents.** [SC-006 ADEF](https://github.com/Observalytics-SL/adef) (called AAIF until version 3.5) defines how to *run* a portable agent. [SC-014 ACPM](https://github.com/Observalytics-SL/acpm) defines what it *offers*. AREG defines where to *find* it, and how to tell that the document you fetched is the one that was published.

## The problem

An ADEF agent definition is a portable document, but there is no standard way to publish it so that orchestrators, platforms, and teams can find, verify, and fetch it. Every deployment either hard-codes an agent URL or builds a proprietary catalogue. There is no shared vocabulary for expressing what an agent is, who published it, what version it is, whether it has been yanked, or how to verify its authenticity.

## The solution

A registry entry is a lightweight metadata document that records a published agent:

```json
{
  "sc_standard": "SC-013",
  "sc_version": "0.2.0",
  "registry_id": "c3d4e5f6-a7b8-4012-8def-012345678912",
  "agent_id": "d4e5f6a7-0004-4000-8000-000000000004",
  "agent_version": "2.1.0",
  "published_at": "2026-12-14T00:00:00Z",
  "publisher": {
    "name": "Acme Agents",
    "url": "https://agents.acme.example",
    "public_key_url": "https://agents.acme.example/.well-known/jwks.json"
  },
  "adef_url": "https://agents.acme.example/agents/ticket-triage/2.1.0/definition.json",
  "definition_digest": "sha256:a8d178616a746db1e4444947c3daaa98cb287fd599670498385571323fa16570",
  "signatures": ["eyJhbGciOiJFZERTQSIsImtpZCI6Imh0dHBzOi8v…..ofKDGgbogFjU4nRE…"],
  "tags": ["support", "triage"],
  "required_capabilities": ["tool.mcp", "compliance.audit_log"]
}
```

AREG defines the **registry entry schema** and the **REST API** for publishing, discovering, and resolving agents. A registry entry points to a full ADEF definition, pins it with a digest, and optionally carries signatures, an ACPM capability profile and the agent's published track record. Consumers can filter and verify agents without fetching the definition of every candidate.

## New in 0.2

Every 0.1.0 entry is still valid.

- **The ADEF name.** `adef_url` replaces `aaif_url`, which stays as a deprecated alias.
- **`definition_digest`.** Pins an entry to one document. Any consumer can see that the file at `adef_url` was swapped, without keys.
- **One signature for the definition and the entry.** `signatures[]` are signed over the same bytes ADEF signs, with a key id and Ed25519. A definition signed with the ADEF tooling needs no second signature for the registry.
- **Track record.** `outcome_summaries[]` point at ADEF outcome summaries: how often the agent's intended outcome was independently confirmed.
- **Ownership.** Only the account that published an agent can publish its later versions. A yanked version can never be published again.
- **Registry description.** `GET /v1/registry` says who runs a registry, which level it claims and what it checks.
- **Search.** Filters for all versions of an agent, for one exact document by digest, and for signed entries. The list has a defined order.
- **A registry you can run.** A reference implementation of the whole API, with its test suite.

## Status

AREG is a **Proposed standard** — v0.2.0. The schemas are defined and validated, the REST API is specified in [SPECIFICATION.md](SPECIFICATION.md), and [tools/areg/](tools/areg/) holds a reference registry that implements it. Before advancing to Draft, at least one public registry must be deployed and tested against this schema.

This is an early-stage standard with no external adopters yet. If you implement it, you are a founding adopter — open a PR to [ADOPTERS.md](ADOPTERS.md).

To cite AREG, use [`CITATION.cff`](CITATION.cff) or the Zenodo DOI [10.5281/zenodo.25232359](https://doi.org/10.5281/zenodo.25232359), which covers 0.2.0 and later and resolves to the latest version. Zenodo keeps the earlier version as a separate record: 0.1.0 is [10.5281/zenodo.20845322](https://doi.org/10.5281/zenodo.20845322).

## Files

| File | Description |
|------|-------------|
| [SPECIFICATION.md](SPECIFICATION.md) | Full specification: registry entry schema, REST API, digest and signing model, discovery, versioning |
| [ABSTRACT.md](ABSTRACT.md) | Structured abstract for registry submission, IETF I-D, and citation |
| [CONFORMANCE.md](CONFORMANCE.md) | Registry-implementation conformance levels and self-certification |
| [WHITEPAPER.md](WHITEPAPER.md) | Publication essay — the case for a standard agent registry and readiness assessment |
| [schema/registry-entry.schema.json](schema/registry-entry.schema.json) | JSON Schema 2020-12 for a registry entry |
| [schema/registry-description.schema.json](schema/registry-description.schema.json) | JSON Schema 2020-12 for the document at `GET /v1/registry` |
| [context.jsonld](context.jsonld) | JSON-LD context mapping AREG terms to semantic URIs |
| [examples/](examples/) | Three entries (two unsigned with a digest, one signed), a registry description, and the definition and public key the signed entry verifies against |
| [tools/areg/](tools/areg/) | Reference tooling: entry checker, digest, signatures, and the reference registry |
| [tests/conformance/](tests/conformance/) | Valid and invalid entries for testing an implementation |
| [CITATION.cff](CITATION.cff) | Citation metadata |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [ADOPTERS.md](ADOPTERS.md) | Self-service adopter registry |
| [NOTICE](NOTICE) | Copyright and implementation disclaimer |

## Try it

```bash
pip install jsonschema cryptography        # cryptography only for signatures

python tools/validate.py                   # the examples against the schemas
python tools/test_entries.py               # fixtures, digest, signatures
python tools/test_registry.py              # every endpoint of the reference registry

cd tools
python -m areg digest ../examples/definitions/ticket-triage.json
python -m areg check  ../examples/ticket-triage-entry.json \
    --definition ../examples/definitions/ticket-triage.json \
    --jwks ../examples/keys/acme-agents.jwks.json
python -m areg serve --port 8013           # the reference registry; prints a publisher token
curl http://127.0.0.1:8013/v1/registry
```

The reference registry keeps its entries in memory, or in a JSON file with `--store`. It is meant for tests and as a starting point, not for production.

## Relationship to the Schema Commons stack

| Standard | Layer | Question answered |
|----------|-------|-------------------|
| [ADEF — SC-006](https://github.com/Observalytics-SL/adef) | Definition | What *is* this agent? |
| **AREG — SC-013** | **Registry** | **Where do I *find* it, and is this the document?** |
| [ACPM — SC-014](https://github.com/Observalytics-SL/acpm) | Profile | What does it *offer*? |

An AREG registry entry carries the `agent_id` and `required_capabilities[]` of the ADEF definition, its digest and signatures in ADEF's own format, pointers to its ADEF outcome summaries, and an optional `acpm_profile_url`. One digest and one signature format serve all three standards.


*Licensed CC BY 4.0 — part of [Schema Commons](https://github.com/Observalytics-SL).*
