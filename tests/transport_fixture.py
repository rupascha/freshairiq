"""Fake recorders: the automatic send's view of a fake export, chosen by the production selection after the local position."""
from __future__ import annotations

import json
from typing import Any, Mapping

from custom_components.freshairiq.diagnostic_backlog import line_digest, migrated_progress, select_backlog

NAME = "records.jsonl"


def record_lines(records: Any) -> list[tuple[str, str, int]]:
    """The records as one daily file: ``(name, line, end offset)``."""
    lines, end = [], 0
    for record in records or []:
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        end += len(line.encode("utf-8"))
        lines.append((NAME, line, end))
    return lines


def lines_after(lines: list[tuple[str, str, int]], progress: Any) -> list[tuple[str, str, int]]:
    """Like the recorder: on after the anchored position, else after the first anchor line, else from the start."""
    entry = progress.get(NAME) if isinstance(progress, Mapping) else None
    if not isinstance(entry, Mapping):
        return lines
    anchors = [index for index, (_name, line, end) in enumerate(lines) if line_digest(line) == entry.get("tail")]
    exact = [index for index in anchors if lines[index][2] == entry.get("bytes")]
    return lines[(exact or anchors or [-1])[0] + 1:]


def transport_export(exported: Mapping[str, Any], progress: Any = None, *, ranges: Any = None, skip: Any = (),
                     oldest: Any = None, removals: Any = None, **limits: Any) -> dict[str, Any]:
    document = dict(exported)
    selection = select_backlog(lines_after(record_lines(document.get("records")), progress), compact=lambda record: record,
                               ranges=ranges, skip=skip, **limits)
    document["records"] = selection.pop("records")
    kept = {NAME: progress[NAME]} if isinstance(progress, Mapping) and NAME in progress else {}
    selection["progress"] = {**kept, **selection["progress"]}
    selection["oldest_available_at"] = oldest
    selection["removals"] = list(removals or [])
    document["transport_selection"] = selection
    return document


def transport_migration(exported: Mapping[str, Any], cursor: Any) -> dict[str, Any]:
    return {**migrated_progress(record_lines(exported.get("records")), cursor), "read_errors": 0}
