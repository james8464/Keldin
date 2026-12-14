"""One local-only policy for the JSON bridge and direct provider calls."""

from __future__ import annotations

import argparse
import os
import sys

from Backend.Core.france.network import validate_endpoint

_LOCAL_COMMANDS = {
    "benchmark",
    "bundle-check",
    "inspect-custom-assessment",
    "inspect-custom-page-layout",
    "list-models",
    "local-model-guidance",
    "mlx-status",
    "ollama-status",
    "review-french-assessment",
}
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


def offline_mode() -> bool:
    return os.environ.get("KELDIN_OFFLINE") == "1"


def check_provider(provider: str, model: str, endpoint: str) -> None:
    if provider == "apple":
        return
    if provider != "ollama":
        raise ValueError("Offline mode requires local Ollama or a prepared MLX model.")
    _check_endpoint(endpoint, model)


def _check_endpoint(endpoint: str, model: str) -> None:
    from Backend.Core.ollama_admission import require_local_ollama_route

    try:
        validate_endpoint(endpoint, allow_remote=False)
        require_local_ollama_route(endpoint, model)
    except (ValueError, RuntimeError) as error:
        raise ValueError(
            "Offline mode requires a local Ollama endpoint and model."
        ) from error


def check_command(args: argparse.Namespace) -> None:
    if getattr(args, "allow_remote", False):
        raise ValueError("Remote access is disabled in offline mode.")
    if args.command in {"generate", "generate-assessment"}:
        args.api_key = ""
        if args.command == "generate":
            from Backend.Core.generator_registry import generator_capability

            if args.dry_run or not generator_capability(args.subject).uses_ai:
                return
        check_provider(args.provider, args.model, args.ollama_url)
    elif args.command == "setup-mlx" and args.local_only:
        return
    elif args.command not in _LOCAL_COMMANDS:
        raise ValueError("This operation needs network access. Offline mode is on.")
    elif args.command in {"list-models", "ollama-status"}:
        _check_endpoint(args.ollama_url, "")
    elif args.command == "inspect-custom-page-layout":
        _check_endpoint("http://127.0.0.1:11434", args.model)


def _local_sockets_only(event: str, args: tuple[object, ...]) -> None:
    # Backstop for Python libraries, including HTTP redirects. Unix sockets
    # use a pathname, so only check host names and Internet address tuples.
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event in {"socket.connect", "socket.sendto"} and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if host not in _LOCAL_HOSTS:
        raise PermissionError("Offline mode blocks external network access.")


def restrict_bridge_process() -> None:
    """Apply before importing any model runtime in this single-command process."""
    for key in (
        "KELDIN_API_KEY",
        "PAPER_CREATOR_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "HF_TOKEN",
    ):
        os.environ.pop(key, None)
    os.environ.update(
        KELDIN_OFFLINE="1",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        NO_PROXY="*",
        no_proxy="*",
    )
    sys.addaudithook(_local_sockets_only)
