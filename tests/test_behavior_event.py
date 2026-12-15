"""행동 이벤트 계약(commerce.behavior.v1)이 INGEST 요구사항을 지키는지 검증한다."""

import io
import json
import tomllib
from pathlib import Path
from typing import Any

import contract_check as cc
import fastavro
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOPIC = "commerce.behavior.v1"
SCHEMA_PATH = ROOT / "schemas/avro/commerce/behavior/UserBehaviorEvent.avsc"
EXAMPLES = ROOT / "examples" / TOPIC


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return loaded


def field(schema: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(f for f in schema["fields"] if f["name"] == name)
    return found


def example(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return loaded


def test_ingest_r1_event_id_is_a_required_uuid(schema: dict[str, Any]) -> None:
    """[INGEST-R1] event_id는 기본값 없는 UUID 문자열이고, 없거나 UUID가 아니면 거부된다."""
    event_id = field(schema, "event_id")
    assert event_id["type"] == {"type": "string", "logicalType": "uuid"}
    assert "default" not in event_id

    assert cc.validate_datum(schema, example("valid/view.json")) == []
    assert cc.validate_datum(schema, example("invalid/missing-event-id.json")) != []
    assert cc.validate_datum(schema, example("invalid/event-id-not-uuid.json")) != []


def test_ingest_r2_occurred_at_is_required_epoch_millis(schema: dict[str, Any]) -> None:
    """[INGEST-R2] occurred_at은 기본값 없는 밀리초 시각이고, 문자열 시각은 거부된다."""
    occurred_at = field(schema, "occurred_at")
    assert occurred_at["type"] == {"type": "long", "logicalType": "timestamp-millis"}
    assert "default" not in occurred_at

    assert cc.validate_datum(schema, example("invalid/occurred-at-as-text.json")) != []


def test_ingest_r3_topic_key_is_non_null_user_id(schema: dict[str, Any]) -> None:
    """[INGEST-R3] 토픽의 메시지 키는 user_id이고 null이 될 수 없다."""
    with (ROOT / "topics.toml").open("rb") as handle:
        topic = tomllib.load(handle)["topics"][TOPIC]
    assert topic["key"] == "user_id"
    assert field(schema, "user_id")["type"] == "string"

    assert cc.validate_datum(schema, example("invalid/null-user-id.json")) != []
    assert cc.check_topics(ROOT) == []


def test_ingest_r4_unknown_event_type_reads_as_unknown(schema: dict[str, Any]) -> None:
    """[INGEST-R4] 쓰는 쪽이 새 event_type을 보내도 옛 스키마로 읽으면 UNKNOWN이 된다."""
    event_type = field(schema, "event_type")["type"]
    assert event_type["default"] == "UNKNOWN"
    assert event_type["symbols"][0] == "UNKNOWN"

    newer = json.loads(json.dumps(schema))
    field(newer, "event_type")["type"]["symbols"].append("PURCHASE")
    datum = {**example("valid/view.json"), "event_type": "PURCHASE"}
    buffer = io.BytesIO()
    fastavro.schemaless_writer(buffer, fastavro.parse_schema(newer), datum)
    buffer.seek(0)

    read = fastavro.schemaless_reader(
        buffer, fastavro.parse_schema(newer), fastavro.parse_schema(json.loads(json.dumps(schema)))
    )

    assert isinstance(read, dict)
    assert read["event_type"] == "UNKNOWN"
    assert read["user_id"] == datum["user_id"]


def test_ingest_r4_writer_cannot_send_a_value_outside_its_schema(schema: dict[str, Any]) -> None:
    """[INGEST-R4] 자기 스키마에 없는 event_type은 보낼 수 없다."""
    assert cc.validate_datum(schema, example("invalid/unknown-event-type.json")) != []


def test_ingest_r5_all_examples_match_their_expectation() -> None:
    """[INGEST-R5] valid 예시는 모두 통과하고 invalid 예시는 모두 거부된다."""
    assert cc.check_schemas(ROOT) == []
    assert cc.check_examples(ROOT) == []
    assert len(list((EXAMPLES / "valid").glob("*.json"))) >= 2
    assert len(list((EXAMPLES / "invalid").glob("*.json"))) >= 5
