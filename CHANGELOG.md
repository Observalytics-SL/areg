# AREG Changelog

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

- No reference registry implementation — nothing implements §E to run or fork; `tools/validate.py` validates entry documents only.
- No conformance self-certification report schema or `/.well-known` publication convention (see CONFORMANCE.md §3).
- Cursor-based pagination not specified; §E defines `page`/`per_page` only.
- No external adopters — at least one publicly deployed registry must be tested against this schema before advancing to Draft.
