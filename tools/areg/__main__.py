"""Command line for the AREG reference tooling: python -m areg --help"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from typing import Any

from . import (Registry, SigningError, check_entry, document_digest, generate_key, schema_errors,
               schema_name, serve, sign_definition)
from .fetch import guarded_fetch
from .signing import jwk_set


def _load(path: str) -> Any:
    with (sys.stdin if path == "-" else open(path, encoding="utf-8")) as handle:
        return json.load(handle)


def _validate(args: argparse.Namespace) -> int:
    failed = 0
    for path in args.files:
        document = _load(path)
        errors = schema_errors(document)
        failed += bool(errors)
        print(f"  {'FAIL' if errors else 'PASS'}  {path}  ({schema_name(document)})")
        for error in errors:
            print(f"        {error}")
    return 1 if failed else 0


def _digest(args: argparse.Namespace) -> int:
    print(document_digest(_load(args.definition)))
    return 0


def _keygen(args: argparse.Namespace) -> int:
    private, public = generate_key(args.kid)
    descriptor = os.open(args.private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(private, handle, indent=2)
    keys = {"keys": []}
    if os.path.exists(args.public):
        keys = {"keys": jwk_set(_load(args.public))}
    keys["keys"] = [key for key in keys["keys"] if key.get("kid") != args.kid] + [public]
    with open(args.public, "w", encoding="utf-8") as handle:
        json.dump(keys, handle, indent=2)
    print(f"private key: {args.private} (keep it secret)\npublic JWK Set: {args.public}")
    return 0


def _sign(args: argparse.Namespace) -> int:
    print(sign_definition(_load(args.definition), _load(args.key)))
    return 0


def _check(args: argparse.Namespace) -> int:
    entry = _load(args.entry)
    definition = _load(args.definition) if args.definition else None
    keys = _load(args.jwks) if args.jwks else None
    summaries = {}
    for item in args.summary or []:
        url, _, path = item.partition("=")
        summaries[url] = _load(path)
    report = check_entry(entry, definition, keys, summaries)
    for result in report.signatures:
        print(f"  signature  {result['kid'] or '(no kid)'}  {result['alg']}  {result['status']}")
    for warning in report.warnings:
        print(f"  warning    {warning}")
    for error in report.errors:
        print(f"  error      {error}")
    print("OK" if report.ok else "NOT OK")
    return 0 if report.ok else 1


def _serve(args: argparse.Namespace) -> int:
    if args.tokens:
        tokens = _load(args.tokens)
    else:
        tokens = {secrets.token_urlsafe(24): "local"}
        print(f"publisher token for this run: {next(iter(tokens))}", flush=True)
    registry = Registry(tokens=tokens, fetch=None if args.no_fetch else guarded_fetch,
                        store=args.store, base_url=f"http://{args.host}:{args.port}/v1",
                        signatures_required=args.require_signatures,
                        digest_required=args.require_digest)
    print(f"AREG reference registry on http://{args.host}:{args.port}/v1 "
          f"({registry.description()["conformance_level"]} level; not for production)", flush=True)
    serve(registry, args.host, args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="areg", description="Reference tooling for SC-013 AREG.")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("validate", help="validate entries or registry descriptions against the schema")
    command.add_argument("files", nargs="+")
    command.set_defaults(run=_validate)

    command = commands.add_parser("digest", help="print the definition_digest of an agent definition")
    command.add_argument("definition")
    command.set_defaults(run=_digest)

    command = commands.add_parser("keygen", help="make an Ed25519 key pair")
    command.add_argument("--kid", required=True)
    command.add_argument("--private", required=True, help="file for the private JWK (must not exist)")
    command.add_argument("--public", required=True, help="JWK Set to add the public key to")
    command.set_defaults(run=_keygen)

    command = commands.add_parser("sign", help="print a signatures[] value for an agent definition")
    command.add_argument("definition")
    command.add_argument("--key", required=True, help="private Ed25519 JWK")
    command.set_defaults(run=_sign)

    command = commands.add_parser("check", help="check an entry against its definition, keys and summaries")
    command.add_argument("entry")
    command.add_argument("--definition", help="the agent definition the entry points at")
    command.add_argument("--jwks", help="the publisher's JWK Set")
    command.add_argument("--summary", action="append", metavar="URL=FILE",
                         help="an outcome summary listed in the entry (repeatable)")
    command.set_defaults(run=_check)

    command = commands.add_parser("serve", help="run the reference registry")
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8013)
    command.add_argument("--store", help="JSON file to keep the entries in")
    command.add_argument("--tokens", help="JSON file mapping bearer tokens to publisher accounts")
    command.add_argument("--no-fetch", action="store_true",
                         help="do not fetch definitions and keys at publish time (Publish level)")
    command.add_argument("--require-signatures", action="store_true")
    command.add_argument("--require-digest", action="store_true")
    command.set_defaults(run=_serve)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (SigningError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
