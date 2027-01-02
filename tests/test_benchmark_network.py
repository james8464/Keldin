"""Network diagnostics must remain bounded and optional."""

import io
from types import SimpleNamespace

import pytest

from Backend.Core import benchmark


class Response(io.BytesIO):
    status = 200

    def close(self):
        self.consumed = self.tell()
        super().close()


def test_download_stops_at_sample_limit(monkeypatch):
    response = Response(b"x" * (benchmark.NETWORK_SAMPLE_LIMIT + 1))

    def opener(handler):
        assert (
            handler.redirect_request(None, None, 302, "", {}, "https://example.org")
            is None
        )
        return SimpleNamespace(open=lambda request, timeout: response)

    monkeypatch.setattr(benchmark.urllib.request, "build_opener", opener)
    speed = benchmark.network_download_mb_s()
    assert speed is not None and speed > 0
    assert response.closed and response.consumed == benchmark.NETWORK_SAMPLE_LIMIT


@pytest.mark.parametrize(
    "error", [ValueError(), OSError(), benchmark.http.client.IncompleteRead(b"")]
)
def test_local_probe_failure_is_not_fatal(monkeypatch, error):
    def unavailable(request, *, timeout):
        assert request.full_url == "http://127.0.0.1:11434/api/tags"
        assert timeout < 1
        raise error

    monkeypatch.setattr(benchmark, "open_ollama_request", unavailable)
    assert benchmark.ollama_latency_ms() is None
