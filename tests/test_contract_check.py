"""계약 검사 도구의 판정 규칙 검증."""

import json
import subprocess
from pathlib import Path
from typing import Any

import contract_check as cc
import pytest
from contract_check import Level

BASE: dict[str, Any] = {
    "type": "record",
    "name": "E",
    "namespace": "x",
    "doc": "설명",
    "fields": [
        {"name": "a", "type": "string", "doc": "a"},
        {
            "name": "t",
            "type": {
                "type": "enum",
                "name": "T",
                "symbols": ["UNKNOWN", "A"],
                "default": "UNKNOWN",
            },
        },
    ],
}


def variant(**changes: Any) -> str:
    schema = json.loads(json.dumps(BASE))
    if "add_field" in changes:
        schema["fields"].append(changes["add_field"])
    if "drop_field" in changes:
        schema["fields"] = [f for f in schema["fields"] if f["name"] != changes["drop_field"]]
    if "doc" in changes:
        schema["doc"] = changes["doc"]
    if "retype" in changes:
        schema["fields"][0]["type"] = changes["retype"]
    if "add_symbol" in changes:
        schema["fields"][1]["type"]["symbols"].append(changes["add_symbol"])
    return json.dumps(schema)


OLD = json.dumps(BASE)
OPTIONAL_FIELD = {"name": "b", "type": ["null", "string"], "default": None}


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        (OLD, Level.NONE),
        (json.dumps(BASE, indent=4), Level.NONE),
        (variant(doc="다른 설명"), Level.PATCH),
        (variant(add_field=OPTIONAL_FIELD), Level.MINOR),
        (variant(add_symbol="B"), Level.MINOR),
        (variant(add_field={"name": "b", "type": "string"}), Level.MAJOR),
        (variant(drop_field="a"), Level.MAJOR),
        (variant(retype="long"), Level.MAJOR),
        (None, Level.MAJOR),
    ],
    ids=[
        "같음", "서식만", "설명만", "기본값 있는 필드 추가", "enum 값 추가",
        "기본값 없는 필드 추가", "필드 삭제", "타입 변경", "스키마 삭제",
    ],
)  # fmt: skip
def test_ingest_r6_change_level(new: str | None, expected: Level) -> None:
    """[INGEST-R6] 스키마 변경은 깨짐(MAJOR)·추가(MINOR)·설명(PATCH)으로 분류된다."""
    assert cc.classify_change(OLD, new) == expected


def test_ingest_r6_new_schema_is_minor() -> None:
    """[INGEST-R6] 새 스키마 추가는 MINOR다."""
    assert cc.classify_change(None, OLD) == Level.MINOR


@pytest.mark.parametrize(
    ("old", "new", "required", "ok"),
    [
        ("1.2.3", "1.2.3", Level.NONE, True),
        ("1.2.3", "1.2.4", Level.PATCH, True),
        ("1.2.3", "1.3.0", Level.PATCH, True),
        ("1.2.3", "1.2.4", Level.MINOR, False),
        ("1.2.3", "1.3.0", Level.MINOR, True),
        ("1.2.3", "1.3.0", Level.MAJOR, False),
        ("1.2.3", "2.0.0", Level.MAJOR, True),
        ("1.2.3", "1.2.3", Level.PATCH, False),
        ("1.2.3", "1.2.2", Level.NONE, False),
    ],
)
def test_ingest_r6_version_must_rise_enough(old: str, new: str, required: Level, ok: bool) -> None:
    """[INGEST-R6] VERSION이 변경 수준만큼 오르지 않으면 실패한다."""
    assert (cc.check_version(old, new, required) is None) == ok


def test_parse_version_rejects_malformed_text() -> None:
    with pytest.raises(ValueError, match="VERSION"):
        cc.parse_version("1.2")


# --- git 기준과 비교 -------------------------------------------------------


