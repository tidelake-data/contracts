"""격리 토픽 계약(commerce.behavior.dlq.v1)이 INGEST-R12를 지키는지 검증한다."""

import json
import tomllib
from pathlib import Path
from typing import Any

import contract_check as cc
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOPIC = "commerce.behavior.dlq.v1"
SCHEMA_PATH = ROOT / "schemas/avro/commerce/behavior/QuarantinedRecord.avsc"
EXAMPLES = ROOT / "examples" / TOPIC
NULLABLE_BYTES = ["null", "bytes"]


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


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("source_topic", "string"),
        ("source_partition", "int"),
        ("source_offset", "long"),
        ("reason", "string"),
        ("job", "string"),
    ],
)
def test_ingest_r12_origin_reason_and_job_are_required(
    schema: dict[str, Any], name: str, kind: str
) -> None:
    """[INGEST-R12] 원본의 토픽·파티션·오프셋, 사유 코드, 잡 이름은 기본값 없는 필수 필드다."""
    found = field(schema, name)
    assert found["type"] == kind
    assert "default" not in found


def test_ingest_r12_original_bytes_are_optional(schema: dict[str, Any]) -> None:
    """[INGEST-R12] 원본 키와 값의 바이트는 해독 불가일 때만 채우므로 null이 기본이다."""
    for name in ("source_key", "source_value"):
        found = field(schema, name)
        assert found["type"] == NULLABLE_BYTES
        assert found["default"] is None


def test_ingest_r12_undecodable_example_carries_original_bytes(schema: dict[str, Any]) -> None:
    """[INGEST-R12] 해독 불가 예시는 원본 바이트를 가진 채로 통과한다."""
    datum = example("valid/undecodable.json")
    assert datum["reason"] == "UNDECODABLE"
    assert datum["source_value"] is not None
    assert cc.validate_datum(schema, datum) == []


def test_ingest_r12_rule_violation_example_has_no_bytes(schema: dict[str, Any]) -> None:
    """[INGEST-R12] 규칙 위반 예시는 원본 위치만 가지고 통과한다."""
    datum = example("valid/missing-product.json")
    assert datum["source_key"] is None
    assert datum["source_value"] is None
    assert cc.validate_datum(schema, datum) == []


@pytest.mark.parametrize(
    "name",
    ["missing-reason.json", "null-job.json", "offset-as-text.json", "missing-source-topic.json"],
)
def test_ingest_r12_incomplete_records_are_rejected(schema: dict[str, Any], name: str) -> None:
    """[INGEST-R12] 사유, 잡, 원본 위치가 빠지거나 형식이 틀린 격리 메시지는 거부된다."""
    assert cc.validate_datum(schema, example(f"invalid/{name}")) != []


def test_ingest_r12_topic_has_no_message_key() -> None:
    """[INGEST-R12] 격리 토픽은 메시지 키가 없고, 토픽 검사를 통과한다."""
    with (ROOT / "topics.toml").open("rb") as handle:
        topic = tomllib.load(handle)["topics"][TOPIC]
    assert "key" not in topic
    assert cc.check_topics(ROOT) == []
    assert cc.check_examples(ROOT) == []
