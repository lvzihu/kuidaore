from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, ToolResultBlock, UserMessage, query

from core.agents_config import load_model
from core.settings_store import load_settings, save_settings
from ingestion.browser_ingest import _extract_json_array, _tool_result_text
from ingestion.filters import category_from_detail, is_food_category
from ingestion.mcp_config import (
    chrome_devtools_mcp_server,
    cleanup_chrome_debug,
    require_chrome_debug,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "curation"
TERMINAL_STATUSES = {"saved", "already_saved", "not_japan"}


@dataclass(frozen=True)
class Candidate:
    key: str
    name: str
    category: str


@dataclass
class CandidateResult:
    name: str
    status: str
    address: str | None = None
    error: str | None = None


@dataclass
class CurationProgress:
    source_list: str
    destination_list: str
    candidates: list[Candidate] = field(default_factory=list)
    results: dict[str, CandidateResult] = field(default_factory=dict)


@dataclass
class CurationResult:
    scanned: bool
    total_candidates: int
    saved: int
    already_saved: int
    not_japan: int
    errors: int
    pending: int
    applied: bool

    def summary(self) -> str:
        if not self.scanned:
            return "No candidate-scan checkpoint exists yet. Run curate-japan-list with debug Chrome."
        mode = "Migration" if self.applied else "Read-only scan"
        return (
            f"{mode}: {self.total_candidates} food candidates; "
            f"{self.saved} saved, {self.already_saved} already in the list, "
            f"{self.not_japan} outside Japan, {self.errors} errors, "
            f"{self.pending} pending."
        )


def _slug(value: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in value).strip("-")


def _progress_path(source_list: str, destination_list: str) -> Path:
    return DATA_DIR / f"{_slug(source_list)}--to--{_slug(destination_list)}.json"


def _candidate_key(name: str, category: str) -> str:
    normalized = f"{name.strip().casefold()}|{category.strip().casefold()}"
    return hashlib.sha1(normalized.encode()).hexdigest()


def _load_progress(source_list: str, destination_list: str) -> CurationProgress:
    path = _progress_path(source_list, destination_list)
    if not path.exists():
        return CurationProgress(source_list=source_list, destination_list=destination_list)
    raw = json.loads(path.read_text())
    return CurationProgress(
        source_list=raw["source_list"],
        destination_list=raw["destination_list"],
        candidates=[Candidate(**item) for item in raw.get("candidates", [])],
        results={key: CandidateResult(**item) for key, item in raw.get("results", {}).items()},
    )


def _save_progress(progress: CurationProgress) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "source_list": progress.source_list,
        "destination_list": progress.destination_list,
        "candidates": [asdict(item) for item in progress.candidates],
        "results": {key: asdict(item) for key, item in progress.results.items()},
    }
    _progress_path(progress.source_list, progress.destination_list).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False)
    )


def _options(max_turns: int) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=load_model("ingestion"),
        mcp_servers={"chrome-devtools": chrome_devtools_mcp_server()},
        tools=[],
        strict_mcp_config=True,
        allowed_tools=["mcp__chrome-devtools__navigate", "mcp__chrome-devtools__evaluate"],
        disallowed_tools=["mcp__chrome-devtools__screenshot"],
        permission_mode="bypassPermissions",
        max_turns=max_turns,
        max_buffer_size=10 * 1024 * 1024,
    )


async def _json_arrays_from_query(prompt: str, *, max_turns: int) -> list[list[dict[str, Any]]]:
    arrays: list[list[dict[str, Any]]] = []
    async for message in query(prompt=prompt, options=_options(max_turns)):
        if not isinstance(message, UserMessage) or not isinstance(message.content, list):
            continue
        for block in message.content:
            if not isinstance(block, ToolResultBlock) or block.is_error:
                continue
            try:
                parsed = _extract_json_array(_tool_result_text(block.content))
            except (ValueError, json.JSONDecodeError):
                continue
            if isinstance(parsed, list) and all(isinstance(item, dict) for item in parsed):
                arrays.append(parsed)
    return arrays


async def _scan_candidates(source_list: str) -> list[Candidate]:
    prompt = f"""
This is a read-only task. Navigate to Google Maps and open Saved > Lists >
the list named exactly {source_list!r}. Find the scrollable list container
and scroll it until the number of `button.SMP2wb` rows is unchanged for at
least three checks, waiting about 700ms between scrolls.

Then call evaluate exactly once to return a JSON array containing every row
as {{"name": NAME, "detail": INNER_TEXT}}. NAME is the text of the row's
`.fontHeadlineSmall.rZF81c` child; INNER_TEXT is the row button's innerText.
Return only small JSON-serializable values. Do not click a place, save,
unsave, create a list, or modify the account.
"""
    arrays = await _json_arrays_from_query(prompt, max_turns=100)
    raw = next(
        (items for items in reversed(arrays) if items and all("name" in item for item in items)),
        None,
    )
    if raw is None:
        raise RuntimeError("Candidate scan finished without returning saved-list rows.")

    unique: dict[str, Candidate] = {}
    for item in raw:
        name = str(item.get("name") or "").strip()
        category = category_from_detail(str(item.get("detail") or ""))
        if not name or not category or not is_food_category(category):
            continue
        candidate = Candidate(key=_candidate_key(name, category), name=name, category=category)
        unique[candidate.key] = candidate
    return list(unique.values())


