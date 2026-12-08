"""Find, check and publish the release draft of the release workflow – by its ID, never by its tag.

A tag can carry a published release and any number of drafts at the same time. ``gh release view <tag>``
and ``gh release edit <tag>`` resolve the tag to the published release first (GitHub's
``/releases/tags/{tag}`` only knows published releases), so with a release already published for the
tag they read and change that release instead of the new draft (v1.0.0, release run #4).

Every step therefore works on the draft that ``gh release create --draft`` has just made, found by the
URL that command prints:

``check-tag TAG``                 stop when a release for TAG is already published (it is never changed)
``draft-id TAG URL``              the ID of the new draft behind URL (waits a little until it is listed)
``assets ID TAG FILE...``         the draft holds exactly these files, fully uploaded, same size and SHA-256
``publish ID TAG FILE...``        check again, publish this draft and confirm it is the tag's release now

All GitHub calls go through ``gh api`` (``GH_TOKEN``, repository from ``GITHUB_REPOSITORY``). Only
temporary failures (no answer, HTTP 5xx, 429) are retried, a few times; everything else stops with a
message saying what was found and that the published release was not touched.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ATTEMPTS = 4
LISTED_ATTEMPTS = 6
TRANSIENT = {429, 500, 502, 503, 504}


class ReleaseError(Exception):
    pass


def _delay(attempt: int) -> None:
    time.sleep(float(os.environ.get("RELEASE_PUBLISH_DELAY", "5")) * (2 ** attempt))


def _repo() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ReleaseError("GITHUB_REPOSITORY is not set to owner/name")
    return repo


def api(path: str, method: str = "GET", fields: tuple[str, ...] = ()) -> tuple[int, Any]:
    """One GitHub API call: (HTTP status, parsed body). Temporary failures are retried, then raised."""
    cmd = ["gh", "api", "-i", "-X", method, f"repos/{_repo()}/{path}"]
    for field in fields:
        cmd += ["-F", field]
    last = ""
    for attempt in range(ATTEMPTS):
        run = subprocess.run(cmd, text=True, capture_output=True)
        head, _, body = run.stdout.replace("\r\n", "\n").partition("\n\n")
        match = re.match(r"HTTP/\S+ (\d{3})", head)
        status = int(match.group(1)) if match else 0
        if status and status not in TRANSIENT:
            try:
                return status, json.loads(body) if body.strip() else None
            except ValueError:
                raise ReleaseError(f"{method} {path}: HTTP {status} with an answer that is not JSON") from None
        last = f"HTTP {status}" if status else (run.stderr.strip() or f"gh exit code {run.returncode}")
        if attempt + 1 < ATTEMPTS:
            print(f"{method} {path}: {last} – trying again ({attempt + 2}/{ATTEMPTS})", file=sys.stderr)
            _delay(attempt)
    raise ReleaseError(f"{method} {path}: no usable answer from GitHub after {ATTEMPTS} attempts ({last})")


def _ok(status: int, body: Any, what: str) -> Any:
    if status in (401, 403):
        raise ReleaseError(f"{what}: HTTP {status} – the workflow token may not read or write releases (permissions: contents: write)")
    if status != 200:
        message = body.get("message") if isinstance(body, dict) else body
        raise ReleaseError(f"{what}: HTTP {status} ({message})")
    return body


def _release(body: Any, what: str) -> dict[str, Any]:
    if not isinstance(body, dict) or not isinstance(body.get("id"), int) or not isinstance(body.get("assets"), list):
        raise ReleaseError(f"{what}: unexpected answer from GitHub (no release object)")
    return body


def releases() -> list[dict[str, Any]]:
    """All releases including drafts (every page)."""
    found: list[dict[str, Any]] = []
    for page in range(1, 51):
        body = _ok(*api(f"releases?per_page=100&page={page}"), "list releases")
        if not isinstance(body, list):
            raise ReleaseError("list releases: unexpected answer from GitHub (no list)")
        found += body
        if len(body) < 100:
            return found
    raise ReleaseError("list releases: more than 5000 releases")


def published(tag: str) -> dict[str, Any] | None:
    status, body = api(f"releases/tags/{tag}")
    if status == 404:
        return None
    return _release(_ok(status, body, f"release {tag}"), f"release {tag}")


def _describe(rel: dict[str, Any]) -> str:
    names = ", ".join(a.get("name", "?") for a in rel["assets"]) or "no assets"
    return f"release {rel['id']} by {(rel.get('author') or {}).get('login', '?')} ({names})"


def check_tag(tag: str) -> None:
    rel = published(tag)
    if rel is not None:
        raise ReleaseError(f"{tag} is already published as {_describe(rel)}. Nothing was created or changed: a published "
                           f"release is never edited by this workflow. Add missing assets to it by hand or release a new version.")
    drafts = [r for r in releases() if r.get("draft") and r.get("tag_name") == tag]
    for draft in drafts:
        print(f"note: older draft for {tag} left as it is: {_describe(draft)}", file=sys.stderr)


def draft_id(tag: str, url: str) -> int:
    url = (url.strip().splitlines() or [""])[-1].strip()
    if not url.startswith("https://"):
        raise ReleaseError(f"gh release create did not print the draft's URL (got {url!r})")
    for attempt in range(LISTED_ATTEMPTS):
        hits = [r for r in releases() if r.get("html_url") == url]
        if len(hits) == 1:
            rel = hits[0]
            if not rel.get("draft") or rel.get("tag_name") != tag or not isinstance(rel.get("id"), int):
                raise ReleaseError(f"{url} is not a draft for {tag}: draft={rel.get('draft')}, tag={rel.get('tag_name')}")
            return rel["id"]
        if len(hits) > 1:
            raise ReleaseError(f"{url} matches {len(hits)} releases")
        if attempt + 1 < LISTED_ATTEMPTS:
            print(f"draft {url} not listed yet – waiting ({attempt + 2}/{LISTED_ATTEMPTS})", file=sys.stderr)
            _delay(min(attempt, 3))
    raise ReleaseError(f"the new draft {url} is not listed by GitHub")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _asset_problems(rel: dict[str, Any], tag: str, files: list[Path]) -> list[str]:
    problems = []
    if rel.get("tag_name") != tag:
        problems.append(f"release {rel['id']} belongs to {rel.get('tag_name')}, not {tag}")
    names = [a.get("name") for a in rel["assets"]]
    expected = [f.name for f in files]
    for extra in sorted(set(names) - set(expected)):
        problems.append(f"unexpected asset {extra}")
    for path in files:
        hits = [a for a in rel["assets"] if a.get("name") == path.name]
        if len(hits) != 1:
            problems.append(f"{path.name}: {len(hits)} assets with this name")
            continue
        asset = hits[0]
        if asset.get("state") != "uploaded":
            problems.append(f"{path.name}: upload state {asset.get('state')!r}")
        if asset.get("size") != path.stat().st_size:
            problems.append(f"{path.name}: {asset.get('size')} bytes on GitHub, {path.stat().st_size} built")
        digest = asset.get("digest")
        if digest is not None and digest != f"sha256:{_sha256(path)}":
            problems.append(f"{path.name}: SHA-256 on GitHub differs from the built file")
    return problems


def assets(release_id: int, tag: str, files: list[Path], *, want_draft: bool = True) -> list[str]:
    """The draft's assets, checked; waits a little for uploads that are still being processed."""
    for attempt in range(LISTED_ATTEMPTS):
        rel = _release(_ok(*api(f"releases/{release_id}"), f"release {release_id}"), f"release {release_id}")
        if bool(rel.get("draft")) != want_draft:
            raise ReleaseError(f"release {release_id} is {'a draft' if rel.get('draft') else 'published'} – expected the opposite")
        problems = _asset_problems(rel, tag, files)
        if not problems:
            return [a["name"] for a in rel["assets"]]
        pending = all("upload state" in p or "0 assets" in p for p in problems)
        if not pending or attempt + 1 == LISTED_ATTEMPTS:
            raise ReleaseError(f"release {release_id} is not complete: " + "; ".join(problems))
        print(f"release {release_id}: {'; '.join(problems)} – waiting ({attempt + 2}/{LISTED_ATTEMPTS})", file=sys.stderr)
        _delay(min(attempt, 3))
    raise ReleaseError(f"release {release_id} is not complete")


