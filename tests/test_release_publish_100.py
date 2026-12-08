"""v1.0.0 release run #4: the publish step checked and published the release *by tag*.

The owner had already published a release for v1.0.0 (without freshairiq.zip). ``gh release create --draft``
made a second release for the same tag (a draft, printed as ``…/releases/tag/untagged-…``); ``gh release
view v1.0.0`` then read the published release, ``grep -qx freshairiq.zip`` found nothing and the step ended
with exit code 1 – no message, a hidden draft with both assets and a public release without the HACS asset.
When gh's lookup returned the draft instead, ``gh release edit v1.0.0 --draft=false`` still changed the
published release and the step ended green while the draft stayed unpublished.

These tests run the workflow's own publish script with a stand-in for ``gh`` that answers like GitHub's REST
API (release and asset objects as GitHub returns them) and resolves a tag the way gh 2.89 did against a local
copy of the API: ``view`` asks GraphQL ``release(tagName)`` and ``/releases/tags/{tag}`` at the same time and
used either answer (both outcomes seen), ``edit`` changed the release behind ``/releases/tags/{tag}``, which
only knows published releases. ``graphql_prefers_draft`` selects the second outcome.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REPO = "rupascha/freshairiq"
TAG = "v1.0.0"
CLEAN = "FreshAirIQ-v1.0.0-CLEAN.zip"

# the publish step of v1.0.0 (release run #4), unchanged
ORIGINAL_STEP = textwrap.dedent('''\
    VERSION="${GITHUB_REF_NAME#v}"
    SOURCE="release-artifact/FreshAirIQ-release.zip"
    python tools/github_release_gate.py --zip "$SOURCE"
    ASSET="FreshAirIQ-v${VERSION}-CLEAN.zip"
    cp "$SOURCE" "$ASSET"
    cp release-artifact/freshairiq.zip freshairiq.zip
    RELEASE_ASSET="$ASSET"
    gh release create "$GITHUB_REF_NAME" "$RELEASE_ASSET" freshairiq.zip --draft --verify-tag --title "FreshAirIQ $VERSION" --notes-file "docs/releases/RELEASE_NOTES_${VERSION}.md"
    gh release view "$GITHUB_REF_NAME" --json assets --jq '.assets[].name' > draft-assets.txt
    grep -qx freshairiq.zip draft-assets.txt
    grep -qxF "$ASSET" draft-assets.txt
    gh release edit "$GITHUB_REF_NAME" --draft=false
''')

FAKE_GH = r'''#!PYTHON
import hashlib, json, os, re, sys
STATE = os.environ["FAKE_GH_STATE"]
API = "https://api.github.com"
REPO = "rupascha/freshairiq"
st = json.load(open(STATE))
st.setdefault("calls", []).append(sys.argv[1:])

def save():
    json.dump(st, open(STATE, "w"), indent=1)

def release_json(r, reads=False):
    if reads and st.get("starter_reads", 0) > 0:
        st["starter_reads"] -= 1
        state = "starter"
    else:
        state = None
    tag = r["tag_name"]
    path = f"untagged-{r['id']:020x}" if r["draft"] else tag
    return {"url": f"{API}/repos/{REPO}/releases/{r['id']}", "assets_url": f"{API}/repos/{REPO}/releases/{r['id']}/assets",
            "upload_url": f"https://uploads.github.com/repos/{REPO}/releases/{r['id']}/assets{{?name,label}}",
            "html_url": f"https://github.com/{REPO}/releases/tag/{path}", "id": r["id"], "node_id": f"RE_kwDO{r['id']}",
            "author": {"login": r.get("author", "github-actions[bot]"), "id": 41898282, "type": "Bot"},
            "tag_name": tag, "target_commitish": "main", "name": r.get("name", ""), "draft": r["draft"], "immutable": False,
            "prerelease": False, "created_at": "2026-12-02T13:20:00Z", "updated_at": "2026-12-02T13:20:00Z",
            "published_at": None if r["draft"] else "2026-12-02T13:39:00Z", "body": r.get("body", ""),
            "tarball_url": None if r["draft"] else f"{API}/repos/{REPO}/tarball/{tag}",
            "zipball_url": None if r["draft"] else f"{API}/repos/{REPO}/zipball/{tag}",
            "assets": [{"url": f"{API}/repos/{REPO}/releases/assets/{a['id']}", "id": a["id"], "node_id": f"RA_{a['id']}",
                        "name": a["name"], "label": "", "uploader": {"login": "github-actions[bot]"},
                        "content_type": "application/zip", "state": state or a.get("state", "uploaded"), "size": a["size"],
                        "digest": a.get("digest"), "download_count": 0, "created_at": "2026-12-02T13:20:05Z",
                        "updated_at": "2026-12-02T13:20:06Z",
                        "browser_download_url": f"https://github.com/{REPO}/releases/download/{tag}/{a['name']}"}
                       for a in r["assets"]]}

def by_id(rid):
    return next((r for r in st["releases"] if r["id"] == rid), None)

def published(tag):
    return next((r for r in st["releases"] if r["tag_name"] == tag and not r["draft"]), None)

def graphql_release(tag):
    hits = [r for r in st["releases"] if r["tag_name"] == tag]
    hits.sort(key=lambda r: (not r["draft"]) if st.get("graphql_prefers_draft") else r["draft"])
    return hits[0] if hits else None

def fail(msg, code=1):
    save(); print(msg, file=sys.stderr); sys.exit(code)

def fault(method, path):
    for f in st.get("faults", []):
        if f["method"] == method and re.search(f["path"], path) and f["times"] != 0:
            f["times"] -= 1
            return f["status"]
    return None

def out(status, body):
    save()
    reason = {200: "OK", 201: "Created", 403: "Forbidden", 404: "Not Found", 422: "Unprocessable Entity", 500: "Internal Server Error", 502: "Bad Gateway"}.get(status, "")
    if status == 0:
        print("error connecting to api.github.com", file=sys.stderr); sys.exit(1)
    print(f"HTTP/2.0 {status} {reason}\nContent-Type: application/json; charset=utf-8\nX-Github-Api-Version-Selected: 2022-11-28\n")
    print(body if isinstance(body, str) else json.dumps(body))
    sys.exit(0 if status < 400 else 1)

args = sys.argv[1:]
if args[:2] == ["release", "create"]:
    tag = args[2]
    files = []
    i = 3
    while i < len(args) and not args[i].startswith("--"):
        files.append(args[i]); i += 1
    if "--verify-tag" in args and tag not in st["tags"]:
        fail(f"tag {tag} doesn't exist in the repo, aborting due to --verify-tag flag")
    if "--draft" not in args:
        fail("this stand-in only creates drafts")
    rid = max([r["id"] for r in st["releases"]] + [300000000]) + 1
    rel = {"id": rid, "tag_name": tag, "draft": True, "assets": []}
    st["releases"].append(rel)
    st["hidden_from"] = rid
    for f in files:
        data = open(f, "rb").read()
        if st.get("fail_upload") == os.path.basename(f):
            fail(f"failed to upload {os.path.basename(f)}: HTTP 502: Bad Gateway (https://uploads.github.com/...)")
        name = st.get("rename_upload", {}).get(os.path.basename(f), os.path.basename(f))
        size = len(data) - st.get("truncate", {}).get(name, 0)
        rel["assets"].append({"id": rid * 10 + len(rel["assets"]), "name": name, "size": size,
                              "digest": "sha256:" + "0" * 64 if st.get("bad_digest") == name else "sha256:" + hashlib.sha256(data[:size]).hexdigest()})
    save()
    print(release_json(rel)["html_url"])
    sys.exit(0)
if args[:2] == ["release", "view"]:
    hit = graphql_release(args[2])
    rel = hit if hit and hit["draft"] else published(args[2])
    if rel is None:
        fail("release not found")
    save()
    print("\n".join(a["name"] for a in rel["assets"]))
    sys.exit(0)
if args[:2] == ["release", "edit"]:
    rel = published(args[2]) or graphql_release(args[2])
    if rel is None:
        fail("release not found")
    if "--draft=false" in args:
        if rel["draft"] and published(args[2]):
            fail("HTTP 422: Validation Failed (tag_name already_exists)")
        rel["draft"] = False
    save()
    print(release_json(rel)["html_url"])
    sys.exit(0)
if args[:2] == ["api", "-i"]:
    method = args[args.index("-X") + 1]
    path = next(a for a in args if a.startswith("repos/"))[len(f"repos/{REPO}/"):]
    fields = [args[i + 1] for i, a in enumerate(args) if a == "-F"]
    f = fault(method, path)
    if f is not None:
        out(f, {"message": "fault"} if f else "")
    if st.get("raw_answer"):
        out(200, st["raw_answer"])
    m = re.fullmatch(r"releases/tags/(.+)", path)
    if m and method == "GET":
        rel = published(m.group(1))
        out(200, release_json(rel)) if rel else out(404, {"message": "Not Found", "documentation_url": "https://docs.github.com/rest/releases/releases#get-a-release-by-tag-name", "status": "404"})
    m = re.fullmatch(r"releases\?per_page=(\d+)&page=(\d+)", path)
    if m and method == "GET":
        rels = sorted(st["releases"], key=lambda r: -r["id"])
        if st.get("hidden_lists", 0) > 0:
            st["hidden_lists"] -= 1
            rels = [r for r in rels if r["id"] != st.get("hidden_from")]
        n, p = int(m.group(1)), int(m.group(2))
        out(200, [release_json(r) for r in rels[(p - 1) * n:p * n]])
    m = re.fullmatch(r"releases/(\d+)", path)
    if m:
        rel = by_id(int(m.group(1)))
        if rel is None:
            out(404, {"message": "Not Found", "status": "404"})
        if method == "GET":
            out(200, release_json(rel, reads=True))
        if method == "PATCH":
            if st.get("publish_by_hand_before_patch"):
                st["releases"].append({"id": 1, "tag_name": rel["tag_name"], "draft": False, "author": "rupascha", "assets": []})
            if "draft=false" in fields:
                if published(rel["tag_name"]) and rel["draft"]:
                    out(422, {"message": "Validation Failed", "errors": [{"resource": "Release", "code": "already_exists", "field": "tag_name"}], "status": "422"})
                rel["draft"] = False
            out(200, release_json(rel))
    out(404, {"message": "Not Found", "status": "404"})
fail(f"stand-in gh: unsupported call {args}", 2)
'''


def _published_by_owner(assets=(CLEAN,)):
    return {"id": 270000001, "tag_name": TAG, "draft": False, "author": "rupascha",
            "assets": [{"id": 9000 + i, "name": n, "size": 300, "digest": None} for i, n in enumerate(assets)]}


def _publish_step() -> str:
    wf = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["publish"]["steps"] if s.get("name") == "Draft release with both assets, verify, publish")
    assert step["shell"] == "bash" and step["env"] == {"GH_TOKEN": "${{ github.token }}"}
    return step["run"]


def _run(tmp_path: Path, script: str, state: dict, shell=("bash", "--noprofile", "--norc", "-e")):
    work, bin_dir = tmp_path / "work", tmp_path / "bin"
    (work / "release-artifact").mkdir(parents=True)
    (work / "docs/releases").mkdir(parents=True)
    (work / "tools").mkdir()
    bin_dir.mkdir()
    (work / "release-artifact/FreshAirIQ-release.zip").write_bytes(b"C" * 300)
    (work / "release-artifact/freshairiq.zip").write_bytes(b"H" * 200)
    (work / "docs/releases/RELEASE_NOTES_1.0.0.md").write_text("notes", encoding="utf-8")
    (work / "tools/github_release_gate.py").write_text("print('GitHub/HACS release gate: PASS (FreshAirIQ 1.0.0)')\n", encoding="utf-8")
    shutil.copy(ROOT / "tools/release_publish.py", work / "tools/release_publish.py")
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH.replace("#!PYTHON", f"#!{sys.executable}"), encoding="utf-8")
    gh.chmod(0o755)
    (bin_dir / "python").symlink_to(sys.executable)
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"tags": [TAG], **state}), encoding="utf-8")
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "GITHUB_REF_NAME": TAG, "GITHUB_REPOSITORY": REPO, "GH_TOKEN": "test",
           "FAKE_GH_STATE": str(state_file), "RELEASE_PUBLISH_DELAY": "0", "HOME": str(tmp_path)}
    script_file = tmp_path / "step.sh"
    script_file.write_text(script, encoding="utf-8")
    run = subprocess.run([*shell, str(script_file)], cwd=work, env=env, text=True, capture_output=True, timeout=120)
    final = json.loads(state_file.read_text(encoding="utf-8"))
    return run, final


def _rel(final, rid):
    return next(r for r in final["releases"] if r["id"] == rid)


def _drafts(final):
    return [r for r in final["releases"] if r["draft"]]


# --- the failure of v1.0.0, reproduced with the unchanged step -------------------------------------------------

def test_unchanged_step_fails_silently_when_the_tag_is_already_published(tmp_path):
    run, final = _run(tmp_path, ORIGINAL_STEP, {"releases": [_published_by_owner()]}, shell=("bash", "-e"))
    assert run.returncode == 1
    assert "PASS (FreshAirIQ 1.0.0)" in run.stdout and "/releases/tag/untagged-" in run.stdout   # the log of run #4
    assert run.stderr == ""                                                                       # grep -q: no message
    public = _rel(final, 270000001)
    assert [a["name"] for a in public["assets"]] == [CLEAN]                                       # no freshairiq.zip
    (draft,) = _drafts(final)
    assert sorted(a["name"] for a in draft["assets"]) == sorted([CLEAN, "freshairiq.zip"])        # complete, but hidden


def test_unchanged_step_reports_success_although_nothing_was_published(tmp_path):
    run, final = _run(tmp_path, ORIGINAL_STEP, {"releases": [_published_by_owner()], "graphql_prefers_draft": True}, shell=("bash", "-e"))
    assert run.returncode == 0                                                                    # green …
    assert len(_drafts(final)) == 1                                                               # … but the draft stayed a draft
    assert ["release", "edit", TAG, "--draft=false"] in final["calls"]                            # edit went to the tag's published release


# --- the step now ------------------------------------------------------------------------------------------------

def test_a_new_tag_is_drafted_checked_and_published_by_its_id(tmp_path):
    run, final = _run(tmp_path, _publish_step(), {"releases": []})
    assert run.returncode == 0, run.stderr
    (rel,) = final["releases"]
    assert not rel["draft"] and sorted(a["name"] for a in rel["assets"]) == sorted([CLEAN, "freshairiq.zip"])
    assert "published https://github.com/rupascha/freshairiq/releases/tag/v1.0.0" in run.stdout
    patches = [c for c in final["calls"] if "PATCH" in c]
    assert patches == [["api", "-i", "-X", "PATCH", f"repos/{REPO}/releases/{rel['id']}", "-F", "draft=false"]]
    assert not any(c[:2] in (["release", "view"], ["release", "edit"]) for c in final["calls"])


def test_a_published_release_of_the_tag_stops_the_step_before_anything_is_created(tmp_path):
    before = _published_by_owner()
    run, final = _run(tmp_path, _publish_step(), {"releases": [before]})
    assert run.returncode == 1
    assert "v1.0.0 is already published as release 270000001 by rupascha (FreshAirIQ-v1.0.0-CLEAN.zip)" in run.stderr
    assert "::error title=Release not published::" in run.stderr
    assert final["releases"] == [before]                                                          # untouched, no new draft
    assert not any("PATCH" in c or c[:2] == ["release", "create"] for c in final["calls"])


def test_an_older_draft_of_a_failed_attempt_is_left_alone_and_the_new_one_is_published(tmp_path):
    old = {"id": 280000000, "tag_name": TAG, "draft": True, "assets": [{"id": 1, "name": CLEAN, "size": 300, "digest": None}]}
    run, final = _run(tmp_path, _publish_step(), {"releases": [old]})
    assert run.returncode == 0, run.stderr
    assert "older draft for v1.0.0 left as it is: release 280000000" in run.stderr
    assert _rel(final, 280000000) == old
    new = [r for r in final["releases"] if r["id"] != 280000000][0]
    assert not new["draft"] and len(new["assets"]) == 2


@pytest.mark.parametrize("state, message", [
    ({"fail_upload": "freshairiq.zip"}, "failed to upload freshairiq.zip"),
    ({"rename_upload": {"freshairiq.zip": "freshairiq (1).zip"}}, "freshairiq.zip: 0 assets with this name"),
    ({"truncate": {"freshairiq.zip": 17}}, "freshairiq.zip: 183 bytes on GitHub, 200 built"),
    ({"starter_reads": 99}, "upload state 'starter'"),
])
def test_an_incomplete_draft_is_never_published(tmp_path, state, message):
    run, final = _run(tmp_path, _publish_step(), {"releases": [], **state})
    assert run.returncode != 0 and message in run.stderr
    assert all(r["draft"] for r in final["releases"])
    assert not any("PATCH" in c for c in final["calls"])


def test_a_different_sha256_on_github_stops_the_step(tmp_path):
    run, final = _run(tmp_path, _publish_step(), {"releases": [], "bad_digest": "freshairiq.zip"})
    assert run.returncode != 0 and "freshairiq.zip: SHA-256 on GitHub differs from the built file" in run.stderr
    assert "bytes on GitHub" not in run.stderr                                                    # same size, other content
    assert all(r["draft"] for r in final["releases"])


def test_late_listing_late_upload_state_and_temporary_errors_are_waited_for_a_few_times(tmp_path):
    state = {"releases": [], "hidden_lists": 2, "starter_reads": 2,
             "faults": [{"method": "GET", "path": r"^releases/tags/", "status": 502, "times": 2},
                        {"method": "PATCH", "path": r"^releases/\d+$", "status": 0, "times": 1}]}
    run, final = _run(tmp_path, _publish_step(), state)
    assert run.returncode == 0, run.stderr
    assert "not listed yet" in run.stderr and "trying again" in run.stderr and "upload state 'starter'" in run.stderr
    assert not final["releases"][0]["draft"]


def test_persistent_errors_missing_rights_and_odd_answers_stop_without_publishing(tmp_path):
    for i, (state, message) in enumerate([
        ({"faults": [{"method": "PATCH", "path": r"^releases/\d+$", "status": 500, "times": -1}]}, "no usable answer from GitHub after 4 attempts (HTTP 500)"),
        ({"faults": [{"method": "GET", "path": r"^releases/tags/", "status": 403, "times": -1}]}, "HTTP 403 – the workflow token may not read or write releases"),
        ({"faults": [{"method": "GET", "path": r"^releases/\d+$", "status": 0, "times": -1}]}, "error connecting to api.github.com"),
        ({"raw_answer": "{}"}, "unexpected answer from GitHub"),
        ({"raw_answer": "<html>"}, "answer that is not JSON"),
    ]):
        run, final = _run(tmp_path / str(i), _publish_step(), {"releases": [], **state})
        assert run.returncode != 0 and message in run.stderr, (state, run.stderr)
        assert all(r["draft"] for r in final["releases"]), state


def test_a_release_published_by_hand_meanwhile_is_not_touched(tmp_path):
    state = {"releases": [], "publish_by_hand_before_patch": True}
    run, final = _run(tmp_path, _publish_step(), state)
    assert run.returncode != 0 and "HTTP 422" in run.stderr
    assert _rel(final, 1)["assets"] == [] and not _rel(final, 1)["draft"]
    assert len(_drafts(final)) == 1


def test_the_publish_step_uses_strict_bash_and_no_lookup_by_tag():
    run = _publish_step()
    assert run.startswith("set -euo pipefail\n")
    assert "gh release view" not in run and "gh release edit" not in run
    assert run.index("release_publish.py check-tag") < run.index("gh release create") < run.index("release_publish.py draft-id") \
        < run.index("release_publish.py assets") < run.index("grep -qx freshairiq.zip") < run.index("release_publish.py publish")
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs["filename"] == "freshairiq.zip" and "freshairiq.zip" in run.split("release_publish.py publish", 1)[1]
    assert os.access(ROOT / "tools/release_publish.py", os.R_OK)
