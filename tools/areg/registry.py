"""
areg.registry — a reference registry for the AREG REST API (SPECIFICATION §E).

    registry = Registry(tokens={"secret-token": "acme"}, fetch=guarded_fetch)
    status, body = registry.handle("GET", "/v1/entries", {"tag": ["finance"]})
    serve(registry, port=8013)

It implements every endpoint and every check of the specification, up to the
Full conformance level, in memory with an optional JSON file behind it.
Stored entries are never changed in place: an update stores a new object, so
a response can be written after the lock is released. Publishing fetches the
definition and keys without holding the lock. It is
meant to be read, run in tests and forked. It is not hardened for production:
there is no rate limiting, no review workflow and one process holds all state.

`fetch` is the function the registry uses to get the definition and the
publisher's keys when an entry is published. With `fetch=None` nothing is
fetched and the registry cannot claim more than the Publish level.
"""
from __future__ import annotations

import hmac
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from .entries import (consistency_errors, definition_errors, definition_url, is_signed,
                      normal_url, origin, schema_errors, version_key)
from .jcs import DocumentError, document_digest, loads
from .signing import ALGORITHMS, SigningError, accepted, keys_from_bytes, verify_entry

VERSION = "0.2.0"
MEDIA_TYPE = "application/areg+json"
MAX_BODY = 1 << 20
MUTABLE = ("tags", "acpm_profile_url", "outcome_summaries")
ASSIGNED = ("registry_id", "published_at", "updated_at")
LIST_PARAMETERS = {"tag", "capability", "conformance_level", "publisher_url", "agent_id",
                   "definition_digest", "signed", "include_yanked", "page", "per_page"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra: Any):
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _flag(query: dict[str, list[str]], name: str) -> bool | None:
    if name not in query:
        return None
    value = query[name][-1].lower()
    if value not in ("true", "false"):
        raise ApiError(400, "invalid_parameter", f"{name} must be true or false")
    return value == "true"


def _number(query: dict[str, list[str]], name: str, default: int, maximum: int | None = None) -> int:
    if name not in query:
        return default
    try:
        value = int(query[name][-1])
    except ValueError:
        value = 0
    if value < 1 or (maximum and value > maximum):
        limit = f" and at most {maximum}" if maximum else ""
        raise ApiError(400, "invalid_parameter", f"{name} must be a whole number of at least 1{limit}")
    return value


