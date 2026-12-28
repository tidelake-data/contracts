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


def test_gold_r13_gold_tables_are_defined() -> None:
    """[GOLD-R13] tables.toml은 gold 테이블 셋과 ENRICH 테이블 하나를 정의하고 검사를 통과한다."""
    assert sorted(tables()) == sorted([*TABLES, ENRICH_TABLE])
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


# --- ENRICH: 상품 정보를 붙인 카테고리 지표 --------------------------------

# 메인 레포 변경 014 설계 문서의 "계약 변경" 표와 같다.
ENRICH_TABLE = "gold.category_activity_1m"
ENRICH_SCHEMA = "schemas/avro/commerce/enrich/CategoryActivity1m.avsc"
ENRICH_KEYS = ["window_start", "category"]
ENRICH_VALUES = [
    "view_count",
    "click_count",
    "add_to_cart_count",
    "add_amount",
    "event_count",
    "order_count",
    "order_amount",
    "emitted_at",
]
ENRICH_TIMESTAMPS = ["window_start", "emitted_at"]


def enrich_schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((ROOT / ENRICH_SCHEMA).read_text("utf-8"))
    return loaded


def enrich_fields() -> dict[str, dict[str, Any]]:
    return {f["name"]: f for f in enrich_schema()["fields"]}


def test_enrich_r1_category_activity_table_points_to_its_record_and_keys() -> None:
    """[ENRICH-R1] gold.category_activity_1m은 새 스키마와 키 window_start, category를 가리킨다."""
    meta = tables()[ENRICH_TABLE]
    assert meta["schema"] == ENRICH_SCHEMA
    assert meta["key"] == ENRICH_KEYS
    assert enrich_schema()["name"] == "CategoryActivity1m"
    assert enrich_schema()["namespace"] == "etl.commerce.enrich.gold.v1"


def test_enrich_r1_columns_are_keys_then_values() -> None:
    """[ENRICH-R1] 스키마의 필드는 키와 값이 전부이고 순서가 같다(두 저장소의 컬럼이 된다)."""
    assert [f["name"] for f in enrich_schema()["fields"]] == [*ENRICH_KEYS, *ENRICH_VALUES]


def test_enrich_r1_field_types_follow_the_design() -> None:
    """[ENRICH-R1] 시각은 timestamp-millis, category는 문자열, 나머지는 기본값 없는 long이다."""
    fields = enrich_fields()
    assert fields["category"]["type"] == "string"
    for name in ENRICH_TIMESTAMPS:
        assert fields[name]["type"] == TIMESTAMP
    numbers = [n for n in ENRICH_VALUES if n not in ENRICH_TIMESTAMPS]
    for name in numbers:
        assert fields[name]["type"] == "long"
    assert all("default" not in f for f in fields.values())


def test_enrich_r1_every_field_says_why_it_exists() -> None:
    """[ENRICH-R1] 모든 필드와 레코드에 설명이 있다."""
    assert enrich_schema().get("doc")
    assert all(f.get("doc") for f in enrich_schema()["fields"])


def test_enrich_r1_valid_examples_pass() -> None:
    """[ENRICH-R1] 통과 예시(UNKNOWN 카테고리, 건수가 0이 된 행 포함)는 스키마로 검증된다."""
    paths = examples(ENRICH_TABLE, "valid")
    assert len(paths) >= 2
    for path in paths:
        assert cc.validate_datum(enrich_schema(), json.loads(path.read_text("utf-8"))) == []


def test_enrich_r1_invalid_examples_are_rejected() -> None:
    """[ENRICH-R1] 키가 없거나 버전 컬럼이 null이거나 금액의 형식이 틀린 예시는 거부된다."""
    paths = examples(ENRICH_TABLE, "invalid")
    assert len(paths) >= 3
    for path in paths:
        assert cc.validate_datum(enrich_schema(), json.loads(path.read_text("utf-8"))) != []


def test_enrichops_r1_category_activity_versions_by_emitted_at() -> None:
    """[ENRICHOPS-R1] 이 테이블의 ClickHouse 버전 컬럼은 tables.toml이 정한 emitted_at이다."""
    assert tables()[ENRICH_TABLE]["version"] == "emitted_at"
    assert cc.check_tables(ROOT) == []


def test_enrichops_r1_other_tables_keep_the_default_version() -> None:
    """[ENRICHOPS-R1] version을 적지 않은 기존 테이블은 기본값 event_count를 쓴다."""
    for table in TABLES:
        assert "version" not in tables()[table]
        assert cc.table_version(tables()[table]) == "event_count"
    assert cc.table_version(tables()[ENRICH_TABLE]) == "emitted_at"


def test_enrich_r1_version_is_raised_for_the_new_schema() -> None:
    """[ENRICH-R1] 새 스키마 추가(minor)에 맞춰 VERSION이 0.6.0에서 0.7.0 이상으로 올랐다."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8")
    assert cc.check_version("0.6.0", version, Level.MINOR) is None
