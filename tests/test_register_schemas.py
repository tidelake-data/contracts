"""스키마 등록 도구의 검증(INGEST-R7)."""

import json
from pathlib import Path

import pytest
from register_schemas import (
    Registered,
    Registration,
    RegistrationError,
    planned,
    register_all,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = '{"type": "record", "name": "A", "fields": [{"name": "id", "type": "string"}]}'


class FakeRegistry:
    """같은 스키마를 다시 받으면 버전을 늘리지 않는, 레지스트리의 동작을 흉내 낸 가짜."""

    def __init__(self) -> None:
        self.versions: dict[str, list[str]] = {}

    def latest(self, subject: str) -> Registered | None:
        stored = self.versions.get(subject)
        return Registered(len(stored), stored[-1]) if stored else None

    def register(self, subject: str, schema: str) -> None:
        stored = self.versions.setdefault(subject, [])
        if not any(json.loads(old) == json.loads(schema) for old in stored):
            stored.append(schema)


class DroppingRegistry(FakeRegistry):
    def register(self, subject: str, schema: str) -> None:
        return None


def test_ingest_r7_every_topic_maps_to_its_value_subject() -> None:
    """[INGEST-R7] 토픽마다 주제 `<토픽>-value`에 그 토픽의 스키마를 등록한다."""
    registrations = planned(ROOT)

    by_subject = {r.subject: json.loads(r.schema) for r in registrations}
    assert set(by_subject) == {
        "commerce.behavior.v1-value",
        "commerce.behavior.dlq.v1-value",
        "commerce.cdc.dlq.v1-value",
        "commerce.cdc.products.v1-value",
        "commerce.cdc.customers.v1-value",
        "commerce.cdc.orders.v1-value",
    }
    assert by_subject["commerce.behavior.v1-value"]["name"] == "UserBehaviorEvent"


def test_ingest_r7_first_run_registers_the_schema() -> None:
    """[INGEST-R7] 처음 실행하면 주제의 최신 스키마가 계약의 스키마가 된다."""
    registry = FakeRegistry()

    outcomes = register_all([Registration("t-value", SCHEMA)], registry)

    assert [(o.subject, o.version, o.created) for o in outcomes] == [("t-value", 1, True)]
    latest = registry.latest("t-value")
    assert latest is not None
    assert json.loads(latest.schema) == json.loads(SCHEMA)


def test_ingest_r7_second_run_adds_no_version() -> None:
    """[INGEST-R7] 다시 실행해도 버전이 늘지 않는다."""
    registry = FakeRegistry()
    register_all([Registration("t-value", SCHEMA)], registry)

    outcomes = register_all([Registration("t-value", SCHEMA)], registry)

    assert [(o.version, o.created) for o in outcomes] == [(1, False)]
    assert len(registry.versions["t-value"]) == 1


def test_ingest_r7_changed_schema_becomes_a_new_version() -> None:
    """[INGEST-R7] 스키마가 바뀌면 새 버전으로 등록된다."""
    registry = FakeRegistry()
    register_all([Registration("t-value", SCHEMA)], registry)
    changed = json.loads(SCHEMA)
    changed["fields"].append({"name": "note", "type": "string", "default": ""})

    outcomes = register_all([Registration("t-value", json.dumps(changed))], registry)

    assert [(o.version, o.created) for o in outcomes] == [(2, True)]


def test_ingest_r7_fails_when_latest_differs_after_registering() -> None:
    """[INGEST-R7] 등록한 뒤 최신 스키마가 계약과 다르면 실패한다."""
    with pytest.raises(RegistrationError, match="t-value"):
        register_all([Registration("t-value", SCHEMA)], DroppingRegistry())
