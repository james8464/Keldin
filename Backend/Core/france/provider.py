# Explicit French transport policy; UK prompt detection remains unchanged.

import json
from collections.abc import Callable
from hashlib import sha256
from typing import Protocol

from Backend.Core.france.database_audit_contract import DatabaseAuditContract
from Backend.Core.france.database_audit_prose import database_audit_selection_schema
from Backend.Core.france.database_contract import DatabaseContract
from Backend.Core.france.database_depth_contract import DatabaseDepthContract
from Backend.Core.france.database_depth_prose import database_depth_selection_schema
from Backend.Core.france.database_prose import database_selection_schema
from Backend.Core.france.database_reasoning_prose import (
    database_reasoning_selection_schema,
)
from Backend.Core.france.database_reconciliation_contract import (
    DatabaseReconciliationContract,
)
from Backend.Core.france.database_reconciliation_prose import (
    database_reconciliation_selection_schema,
)
from Backend.Core.france.graph_resilience_contract import GraphResilienceContract
from Backend.Core.france.graph_resilience_prose import graph_resilience_selection_schema
from Backend.Core.france.graph_route_trace_contract import GraphRouteTraceContract
from Backend.Core.france.graph_route_trace_prose import (
    graph_route_trace_selection_schema,
)
from Backend.Core.france.graph_tree_authoring import (
    contract_question_schema,
    french_retry_prompt,
    part_response_schema,
    part_selection_schema,
    question_selection_schema,
)
from Backend.Core.france.graph_tree_depth_contract import GraphTreeDepthContract
from Backend.Core.france.graph_tree_depth_prose import (
    graph_tree_depth_selection_schema,
)
from Backend.Core.france.graph_two_outage_contract import GraphTwoOutageContract
from Backend.Core.france.graph_two_outage_prose import (
    graph_two_outage_selection_schema,
)
from Backend.Core.france.network import ollama_request
from Backend.Core.france.network_contract import NetworkContract
from Backend.Core.france.network_depth_contract import NetworkDepthContract
from Backend.Core.france.network_depth_prose import network_depth_selection_schema
from Backend.Core.france.network_incident_contract import NetworkIncidentContract
from Backend.Core.france.network_incident_prose import (
    network_incident_selection_schema,
)
from Backend.Core.france.network_prose import network_selection_schema
from Backend.Core.france.network_reasoning_contract import NetworkReasoningContract
from Backend.Core.france.network_reasoning_prose import (
    network_reasoning_selection_schema,
)
from Backend.Core.france.nsi import NSIQuestion, authoring_schema
from Backend.Core.france.pipeline import REVIEW_FLAGS
from Backend.Core.france.verification import _same_typed_value
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.legacy_migration import LEGACY_V32_ORIGIN
from Backend.Core.providers import HostedLLMClient, _decode_provider_json


# Explicit no-transport identity for the verified V32 case authoring path.
class ApplicationOwnedFrenchClient:
    provider = "application-owned"
    model = "app-owned-v32"
    # V32's recorded identity does not change when the app is renamed.
    model_digest = sha256(LEGACY_V32_ORIGIN).hexdigest()

    def generate_json(self, *args, **kwargs):
        raise RuntimeError("Application-owned authoring cannot call a language model")


