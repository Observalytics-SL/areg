# SC-013 AREG — Abstract

**Standard:** SC-013 · **Full name:** Agent Registry
**Acronym:** AREG · **Version:** 0.2.0 · **Status:** Proposed
**License:** CC BY 4.0 · **Date:** December 2026
**Repository:** https://github.com/Observalytics-SL/areg
**Schema:** https://schemacommons.org/SC-013/registry-entry.schema.json
**Namespace:** https://schemacommons.org/SC-013/vocab#

---

## One-paragraph abstract (for directories, registries, and citations)

The Agent Registry (AREG, SC-013) is an open, vendor-neutral specification for publishing, discovering, and resolving artificial intelligence agent definitions. An AREG registry entry is a lightweight metadata document that records where a specific version of an agent definition can be fetched, who published it, which exact document it is, and who vouches for it — without re-hosting the definition itself. AREG also defines a REST API that conforming registry servers implement to expose search, resolution, and publication endpoints. It composes with the Agent Definition and Exchange Format (ADEF, SC-006; called AAIF until version 3.5), which defines the content a registry entry points to, and the Agent Capability and Profile Model (ACPM, SC-014), which a registry entry may optionally reference for richer capability, trust, cost, and SLA information. AREG is part of Schema Commons, a family of open, CC BY 4.0 licensed data standards.

---

## Extended abstract (for conference submission, IETF I-D, or W3C Note)

### Problem

The AI agent ecosystem has standards emerging for how to *run* a portable agent definition (SC-006 ADEF) and, separately, for describing what an agent, platform, tool, or model *offers* (SC-014 ACPM). Neither addresses a third problem: how to *find* an agent in the first place, and how to know that the document found is the one that was published. Today, agent discovery is either hard-coded (a URL baked into client configuration) or built as a proprietary internal catalogue with no shared format.

### Contribution

AREG defines a registry entry document as a JSON Schema (draft 2020-12) object, plus a REST API that registry servers implement:

1. **Entry, not copy** — a registry entry is a pointer-and-metadata record (`agent_id`, `agent_version`, `adef_url`, `publisher`); the authoritative agent definition remains hosted at `adef_url`, not re-hosted by the registry.
2. **Immutability and soft deletes** — once published, an entry's `adef_url`, digest, signatures and `published_at` never change, and a version can be published only once; retraction is modeled as yanking (`yanked: true` + `yank_reason`), which preserves the record for audit rather than deleting it — the same model npm and crates.io use for packages, applied to agent definitions.
3. **Integrity without keys** — `definition_digest`, a SHA-256 over the RFC 8785 canonical JSON of the definition, lets any consumer detect that the document at `adef_url` is not the one that was registered.
4. **One signature for the definition and the entry** — `signatures[]` holds detached JWS (RFC 7515) values over the same bytes ADEF signs, each naming its key, with Ed25519 as the algorithm every verifier supports. A definition signed with ADEF tooling needs no second signature for the registry.
5. **Ownership** — only the account that published an agent's first version can publish later versions, so "resolve latest" cannot be hijacked by another publisher.
6. **A REST API** (§E) covering list/search, single-entry fetch, "resolve latest," publish, metadata update, yank, and a registry description that says what a registry checks — with a minimal, interoperable filter surface so richer search remains a registry extension rather than a conformance requirement.
7. **Track record** — an entry can point at ADEF outcome summaries, which count how often the agent's intended outcome was independently confirmed.
8. **Registry-level, not document-level, conformance** — four cumulative levels (Discover → Publish → Signed → Full, §I) describe what a *registry implementation* supports, distinct from whether an individual entry is valid.

The minimum conformant registry entry requires `sc_standard: "SC-013"`, `sc_version`, `registry_id`, `agent_id`, `agent_version`, `published_at`, `publisher`, and `adef_url`.

### Design rationale

AREG deliberately does not re-host the content it points to: the registry's job is discovery, integrity and authorship, not execution or capability description, both of which are explicitly out of scope and delegated to ADEF and ACPM respectively. This keeps AREG small and lets any party run a conforming registry without needing to also implement an agent runtime. Versioning, yanking and ownership follow package-registry precedent (npm, crates.io) rather than inventing new semantics, on the reasoning that agent definitions are, from a registry's point of view, versioned publishable artifacts much like software packages. The digest and the signature format are ADEF's own, so that one value and one set of keys serve the definition, its outcome records, its ACPM profile and its registry entry.

### Relationship to adjacent standards

AREG does not replace SC-006 (ADEF) or SC-014 (ACPM). ADEF defines what an agent *is*; ACPM defines what it *offers*; AREG defines where to *find* it. A registry entry links all three: `agent_id` matches the ADEF definition, `adef_url` resolves to it, `definition_digest` pins it, and an optional `acpm_profile_url` points to a capability profile. AREG is also deliberately scoped narrower than the Agent2Agent (A2A) Protocol's Agent Card, which is a runtime service-discovery document served by an agent itself rather than a searchable catalog record. MCP Server Cards and the MCP Registry locate MCP servers, the tools an agent may use, where AREG locates agent definitions. See SPECIFICATION.md §L and §H for the full comparison.

### Validation

The schemas are implemented as JSON Schema 2020-12. The repository holds three example entries, checked in CI against copies of the definitions they point at (identity, digest, and for the signed example the signature); conformance fixtures of valid, invalid and semantically invalid entries; and a reference registry that implements the whole REST API, exercised by a test suite covering every endpoint and status code. Signatures made with the ADEF tooling verify in the AREG tooling, and every entry published under 0.1.0 remains valid.

### Status and next steps

AREG 0.2.0 is a **Proposed** standard. The entry schema, REST API, digest and signing model are specified and implemented in reference tooling, but there is no deployed public registry and no external adopter yet. Priority gaps before a stable release: (1) at least one independently operated registry deployed and tested against this specification; (2) a test runner that can be pointed at any registry; (3) cursor-based pagination and federation between registries. Community contributions are invited.

---

## Keywords

AI agents · agent registry · agent discovery · agent portability · digital signatures · JWS · versioning and yanking · JSON Schema · Schema Commons · service discovery

---

## Citation

```bibtex
@techreport{areg-sc013-v0,
  title     = {Agent Registry (AREG) — SC-013 v0.2.0},
  author    = {van Bussel, Bob},
  year      = {2026},
  month     = {December},
  type      = {Proposed Standard},
  institution = {Schema Commons},
  url       = {https://github.com/Observalytics-SL/areg},
  note      = {CC BY 4.0. Schema: registry-entry.schema.json (sc_version 0.2.0)}
}
```

---

## Contact

- **Issues and proposals:** https://github.com/Observalytics-SL/areg/issues
- **Working group:** See CONTRIBUTING.md in the repository
- **General enquiries:** general@observalytics.com
