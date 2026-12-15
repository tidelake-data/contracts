"""등록 도구의 HTTP 어댑터와 진입점. 실제 소켓으로 레지스트리의 REST 응답을 흉내 낸 서버에 붙는다.

실제 레지스트리(HTTPS, 호환성 검사)와의 검증은 infra의 클러스터 테스트가 한다.
"""

import base64
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest
from register_schemas import HttpRegistry, main

ROOT = Path(__file__).resolve().parents[1]
USER, PASSWORD = "contracts", "test-password"  # 테스트 서버 전용 값
SUBJECT = "commerce.behavior.v1-value"


class StubRegistry(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.versions: dict[str, list[str]] = {}
        self.drop_writes = False

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: StubRegistry

    def log_message(self, format: str, *args: object) -> None:
        return None

    def _reply(self, status: int, body: object) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _authorized(self) -> bool:
        expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if self.headers.get("Authorization") == expected:
            return True
        self._reply(401, {"error_code": 401})
        return False

    def _subject(self) -> str:
        return unquote(self.path.split("/")[2])

    def do_GET(self) -> None:
        if not self._authorized():
            return
        stored = self.server.versions.get(self._subject())
        if not stored:
            self._reply(404, {"error_code": 40401})
            return
        self._reply(200, {"version": len(stored), "schema": stored[-1]})

    def do_POST(self) -> None:
        if not self._authorized():
            return
        length = int(self.headers["Content-Length"])
        schema = json.loads(self.rfile.read(length))["schema"]
        stored = self.server.versions.setdefault(self._subject(), [])
        known = any(json.loads(old) == json.loads(schema) for old in stored)
        if not known and not self.server.drop_writes:
            stored.append(schema)
        self._reply(200, {"id": 1})


@pytest.fixture
def registry() -> Iterator[StubRegistry]:
    server = StubRegistry()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def env(server: StubRegistry, password: str = PASSWORD) -> dict[str, str]:
    return {
        "SCHEMA_REGISTRY_URL": server.url + "/",
        "SCHEMA_REGISTRY_USER": USER,
        "SCHEMA_REGISTRY_PASSWORD": password,
    }


def test_http_registry_returns_none_for_unknown_subject(registry: StubRegistry) -> None:
    client = HttpRegistry(registry.url, USER, PASSWORD, None)

    assert client.latest("unknown-value") is None


def test_ingest_r7_command_registers_and_rerun_adds_no_version(
    registry: StubRegistry, capsys: pytest.CaptureFixture[str]
) -> None:
    """[INGEST-R7] 명령을 두 번 실행해도 주제의 버전은 하나이고 스키마는 계약과 같다."""
    assert main(env(registry), ROOT) == 0
    assert main(env(registry), ROOT) == 0

    stored = registry.versions[SUBJECT]
    assert len(stored) == 1
    assert json.loads(stored[0])["name"] == "UserBehaviorEvent"
    out = capsys.readouterr().out
    assert f"{SUBJECT}: 버전 1 (새 버전)" in out
    assert f"{SUBJECT}: 버전 1 (변경 없음)" in out


def test_ingest_r7_command_fails_on_rejected_credentials(
    registry: StubRegistry, capsys: pytest.CaptureFixture[str]
) -> None:
    """[INGEST-R7] 레지스트리가 요청을 거부하면 0이 아닌 값으로 끝나고 아무것도 등록되지 않는다."""
    assert main(env(registry, password="wrong"), ROOT) == 1  # noqa: S106

    assert registry.versions == {}
    assert "실패" in capsys.readouterr().err


def test_ingest_r7_command_fails_when_schema_is_not_stored(
    registry: StubRegistry, capsys: pytest.CaptureFixture[str]
) -> None:
    """[INGEST-R7] 등록 뒤 최신 스키마가 계약과 다르면 0이 아닌 값으로 끝난다."""
    registry.drop_writes = True

    assert main(env(registry), ROOT) == 1

    assert "-value: 등록 뒤 최신 스키마가 계약과 다르다" in capsys.readouterr().err
