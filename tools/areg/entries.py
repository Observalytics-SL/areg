"""
areg.entries — check a registry entry (SPECIFICATION §D, §F).

    schema_errors(document)                 what the JSON Schema rejects
    check_entry(entry, definition, keys)    schema, consistency, digest, signatures

`check_entry` needs nothing from the network: the caller hands it the agent
definition, the publisher's keys and any outcome summaries it has fetched.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .jcs import DocumentError, document_digest
from .signing import accepted, verify_entry

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"

# The schema patterns, matched the way JSON Schema means them. Python's `re`
# lets `$` match before a final newline and `\d` match any Unicode digit, so a
# validator built on it accepts "1.0.0\n" or "١.0.0". These are checked again
# here, together with what SemVer 2.0.0 adds: no leading zeros.
SEMVER = re.compile(r"(0|[1-9][0-9]{0,17})\.(0|[1-9][0-9]{0,17})\.(0|[1-9][0-9]{0,17})")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_SCHEMAS: dict[str, Any] = {}


def _validator(name: str):
    if name not in _SCHEMAS:
        try:
            from jsonschema import Draft202012Validator
        except ImportError as error:
            raise SystemExit("Install jsonschema first:  pip install jsonschema") from error
        with (SCHEMA_DIR / f"{name}.schema.json").open(encoding="utf-8") as handle:
            _SCHEMAS[name] = Draft202012Validator(json.load(handle))
    return _SCHEMAS[name]


def schema_name(document: Any) -> str:
    """Which AREG schema a document is meant for."""
    if isinstance(document, dict) and "base_url" in document and "registry_id" not in document:
        return "registry-description"
    return "registry-entry"


def schema_errors(document: Any, name: str | None = None) -> list[str]:
    errors = sorted(_validator(name or schema_name(document)).iter_errors(document),
                    key=lambda e: list(map(str, e.absolute_path)))
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in errors]


def parse_time(value: Any) -> datetime | None:
    """Parse an RFC 3339 timestamp with offset; None if it is not one."""
    if not isinstance(value, str) or len(value) < 20 or value[10] not in "Tt":
        return None
    text = value.upper()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    head, offset = text[:19], text[19:]
    if offset.startswith("."):          # Python < 3.11 accepts only 3 or 6 fractional digits
        digits = len(offset[1:]) - len(offset[1:].lstrip("0123456789"))
        head += "." + offset[1:1 + digits][:6].ljust(6, "0")
        offset = offset[1 + digits:]
    try:
        parsed = datetime.fromisoformat(head + offset)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def is_uuid(value: Any) -> bool:
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value.lower()
    except ValueError:
        return False


def definition_url(entry: dict[str, Any]) -> str | None:
    """`adef_url`, or the deprecated `aaif_url` of AREG 0.1."""
    return entry.get("adef_url") or entry.get("aaif_url")


def is_signed(entry: dict[str, Any]) -> bool:
    return bool(entry.get("signatures")) or entry.get("signature") is not None


def version_key(version: str) -> tuple[int, ...]:
    """Sort key for a version that SEMVER accepts."""
    return tuple(int(part) for part in version.split("."))


def same_id(a: Any, b: Any) -> bool:
    """Two agent ids are the same UUID, whatever the letter case."""
    return isinstance(a, str) and isinstance(b, str) and a.lower() == b.lower()


def normal_url(url: str) -> str:
    """
    A URL reduced for comparison: scheme and host in lower case, the default
    port left out, no trailing slash. Raises ValueError for a URL that has none.
    """
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    if not scheme or not host:
        raise ValueError("not an absolute URL")
    port = parts.port
    netloc = host if ":" not in host else f"[{host}]"
    if port is not None and port != {"https": 443, "http": 80}.get(scheme):
        netloc += f":{port}"
    return f"{scheme}://{netloc}{parts.path.rstrip('/')}"


def origin(url: str) -> str:
    """Scheme, host and port of a URL, as normal_url writes them."""
    parts = urlsplit(normal_url(url))
    return f"{parts.scheme}://{parts.netloc}"


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    signatures: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _urls(entry: dict[str, Any]) -> list[tuple[str, Any]]:
    publisher = entry.get("publisher") if isinstance(entry.get("publisher"), dict) else {}
    found = [("adef_url", entry.get("adef_url")), ("aaif_url", entry.get("aaif_url")),
             ("publisher.url", publisher.get("url")),
             ("publisher.public_key_url", publisher.get("public_key_url")),
             ("acpm_profile_url", entry.get("acpm_profile_url"))]
    for index, item in enumerate(entry.get("outcome_summaries") or []):
        if isinstance(item, dict):
            found.append((f"outcome_summaries/{index}/url", item.get("url")))
    return [(name, value) for name, value in found if value is not None]


def consistency_errors(entry: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Rules the schema cannot express. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    for name in ("registry_id", "agent_id"):
        if name in entry and not is_uuid(entry[name]):
            errors.append(f"{name}: not a UUID")
    for name in ("sc_version", "agent_version"):
        if isinstance(entry.get(name), str) and not SEMVER.fullmatch(entry[name]):
            errors.append(f"{name}: not MAJOR.MINOR.PATCH in ASCII digits without leading zeros")
    digests = [("definition_digest", entry.get("definition_digest"))]
    for index, item in enumerate(entry.get("outcome_summaries") or []):
        if isinstance(item, dict):
            digests.append((f"outcome_summaries/{index}/digest", item.get("digest")))
    for name, value in digests:
        if isinstance(value, str) and not DIGEST.fullmatch(value):
            errors.append(f"{name}: not sha256: and 64 lower-case hex digits")
    times = {}
    for name in ("published_at", "updated_at"):
        if name in entry:
            times[name] = parse_time(entry[name])
            if times[name] is None:
                errors.append(f"{name}: not an RFC 3339 date-time with offset")
    if times.get("published_at") and times.get("updated_at") and times["updated_at"] < times["published_at"]:
        errors.append("updated_at: earlier than published_at")
    for name, value in _urls(entry):
        try:
            parts = urlsplit(value) if isinstance(value, str) else None
            _ = parts and parts.port
        except ValueError:
            parts = None
        if not parts or not parts.scheme or not parts.netloc or not parts.hostname:
            errors.append(f"{name}: not an absolute URL")
        elif parts.scheme != "https" and name != "publisher.url":
            warnings.append(f"{name}: not an https URL; a consumer that verifies will not fetch it")
    if entry.get("adef_url") and entry.get("aaif_url") and entry["adef_url"] != entry["aaif_url"]:
        errors.append("aaif_url: differs from adef_url; the deprecated name must carry the same URL")
    publisher = entry.get("publisher") if isinstance(entry.get("publisher"), dict) else {}
    if is_signed(entry) and not publisher.get("public_key_url"):
        errors.append("publisher.public_key_url: required when the entry is signed")
    if entry.get("yanked") is True and not (isinstance(entry.get("yank_reason"), str) and entry["yank_reason"].strip()):
        errors.append("yank_reason: required when yanked is true")
    if entry.get("yanked") is not True and entry.get("yank_reason") is not None:
        errors.append("yank_reason: set although the entry is not yanked")
    if not entry.get("definition_digest") and "aaif_url" not in entry:
        warnings.append("definition_digest: absent; a consumer cannot tell whether the document changed")
    return errors, warnings


def definition_errors(entry: dict[str, Any], definition: Any) -> tuple[list[str], list[str]]:
    """Compare the entry with the agent definition it points at."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(definition, dict):
        return ["definition: not a JSON object"], warnings
    agent = definition.get("agent") if isinstance(definition.get("agent"), dict) else {}
    if not same_id(definition.get("agent_id"), entry.get("agent_id")):
        errors.append(f"agent_id: the definition says {str(definition.get('agent_id'))[:80]!r}")
    if agent.get("version") != entry.get("agent_version"):
        errors.append(f"agent_version: the definition says {str(agent.get('version'))[:80]!r}")
    try:
        actual = document_digest(definition)
    except DocumentError as error:
        return errors + [f"definition: {error}"], warnings
    digest = entry.get("definition_digest")
    if digest and digest != actual:
        errors.append(f"definition_digest: the document is not the one that was registered (its digest is {actual})")
    if "required_capabilities" in entry:
        declared = agent.get("required_capabilities") or []
        if not isinstance(declared, list) or not all(isinstance(item, str) for item in declared):
            errors.append("required_capabilities: agent.required_capabilities of the definition is not a list of strings")
        elif set(entry["required_capabilities"]) != set(declared):
            errors.append("required_capabilities: not the same values as agent.required_capabilities[] "
                          f"of the definition ({sorted(declared)})")
    provenance = definition.get("provenance") if isinstance(definition.get("provenance"), dict) else {}
    if entry.get("license") and provenance.get("license") and entry["license"] != provenance["license"]:
        warnings.append(f"license: the definition says {provenance['license']!r}")
    return errors, warnings