class FrenchOllamaClient(HostedLLMClient):
    model_digest: str

    def __init__(self, *, model: str, base_url: str, seed: int):
        super().__init__(provider="ollama", model=model, api_key="", base_url=base_url)
        self.generation_seed = seed

    def generate_json(self, prompt: str, retries: int = 2) -> dict:
        if type(retries) is not int or not 1 <= retries <= 3:
            raise ValueError("Une à trois tentatives sont autorisées")
        self.last_transport_attempts: list[dict] = []
        schema, budget = response_policy(prompt)
        for attempt in range(retries):
            current = french_retry_prompt(prompt, attempt)
            seed = (
                int.from_bytes(
                    sha256(
                        f"{self.generation_seed}:{attempt}:{prompt}".encode()
                    ).digest()[:4],
                    "big",
                )
                % 2_147_483_647
            )
            try:
                response = self._ollama(
                    current,
                    schema=schema,
                    output_budget=budget,
                    seed=seed,
                    request_function=ollama_request,
                    respect_model_context=False,
                    retain_failed_response=True,
                    strict_json=prompt.startswith(
                        (
                            "Sélectionne la partie ",
                            "Répare une sélection verrouillée",
                            "Sélectionne l'exercice 2",
                            "Sélectionne l'exercice 3",
                            "Sélectionne l'exercice 1 v17",
                            "Sélectionne l'exercice 1 v20",
                            "Sélectionne l'exercice 1 v22",
                            "Sélectionne l'exercice 1 v25",
                            "Sélectionne la séquence réseau v15",
                        )
                    ),
                )
                break
            except ValueError as error:
                if isinstance(error, GenerationEvidenceError):
                    raw = error.details.get("raw_response", "")
                    if not isinstance(raw, str):
                        raw = ""
                    self.last_transport_attempts.append(
                        {
                            "attempt": attempt + 1,
                            "raw_response": raw,
                            "raw_response_sha256": sha256(
                                raw.encode("utf-8")
                            ).hexdigest(),
                            "prompt_sha256": error.details.get(
                                "prompt_sha256",
                                sha256(current.encode("utf-8")).hexdigest(),
                            ),
                            "stop_reason": error.details.get("stop_reason"),
                            "error": str(error),
                        }
                    )
                if attempt == retries - 1:
                    if self.last_transport_attempts:
                        raise GenerationEvidenceError(
                            str(error),
                            details={"attempts": self.last_transport_attempts},
                        ) from error
                    raise
        return response


class _SelectionContract(Protocol):
    @property
    def digest(self) -> str: ...


def _selection_payload(prompt: str) -> tuple[dict, dict]:
    """Check both embedded objects before selecting a response format."""
    _, header, rest = prompt.partition("schéma :\n")
    schema_text, separator, request_text = rest.partition("\nDONNÉES_JSON\n")
    if not header or not separator:
        raise ValueError("Schéma ou données de sélection absents")
    schema = _decode_provider_json(schema_text)
    request = _decode_provider_json(request_text)
    if not isinstance(schema, dict) or not isinstance(request, dict):
        raise ValueError("Schéma ou données de sélection invalides")
    return schema, request


def _selection_policy[Contract: _SelectionContract](
    prompt: str,
    decode: Callable[[dict], Contract],
    build_schema: Callable[[Contract], dict],
    mismatch: str,
) -> tuple[dict, int]:
    embedded, request = _selection_payload(prompt)
    raw = request.get("contract")
    if not isinstance(raw, dict):
        raise ValueError(mismatch)
    contract = decode(raw)
    schema = build_schema(contract)
    if (
        not _same_typed_value(embedded, schema)
        or request.get("contract_sha256") != contract.digest
    ):
        raise ValueError(mismatch)
    return schema, 2048