class Registry:
    def __init__(self, *, tokens: dict[str, str] | None = None,
                 fetch: Callable[[str], bytes] | None = None, store: str | None = None,
                 name: str = "AREG reference registry", base_url: str = "http://localhost:8013/v1",
                 operator: dict[str, str] | None = None, signatures_required: bool = False,
                 digest_required: bool = False, key_origin_checked: bool = True,
                 clock: Callable[[], str] = _now):
        self.tokens = dict(tokens or {})
        self.fetch = fetch
        self.store = store
        self.name, self.base_url, self.operator = name, base_url, operator
        self.signatures_required = signatures_required
        self.digest_required = digest_required
        self.key_origin_checked = key_origin_checked
        self.clock = clock
        self.entries: dict[str, dict[str, Any]] = {}
        self.owners: dict[str, str] = {}            # registry_id -> account
        self.agents: dict[str, str] = {}            # agent_id -> account
        self.publishers: dict[str, str] = {}        # publisher.url -> account
        self._lock = threading.RLock()
        if store and os.path.exists(store):
            with open(store, encoding="utf-8") as handle:
                saved = json.load(handle)
            self.entries, self.owners = saved["entries"], saved["owners"]
            self.agents, self.publishers = saved["agents"], saved["publishers"]

    # ── description ────────────────────────────────────────────────────────

    def description(self) -> dict[str, Any]:
        document: dict[str, Any] = {
            "sc_standard": "SC-013", "sc_version": VERSION, "name": self.name,
            "base_url": self.base_url,
            "conformance_level": "Full" if self.fetch else "Publish",
            "policies": {"definition_fetched": bool(self.fetch),
                         "digest_required": self.digest_required,
                         "signatures_required": self.signatures_required,
                         "key_origin_checked": bool(self.fetch) and self.key_origin_checked},
        }
        if self.operator:
            document["operator"] = self.operator
        if self.fetch:
            document["signature_algorithms"] = list(ALGORITHMS)
        return document

    # ── request handling ───────────────────────────────────────────────────

    def handle(self, method: str, path: str, query: dict[str, list[str]] | None = None,
               headers: dict[str, str] | None = None, body: bytes | None = None) -> tuple[int, Any]:
        """Answer one request. Returns the status code and the JSON value of the response body."""
        headers = {key.lower(): value for key, value in (headers or {}).items()}
        try:
            return self._route(method.upper(), path, query or {}, headers, body)
        except ApiError as error:
            return error.status, {"error": error.code, "detail": error.detail, **error.extra}
        except Exception:  # a bug must not take the connection down with it
            return 500, {"error": "internal_error", "detail": "the registry failed on this request"}

    def _route(self, method, path, query, headers, body) -> tuple[int, Any]:
        parts = [part for part in path.split("/") if part]
        if not parts or parts[0] != "v1":
            raise ApiError(404, "not_found", "the API lives under /v1")
        parts = parts[1:]
        routes: dict[tuple[str, int], dict[str, Callable[..., tuple[int, Any]]]] = {
            ("registry", 1): {"GET": lambda: (200, self.description())},
            ("entries", 1): {"GET": lambda: self._list(query),
                             "POST": lambda: self._publish(headers, body)},
            ("entries", 2): {"GET": lambda: (200, self._entry(parts[1])),
                             "PATCH": lambda: self._update(parts[1], headers, body),
                             "DELETE": lambda: self._yank(parts[1], headers, body)},
            ("resolve", 2): {"GET": lambda: self._resolve(parts[1])},
            ("resolve", 3): {"GET": lambda: self._resolve(parts[1], parts[2])},
        }
        route = routes.get((parts[0], len(parts))) if parts else None
        if route is None:
            raise ApiError(404, "not_found", "no such resource")
        if method not in route:
            raise ApiError(405, "method_not_allowed", f"{method} is not defined for this resource",
                           allow=sorted(route))
        return route[method]()

    def _account(self, headers: dict[str, str]) -> str:
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer" and token:
            for known, account in self.tokens.items():
                if hmac.compare_digest(known.encode(), token.strip().encode()):
                    return account
        raise ApiError(401, "unauthorized", "this request needs a valid bearer token")

    @staticmethod
    def _json(headers: dict[str, str], body: bytes | None) -> dict[str, Any]:
        media = headers.get("content-type", "").split(";")[0].strip().lower()
        if media not in (MEDIA_TYPE, "application/json"):
            raise ApiError(415, "unsupported_media_type", f"send the body as {MEDIA_TYPE}")
        if body is not None and len(body) > MAX_BODY:
            raise ApiError(413, "too_large", f"the body is larger than {MAX_BODY} bytes")
        try:
            value = loads(body or b"")
        except DocumentError as error:
            raise ApiError(400, "invalid_json", f"the body is not I-JSON: {error}") from error
        if not isinstance(value, dict):
            raise ApiError(400, "invalid_json", "the body must be a JSON object")
        return value

    def _entry(self, registry_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self.entries.get(registry_id.lower())
        if entry is None:
            raise ApiError(404, "not_found", "no entry has this registry_id")
        return entry

    def _owned(self, registry_id: str, headers: dict[str, str]) -> dict[str, Any]:
        account = self._account(headers)
        entry = self._entry(registry_id)
        if self.owners[entry["registry_id"]] != account:
            raise ApiError(403, "forbidden", "this entry belongs to another publisher")
        return entry

    def _save(self) -> None:
        """Write the state to the store. Call with the lock held."""
        if not self.store:
            return
        temporary = self.store + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump({"entries": self.entries, "owners": self.owners, "agents": self.agents,
                       "publishers": self.publishers}, handle, indent=2)
        os.replace(temporary, self.store)

    # ── read ───────────────────────────────────────────────────────────────

    def _list(self, query: dict[str, list[str]]) -> tuple[int, Any]:
        unknown = sorted(set(query) - LIST_PARAMETERS)
        if unknown:
            raise ApiError(400, "invalid_parameter", f"unknown parameter: {', '.join(unknown)}")
        page = _number(query, "page", 1)
        per_page = _number(query, "per_page", 20, 100)
        signed, include_yanked = _flag(query, "signed"), _flag(query, "include_yanked")
        with self._lock:
            snapshot = list(self.entries.values())
        found = []
        for entry in snapshot:
            if entry.get("yanked") and not include_yanked:
                continue
            if "tag" in query and not set(query["tag"]) & set(entry.get("tags", [])):
                continue
            if "capability" in query and not set(query["capability"]) <= set(entry.get("required_capabilities", [])):
                continue
            if "conformance_level" in query and entry.get("conformance_level") != query["conformance_level"][-1]:
                continue
            if "publisher_url" in query and entry["publisher"]["url"] != query["publisher_url"][-1]:
                continue
            if "agent_id" in query and entry["agent_id"].lower() != query["agent_id"][-1].lower():
                continue
            if "definition_digest" in query and entry.get("definition_digest") != query["definition_digest"][-1]:
                continue
            if signed is not None and is_signed(entry) != signed:
                continue
            found.append(entry)
        found.sort(key=lambda entry: entry["registry_id"])
        found.sort(key=lambda entry: entry["published_at"], reverse=True)
        start = (page - 1) * per_page
        return 200, {"entries": found[start:start + per_page], "total": len(found),
                     "page": page, "per_page": per_page}

    def _resolve(self, agent_id: str, version: str | None = None) -> tuple[int, Any]:
        with self._lock:
            versions = [entry for entry in self.entries.values() if entry["agent_id"].lower() == agent_id.lower()]
        if version is not None:
            for entry in versions:
                if entry["agent_version"] == version:
                    if entry.get("yanked"):
                        raise ApiError(410, "yanked", "this version was yanked",
                                       yank_reason=entry.get("yank_reason"),
                                       registry_id=entry["registry_id"])
                    return 200, entry
            raise ApiError(404, "not_found", "no entry for this agent_id and version")
        live = [entry for entry in versions if not entry.get("yanked")]
        if not live:
            raise ApiError(404, "not_found", "no entry for this agent_id that is not yanked")
        return 200, max(live, key=lambda entry: version_key(entry["agent_version"]))

    # ── write ──────────────────────────────────────────────────────────────

    def _fetch_json(self, url: str, what: str) -> Any:
        try:
            data = self.fetch(url)
        except Exception as error:  # the fetcher is supplied by the operator
            raise ApiError(422, f"{what}_unavailable", f"could not get the {what} at {url}: {error}") from error
        try:
            return loads(data)
        except DocumentError as error:
            raise ApiError(422, f"{what}_invalid", f"the {what} at {url} is not I-JSON: {error}") from error

    def _check_against_definition(self, entry: dict[str, Any]) -> None:
        definition = self._fetch_json(definition_url(entry), "definition")
        errors, _warnings = definition_errors(entry, definition)
        if errors:
            code = "digest_mismatch" if errors[0].startswith("definition_digest") else "definition_mismatch"
            raise ApiError(422, code, "; ".join(errors))
        entry.setdefault("definition_digest", document_digest(definition))
        if not is_signed(entry):
            return
        key_url = entry["publisher"]["public_key_url"]
        if self.key_origin_checked and origin(entry["publisher"]["url"]) != origin(key_url):
            raise ApiError(422, "key_origin", "publisher.public_key_url must have the same origin "
                                              "as publisher.url")
        try:
            keys = keys_from_bytes(self.fetch(key_url))
        except Exception as error:
            raise ApiError(422, "keys_unavailable", f"could not get the keys at {key_url}: {error}") from error
        try:
            results = verify_entry(entry, definition, keys)
        except SigningError as error:
            raise ApiError(500, "cannot_verify", str(error)) from error
        if not accepted(results):
            detail = ", ".join(f"{r['kid'] or 'no kid'}: {r['status']}" for r in results)
            raise ApiError(422, "signature_invalid",
                           f"no signature verifies under the publisher's keys, or one fails ({detail})")

    def _claim_errors(self, entry: dict[str, Any], account: str) -> None:
        """Ownership and uniqueness. Call with the lock held."""
        agent = entry["agent_id"].lower()
        if self.agents.get(agent, account) != account:
            raise ApiError(403, "forbidden", "this agent_id belongs to another publisher")
        if self.publishers.get(normal_url(entry["publisher"]["url"]), account) != account:
            raise ApiError(403, "forbidden", "this publisher.url belongs to another publisher")
        if any(other["agent_id"].lower() == agent and other["agent_version"] == entry["agent_version"]
               for other in self.entries.values()):
            raise ApiError(409, "conflict", "this agent_id and agent_version are already published")

    def _publish(self, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
        account = self._account(headers)
        entry = self._json(headers, body)
        for name in ASSIGNED:
            entry.pop(name, None)
        if entry.get("yanked") or entry.get("yank_reason") is not None:
            raise ApiError(400, "invalid_entry", "an entry cannot be published as yanked")
        entry["registry_id"] = str(uuid.uuid4())
        entry["published_at"] = self.clock()
        problems = schema_errors(entry, "registry-entry") or consistency_errors(entry)[0]
        if problems:
            raise ApiError(400, "invalid_entry", "; ".join(problems))
        with self._lock:
            self._claim_errors(entry, account)
        if self.signatures_required and not is_signed(entry):
            raise ApiError(422, "signature_required", "this registry accepts signed entries only")
        if self.digest_required and not entry.get("definition_digest"):
            raise ApiError(422, "digest_required", "this registry needs definition_digest")
        if self.fetch:
            self._check_against_definition(entry)   # network: without the lock
        with self._lock:
            self._claim_errors(entry, account)      # again: another request may have won meanwhile
            self.entries[entry["registry_id"]] = entry
            self.owners[entry["registry_id"]] = account
            self.agents[entry["agent_id"].lower()] = account
            self.publishers[normal_url(entry["publisher"]["url"])] = account
            self._save()
        return 201, {"registry_id": entry["registry_id"], "published_at": entry["published_at"]}

    def _update(self, registry_id: str, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
        patch = self._json(headers, body)
        with self._lock:
            return self._apply_update(registry_id, headers, patch)

    def _apply_update(self, registry_id: str, headers: dict[str, str], patch: dict[str, Any]) -> tuple[int, Any]:
        entry = self._owned(registry_id, headers)
        if entry.get("yanked"):
            raise ApiError(409, "conflict", "a yanked entry cannot be updated")
        updated = json.loads(json.dumps(entry))
        for name, value in patch.items():
            if name == "publisher" and isinstance(value, dict):
                for inner, inner_value in value.items():
                    if inner == "contact":
                        updated["publisher"].pop("contact", None)
                        if inner_value is not None:
                            updated["publisher"]["contact"] = inner_value
                    elif inner_value != entry["publisher"].get(inner):
                        raise ApiError(422, "immutable_field", f"publisher.{inner} cannot be changed")
            elif name in MUTABLE:
                updated.pop(name, None)
                if value is not None:
                    updated[name] = value
            elif name not in entry or value != entry[name]:
                raise ApiError(422, "immutable_field", f"{name} cannot be changed")
        updated["updated_at"] = self.clock()
        problems = schema_errors(updated, "registry-entry") or consistency_errors(updated)[0]
        if problems:
            raise ApiError(400, "invalid_entry", "; ".join(problems))
        self.entries[entry["registry_id"]] = updated
        self._save()
        return 200, updated

    def _yank(self, registry_id: str, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
        request = self._json(headers, body)
        with self._lock:
            entry = self._owned(registry_id, headers)
            if entry.get("yanked"):
                raise ApiError(409, "conflict", "the entry is already yanked")
            reason = request.get("yank_reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ApiError(400, "invalid_request", "yank_reason is required")
            yanked = {**entry, "yanked": True, "yank_reason": reason, "updated_at": self.clock()}
            self.entries[entry["registry_id"]] = yanked
            self._save()
        return 200, yanked


# ── HTTP ───────────────────────────────────────────────────────────────────

def _handler(registry: Registry) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "areg-reference/" + VERSION

        def _answer(self) -> None:
            url = urlsplit(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                status, body = 413, {"error": "too_large", "detail": f"the body is larger than {MAX_BODY} bytes"}
                self.close_connection = True
            else:
                status, body = registry.handle(self.command, url.path, parse_qs(url.query),
                                               dict(self.headers.items()),
                                               self.rfile.read(length) if length else None)
            payload = json.dumps(body, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", MEDIA_TYPE)
            self.send_header("Content-Length", str(len(payload)))
            if status == 401:
                self.send_header("WWW-Authenticate", "Bearer")
            if status == 405:
                self.send_header("Allow", ", ".join(body.get("allow", [])))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = do_HEAD = do_OPTIONS = _answer

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    return Handler


def make_server(registry: Registry, host: str = "127.0.0.1", port: int = 8013) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), _handler(registry))


def serve(registry: Registry, host: str = "127.0.0.1", port: int = 8013) -> None:
    server = make_server(registry, host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
