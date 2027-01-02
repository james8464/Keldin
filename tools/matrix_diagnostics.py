"""Measure replayed key accuracy, variation and cost across retained matrix runs."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from contextlib import suppress
from pathlib import Path

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.independent_solver import (
    IndependentSolver,
    require_solution_matches_scheme,
)
from tools.atomic_json import write_json_atomically
from tools.live_generation_matrix import (
    REGISTRY_PATH,
    matrix_jobs,
    verify_release_matrix,
)


def _digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def _package(root: Path, row: dict) -> list[dict]:
    path = Path(row["files"]["assessment_package"])
    if not path.is_absolute():
        path = root / path
    path = path.resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError(f"{row['id']} package is outside its evidence folder")
    if not path.is_file():
        raise ValueError(f"{row['id']} package must be a regular file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row["artifact_sha256"]["assessment_package"]:
        raise ValueError(f"{row['id']} assessment package digest mismatch")
    package = json.loads(data)
    if (
        type(package["seed"]) is not int
        or type(package["preview"]) is not bool
        or any(
            package[k] != row[k]
            for k in ("seed", "model", "provider", "preview", "paper")
        )
        or package["subject"] != row["backend_subject"]
    ):
        raise ValueError(f"{row['id']} package identity mismatch")
    items = package["items"]
    if (
        not isinstance(items, list)
        or not items
        or len({i["id"] for i in items}) != len(items)
    ):
        raise ValueError(f"{row['id']} missing or duplicate items")
    return items


def _replay(item: dict, part: dict, solver: IndependentSolver, counts: Counter):
    if item["kind"] != "multiple_choice":
        return
    counts["multiple_choice"] += 1
    choices = item["choices"]
    key = item["correct_choice"]
    if type(key) is not int or not 0 <= key < len(choices) or len(choices) < 2:
        raise ValueError("invalid assessment choice key")
    if not part:
        return
    if any(
        item[k] != part[k]
        for k in ("prompt", "marks", "kind", "choices", "correct_choice")
    ):
        raise ValueError("item differs from retained candidate projection")
    try:
        # Keep the draft answers away from the solver, including in its input.
        blind = {
            k: v
            for k, v in part.items()
            if k not in ("correct_choice", "mark_scheme", "structured_mark_scheme")
        }
        solution = solver.solve_if_deterministic(
            {**blind, "id": item["id"], "subject": item["subject"]}, []
        )
    except ValueError:
        counts["solver_errors"] += 1
        return
    if solution is None:
        return
    counts["checked_keys"] += 1
    try:
        require_solution_matches_scheme(solution, item, expected_choice=choices[key])
    except GenerationEvidenceError:
        # A disputed key cannot establish which alternatives are invalid.
        return
    counts["key_matches"] += 1
    counts["invalid_trials"] += len(choices) - 1
    for index, choice in enumerate(choices):
        if index == key:
            continue
        with suppress(GenerationEvidenceError):
            require_solution_matches_scheme(solution, item, expected_choice=choice)
            counts["invalid_accepts"] += 1


def _route(rows: dict[int, tuple[Path, dict]], solver: IndependentSolver) -> dict:
    counts = Counter(
        dict.fromkeys(
            (
                "multiple_choice",
                "checked_keys",
                "key_matches",
                "invalid_trials",
                "invalid_accepts",
                "solver_errors",
            ),
            0,
        )
    )
    signatures = defaultdict(list)
    durations = []
    peaks = []
    passed = []
    for seed, (root, row) in sorted(rows.items()):
        if row.get("passed") is not True:
            continue
        if (
            row.get("status") != "completed"
            or row.get("generation_passed") is not True
            or row.get("reference_demand_passed") is not True
        ):
            raise ValueError(f"{row['id']} inconsistent success status")
        items = _package(root, row)
        passed.append(seed)
        duration = row.get("duration_seconds")
        if (
            (type(duration) is float or type(duration) is int)
            and math.isfinite(duration)
            and duration >= 0
        ):
            durations.append(duration)
        peak = row.get("peak_backend_rss_bytes")
        if type(peak) is int and peak > 0:
            peaks.append(peak)
        for item in items:
            identity = item.get("difficulty_candidate_projection", {}).get(
                "identity_content", {}
            )
            _replay(item, identity.get("part", {}), solver, counts)
            content = {
                k: item.get(k)
                for k in (
                    "prompt",
                    "context",
                    "choices",
                    "options",
                    "chart_values",
                    "marks",
                    "mark_scheme",
                    "structured_mark_scheme",
                    "correct_choice",
                )
            }
            # Most subjects retain the parent stimulus separately. AQA CS
            # and Edexcel use a nested question including its sibling parts.
            # A change in one sibling should not hide duplication in another.
            content["parent_source"] = identity.get("parent_source")
            content["source_bindings"] = identity.get("source_bindings")
            if question := identity.get("question"):
                content["question"] = {
                    k: v for k, v in question.items() if k != "parts"
                }
            signatures[item["id"]].append((_digest(item["prompt"]), _digest(content)))
    shared = [
        values
        for values in signatures.values()
        if len(values) == len(passed) and len(passed) > 1
    ]
    return {
        "seeds": sorted(rows),
        "passed_seeds": passed,
        "success_rate": len(passed) / len(rows) if rows else None,
        "median_seconds": statistics.median(durations) if durations else None,
        "timed_papers": len(durations),
        "peak_backend_rss_bytes": max(peaks, default=None),
        "memory_samples": len(peaks),
        "shared_slots": len(shared),
        "same_prompt": sum(len({x[0] for x in group}) == 1 for group in shared),
        "same_content": sum(len(set(group)) == 1 for group in shared),
        "repeat_instances": sum(len(group) - len(set(group)) for group in shared),
        **counts,
        "key_agreement": counts["key_matches"] / counts["checked_keys"]
        if counts["checked_keys"]
        else None,
        "invalid_accept_rate": counts["invalid_accepts"] / counts["invalid_trials"]
        if counts["invalid_trials"]
        else None,
    }


def diagnose(paths: list[Path]) -> dict:
    jobs = {j.id: j for j in matrix_jobs(json.loads(REGISTRY_PATH.read_bytes()))}
    cohorts = set()
    receipts = set()
    rows: defaultdict[str, dict[int, tuple[Path, dict]]] = defaultdict(dict)
    for path in paths:
        path = path.resolve(strict=True)
        report = json.loads(path.read_bytes())
        if (
            type(report["schema_version"]) is not int
            or report["schema_version"] != 1
            or type(report["preview"]) is not bool
            or not report["results"]
        ):
            raise ValueError("expected a populated generation matrix report")
        if not report["preview"]:
            # Partial and failed matrices are useful diagnostics too.
            with suppress(OSError, ValueError, TypeError, KeyError):
                receipts.add(verify_release_matrix(path))
        for row in report["results"]:
            job = jobs[row["id"]]
            identity = row["request_identity"]
            if (
                identity["job"] != job.id
                or type(row["seed"]) is not int
                or type(identity["seed"]) is not int
                or type(row["preview"]) is not bool
                or type(identity["preview"]) is not bool
                or any(
                    identity[k] != row[k]
                    for k in ("seed", "preview", "provider", "model", "model_digest")
                )
                or any(row[k] != report[k] for k in ("preview", "provider", "model"))
                or row["paper"] != job.paper
                or row["backend_subject"] != job.backend_subject
            ):
                raise ValueError(f"{job.id} inconsistent matrix identity")
            cohorts.add(
                (
                    row["preview"],
                    row["provider"],
                    row["model"],
                    row["model_digest"],
                    identity["runtime_sha256"],
                )
            )
            route = rows[job.id]
            if row["seed"] in route:
                raise ValueError(f"{job.id} repeated seed, supply each run once")
            route[row["seed"]] = (path.parent, row)
    if len(cohorts) != 1:
        raise ValueError(
            "supply one model, model digest, runtime and execution mode per analysis"
        )
    preview, provider, model, digest, runtime = cohorts.pop()
    solver = IndependentSolver()
    routes = {job: _route(rows[job], solver) for job in jobs}
    total = {
        key: sum(row[key] for row in routes.values())
        for key in (
            "multiple_choice",
            "checked_keys",
            "key_matches",
            "invalid_trials",
            "invalid_accepts",
            "solver_errors",
            "shared_slots",
            "same_prompt",
            "same_content",
            "repeat_instances",
        )
    }
    return {
        "schema_version": 1,
        "preview": preview,
        "provider": provider,
        "model": model,
        "model_digest": digest,
        "runtime_sha256": runtime,
        "release_matrix_sha256": sorted(receipts),
        "total": {
            **total,
            "papers": sum(len(r["seeds"]) for r in routes.values()),
            "passed": sum(len(r["passed_seeds"]) for r in routes.values()),
        },
        "routes": routes,
    }


def regressions(
    report: dict, baseline: dict, max_ratio: float | None = None
) -> list[str]:
    if (
        report["preview"] != baseline["preview"]
        or report["routes"].keys() != baseline["routes"].keys()
    ):
        raise ValueError("compare the same execution mode and registry routes")
    if max_ratio is not None and (not math.isfinite(max_ratio) or max_ratio < 1):
        raise ValueError("maximum performance ratio must be finite and at least one")
    issues = []
    for route, current in report["routes"].items():
        old = baseline["routes"][route]
        if current["seeds"] != old["seeds"]:
            raise ValueError(f"{route} unmatched seed sets")
        if set(old["passed_seeds"]) - set(current["passed_seeds"]):
            issues.append(f"{route} previously passing paper failed")
        for key in ("key_matches", "checked_keys", "invalid_trials"):
            if current[key] < old[key]:
                issues.append(f"{route} fewer {key}")
        for key in ("solver_errors", "invalid_accepts"):
            if current[key] > old[key]:
                issues.append(f"{route} more {key}")
        if (
            current["checked_keys"] - current["key_matches"]
            > old["checked_keys"] - old["key_matches"]
        ):
            issues.append(f"{route} more key disagreements")
        if current["passed_seeds"] == old["passed_seeds"] and old["shared_slots"]:
            for key in ("same_content", "repeat_instances"):
                if (
                    not current["shared_slots"]
                    or current[key] * old["shared_slots"]
                    > old[key] * current["shared_slots"]
                ):
                    issues.append(f"{route} higher {key} per shared slot")
        if max_ratio is not None:
            for key, samples in (
                ("median_seconds", "timed_papers"),
                ("peak_backend_rss_bytes", "memory_samples"),
            ):
                if old[key] is not None and (
                    current[samples] < old[samples]
                    or current[key] > old[key] * max_ratio
                ):
                    issues.append(f"{route} {key} missing or over budget")
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--baseline", type=Path, nargs="+")
    parser.add_argument("--max-cost-ratio", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.max_cost_ratio is not None and not args.baseline:
        parser.error("--max-cost-ratio requires --baseline")
    try:
        if args.output.exists():
            raise ValueError("choose a new report path")
        result = diagnose(args.reports)
        if args.baseline:
            baseline = diagnose(args.baseline)
            result["baseline"] = {
                k: baseline[k]
                for k in (
                    "model",
                    "provider",
                    "model_digest",
                    "runtime_sha256",
                    "total",
                )
            }
            result["regressions"] = regressions(result, baseline, args.max_cost_ratio)
        write_json_atomically(args.output, result)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(result["total"], indent=2))
    if result.get("regressions"):
        raise SystemExit("\n".join(result["regressions"]))


if __name__ == "__main__":
    main()
