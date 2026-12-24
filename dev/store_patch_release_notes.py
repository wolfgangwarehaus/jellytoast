#!/usr/bin/env python3
"""Stamp "What's new" text into a Microsoft Store submission JSON.

Usage:
  store_patch_release_notes.py submission.json whats_new.txt out.json
      [--package FILE] [--status STATUS]
  store_patch_release_notes.py submission.json whats_new.txt --verify

Reads the submission returned by `msstore submission get`, sets the
release-notes field on every language listing, writes the patched JSON
for `msstore submission updateMetadata`. Companion to store_whats_new.py
(see msstore.yml).

The Partner Center submission resource nests notes at
listings.<lang>.baseListing.releaseNotes (camelCase), but the msstore
CLI has round-tripped PascalCase in places — so the walk matches keys
case-insensitively and writes back whatever casing the document already
uses. Exits non-zero if no listings structure is found: the workflow
catches that and falls back to publishing with carried-forward notes
rather than guessing at a shape Partner Center might reject.

`msstore submission get` hands back whatever it finds: the waiting draft,
or else the last PUBLISHED submission. --package and --status make sure
it's the one we mean, so the notes can't land on the wrong release.
--verify changes nothing; it checks that the submission really carries
the text (0.2.4 to 0.3.0 all "stamped" notes that never reached the Store).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _key(d: dict, name: str) -> str | None:
    """The dict's actual key matching `name` case-insensitively."""
    for k in d:
        if k.lower() == name.lower():
            return k
    return None


def _targets(submission: dict) -> list[dict]:
    """The dict that holds the release notes, for every language listing."""
    listings_key = _key(submission, "listings")
    if listings_key is None or not isinstance(submission[listings_key], dict):
        return []
    targets = []
    for listing in submission[listings_key].values():
        if not isinstance(listing, dict):
            continue
        base_key = _key(listing, "baseListing")
        nested = base_key and isinstance(listing[base_key], dict)
        targets.append(listing[base_key] if nested else listing)
    return targets


def patch(submission: dict, notes: str) -> int:
    """Set release notes on every listing; returns how many were stamped."""
    targets = _targets(submission)
    for target in targets:
        target[_key(target, "releaseNotes") or "releaseNotes"] = notes
    return len(targets)


def carries(submission: dict, notes: str) -> bool:
    """Whether every listing has exactly these notes (line endings aside)."""

    def norm(text: object) -> list[str]:
        return [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]

    targets = _targets(submission)
    return bool(targets) and all(
        norm(t.get(_key(t, "releaseNotes") or "")) == norm(notes) for t in targets
    )


def wrong_submission(submission: dict, package: str | None, status: str | None) -> str | None:
    """Why this isn't the submission we want, or None when it is."""
    if status:
        found = submission.get(_key(submission, "status") or "")
        if str(found).lower() != status.lower():
            return f"the submission's status is {found}, not {status}"
    if package:
        packages = submission.get(_key(submission, "applicationPackages") or "") or []
        names = [
            p.get(_key(p, "fileName") or "")
            for p in packages
            if str(p.get(_key(p, "fileStatus") or "")).lower() != "pendingdelete"
        ]
        if package not in names:
            return f"the submission holds {names or 'no package'}, not {package}"
    return None


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|[\x00-\x08\x0b-\x1f]")


def extract_json(raw: str) -> dict:
    """The submission object from `msstore submission get` output.

    The CLI prints the JSON via AnsiConsole with a status spinner on the
    same stream — chatter lines land before the payload (0.1.8 run) and
    spinner ANSI escapes can be woven straight through it (0.1.9 run:
    'Invalid control character' mid-JSON). The workflow sets NO_COLOR
    to suppress them at the source; this strips any survivors and
    parses the outermost brace span with strict=False so a stray
    control char inside a string can't sink the stamping.
    """
    raw = _ANSI.sub("", raw)
    try:
        return json.loads(raw, strict=False)
    except ValueError:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found in the CLI output") from None
        return json.loads(raw[start : end + 1], strict=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stamp or check the Store's What's-new text.")
    ap.add_argument("submission", type=Path)
    ap.add_argument("notes", type=Path)
    ap.add_argument("out", type=Path, nargs="?")
    ap.add_argument("--package", help="refuse unless the submission holds this package")
    ap.add_argument("--status", help="refuse unless the submission has this status")
    ap.add_argument("--verify", action="store_true", help="only check the notes are there")
    args = ap.parse_args(argv)
    if not args.verify and args.out is None:
        ap.error("out is required unless --verify is given")

    submission = extract_json(args.submission.read_text(encoding="utf-8"))
    notes = args.notes.read_text(encoding="utf-8").strip()
    if not notes:
        print("error: empty what's-new text", file=sys.stderr)
        return 1
    wrong = wrong_submission(submission, args.package, args.status)
    if wrong:
        print(f"error: {wrong}", file=sys.stderr)
        return 1
    if args.verify:
        if not carries(submission, notes):
            print("error: the submission does not carry this what's-new text", file=sys.stderr)
            return 1
        print("the submission carries this what's-new text")
        return 0
    stamped = patch(submission, notes)
    if not stamped:
        print(
            "error: no listings structure in the submission JSON — "
            "dump it in the workflow log and adjust this script.",
            file=sys.stderr,
        )
        return 1
    args.out.write_text(json.dumps(submission, indent=2), encoding="utf-8")
    print(f"stamped releaseNotes on {stamped} listing(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
