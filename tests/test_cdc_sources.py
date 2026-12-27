"""원천 테이블 셋의 계약(sources.toml, 토픽, 변경 레코드)이 CDC-R3을 지키는지 검증한다."""

import json
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import contract_check as cc
import pytest
from contract_check import Level

ROOT = Path(__file__).resolve().parents[1]
METADATA = ["op", "source_lsn", "source_ts_ms"]


@dataclass(frozen=True, slots=True)
class Expected:
    """원천 테이블 하나에 대해 계약이 가져야 하는 값."""

    table: str
    record: str
    key: str
    columns: tuple[str, ...]

    @property
    def source(self) -> str:
        return f"commerce.public.{self.table}"

    @property
    def topic(self) -> str:
        return f"commerce.cdc.{self.table}.v1"

    @property
    def schema_path(self) -> str:
        return f"schemas/avro/commerce/cdc/{self.record}.avsc"


SOURCES = [
    Expected(
        "products",
        "ProductChange",
        "product_id",
        ("product_id", "name", "category", "price", "status", "updated_at"),
    ),
    Expected(
        "customers",
        "CustomerChange",
        "customer_id",
        ("customer_id", "grade", "region", "status", "updated_at"),
    ),
    Expected(
        "orders",
        "OrderChange",
        "order_id",
        (
            "order_id",
            "customer_id",
            "product_id",
            "quantity",
            "amount",
            "status",
            "ordered_at",
            "updated_at",
        ),
    ),
]
each_source = pytest.mark.parametrize("expected", SOURCES, ids=lambda expected: expected.table)


def source(expected: Expected, root: Path = ROOT) -> dict[str, Any]:
    with (root / "sources.toml").open("rb") as handle:
        loaded: dict[str, Any] = tomllib.load(handle)["sources"][expected.source]
    return loaded


def schema(expected: Expected) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((ROOT / expected.schema_path).read_text("utf-8"))
    return loaded


def copy_of_contract(tmp_path: Path) -> Path:
    for name in ("sources.toml", "topics.toml"):
        shutil.copy(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / "schemas", tmp_path / "schemas")
    return tmp_path


def rewrite(path: Path, old: str, new: str) -> None:
    text = path.read_text("utf-8")
    assert old in text
    path.write_text(text.replace(old, new), "utf-8")


def test_cdc_r3_contract_defines_the_three_source_tables() -> None:
    """[CDC-R3] 계약의 원천 테이블은 products, customers, orders 셋이다."""
    with (ROOT / "sources.toml").open("rb") as handle:
        names = set(tomllib.load(handle)["sources"])

    assert names == {expected.source for expected in SOURCES}


@each_source
def test_cdc_r3_source_table_points_to_its_topic_and_key(expected: Expected) -> None:
    """[CDC-R3] 원천 테이블은 토픽 commerce.cdc.<테이블>.v1에 실리고 메시지 키는 기본 키다."""
    with (ROOT / "topics.toml").open("rb") as handle:
        topic = tomllib.load(handle)["topics"][expected.topic]

    assert source(expected)["topic"] == expected.topic
    assert source(expected)["primary_key"] == [expected.key]
    assert topic == {
        "schema": expected.schema_path,
        "key": expected.key,
        "description": topic["description"],
    }
    assert schema(expected)["namespace"] == "etl.commerce.cdc.v1"
    assert schema(expected)["name"] == expected.record


@each_source
def test_cdc_r3_record_fields_are_columns_then_change_metadata(expected: Expected) -> None:
    """[CDC-R3] 변경 레코드의 필드는 테이블의 컬럼(같은 순서)과 변경 정보 셋이다."""
    fields = schema(expected)["fields"]

    assert [column["name"] for column in source(expected)["columns"]] == list(expected.columns)
    assert [field["name"] for field in fields] == [*expected.columns, *METADATA]
    assert all(field.get("doc") for field in fields)


@each_source
def test_cdc_r3_columns_use_only_the_types_consumers_map(expected: Expected) -> None:
    """[CDC-R3] 원천 컬럼의 타입은 소비자가 옮길 줄 아는 text, bigint, timestamptz뿐이다."""
    types = {column["type"] for column in source(expected)["columns"]}

    assert types <= {"text", "bigint", "timestamptz"}


def test_cdc_r3_source_check_passes_for_the_contract() -> None:
    """[CDC-R3] 계약 검사가 원천 테이블 정의를 통과시킨다."""
    assert cc.check_sources(ROOT) == []


@each_source
def test_cdc_r3_source_check_rejects_reordered_columns(expected: Expected, tmp_path: Path) -> None:
    """[CDC-R3] 컬럼과 스키마 필드의 순서가 다르면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    lines = (root / "sources.toml").read_text("utf-8").splitlines()
    first = next(i for i, line in enumerate(lines) if f'name = "{expected.key}"' in line)
    lines[first], lines[first + 1] = lines[first + 1], lines[first]
    (root / "sources.toml").write_text("\n".join(lines), "utf-8")

    assert any("순서" in problem for problem in cc.check_sources(root))


@each_source
def test_cdc_r3_source_check_rejects_a_renamed_column(expected: Expected, tmp_path: Path) -> None:
    """[CDC-R3] 스키마에 없는 이름의 컬럼이 있으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(root / "sources.toml", f'name = "{expected.key}"', 'name = "renamed"')

    assert cc.check_sources(root) != []


