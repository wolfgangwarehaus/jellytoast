"""Coverage for dev/store_whats_new.py + dev/store_patch_release_notes.py —
the CHANGELOG → Microsoft Store "What's new" pipeline (msstore.yml, ops#3).

The Store submission carries these notes verbatim to users, so the
contract is pinned: version-block extraction, the Windows-audience
curation rule, plain-text rendering, the bullet-boundary length cap, and
casing-tolerant stamping into the submission JSON.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_DEV = Path(__file__).resolve().parent.parent / "dev"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _DEV / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


wn = _load("store_whats_new")
pn = _load("store_patch_release_notes")

_CHANGELOG = """\
# Changelog

## [Unreleased]

- **Future thing.** Not this release.

## [9.9.9] - 2099-01-01

- **Faster everything.** The app is now faster
  on big libraries.
- **AppImage self-updates actually work now.** Linux packaging fix.
- **Better on Windows and macOS.** Cross-platform but Store-relevant.
- **A `code` fix** with a [link](https://example.com) inside.
- **Small stuff.** A pile of tiny fixes nobody needs itemized in a store.
- **Two-sentence entry.** First detail sentence. Second detail sentence
  stays in the changelog.
- A bullet without a bold lead. Its second sentence is dropped.

## [9.9.8] - 2098-01-01

- Old release bullet.
"""


def test_extracts_only_the_requested_block():
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "Faster everything" in text
    assert "Future thing" not in text
    assert "Old release bullet" not in text


def test_drops_non_windows_bullets_keeps_mixed_ones():
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "AppImage" not in text  # Linux packaging — not for the Store listing
    assert "Better on Windows and macOS" in text  # mentions Windows → kept


def test_mac_platform_profile_filters_for_mas():
    text = wn.whats_new(_CHANGELOG, "9.9.9", platform="mac")
    assert "AppImage" not in text
    assert "Better on Windows and macOS" in text  # mentions macOS → kept


def test_default_lines_are_titles_only():
    # Titles only by default (august, 2026-07-06 — settled after trying
    # both: full bullets and title+sentence both read too long in the
    # Store field).
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "• Faster everything" in text
    assert "big libraries" not in text
    assert "• Faster everything." not in text  # no trailing period


def test_detail_mode_appends_first_sentence():
    text = wn.whats_new(_CHANGELOG, "9.9.9", detail=True)
    assert "• Faster everything. The app is now faster on big libraries." in text
    assert "• Two-sentence entry. First detail sentence." in text
    assert "Second detail sentence" not in text


def test_overlong_detail_stays_title_only():
    long_changelog = "## [1.0.0]\n\n- **Tiny title.** " + "y" * 400 + "."
    text = wn.whats_new(long_changelog, "1.0.0", detail=True)
    assert text == "• Tiny title."


def test_generic_catchall_bullets_are_skipped():
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "Small stuff" not in text


def test_boldless_bullet_falls_back_to_first_sentence():
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "• A bullet without a bold lead" in text
    assert "Its second sentence" not in text  # titles-only default
    detailed = wn.whats_new(_CHANGELOG, "9.9.9", detail=True)
    assert "• A bullet without a bold lead. Its second sentence is dropped." in detailed


def test_renders_plain_text_bullets():
    text = wn.whats_new(_CHANGELOG, "9.9.9")
    assert "**" not in text and "`" not in text and "](" not in text
    assert text.startswith("• ")


def test_caps_on_bullet_boundary():
    long_changelog = "## [1.0.0]\n\n" + "\n".join(
        f"- **Item {i} " + "x" * 400 + ".** prose." for i in range(6)
    )
    text = wn.whats_new(long_changelog, "1.0.0")
    assert len(text) <= wn.STORE_LIMIT
    assert text.endswith("x")  # a whole line, not a mid-title cut


def test_missing_version_returns_none():
    assert wn.whats_new(_CHANGELOG, "0.0.1") is None


def test_patch_stamps_camel_and_pascal_casings():
    camel = {"listings": {"en-us": {"baseListing": {"releaseNotes": "old"}}}}
    assert pn.patch(camel, "new") == 1
    assert camel["listings"]["en-us"]["baseListing"]["releaseNotes"] == "new"

    pascal = {"Listings": {"en-us": {"BaseListing": {"ReleaseNotes": "old"}}}}
    assert pn.patch(pascal, "new") == 1
    listing = pascal["Listings"]["en-us"]["BaseListing"]
    assert listing["ReleaseNotes"] == "new"
    assert "releaseNotes" not in listing  # writes back the document's casing


def test_patch_refuses_unknown_shapes():
    assert pn.patch({"nothing": "here"}, "new") == 0


def test_extract_json_strips_ansi_woven_through_payload():
    # 0.1.9 run: spinner escapes landed INSIDE the JSON span and a raw
    # control char sat in a string value ('Invalid control character').
    woven = '\x1b[32mRetrieving\x07\x1b[0m{"listings": {"en\x1b[2K-us":\n {"baseListing": {"description": "line1\x02line2"}}}}'
    d = pn.extract_json(woven)
    assert "en-us" in d["listings"]


def test_extract_json_tolerates_cli_chatter():
    # `msstore submission get` writes status-spinner lines to stdout before
    # the JSON payload (seen live on the 0.1.8 run) — the extractor must
    # find the object anyway, and still take clean JSON as-is.
    wrapped = 'Retrieving Submission...\n✅ done\n{"listings": {"en-us": {"baseListing": {}}}}\n'
    assert "listings" in pn.extract_json(wrapped)
    assert pn.extract_json('{"a": 1}') == {"a": 1}

    import pytest

    with pytest.raises(ValueError):
        pn.extract_json("no json here at all")


def test_mac_only_bullet_stays_off_the_windows_listing():
    # 0.3.0's "The Mac app opens again" says Mac, not macOS, and got through.
    text = (
        "## [1.0.0]\n\n- **The Mac app opens again.** It could stop at start.\n- **Both.** Fine.\n"
    )
    assert wn.whats_new(text, "1.0.0") == "• Both"
    assert "The Mac app opens again" in wn.whats_new(text, "1.0.0", platform="mac")


def _submission(
    status="PendingCommit", notes="old", files=(("jellytoast-9.9.9-store.msix", "PendingUpload"),)
):
    return {
        "Status": status,
        "Listings": {"en-us": {"BaseListing": {"ReleaseNotes": notes}}},
        "ApplicationPackages": [{"FileName": n, "FileStatus": s} for n, s in files],
    }


def test_refuses_the_wrong_submission():
    # `submission get` falls back to the last published one; notes stamped on
    # that (or on a draft without the new package) never reach the Store.
    pkg = "jellytoast-9.9.9-store.msix"
    assert pn.wrong_submission(_submission(), pkg, "PendingCommit") is None
    assert "Published" in pn.wrong_submission(_submission("Published"), pkg, "PendingCommit")
    assert "Certification" in pn.wrong_submission(_submission("Certification"), pkg, "Published")
    old = _submission(files=(("jellytoast-9.9.8-store.msix", "Uploaded"),))
    assert "9.9.8" in pn.wrong_submission(old, pkg, "PendingCommit")
    leaving = _submission(files=((pkg, "PendingDelete"),))
    assert pn.wrong_submission(leaving, pkg, None)
    assert pn.wrong_submission({}, pkg, None) and pn.wrong_submission({}, None, "Published")


def test_verify_reads_what_the_store_has(tmp_path):
    import json

    notes = tmp_path / "notes.txt"
    notes.write_text("• One\n• Two\n", encoding="utf-8")
    sub = tmp_path / "sub.json"

    sub.write_text(json.dumps(_submission(notes="• Old")), encoding="utf-8")
    assert pn.main([str(sub), str(notes), "--verify"]) == 1
    sub.write_text(json.dumps(_submission(notes="• One\r\n• Two")), encoding="utf-8")
    assert pn.main([str(sub), str(notes), "--verify"]) == 0
    sub.write_text(json.dumps({"Status": "Published"}), encoding="utf-8")
    assert pn.main([str(sub), str(notes), "--verify"]) == 1  # no listings: not proof


def test_stamping_a_wrong_submission_writes_nothing(tmp_path):
    import json

    sub, notes, out = tmp_path / "s.json", tmp_path / "n.txt", tmp_path / "o.json"
    sub.write_text(json.dumps(_submission("Published")), encoding="utf-8")
    notes.write_text("• New", encoding="utf-8")
    args = [str(sub), str(notes), str(out), "--package", "jellytoast-9.9.9-store.msix"]
    assert pn.main([*args, "--status", "PendingCommit"]) == 1 and not out.exists()
    assert pn.main([*args, "--status", "Published"]) == 0
    assert pn.carries(json.loads(out.read_text(encoding="utf-8")), "• New")


def test_the_store_job_stamps_after_the_upload():
    # `msstore publish` deletes the waiting draft, so anything stamped before
    # it is lost (0.2.4, 0.2.5 and 0.3.0 shipped the old text that way).
    job = (_DEV.parent / ".github" / "workflows" / "msstore.yml").read_text(encoding="utf-8")
    upload = job.index("run: msstore publish ")
    stamp = job.index("msstore submission updateMetadata $env:STORE_ID")
    submit = job.index("msstore submission publish $env:STORE_ID")
    verify = job.index("whats_new.txt --verify")
    assert upload < stamp < submit < verify
    assert job.count('msstore publish "') == 1
    assert "--noCommit" in job[upload : job.index("\n", upload)]
    # Its reply holds the draft's upload link, and the logs are public.
    assert "| Set-Content updated.json" in job[stamp : job.index("\n", stamp)]
