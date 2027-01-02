#!/usr/bin/env python3
# Create calibration reports from response rows, with optional encrypted storage.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Support direct script execution as well as `python -m tools.<name>`.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from Backend.Core.calibration_store import (
    CalibrationMetadata,
    CalibrationStore,
    ConsentRecord,
)
from Backend.Core.legacy_migration import environment_value
from Backend.Core.psychometrics import calibrate_responses, load_responses
from tools.atomic_json import write_json_atomically


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Calibrate one exact generated paper from anonymised long-form "
            "student response data."
        )
    )
    parser.add_argument("responses", type=Path, nargs="?")
    parser.add_argument("--family")
    parser.add_argument("--paper")
    parser.add_argument("--form-id")
    parser.add_argument("--review", type=Path)
    parser.add_argument(
        "--policy",
        type=Path,
        help=(
            "Versioned assessment-specialist threshold policy. The bundled "
            "draft policy reports diagnostics but cannot promote readiness."
        ),
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--secure-store",
        type=Path,
        help="Encrypt row-level data in this local store before aggregation.",
    )
    parser.add_argument(
        "--key-file",
        type=Path,
        help="Fernet key file; otherwise KELDIN_CALIBRATION_KEY is used.",
    )
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--consents", type=Path)
    parser.add_argument("--dataset-id")
    parser.add_argument("--export-encrypted", type=Path)
    parser.add_argument("--delete", action="store_true")
    args = parser.parse_args()
    _validate_operation(args, parser=parser)

    review = (
        json.loads(args.review.read_text(encoding="utf-8")) if args.review else None
    )
    if args.secure_store:
        return _run_secure(args, review=review, parser=parser)

    required = {
        "responses": args.responses,
        "family": args.family,
        "paper": args.paper,
        "form-id": args.form_id,
        "output": args.output,
    }
    if missing := [name for name, value in required.items() if value is None]:
        parser.error("legacy aggregation requires " + ", ".join(missing))
    payload = calibrate_responses(
        load_responses(args.responses),
        family=args.family,
        paper=args.paper,
        form_id=args.form_id,
        review=review,
        policy_path=args.policy,
    )
    write_json_atomically(args.output, payload, sort_keys=True)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "candidates": payload["sample"]["candidates"],
                "items": payload["sample"]["items"],
                "difficulty_independently_verified": payload[
                    "difficulty_independently_verified"
                ],
                "checks": payload["checks"],
            },
            sort_keys=True,
        )
    )
    return 0 if payload["difficulty_independently_verified"] else 2


def _run_secure(
    args: argparse.Namespace,
    *,
    review: dict[str, object] | None,
    parser: argparse.ArgumentParser,
) -> int:
    _validate_operation(args, parser=parser)
    key = _load_key(args.key_file, parser=parser)
    store = CalibrationStore(args.secure_store, key=key)
    dataset_id = args.dataset_id
    if dataset_id:
        if args.delete:
            deleted = store.delete(dataset_id)
            print(json.dumps({"dataset_id": dataset_id, "deleted": deleted}))
            return 0 if deleted else 1
        if args.export_encrypted:
            exported = store.export_encrypted(dataset_id, args.export_encrypted)
            print(json.dumps({"dataset_id": dataset_id, "export": str(exported)}))
            return 0
    else:
        if not all((args.responses, args.metadata, args.consents)):
            parser.error("secure import requires responses, --metadata, and --consents")
        metadata = CalibrationMetadata(
            **json.loads(args.metadata.read_text(encoding="utf-8"))
        )
        raw_consents = json.loads(args.consents.read_text(encoding="utf-8"))
        if not isinstance(raw_consents, list):
            parser.error("--consents must contain a JSON array")
        dataset_id = store.import_csv(
            args.responses,
            metadata=metadata,
            consents=[ConsentRecord(**value) for value in raw_consents],
        )

    payload = store.aggregate(
        dataset_id,
        review=review,
        policy_path=args.policy,
    )
    if args.output:
        write_json_atomically(args.output, payload, sort_keys=True)
    print(
        json.dumps(
            {
                "dataset_id": dataset_id,
                "output": str(args.output) if args.output else None,
                "candidates": payload["sample"]["candidates"],
                "items": payload["sample"]["items"],
                "difficulty_independently_verified": payload[
                    "difficulty_independently_verified"
                ],
                "checks": payload["checks"],
            },
            sort_keys=True,
        )
    )
    return 0 if payload["difficulty_independently_verified"] else 2


def _validate_operation(
    args: argparse.Namespace, *, parser: argparse.ArgumentParser
) -> None:
    action = args.delete or args.export_encrypted is not None
    if args.delete and args.export_encrypted is not None:
        parser.error("choose either --delete or --export-encrypted")
    # Check destinations before reading a key or importing a dataset.
    destination = args.output or args.export_encrypted
    if destination is not None:
        inputs = (
            args.responses,
            args.metadata,
            args.consents,
            args.key_file,
            args.review,
            args.policy,
        )
        if destination.is_symlink() or (
            destination.exists()
            and any(p and p.exists() and destination.samefile(p) for p in inputs)
        ):
            parser.error("choose a destination separate from the calibration inputs")
        if (
            args.output
            and args.secure_store
            and destination.suffix.casefold() == ".pcal"
            and destination.parent.resolve() == args.secure_store.resolve()
        ):
            parser.error("a calibration report cannot replace a stored dataset")
    secure_flags = (
        args.dataset_id,
        args.metadata,
        args.consents,
        args.key_file,
        action,
    )
    if not args.secure_store:
        if any(value is not None and value is not False for value in secure_flags):
            parser.error("secure dataset options require --secure-store")
        return
    if args.dataset_id is not None and not args.dataset_id.strip():
        parser.error("--dataset-id must not be empty")
    if action and not args.dataset_id:
        parser.error("--delete and --export-encrypted require --dataset-id")
    if args.dataset_id and any(
        value is not None for value in (args.responses, args.metadata, args.consents)
    ):
        parser.error("an existing --dataset-id cannot be combined with import inputs")
    if action and any(
        value is not None for value in (args.review, args.policy, args.output)
    ):
        parser.error("delete/export actions cannot be combined with aggregation inputs")
    if any(value is not None for value in (args.family, args.paper, args.form_id)):
        parser.error(
            "secure datasets use metadata instead of --family, --paper or --form-id"
        )
    if not args.dataset_id and not all((args.responses, args.metadata, args.consents)):
        parser.error("secure import requires responses, --metadata, and --consents")


def _load_key(
    key_file: Path | None,
    *,
    parser: argparse.ArgumentParser,
) -> bytes:
    if key_file:
        with key_file.open("rb") as stream:
            raw = stream.read(1025)
        if len(raw) > 1024 or not raw.strip() or not raw.isascii():
            parser.error("invalid calibration key file")
        return raw.strip()
    value = (environment_value("KELDIN_CALIBRATION_KEY", "") or "").strip()
    if not value:
        parser.error(
            "secure storage needs --key-file or KELDIN_CALIBRATION_KEY; "
            "the macOS app should keep this key in Keychain"
        )
    if not value.isascii():
        parser.error("invalid calibration key")
    return value.encode("ascii")


if __name__ == "__main__":
    raise SystemExit(main())
