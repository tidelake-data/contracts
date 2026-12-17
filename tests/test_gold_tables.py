"""gold 테이블 계약(tables.toml과 세 레코드)이 GOLD-R13을 지키는지 검증한다."""

import json
import tomllib
from pathlib import Path
from typing import Any

import contract_check as cc
import pytest
from contract_check import Level

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas/avro/commerce/behavior"
TIMESTAMP = {"type": "long", "logicalType": "timestamp-millis"}
NULLABLE_TIMESTAMP = ["null", TIMESTAMP]

# 테이블 → (레코드 이름, 키 필드, 값 필드). 메인 레포 설계 문서의 "계약 변경" 표와 같다.
TABLES: dict[str, tuple[str, list[str], list[str]]] = {
    "gold.behavior_counts_1m": (
        "BehaviorCount1m",
        ["window_start", "event_type", "platform"],
        ["event_count"],
    ),
    "gold.product_activity_1m": (
        "ProductActivity1m",
        ["window_start", "product_id"],
        [
            "view_count",
            "click_count",
            "add_to_cart_count",
            "remove_from_cart_count",
            "add_quantity",
            "remove_quantity",
            "event_count",
        ],
    ),
    "gold.session_funnel": (
        "SessionFunnel",
        ["session_id"],
        [
            "event_count",
            "first_event_at",
            "last_event_at",
            "first_view_at",
            "first_click_at",
            "first_add_to_cart_at",
        ],
    ),
}
FIRST_STEP_FIELDS = ["first_view_at", "first_click_at", "first_add_to_cart_at"]


def tables() -> dict[str, dict[str, Any]]:
    with (ROOT / "tables.toml").open("rb") as handle:
        loaded: dict[str, dict[str, Any]] = tomllib.load(handle)["tables"]
    return loaded


def schema(record: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((SCHEMA_DIR / f"{record}.avsc").read_text("utf-8"))
    return loaded


def field(record: str, name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(f for f in schema(record)["fields"] if f["name"] == name)
    return found


def examples(table: str, kind: str) -> list[Path]:
    return sorted((ROOT / "examples" / table / kind).glob("*.json"))


def test_gold_r13_three_tables_are_defined() -> None:
    """[GOLD-R13] tables.toml은 gold 테이블 셋을 정의하고 테이블 검사를 통과한다."""
    assert sorted(tables()) == sorted(TABLES)
    assert cc.check_tables(ROOT) == []


@pytest.mark.parametrize("table", sorted(TABLES))
def test_gold_r13_table_points_to_its_record_and_keys(table: str) -> None:
    """[GOLD-R13] 테이블마다 스키마와 키 필드가 설계와 같다."""
    record, keys, _ = TABLES[table]
    meta = tables()[table]
    assert meta["schema"] == f"schemas/avro/commerce/behavior/{record}.avsc"
    assert meta["key"] == keys
    assert schema(record)["namespace"] == "etl.commerce.behavior.gold.v1"


@pytest.mark.parametrize("table", sorted(TABLES))
def test_gold_r13_columns_are_keys_then_values(table: str) -> None:
    """[GOLD-R13] 스키마의 필드는 키와 값이 전부이고 순서가 같다(두 저장소의 컬럼이 된다)."""
    record, keys, values = TABLES[table]
    assert [f["name"] for f in schema(record)["fields"]] == [*keys, *values]


@pytest.mark.parametrize("table", sorted(TABLES))
def test_gold_r13_every_field_says_why_it_exists(table: str) -> None:
    """[GOLD-R13] 모든 필드에 설명이 있다."""
    record, _, _ = TABLES[table]
    assert all(f.get("doc") for f in schema(record)["fields"])


def test_gold_r13_event_type_and_platform_are_text() -> None:
    """[GOLD-R13] event_type과 platform은 enum이 아니라 문자열이다(값이 늘어도 읽힌다)."""
    assert field("BehaviorCount1m", "event_type")["type"] == "string"
    assert field("BehaviorCount1m", "platform")["type"] == "string"


@pytest.mark.parametrize("record", ["BehaviorCount1m", "ProductActivity1m"])
def test_gold_r13_window_start_is_a_timestamp(record: str) -> None:
    """[GOLD-R13] 구간의 시작은 UTC 밀리초 시각이다."""
    assert field(record, "window_start")["type"] == TIMESTAMP


@pytest.mark.parametrize(
    ("record", "name"),
    [
        (record, name)
        for record, _, values in TABLES.values()
        for name in values
        if name.endswith(("_count", "_quantity"))
    ],
)
def test_gold_r13_counts_are_required_longs(record: str, name: str) -> None:
    """[GOLD-R13] 건수와 수량은 기본값 없는 long이다."""
    found = field(record, name)
    assert found["type"] == "long"
    assert "default" not in found


def test_gold_r13_session_span_is_required_and_steps_are_optional() -> None:
    """[GOLD-R13] 세션의 첫·마지막 시각은 필수이고, 단계별 첫 시각은 없으면 null이다."""
    for name in ("first_event_at", "last_event_at"):
        assert field("SessionFunnel", name)["type"] == TIMESTAMP
    for name in FIRST_STEP_FIELDS:
        found = field("SessionFunnel", name)
        assert found["type"] == NULLABLE_TIMESTAMP
        assert found["default"] is None


@pytest.mark.parametrize("table", sorted(TABLES))
def test_gold_r13_valid_examples_pass(table: str) -> None:
    """[GOLD-R13] 테이블의 통과 예시는 스키마로 검증된다."""
    record, _, _ = TABLES[table]
    paths = examples(table, "valid")
    assert paths
    for path in paths:
        assert cc.validate_datum(schema(record), json.loads(path.read_text("utf-8"))) == []


@pytest.mark.parametrize("table", sorted(TABLES))
def test_gold_r13_invalid_examples_are_rejected(table: str) -> None:
    """[GOLD-R13] 키가 null이거나 값의 형식이 틀린 예시는 거부된다."""
    record, _, _ = TABLES[table]
    paths = examples(table, "invalid")
    assert len(paths) >= 2
    for path in paths:
        assert cc.validate_datum(schema(record), json.loads(path.read_text("utf-8"))) != []


def test_gold_r13_session_without_cart_step_passes() -> None:
    """[GOLD-R13] 담기까지 가지 않은 세션은 그 단계의 시각이 null인 채로 통과한다."""
    path = ROOT / "examples/gold.session_funnel/valid/view-only.json"
    datum = json.loads(path.read_text("utf-8"))
    assert datum["first_view_at"] is not None
    assert datum["first_add_to_cart_at"] is None
    assert cc.validate_datum(schema("SessionFunnel"), datum) == []


def test_gold_r13_examples_pass_the_contract_check() -> None:
    """[GOLD-R13] 계약 검사가 테이블의 예시를 토픽과 같은 방식으로 통과시킨다."""
    assert cc.check_examples(ROOT) == []


def test_gold_r13_version_is_raised_for_new_schemas() -> None:
    """[GOLD-R13] 새 스키마 추가(minor)에 맞춰 VERSION이 0.3.0 이상이다."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8")
    assert cc.check_version("0.2.0", version, Level.MINOR) is None
    assert cc.parse_version(version) >= (0, 3, 0)
