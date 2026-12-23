"""원천 테이블 products의 계약(sources.toml, 토픽, 변경 레코드)이 CDC-R3을 지키는지 검증한다."""

import json
import shutil
import tomllib
from pathlib import Path
from typing import Any

import contract_check as cc
import pytest
from contract_check import Level

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "commerce.public.products"
TOPIC = "commerce.cdc.products.v1"
SCHEMA = "schemas/avro/commerce/cdc/ProductChange.avsc"
COLUMNS = ["product_id", "name", "category", "price", "status", "updated_at"]
METADATA = ["op", "source_lsn", "source_ts_ms"]


def source(root: Path = ROOT) -> dict[str, Any]:
    with (root / "sources.toml").open("rb") as handle:
        loaded: dict[str, Any] = tomllib.load(handle)["sources"][SOURCE]
    return loaded


def schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((ROOT / SCHEMA).read_text("utf-8"))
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


def test_cdc_r3_source_table_points_to_its_topic_and_key() -> None:
    """[CDC-R3] 원천 테이블 products는 토픽 commerce.cdc.products.v1에 실리고 키는 product_id다."""
    with (ROOT / "topics.toml").open("rb") as handle:
        topic = tomllib.load(handle)["topics"][TOPIC]

    assert source()["topic"] == TOPIC
    assert source()["primary_key"] == ["product_id"]
    assert topic == {"schema": SCHEMA, "key": "product_id", "description": topic["description"]}
    assert schema()["namespace"] == "etl.commerce.cdc.v1"


def test_cdc_r3_record_fields_are_columns_then_change_metadata() -> None:
    """[CDC-R3] 변경 레코드의 필드는 테이블의 컬럼(같은 순서)과 변경 정보 셋이다."""
    assert [column["name"] for column in source()["columns"]] == COLUMNS
    assert [f["name"] for f in schema()["fields"]] == [*COLUMNS, *METADATA]
    assert all(f.get("doc") for f in schema()["fields"])


def test_cdc_r3_source_check_passes_for_the_contract() -> None:
    """[CDC-R3] 계약 검사가 원천 테이블 정의를 통과시킨다."""
    assert cc.check_sources(ROOT) == []


def test_cdc_r3_source_check_rejects_reordered_columns(tmp_path: Path) -> None:
    """[CDC-R3] 컬럼과 스키마 필드의 순서가 다르면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    text = (root / "sources.toml").read_text("utf-8")
    lines = text.splitlines()
    first = next(i for i, line in enumerate(lines) if 'name = "name"' in line)
    lines[first], lines[first + 1] = lines[first + 1], lines[first]
    (root / "sources.toml").write_text("\n".join(lines), "utf-8")

    assert any("순서" in problem for problem in cc.check_sources(root))


def test_cdc_r3_source_check_rejects_a_column_missing_from_the_schema(tmp_path: Path) -> None:
    """[CDC-R3] 스키마에 없는 컬럼이 있으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(root / "sources.toml", 'name = "category"', 'name = "brand"')

    assert cc.check_sources(root) != []


def test_cdc_r3_source_check_rejects_a_key_that_differs_from_the_topic(tmp_path: Path) -> None:
    """[CDC-R3] 기본 키가 토픽의 메시지 키와 다르면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(root / "sources.toml", 'primary_key = ["product_id"]', 'primary_key = ["name"]')

    assert any("키" in problem for problem in cc.check_sources(root))


def test_cdc_r3_source_check_rejects_nullability_mismatch(tmp_path: Path) -> None:
    """[CDC-R3] 컬럼은 null을 허용하는데 스키마 필드가 허용하지 않으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(
        root / "sources.toml",
        '{ name = "category", type = "text", nullable = false }',
        '{ name = "category", type = "text", nullable = true }',
    )

    assert any("null" in problem for problem in cc.check_sources(root))


def test_cdc_r3_source_check_rejects_an_unknown_topic(tmp_path: Path) -> None:
    """[CDC-R3] 싣는 토픽이 topics.toml에 없으면 검사가 실패한다."""
    root = copy_of_contract(tmp_path)
    rewrite(root / "sources.toml", f'topic = "{TOPIC}"', 'topic = "commerce.cdc.nothing.v1"')

    assert any("토픽" in problem for problem in cc.check_sources(root))


def test_cdc_r3_contract_without_sources_passes(tmp_path: Path) -> None:
    """[CDC-R3] sources.toml이 없는 계약은 원천 테이블 검사에서 문제가 없다."""
    assert cc.check_sources(tmp_path) == []


@pytest.mark.parametrize("kind", ["valid", "invalid"])
def test_cdc_r3_examples_are_judged_by_the_schema(kind: str) -> None:
    """[CDC-R3] 통과 예시는 검증되고(삽입, 삭제), 키가 null이거나 가격이 문자인 예시는 거부된다."""
    paths = sorted((ROOT / "examples" / TOPIC / kind).glob("*.json"))
    assert len(paths) >= 2
    for path in paths:
        problems = cc.validate_datum(schema(), json.loads(path.read_text("utf-8")))
        assert (problems == []) is (kind == "valid")


def test_cdc_r3_version_is_raised_for_the_new_schema() -> None:
    """[CDC-R3] 새 스키마 추가(minor)에 맞춰 VERSION이 0.4.0 이상이다."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8")
    assert cc.check_version("0.3.0", version, Level.MINOR) is None