def response_policy(prompt: str) -> tuple[dict, int]:
    if prompt.startswith("Sélectionne l'exercice 1 v25"):
        return _selection_policy(
            prompt,
            GraphTwoOutageContract.from_dict,
            graph_two_outage_selection_schema,
            "Graph two-outage schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 2 v24"):
        return _selection_policy(
            prompt,
            DatabaseReconciliationContract.from_dict,
            database_reconciliation_selection_schema,
            "Incident-reconciliation schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 3 v23"):
        return _selection_policy(
            prompt,
            NetworkIncidentContract.from_dict,
            network_incident_selection_schema,
            "Network incident schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 1 v22"):
        return _selection_policy(
            prompt,
            GraphRouteTraceContract.from_dict,
            graph_route_trace_selection_schema,
            "Graph route-trace schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 2 v21"):
        return _selection_policy(
            prompt,
            DatabaseAuditContract.from_dict,
            database_audit_selection_schema,
            "Incident-audit schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 1 v20"):
        return _selection_policy(
            prompt,
            GraphResilienceContract.from_dict,
            graph_resilience_selection_schema,
            "Graph resilience selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 2 v19"):
        return _selection_policy(
            prompt,
            DatabaseDepthContract.from_dict,
            database_reasoning_selection_schema,
            "Database reasoning schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 3 v18"):
        return _selection_policy(
            prompt,
            NetworkReasoningContract.from_dict,
            network_reasoning_selection_schema,
            "Network reasoning selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 1 v17"):
        return _selection_policy(
            prompt,
            GraphTreeDepthContract.from_dict,
            graph_tree_depth_selection_schema,
            "Graph/tree depth selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 2 v16"):
        return _selection_policy(
            prompt,
            DatabaseDepthContract.from_dict,
            database_depth_selection_schema,
            "Database depth selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne la séquence réseau v15"):
        return _selection_policy(
            prompt,
            NetworkDepthContract.from_dict,
            network_depth_selection_schema,
            "Network depth selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 3"):
        return _selection_policy(
            prompt,
            NetworkContract.from_dict,
            network_selection_schema,
            "Network selection schema or contract mismatch",
        )
    if prompt.startswith("Sélectionne l'exercice 2"):
        return _selection_policy(
            prompt,
            DatabaseContract.from_dict,
            database_selection_schema,
            "Database selection schema or contract mismatch",
        )
    if prompt.startswith("Répare une sélection verrouillée"):
        embedded, request = _selection_payload(prompt)
        schema = question_selection_schema(request.get("question_id", ""))
        if not _same_typed_value(embedded, schema):
            raise ValueError("Schéma de réparation de sélection incohérent")
        return schema, 1024
    if prompt.startswith("Sélectionne la partie "):
        part = prompt[len("Sélectionne la partie ") : len("Sélectionne la partie ") + 1]
        schema = part_selection_schema(part)
        embedded, _ = _selection_payload(prompt)
        if not _same_typed_value(embedded, schema):
            raise ValueError("Schéma de sélection incohérent")
        return schema, 2048
    if prompt.startswith("Répare la question verrouillée"):
        schema = contract_question_schema()
        embedded, _ = _selection_payload(prompt)
        if not _same_typed_value(embedded, schema):
            raise ValueError("Schéma de réparation incohérent")
        return schema, 3072
    if prompt.startswith("Rédige la partie "):
        part = prompt[len("Rédige la partie ") : len("Rédige la partie ") + 1]
        schema = part_response_schema(part)
        embedded, _ = _selection_payload(prompt)
        if not _same_typed_value(embedded, schema):
            raise ValueError("Schéma de partie incohérent")
        return schema, 4096
    if prompt.startswith("Rédige directement en français académique"):
        return authoring_schema(), 6144
    if prompt.startswith(
        ("Répare uniquement la question", "Répare uniquement le barème")
    ):
        schema = NSIQuestion.model_json_schema()
        schema["required"].extend(["material_ids", "verification"])
        return schema, 3072
    return _review_policy(prompt)


def _review_policy(prompt: str) -> tuple[dict, int]:
    text = {"type": "string", "minLength": 1, "maxLength": 6000}
    issues = {"type": "array", "items": text, "maxItems": 32}
    if prompt.startswith("Résous indépendamment"):
        candidate = json.loads(prompt.split("\n", 1)[1])
        identifiers = [question["id"] for question in candidate["questions"]]
        properties = {
            "answers": {
                "type": "object",
                "properties": {key: text for key in identifiers},
                "required": identifiers,
                "additionalProperties": False,
            },
            "issues": issues,
            "minutes": {"type": "integer", "minimum": 1, "maximum": 210},
        }
        budget = 4096
    elif prompt.startswith("Vérifie ce sujet"):
        properties = {
            **{flag: {"type": "boolean"} for flag in REVIEW_FLAGS},
            "issues": issues,
            "rationale": text,
            "question_ids": {
                "type": "array",
                "items": {"type": "string", "maxLength": 3},
                "minItems": 4,
                "maxItems": 16,
            },
        }
        budget = 3072
    elif prompt.startswith("Contrôle indépendant des capacités"):
        request = json.loads(prompt.split("\nDONNÉES_JSON\n", 1)[1])
        identifiers = [item["id"] for item in request["question_blueprint"]]
        item = {
            "type": "object",
            "properties": {
                "question_id": {"type": "string", "enum": identifiers},
                "objective_code": {"type": "string", "minLength": 3, "maxLength": 40},
                "aligned": {"type": "boolean"},
                "rationale": {"type": "string", "minLength": 40, "maxLength": 1800},
                "issues": issues,
            },
            "required": [
                "question_id",
                "objective_code",
                "aligned",
                "rationale",
                "issues",
            ],
            "additionalProperties": False,
        }
        properties = {
            "questions": {
                "type": "array",
                "items": item,
                "minItems": len(identifiers),
                "maxItems": len(identifiers),
            }
        }
        budget = 3072
    else:
        raise ValueError("Type de requête française inconnu; aucun repli britannique")
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }, budget