def summary_errors(entry: dict[str, Any], summaries: dict[str, Any]) -> list[str]:
    """Compare `outcome_summaries[]` with the summaries the caller fetched, keyed by URL."""
    errors: list[str] = []
    for index, pointer in enumerate(entry.get("outcome_summaries") or []):
        summary = summaries.get(pointer.get("url")) if isinstance(pointer, dict) else None
        if not isinstance(summary, dict):
            continue
        where = f"outcome_summaries/{index}"
        if not same_id(summary.get("agent_id"), entry.get("agent_id")):
            errors.append(f"{where}: the summary is about agent {summary.get('agent_id')!r}")
        if summary.get("agent_version") not in (None, entry.get("agent_version")):
            errors.append(f"{where}: the summary is about version {summary.get('agent_version')!r}")
        try:
            actual = document_digest(summary)
        except DocumentError as error:
            errors.append(f"{where}: {error}")
            continue
        if pointer.get("digest") and pointer["digest"] != actual:
            errors.append(f"{where}/digest: the summary is not the one that was listed")
        if pointer.get("contract_id") and pointer["contract_id"] != summary.get("contract_id"):
            errors.append(f"{where}/contract_id: the summary says {summary.get('contract_id')!r}")
    return errors


def check_entry(entry: Any, definition: Any = None, keys: Any = None,
                summaries: dict[str, Any] | None = None) -> Report:
    """
    Check *entry* against the schema and the rules of the specification, and,
    when they are given, against its agent definition, the publisher's keys
    and its outcome summaries. Signatures are verified only if both the
    definition and keys are given; a signed entry whose signatures do not
    pass is an error.
    """
    report = Report(errors=schema_errors(entry, "registry-entry"))
    if report.errors:
        return report
    report.errors, report.warnings = consistency_errors(entry)
    if definition is not None:
        errors, warnings = definition_errors(entry, definition)
        report.errors += errors
        report.warnings += warnings
        if keys is not None and isinstance(definition, dict) and not any(e.startswith("definition:") for e in errors):
            report.signatures = verify_entry(entry, definition, keys)
            if report.signatures and not accepted(report.signatures):
                failed = ", ".join(f"{r['kid'] or 'no kid'}: {r['status']}" for r in report.signatures)
                report.errors.append(f"signatures: not accepted ({failed})")
    if summaries:
        report.errors += summary_errors(entry, summaries)
    return report