def publish(release_id: int, tag: str, files: list[Path]) -> str:
    assets(release_id, tag, files)
    check_tag(tag)                                     # someone may have published by hand in the meantime
    _ok(*api(f"releases/{release_id}", "PATCH", ("draft=false",)), f"publish release {release_id}")
    final = published(tag)
    if final is None or final["id"] != release_id:
        raise ReleaseError(f"after publishing, {tag} resolves to {'no release' if final is None else _describe(final)}, not to release {release_id}")
    assets(release_id, tag, files, want_draft=False)
    return str(final.get("html_url"))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) == 2 and args[0] == "check-tag":
            check_tag(args[1])
        elif len(args) == 3 and args[0] == "draft-id":
            print(draft_id(args[1], args[2]))
        elif len(args) >= 4 and args[0] in ("assets", "publish") and args[1].isdigit():
            files = [Path(p) for p in args[3:]]
            missing = [str(p) for p in files if not p.is_file()]
            if missing:
                raise ReleaseError(f"built file missing: {', '.join(missing)}")
            if args[0] == "assets":
                print("\n".join(assets(int(args[1]), args[2], files)))
            else:
                print(f"published {publish(int(args[1]), args[2], files)}")
        else:
            print(__doc__.split("\n\n")[2], file=sys.stderr)
            return 2
    except ReleaseError as exc:
        print(f"::error title=Release not published::{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
