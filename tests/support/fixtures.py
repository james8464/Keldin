"""Small test doubles and assertions shared by backend tests."""


def required[T](value: T | None) -> T:
    """Fail at the point where a fixture is expected to provide a value."""
    assert value is not None
    return value


class RequestOnlyClient:
    """Reject model calls on deterministic paths unless the test provides a reply."""

    def generate_json(self, prompt: str) -> dict[str, object]:
        raise AssertionError("Unexpected model request")


class OfflineAssessmentClient(RequestOnlyClient):
    provider = "test"
    model = "fixture"
    supports_parallel_generation = False
