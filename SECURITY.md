# Security Policy — AREG (SC-013)

AREG is a standard for a registry of AI agent definitions: an entry format, a REST API, and a model for pinning and signing the document an entry points at. An entry carries no executable content, but consumers use entries to decide which agent definition to fetch and run. Security is therefore in scope for the **specification** and for the **reference tooling** in `tools/areg/`.

## Reporting a vulnerability

- **Specification weaknesses** (a construct that invites a false sense of assurance, an under-specified MUST, a missing guardrail): open a public issue titled `[security] SC-013: <summary>` so it can be discussed and corrected in the open.
- **Reference tooling** (`tools/areg/`: signature verification, the digest, the fetch guard, the reference registry): report privately to **security@observalytics.com**.

Please include: the affected section, field or file, the version, a minimal reproducing entry, request or scenario, and the impact you observed.

## Threat model (normative text in SPECIFICATION §F and §J)

A registry entry is a pointer with claims attached. What a consumer can rely on depends on which of the optional protections an entry carries and on what the registry checked.

| Threat | What AREG provides | What remains with the consumer or registry |
|--------|--------------------|--------------------------------------------|
| **The document at `adef_url` is swapped after publication** | `definition_digest` pins the entry to one document; a signature does as well. A registry MUST NOT change either after publication. | Compute the digest of what you fetched and compare. An entry with neither digest nor signature gives no protection. |
| **Someone publishes a higher version of another publisher's agent** | A registry MUST accept new versions of an `agent_id` only from the account that published its first version. | The rule is per registry. It does not help when the owner's own account is compromised: resolve a specific version and digest where a deployment is automatic. |
| **A yanked version is replaced by a different document** | A `(agent_id, agent_version)` pair can be published once, yanked or not. | Re-check cached entries; treat 410 as a stop signal. |
| **A signature under a key that is not the publisher's** | Signatures name a key id. A Signed registry verifies them against `publisher.public_key_url` and SHOULD require that URL to share the origin of `publisher.url`. | `public_key_url` is a statement by whoever held the registry account. Decide which origin or which out-of-band keys you trust for a publisher (§F.5). |
| **Forged signature through the algorithm header** | Verifiers MUST NOT accept `none` or a symmetric algorithm, MUST check the key type against the algorithm, and MUST NOT accept `crit` or `b64` headers. | Use a verifier that enforces this. The reference tooling does, and its tests cover each case. |
| **A key that verifies everything** | Verifiers MUST refuse Ed25519 public keys of small order, under which a signature can be made without a private key and verifies for every document. | Use a verifier that enforces this; many Ed25519 libraries do not. The reference tooling does. |
| **A document with two canonical forms** | Documents must be I-JSON, so the digest is the same in every implementation. | Reject `NaN`, duplicate member names and oversized integers before computing a digest. |
| **Compromised signing key** | None beyond the publisher removing the key from its JWK Set. | Re-fetch keys on an interval; do not trust a signature under a key that has been removed. |
| **The registry is used to reach internal hosts** (server-side request forgery) | A registry that fetches publisher-supplied URLs MUST use `https` only, MUST NOT contact non-public addresses, MUST re-check redirects, and MUST limit size and time. | Operators: the reference fetch guard does not pin the address it checked. Put an egress proxy in front of a production registry. The reference fetcher refuses percent-encoded host names, IPv6 addresses that carry IPv4 ones, and redirects to another origin. |
| **Publisher impersonation** | None. Who may publish is decided by the registry's own authentication. | Registries: review, rate limits, abuse reports. Consumers: read the registry description to see what a registry checks. |
| **A flattering track record** | `outcome_summaries[]` carry a digest so a summary cannot be changed unnoticed. | The pointers are the publisher's choice and the registry does not verify them. Check a summary's issuer and signature (SC-006 §AD.3). |
| **An unsafe agent with a valid entry** | None. A valid digest and signature show which document it is and who vouches for it. | Review the definition before running it. Conformance of a registry says nothing about the agents in it. |

## The reference registry

`python -m areg serve` is a reference implementation for tests and as a starting point. It is not hardened for production: it has no rate limiting, no review workflow, bearer tokens in a file, and all state in one process. Reports about it are welcome; "it should not be exposed to the internet as it is" is known.

## Scope

In scope: the schemas, the normative specification, the reference tooling and this repository's examples. Out of scope: third-party registries and clients (report to their maintainers), and the trustworthiness of any agent listed in any registry.

## Disclosure

We follow coordinated disclosure. Reporters acting in good faith will be credited in the advisory unless they request otherwise.
