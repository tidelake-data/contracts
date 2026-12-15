"""토픽의 값 스키마를 스키마 레지스트리에 등록한다(INGEST-R7).

생산자는 스키마를 등록하지 않는다. 계약에 있는 스키마만 이 도구로 레지스트리에 들어간다.

    uv run python tools/register_schemas.py

접속 정보는 환경변수로 받는다(이름은 .env.example).
"""

import base64
import json
import os
import ssl
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parents[1]
CONTENT_TYPE = "application/vnd.schemaregistry.v1+json"
NOT_FOUND = 404


@dataclass(frozen=True, slots=True)
class Registration:
    subject: str
    schema: str


@dataclass(frozen=True, slots=True)
class Registered:
    version: int
    schema: str


@dataclass(frozen=True, slots=True)
class Outcome:
    subject: str
    version: int
    created: bool


class RegistrationError(Exception):
    """등록한 뒤에도 레지스트리의 최신 스키마가 계약과 다르다."""


class Registry(Protocol):
    def latest(self, subject: str) -> Registered | None: ...

    def register(self, subject: str, schema: str) -> None: ...


def planned(root: Path) -> list[Registration]:
    """토픽 정의에서 등록할 주제와 스키마를 만든다. 주제 이름은 `<토픽>-value`다."""
    topics = tomllib.loads((root / "topics.toml").read_text(encoding="utf-8"))["topics"]
    return [
        Registration(f"{name}-value", (root / topic["schema"]).read_text(encoding="utf-8"))
        for name, topic in sorted(topics.items())
    ]


def register_all(registrations: list[Registration], registry: Registry) -> list[Outcome]:
    """모두 등록하고, 주제마다 최신 스키마가 계약과 같은지 확인한다."""
    outcomes = []
    for registration in registrations:
        before = registry.latest(registration.subject)
        registry.register(registration.subject, registration.schema)
        after = registry.latest(registration.subject)
        if after is None or json.loads(after.schema) != json.loads(registration.schema):
            raise RegistrationError(f"{registration.subject}: 등록 뒤 최신 스키마가 계약과 다르다")
        created = before is None or before.version != after.version
        outcomes.append(Outcome(registration.subject, after.version, created))
    return outcomes


class HttpRegistry:
    """Confluent Schema Registry의 REST API 어댑터. 판정 로직은 두지 않는다."""

    def __init__(self, url: str, user: str, password: str, ca_file: str | None) -> None:
        self._url = url.rstrip("/")
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}", "Content-Type": CONTENT_TYPE}
        self._context = ssl.create_default_context(cafile=ca_file) if ca_file else None

    def _call(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310  # 주소는 운영자가 준 레지스트리 URL이다
            f"{self._url}{path}", data=data, headers=self._headers, method=method
        )
        with urllib.request.urlopen(request, context=self._context, timeout=30) as response:  # noqa: S310
            return json.loads(response.read())

    def latest(self, subject: str) -> Registered | None:
        quoted = urllib.parse.quote(subject, safe="")
        try:
            found = self._call("GET", f"/subjects/{quoted}/versions/latest")
        except urllib.error.HTTPError as error:
            if error.code == NOT_FOUND:
                return None
            raise
        return Registered(int(found["version"]), str(found["schema"]))

    def register(self, subject: str, schema: str) -> None:
        quoted = urllib.parse.quote(subject, safe="")
        self._call("POST", f"/subjects/{quoted}/versions", {"schema": schema})


def main(env: Mapping[str, str] | None = None, root: Path = ROOT) -> int:
    env = os.environ if env is None else env
    registry = HttpRegistry(
        env["SCHEMA_REGISTRY_URL"],
        env["SCHEMA_REGISTRY_USER"],
        env["SCHEMA_REGISTRY_PASSWORD"],
        env.get("SCHEMA_REGISTRY_CA_FILE"),
    )
    try:
        outcomes = register_all(planned(root), registry)
    except (RegistrationError, urllib.error.URLError) as error:
        print(f"[register] 실패: {error}", file=sys.stderr)
        return 1
    for outcome in outcomes:
        state = "새 버전" if outcome.created else "변경 없음"
        print(f"[register] {outcome.subject}: 버전 {outcome.version} ({state})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
