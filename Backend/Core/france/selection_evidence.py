"""Shared evidence checks for bounded NSI authoring retries."""

import json
import os
import tempfile
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.json_io import decode_evidence, same_json


def selection_hash(value: object) -> str:
    return sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def french_retry_prompt(prompt: str, retry_index: int) -> str:
    if type(retry_index) is not int or retry_index not in (0, 1, 2):
        raise ValueError("Numéro de nouvelle tentative invalide")
    if retry_index == 0:
        return prompt
    return (
        prompt + "\nRéparation : la réponse précédente était incomplète. "
        "Renvoyer un objet JSON complet, sans commentaire ni omission."
    )


def valid_transport_attempts(value: object, prompt: str) -> bool:
    return (
        isinstance(value, list)
        and 1 <= len(value) <= 3
        and all(
            isinstance(item, dict)
            and set(item)
            == {
                "attempt",
                "raw_response",
                "raw_response_sha256",
                "prompt_sha256",
                "stop_reason",
                "error",
            }
            and type(item["attempt"]) is int
            and item["attempt"] == index
            and isinstance(item["raw_response"], str)
            and item["raw_response_sha256"]
            == sha256(item["raw_response"].encode("utf-8")).hexdigest()
            and item["prompt_sha256"]
            == sha256(
                french_retry_prompt(prompt, index - 1).encode("utf-8")
            ).hexdigest()
            and (item["stop_reason"] is None or isinstance(item["stop_reason"], str))
            and isinstance(item["error"], str)
            and bool(item["error"])
            for index, item in enumerate(value, start=1)
        )
    )


def transport_attempts(
    client, prompt: str, error: BaseException | None = None
) -> list[dict]:
    attempts = getattr(client, "last_transport_attempts", None)
    if attempts is None and isinstance(error, GenerationEvidenceError):
        attempts = error.details.get("attempts")
    return (
        deepcopy(attempts)
        if isinstance(attempts, list) and valid_transport_attempts(attempts, prompt)
        else []
    )


def validate_selection_failures(
    failures: object,
    prompt: str,
    *,
    accepted: bool,
    label: str,
    render: Callable[[dict], dict],
) -> list[dict]:
    """Verify rejected responses before resuming or replaying an accepted selection."""
    prompt_hash = selection_hash(prompt)
    limit = 2 if accepted else 3
    if not isinstance(failures, list) or len(failures) > limit:
        raise ValueError(f"Invalid {label.lower()} failure evidence")
    for number, failure in enumerate(failures, start=1):
        if (
            not isinstance(failure, dict)
            or set(failure)
            - {
                "attempt",
                "error",
                "prompt_sha256",
                "response",
                "response_sha256",
                "transport_attempts",
            }
            or type(failure.get("attempt")) is not int
            or failure["attempt"] != number
            or (
                "transport_attempts" in failure
                and not valid_transport_attempts(failure["transport_attempts"], prompt)
            )
            or failure.get("prompt_sha256") != prompt_hash
            or not isinstance(failure.get("error"), str)
            or not failure["error"]
            or ("response" in failure) != ("response_sha256" in failure)
            or (
                "response" in failure
                and failure["response_sha256"] != selection_hash(failure["response"])
            )
        ):
            raise ValueError(f"{label} failed response hash mismatch")
        if "response" in failure:
            try:
                render(failure["response"])
            except (ValueError, TypeError, KeyError):
                continue
            raise ValueError(f"{label} failure contains valid response")
    return failures


def save_selection(path: Path, data: dict) -> None:
    """Publish completed JSON without exposing a partially written checkpoint."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".nsi-selection-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


@dataclass(frozen=True)
class SelectionSession:
    """Bind the exercise's approved renderer to the original prompt and run."""

    label: str
    identity: dict
    prompt: str
    render: Callable[[dict], dict]

    def _check_identity(self, state: object, *, resuming: bool = False) -> None:
        if (
            isinstance(state, dict)
            and "failed_attempts" not in state
            and "accepted" in state
        ):
            raise ValueError(f"Invalid {self.label.lower()} failure evidence")
        if (
            not isinstance(state, dict)
            or set(state) != self.identity.keys() | {"accepted", "failed_attempts"}
            or not same_json({key: state[key] for key in self.identity}, self.identity)
        ):
            reason = "changed" if resuming else "mismatch"
            raise ValueError(f"{self.label} selection identity {reason}")

    def _failures(self, state: dict, *, accepted: bool) -> list[dict]:
        return validate_selection_failures(
            state["failed_attempts"],
            self.prompt,
            accepted=accepted,
            label=self.label,
            render=self.render,
        )

    def replay(self, evidence: dict) -> dict:
        self._check_identity(evidence)
        self._failures(evidence, accepted=True)
        accepted = evidence["accepted"]
        if (
            not isinstance(accepted, dict)
            or set(accepted)
            != {"response", "response_sha256", "prompt_sha256", "candidate_sha256"}
            or accepted["prompt_sha256"] != selection_hash(self.prompt)
            or accepted["response_sha256"] != selection_hash(accepted["response"])
        ):
            raise ValueError(f"{self.label} accepted response hash mismatch")
        raw = self.render(accepted["response"])
        if accepted["candidate_sha256"] != selection_hash(raw):
            raise ValueError(f"{self.label} candidate hash mismatch")
        return raw

    def author(self, client, path: Path) -> tuple[dict, dict]:
        state = {**self.identity, "failed_attempts": [], "accepted": None}
        if path.exists():
            state = decode_evidence(path.read_text(encoding="utf-8"))
            self._check_identity(state, resuming=True)
            if state["accepted"] is not None:
                return self.replay(state), deepcopy(state)
        failures = self._failures(state, accepted=False)
        prompt_hash = selection_hash(self.prompt)
        for attempt in range(len(failures) + 1, 4):
            response = None
            try:
                response = client.generate_json(self.prompt)
                raw = self.render(response)
            except (KeyboardInterrupt, InterruptedError):
                save_selection(path, state)
                raise
            except (ValueError, TypeError, KeyError) as error:
                failure = {
                    "attempt": attempt,
                    "error": str(error).strip() or type(error).__name__,
                    "prompt_sha256": prompt_hash,
                }
                if response is not None:
                    failure.update(
                        response=deepcopy(response),
                        response_sha256=selection_hash(response),
                    )
                transport = transport_attempts(client, self.prompt, error)
                if transport:
                    failure["transport_attempts"] = transport
                failures.append(failure)
                save_selection(path, state)
                continue
            state["accepted"] = {
                "response": deepcopy(response),
                "response_sha256": selection_hash(response),
                "prompt_sha256": prompt_hash,
                "candidate_sha256": selection_hash(raw),
            }
            save_selection(path, state)
            return raw, deepcopy(state)
        raise ValueError(f"{self.label} selection rejected after three attempts")