def git(repo: Path, *args: str) -> None:
    command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*command, *args], check=True, capture_output=True)  # noqa: S603


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/E.avsc").write_text(OLD, encoding="utf-8")
    (tmp_path / "VERSION").write_text("0.1.0\n", encoding="utf-8")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def test_ingest_r6_compat_passes_when_nothing_changed(repo: Path) -> None:
    """[INGEST-R6] 바뀐 것이 없으면 통과한다."""
    assert cc.check_compat(repo, "main") == []


def test_ingest_r6_breaking_change_needs_major_bump(repo: Path) -> None:
    """[INGEST-R6] 깨지는 변경에 VERSION을 조금만 올리면 실패하고, major를 올리면 통과한다."""
    (repo / "schemas/E.avsc").write_text(variant(drop_field="a"), encoding="utf-8")
    (repo / "VERSION").write_text("0.2.0\n", encoding="utf-8")

    problems = cc.check_compat(repo, "main")
    assert len(problems) == 1
    assert "schemas/E.avsc" in problems[0]

    (repo / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    assert cc.check_compat(repo, "main") == []


def test_ingest_r6_added_schema_needs_minor_bump(repo: Path) -> None:
    """[INGEST-R6] 스키마를 추가하고 VERSION을 그대로 두면 실패한다."""
    (repo / "schemas/F.avsc").write_text(OLD.replace('"E"', '"F"'), encoding="utf-8")
    assert cc.check_compat(repo, "main") != []

    (repo / "VERSION").write_text("0.2.0\n", encoding="utf-8")
    assert cc.check_compat(repo, "main") == []


def test_compat_is_skipped_when_base_ref_is_missing(repo: Path) -> None:
    assert cc.check_compat(repo, "origin/main") == []


# --- 구조 검사 -------------------------------------------------------------


def test_check_schemas_reports_invalid_avro(tmp_path: Path) -> None:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/Bad.avsc").write_text('{"type": "record"}', encoding="utf-8")
    assert any("Bad.avsc" in p for p in cc.check_schemas(tmp_path))


def test_check_topics_reports_bad_key_and_missing_schema(tmp_path: Path) -> None:
    (tmp_path / "schemas").mkdir()
    nullable = json.loads(OLD)
    nullable["fields"].append({"name": "k", "type": ["null", "string"], "default": None})
    (tmp_path / "schemas/E.avsc").write_text(json.dumps(nullable), encoding="utf-8")
    (tmp_path / "topics.toml").write_text(
        '[topics."t.nullable"]\nschema = "schemas/E.avsc"\nkey = "k"\n'
        '[topics."t.nokey"]\nschema = "schemas/E.avsc"\nkey = "zzz"\n'
        '[topics."t.noschema"]\nschema = "schemas/None.avsc"\nkey = "a"\n',
        encoding="utf-8",
    )

    problems = cc.check_topics(tmp_path)

    assert len(problems) == 3
    assert any("t.nullable" in p for p in problems)
    assert any("t.nokey" in p for p in problems)
    assert any("t.noschema" in p for p in problems)


def test_ingest_r12_topic_without_key_is_accepted(tmp_path: Path) -> None:
    """[INGEST-R12] 키를 적지 않은 토픽은 키 검사를 건너뛴다."""
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/E.avsc").write_text(OLD, encoding="utf-8")
    (tmp_path / "topics.toml").write_text(
        '[topics."t.keyless"]\nschema = "schemas/E.avsc"\n', encoding="utf-8"
    )
    assert cc.check_topics(tmp_path) == []


BYTES_SCHEMA = {
    "type": "record",
    "name": "B",
    "fields": [
        {"name": "raw", "type": "bytes"},
        {"name": "maybe", "type": ["null", "bytes"], "default": None},
    ],
}


def test_ingest_r12_bytes_in_examples_are_written_as_latin1_text() -> None:
    """[INGEST-R12] 예시의 bytes 필드는 Avro JSON 표기(글자 하나가 바이트 하나)로 적는다."""
    assert cc.validate_datum(BYTES_SCHEMA, {"raw": "\u0000\u00ff", "maybe": "abc"}) == []
    assert cc.validate_datum(BYTES_SCHEMA, {"raw": "", "maybe": None}) == []


def test_ingest_r12_bytes_text_outside_one_byte_is_rejected() -> None:
    """[INGEST-R12] 한 바이트로 옮길 수 없는 글자가 든 bytes 예시는 거부된다."""
    assert cc.validate_datum(BYTES_SCHEMA, {"raw": "가", "maybe": None}) != []
    assert cc.validate_datum(BYTES_SCHEMA, {"raw": 1, "maybe": None}) != []


def test_check_examples_reports_wrong_expectation(tmp_path: Path) -> None:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/E.avsc").write_text(OLD, encoding="utf-8")
    (tmp_path / "topics.toml").write_text(
        '[topics."t.one"]\nschema = "schemas/E.avsc"\nkey = "a"\n', encoding="utf-8"
    )
    for kind in ("valid", "invalid"):
        (tmp_path / f"examples/t.one/{kind}").mkdir(parents=True)
    good = json.dumps({"a": "x", "t": "A"})
    (tmp_path / "examples/t.one/valid/bad.json").write_text('{"a": 1, "t": "A"}', encoding="utf-8")
    (tmp_path / "examples/t.one/invalid/good.json").write_text(good, encoding="utf-8")

    problems = cc.check_examples(tmp_path)

    assert len(problems) == 2


def test_check_examples_requires_examples_for_every_topic(tmp_path: Path) -> None:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/E.avsc").write_text(OLD, encoding="utf-8")
    (tmp_path / "topics.toml").write_text(
        '[topics."t.one"]\nschema = "schemas/E.avsc"\nkey = "a"\n', encoding="utf-8"
    )
    assert any("t.one" in p for p in cc.check_examples(tmp_path))


# --- 테이블 ----------------------------------------------------------------

TABLE_SCHEMA = {
    "type": "record",
    "name": "G",
    "fields": [
        {"name": "k1", "type": "string"},
        {"name": "k2", "type": "long"},
        {"name": "v", "type": ["null", "long"], "default": None},
    ],
}


def table_repo(root: Path, tables: str) -> Path:
    (root / "schemas").mkdir()
    (root / "schemas/G.avsc").write_text(json.dumps(TABLE_SCHEMA), encoding="utf-8")
    (root / "tables.toml").write_text(tables, encoding="utf-8")
    return root


def test_gold_r13_table_needs_schema_and_non_null_keys(tmp_path: Path) -> None:
    """[GOLD-R13] 테이블은 스키마가 있고, 키 필드가 스키마에 있으며 null이 될 수 없어야 한다."""
    root = table_repo(
        tmp_path,
        '[tables."g.noschema"]\nschema = "schemas/None.avsc"\nkey = ["k1"]\n'
        '[tables."g.unknown"]\nschema = "schemas/G.avsc"\nkey = ["k1", "zzz"]\n'
        '[tables."g.nullable"]\nschema = "schemas/G.avsc"\nkey = ["k1", "v"]\n'
        '[tables."g.nokey"]\nschema = "schemas/G.avsc"\n'
        '[tables."g.emptykey"]\nschema = "schemas/G.avsc"\nkey = []\n',
    )

    problems = cc.check_tables(root)

    assert len(problems) == 5
    for name in ("g.noschema", "g.unknown", "g.nullable", "g.nokey", "g.emptykey"):
        assert any(name in p for p in problems)


def test_gold_r13_table_with_valid_keys_is_accepted(tmp_path: Path) -> None:
    """[GOLD-R13] 키가 모두 스키마에 있고 null이 될 수 없는 테이블은 통과한다."""
    root = table_repo(tmp_path, '[tables."g.ok"]\nschema = "schemas/G.avsc"\nkey = ["k1", "k2"]\n')
    assert cc.check_tables(root) == []


def test_gold_r13_repo_without_tables_file_passes(tmp_path: Path) -> None:
    """[GOLD-R13] tables.toml이 없는 레포는 테이블 검사를 통과한다."""
    assert cc.check_tables(tmp_path) == []


def test_gold_r13_table_examples_are_checked_like_topics(tmp_path: Path) -> None:
    """[GOLD-R13] 테이블의 예시도 valid는 통과하고 invalid는 거부돼야 한다."""
    root = table_repo(tmp_path, '[tables."g.ok"]\nschema = "schemas/G.avsc"\nkey = ["k1"]\n')
    assert any("g.ok" in p for p in cc.check_examples(root))

    for kind in ("valid", "invalid"):
        (root / f"examples/g.ok/{kind}").mkdir(parents=True)
    good = json.dumps({"k1": "a", "k2": 1, "v": None})
    (root / "examples/g.ok/valid/bad.json").write_text('{"k1": "a", "k2": "x"}', encoding="utf-8")
    (root / "examples/g.ok/invalid/good.json").write_text(good, encoding="utf-8")
    assert len(cc.check_examples(root)) == 2

    (root / "examples/g.ok/valid/bad.json").write_text(good, encoding="utf-8")
    (root / "examples/g.ok/invalid/good.json").write_text('{"k1": null}', encoding="utf-8")
    assert cc.check_examples(root) == []


VERSIONED_SCHEMA = {
    "type": "record",
    "name": "V",
    "fields": [
        {"name": "k", "type": "string"},
        {"name": "n", "type": "long"},
        {"name": "at", "type": {"type": "long", "logicalType": "timestamp-millis"}},
        {"name": "maybe", "type": ["null", "long"], "default": None},
        {"name": "text", "type": "string"},
        {"name": "ratio", "type": "double"},
    ],
}


def versioned_repo(root: Path, versions: dict[str, str]) -> Path:
    (root / "schemas").mkdir()
    (root / "schemas/V.avsc").write_text(json.dumps(VERSIONED_SCHEMA), encoding="utf-8")
    entries = "".join(
        f'[tables."{table}"]\nschema = "schemas/V.avsc"\nkey = ["k"]\nversion = "{column}"\n'
        for table, column in versions.items()
    )
    (root / "tables.toml").write_text(entries, encoding="utf-8")
    return root


def test_enrichops_r1_version_must_be_a_required_long_field(tmp_path: Path) -> None:
    """[ENRICHOPS-R1] version은 스키마에 있고 null이 될 수 없는 long 필드여야 한다."""
    root = versioned_repo(
        tmp_path,
        {"g.missing": "zzz", "g.nullable": "maybe", "g.text": "text", "g.double": "ratio"},
    )

    problems = cc.check_tables(root)

    assert len(problems) == 4
    for name in ("g.missing", "g.nullable", "g.text", "g.double"):
        assert any(name in p and "version" in p for p in problems)


def test_enrichops_r1_version_as_long_or_timestamp_is_accepted(tmp_path: Path) -> None:
    """[ENRICHOPS-R1] long이나 timestamp-millis(long) 필드를 가리키는 version은 통과한다."""
    root = versioned_repo(tmp_path, {"g.count": "n", "g.time": "at"})
    assert cc.check_tables(root) == []


def test_enrichops_r1_version_defaults_to_event_count() -> None:
    """[ENRICHOPS-R1] version을 적지 않은 테이블의 버전 컬럼은 event_count다."""
    assert cc.table_version({"schema": "s.avsc", "key": ["k"]}) == "event_count"
    assert cc.table_version({"schema": "s.avsc", "key": ["k"], "version": "at"}) == "at"


def test_cli_runs_all_checks_on_this_repo(capsys: pytest.CaptureFixture[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    assert cc.main(["--root", str(root), "--base", "origin/main"]) == 0
    assert "통과" in capsys.readouterr().out