@each_source
def test_cdc_r3_source_check_rejects_a_key_that_differs_from_the_topic(
    expected: Expected, tmp_path: Path
) -> None:
    """[CDC-R3] 기본 키가 토픽의 메시지 키와 다르면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(
        root / "sources.toml",
        f'primary_key = ["{expected.key}"]',
        'primary_key = ["status"]',
    )

    assert any("키" in problem for problem in cc.check_sources(root))


@each_source
def test_cdc_r3_source_check_rejects_nullability_mismatch(
    expected: Expected, tmp_path: Path
) -> None:
    """[CDC-R3] 컬럼은 null을 허용하는데 스키마 필드가 허용하지 않으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(
        root / "sources.toml",
        f'{{ name = "{expected.key}", type = "text", nullable = false }}',
        f'{{ name = "{expected.key}", type = "text", nullable = true }}',
    )

    assert any("null" in problem for problem in cc.check_sources(root))


@each_source
def test_cdc_r3_source_check_rejects_an_unknown_topic(expected: Expected, tmp_path: Path) -> None:
    """[CDC-R3] 싣는 토픽이 topics.toml에 없으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(
        root / "sources.toml", f'topic = "{expected.topic}"', 'topic = "commerce.cdc.nothing.v1"'
    )

    assert any("토픽" in problem for problem in cc.check_sources(root))


def test_cdc_r3_contract_without_sources_passes(tmp_path: Path) -> None:
    """[CDC-R3] sources.toml이 없는 계약은 원천 테이블 검사에서 문제가 없다."""
    assert cc.check_sources(tmp_path) == []


@each_source
@pytest.mark.parametrize("kind", ["valid", "invalid"])
def test_cdc_r3_examples_are_judged_by_the_schema(expected: Expected, kind: str) -> None:
    """[CDC-R3] 통과 예시(삽입, 삭제)는 검증되고, 키가 null이거나 타입이 다른 예시는 거부된다."""
    paths = sorted((ROOT / "examples" / expected.topic / kind).glob("*.json"))
    assert len(paths) >= 2
    for path in paths:
        problems = cc.validate_datum(schema(expected), json.loads(path.read_text("utf-8")))
        assert (problems == []) is (kind == "valid")


NEW_COLUMN = "memo"


def with_new_column(expected: Expected, field: dict[str, Any]) -> str:
    """테이블 컬럼의 끝, 변경 정보 앞에 필드 하나를 더한 스키마(원천에 컬럼을 더할 때의 모양)."""
    changed = schema(expected)
    position = len(expected.columns)
    changed["fields"] = [*changed["fields"][:position], field, *changed["fields"][position:]]
    return json.dumps(changed, ensure_ascii=False)


def add_source_column(root: Path, expected: Expected, nullable: bool) -> None:
    lines = (root / "sources.toml").read_text("utf-8").splitlines()
    start = lines.index(f'[sources."{expected.source}"]')
    last = next(i for i in range(start, len(lines)) if 'name = "updated_at"' in lines[i])
    column = f'  {{ name = "{NEW_COLUMN}", type = "text", nullable = {str(nullable).lower()} }},'
    lines.insert(last + 1, column)
    (root / "sources.toml").write_text("\n".join(lines) + "\n", "utf-8")


@each_source
def test_cdcops_r7_adding_a_nullable_column_is_minor(expected: Expected, tmp_path: Path) -> None:
    """[CDCOPS-R7] null 허용 컬럼(기본값 null인 필드)을 더하면 minor이고 원천 정의와 맞는다."""
    old = (ROOT / expected.schema_path).read_text("utf-8")
    new = with_new_column(
        expected,
        {"name": NEW_COLUMN, "type": ["null", "string"], "default": None, "doc": "더한 컬럼."},
    )
    root = copy_of_contract(tmp_path)
    (root / expected.schema_path).write_text(new, "utf-8")
    add_source_column(root, expected, nullable=True)

    assert cc.classify_change(old, new) is Level.MINOR
    assert cc.check_sources(root) == []


@each_source
def test_cdcops_r7_adding_a_non_null_column_is_major(expected: Expected) -> None:
    """[CDCOPS-R7] null 불가 컬럼(기본값 없는 필드)을 더하면 옛 레코드를 읽지 못해 major다."""
    old = (ROOT / expected.schema_path).read_text("utf-8")
    new = with_new_column(expected, {"name": NEW_COLUMN, "type": "string", "doc": "더한 컬럼."})

    assert cc.classify_change(old, new) is Level.MAJOR


def test_cdc_r3_version_is_raised_for_the_new_schemas() -> None:
    """[CDC-R3] 새 스키마 추가(minor)에 맞춰 VERSION이 0.5.0 이상이다."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8")
    assert cc.check_version("0.4.0", version, Level.MINOR) is None