async def _apply_batch(
    source_list: str,
    destination_list: str,
    candidates: list[Candidate],
) -> list[CandidateResult]:
    requested = [{"name": item.name, "category": item.category} for item in candidates]
    prompt = f"""
The user explicitly authorized this Google Maps write operation. Work only
on these candidates:
{json.dumps(requested, ensure_ascii=False)}

Open Saved > Lists > {source_list!r}. Fully load its `button.SMP2wb` rows.
For each requested candidate, one at a time:
1. Find the exact row by name and click it; wait for the detail pane.
2. Read `button[data-item-id="address"]` text.
3. If the address does not contain the standalone country word "Japan"
   (case-insensitive), go Back and record status `not_japan`.
4. If it is in Japan, click the Save/Saved button. In the "Save in your
   lists" menu, find the row named exactly {destination_list!r}. If checked,
   leave it checked and record `already_saved`. If unchecked, click it and
   verify it becomes checked, then record `saved`.
5. If the destination list does not exist, create it with that exact name;
   creation should save the current place. Never alter any other list.
6. Close the save menu by clicking the map canvas if needed, then Back to
   the source list before processing the next candidate.

If one candidate fails, record status `error` and continue. At the very end,
call evaluate once with a literal JSON array (not prose), one object per
requested candidate in the same order:
{{"name": string, "status": "saved"|"already_saved"|"not_japan"|"error",
  "address": string|null, "error": string|null}}.
Do not process or save any place not listed above.
"""
    arrays = await _json_arrays_from_query(prompt, max_turns=max(80, len(candidates) * 20))
    names = {item.name for item in candidates}
    report = next(
        (
            items
            for items in reversed(arrays)
            if {str(item.get("name")) for item in items} == names
            and all("status" in item for item in items)
        ),
        None,
    )
    if report is None:
        raise RuntimeError("Migration batch ended without a complete status report; rerun to resume.")
    return [
        CandidateResult(
            name=str(item["name"]),
            status=str(item["status"]),
            address=item.get("address"),
            error=item.get("error"),
        )
        for item in report
    ]


def _result(progress: CurationProgress, applied: bool, *, scanned: bool = True) -> CurationResult:
    statuses = [item.status for item in progress.results.values()]
    terminal = sum(status in TERMINAL_STATUSES for status in statuses)
    return CurationResult(
        scanned=scanned,
        total_candidates=len(progress.candidates),
        saved=statuses.count("saved"),
        already_saved=statuses.count("already_saved"),
        not_japan=statuses.count("not_japan"),
        errors=statuses.count("error"),
        pending=max(0, len(progress.candidates) - terminal),
        applied=applied,
    )


def curation_status(
    source_list: str = "Starred places", destination_list: str = "Japan List"
) -> CurationResult:
    """Read checkpoint status without requiring or launching Chrome."""
    path = _progress_path(source_list, destination_list)
    return _result(
        _load_progress(source_list, destination_list), applied=False, scanned=path.exists()
    )


async def curate_japan_list(
    source_list: str = "Starred places",
    destination_list: str = "Japan List",
    *,
    apply: bool = False,
    batch_size: int = 10,
    max_batches: int = 1,
) -> CurationResult:
    """Build a custom Japan food list once, checkpointing every batch.

    Without ``apply`` this only scans and stores food-category candidates.
    With ``apply`` it verifies each candidate's detail-page address before
    changing the user's Google Maps account.
    """
    if batch_size < 1 or batch_size > 25:
        raise ValueError("batch_size must be between 1 and 25")
    if max_batches < 0:
        raise ValueError("max_batches must be zero (all) or a positive integer")

    require_chrome_debug()
    progress = _load_progress(source_list, destination_list)
    try:
        if not progress.candidates:
            print(f"Scanning {source_list!r} for food-category candidates...")
            progress.candidates = await _scan_candidates(source_list)
            _save_progress(progress)
            print(f"Found and checkpointed {len(progress.candidates)} food candidates.")

        if not apply:
            return _result(progress, applied=False)

        attempted_this_run: set[str] = set()
        batches_completed = 0
        while True:
            pending = [
                item
                for item in progress.candidates
                if item.key not in attempted_this_run
                if progress.results.get(item.key, CandidateResult(item.name, "pending")).status
                not in TERMINAL_STATUSES
            ]
            if not pending:
                break
            if max_batches and batches_completed >= max_batches:
                break
            batch = pending[:batch_size]
            print(
                f"Processing {len(batch)} places; "
                f"{len(pending)} candidates remain before this batch..."
            )
            reports = await _apply_batch(source_list, destination_list, batch)
            reports_by_name = {item.name: item for item in reports}
            for candidate in batch:
                attempted_this_run.add(candidate.key)
                progress.results[candidate.key] = reports_by_name.get(
                    candidate.name,
                    CandidateResult(candidate.name, "error", error="Missing from batch report"),
                )
            _save_progress(progress)
            batches_completed += 1
            print(_result(progress, applied=True).summary())

        result = _result(progress, applied=True)
        if result.pending == 0 and result.errors == 0:
            settings = load_settings()
            settings.list_name = destination_list
            save_settings(settings)
            print(f"Default ingestion list is now {destination_list!r}.")
        return result
    finally:
        cleanup_chrome_debug()
