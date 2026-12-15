"""
areg — reference tooling for the Agent Registry (Schema Commons SC-013).

    from areg import check_entry, document_digest, Registry

    python -m areg validate examples/*.json
    python -m areg digest definition.json
    python -m areg check entry.json --definition definition.json --jwks keys.json
    python -m areg serve --port 8013

Run from the `tools/` directory, or with `PYTHONPATH=tools`.
"""
from .entries import Report, check_entry, definition_url, is_signed, schema_errors, schema_name
from .jcs import canonical_json, document_digest, signing_payload, unsigned
from .registry import Registry, make_server, serve
from .signing import SigningError, accepted, generate_key, sign_definition, verify_entry

__version__ = "0.2.0"

__all__ = ["Report", "Registry", "SigningError", "accepted", "canonical_json", "check_entry",
           "definition_url", "document_digest", "generate_key", "is_signed", "make_server",
           "schema_errors", "schema_name", "serve", "sign_definition", "signing_payload",
           "unsigned", "verify_entry"]
