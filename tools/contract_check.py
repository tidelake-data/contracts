#!/usr/bin/env python3
"""계약 검사 도구.

    uv run python tools/contract_check.py [--base origin/main]

- 스키마가 유효한 Avro인지, 토픽·테이블·원천 테이블 정의가 스키마와 맞는지 본다.
- 예시가 기대대로 검증되는지 본다.
- 기준 브랜치와 비교해 스키마 변경 수준(깨짐·추가·설명)을 판정하고 VERSION이 그만큼 올랐는지 본다.

판정 규칙은 git을 모르는 순수 함수로 두고, git에서 읽는 부분만 따로 둔다.
"""

import argparse
import enum
import json
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path
from typing import Any

import avro.errors
import avro.schema
import fastavro
from avro.compatibility import ReaderWriterCompatibilityChecker, SchemaCompatibilityType
from fastavro.validation import ValidationError, validate

SCHEMA_DIR = "schemas"
SCHEMA_SUFFIX = ".avsc"


class Level(enum.IntEnum):
    """스키마 변경 수준. VERSION에서 올려야 하는 자리와 같다."""

    NONE = 0
    PATCH = 1
    MINOR = 2
    MAJOR = 3


# --- 변경 수준 판정 --------------------------------------------------------


def _without_docs(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _without_docs(value) for key, value in node.items() if key != "doc"}
    if isinstance(node, list):
        return [_without_docs(item) for item in node]
    return node


def _can_read(reader: str, writer: str) -> bool:
    checker = ReaderWriterCompatibilityChecker()  # type: ignore[no-untyped-call]  # avro가 이 생성자에 타입을 달지 않았다
    result = checker.get_compatibility(avro.schema.parse(reader), avro.schema.parse(writer))
    return bool(result.compatibility == SchemaCompatibilityType.compatible)


def classify_change(old: str | None, new: str | None) -> Level:
    """INGEST-R6: 옛 스키마와 새 스키마를 비교해 변경 수준을 돌려준다.

    새 스키마로 옛 데이터를 읽지 못하거나 옛 스키마로 새 데이터를 읽지 못하면 깨지는 변경이다.
    """
    if old is None:
        return Level.NONE if new is None else Level.MINOR
    if new is None:
        return Level.MAJOR
    old_json, new_json = json.loads(old), json.loads(new)
    if old_json == new_json:
        return Level.NONE
    if not (_can_read(new, old) and _can_read(old, new)):
        return Level.MAJOR
    if _without_docs(old_json) == _without_docs(new_json):
        return Level.PATCH
    return Level.MINOR


def parse_version(text: str) -> tuple[int, int, int]:
    parts = text.strip().split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"VERSION 형식이 major.minor.patch가 아니다: {text.strip()!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def check_version(old: str, new: str, required: Level) -> str | None:
    """INGEST-R6: VERSION이 변경 수준만큼 올랐으면 None, 아니면 사유를 돌려준다."""
    before, after = parse_version(old), parse_version(new)
    if after < before:
        return f"VERSION이 내려갔다: {old.strip()} → {new.strip()}"
    if after[0] > before[0]:
        actual = Level.MAJOR
    elif after[1] > before[1]:
        actual = Level.MINOR
    elif after[2] > before[2]:
        actual = Level.PATCH
    else:
        actual = Level.NONE
    if actual < required:
        return (
            f"VERSION을 {required.name.lower()} 이상 올려야 한다"
            f"(지금 {old.strip()} → {new.strip()})."
        )
    return None


# --- 기준 브랜치와 비교 ----------------------------------------------------


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  # 고정된 git 하위 명령만 쓴다
        ["git", "-C", str(root), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )


def _schema_files(root: Path) -> dict[str, str]:
    base = root / SCHEMA_DIR
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(base.rglob(f"*{SCHEMA_SUFFIX}"))
    }


def _schema_files_at(root: Path, ref: str) -> dict[str, str]:
    listing = _git(root, "ls-tree", "-r", "--name-only", ref, "--", SCHEMA_DIR)
    names = [name for name in listing.stdout.splitlines() if name.endswith(SCHEMA_SUFFIX)]
    return {name: _git(root, "show", f"{ref}:{name}").stdout for name in names}


def check_compat(root: Path, base: str) -> list[str]:
    """기준 브랜치 대비 변경 수준을 판정하고 VERSION을 확인한다. 기준이 없으면 건너뛴다."""
    if _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        print(f"[contracts] 기준 {base}가 없어 호환성 비교를 건너뛴다.")
        return []

    before, after = _schema_files_at(root, base), _schema_files(root)
    levels = {
        name: classify_change(before.get(name), after.get(name))
        for name in sorted(set(before) | set(after))
    }
    required = max(levels.values(), default=Level.NONE)
    old_version = _git(root, "show", f"{base}:VERSION").stdout
    new_version = (root / "VERSION").read_text(encoding="utf-8")
    problem = check_version(old_version or "0.0.0", new_version, required)
    if problem is None:
        return []
    changed = ", ".join(
        f"{name}({level.name.lower()})" for name, level in levels.items() if level != Level.NONE
    )
    return [f"{problem} 바뀐 스키마: {changed or '없음'}"]


# --- 구조 검사 -------------------------------------------------------------


def check_schemas(root: Path) -> list[str]:
    problems: list[str] = []
    for name, text in _schema_files(root).items():
        try:
            avro.schema.parse(text)
        except (avro.errors.AvroException, json.JSONDecodeError) as error:
            problems.append(f"{name}: 유효한 Avro 스키마가 아니다({error}).")
    return problems


def _entries(root: Path, section: str) -> dict[str, dict[str, Any]]:
    """<section>.toml의 [<section>.<이름>] 표를 읽는다. 파일이 없으면 비어 있다."""
    path = root / f"{section}.toml"
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        entries: dict[str, dict[str, Any]] = tomllib.load(handle).get(section, {})
    return entries


def _topics(root: Path) -> dict[str, dict[str, Any]]:
    return _entries(root, "topics")


def _tables(root: Path) -> dict[str, dict[str, Any]]:
    return _entries(root, "tables")


def _key_problems(label: str, schema_path: Path, keys: list[str]) -> list[str]:
    """키 필드가 스키마에 있고 null이 될 수 없는지 본다."""
    fields = {f["name"]: f for f in json.loads(schema_path.read_text("utf-8"))["fields"]}
    problems: list[str] = []
    for name in keys:
        key = fields.get(name)
        if key is None:
            problems.append(f"{label}: 키 필드 {name}가 스키마에 없다.")
        elif isinstance(key["type"], list) and "null" in key["type"]:
            problems.append(f"{label}: 키 필드 {name}가 null이 될 수 있다.")
    return problems


def check_topics(root: Path) -> list[str]:
    """INGEST-R3: 토픽의 스키마가 있고, 메시지 키 필드가 있으며 null이 될 수 없는지 본다.

    key를 적지 않은 토픽은 키 없이 보내는 토픽이다(INGEST-R12의 격리 토픽).
    """
    problems: list[str] = []
    for topic, meta in _topics(root).items():
        schema_path = root / meta["schema"]
        if not schema_path.is_file():
            problems.append(f"토픽 {topic}: 스키마 파일이 없다({meta['schema']}).")
            continue
        if "key" in meta:
            problems.extend(_key_problems(f"토픽 {topic}", schema_path, [meta["key"]]))
    return problems


# ClickHouse 사본이 키마다 남길 행을 가리는 컬럼의 기본값(ADR-0009, GOLD-R11).
DEFAULT_VERSION = "event_count"


def table_version(meta: dict[str, Any]) -> str:
    """ENRICHOPS-R1: 테이블의 버전 컬럼 이름. version을 적지 않은 테이블은 event_count다."""
    return str(meta.get("version", DEFAULT_VERSION))


def _is_long(kind: Any) -> bool:
    """null이 될 수 없는 long인지 본다. timestamp-millis처럼 논리 타입을 얹은 long도 long이다."""
    return kind == "long" or (isinstance(kind, dict) and kind.get("type") == "long")


def _version_problems(label: str, schema_path: Path, meta: dict[str, Any]) -> list[str]:
    """ENRICHOPS-R1: 적어 둔 version이 스키마에 있는 null 아닌 long 필드인지 본다.

    값이 줄어드는 행도 마지막에 낸 값이 이기려면 버전은 크기를 비교할 수 있는 정수여야 한다.
    version을 적지 않은 테이블은 지금까지처럼 이 검사를 받지 않는다.
    """
    if "version" not in meta:
        return []
    name = meta["version"]
    fields = {f["name"]: f for f in json.loads(schema_path.read_text("utf-8"))["fields"]}
    found = fields.get(name)
    if found is None:
        return [f"{label}: version 필드 {name}가 스키마에 없다."]
    if not _is_long(found["type"]):
        return [f"{label}: version 필드 {name}가 null이 될 수 없는 long이 아니다."]
    return []


def check_tables(root: Path) -> list[str]:
    """GOLD-R13: 테이블의 스키마가 있고, 키 필드가 있으며 null이 될 수 없는지 본다.

    테이블은 키마다 최신 값 하나를 가지므로(GOLD-R6) 키가 없는 테이블은 받지 않는다.
    ENRICHOPS-R1: version을 적은 테이블은 그 필드가 null 아닌 long인지도 본다.
    """
    problems: list[str] = []
    for table, meta in _tables(root).items():
        schema_path = root / meta["schema"]
        if not schema_path.is_file():
            problems.append(f"테이블 {table}: 스키마 파일이 없다({meta['schema']}).")
            continue
        keys = meta.get("key", [])
        if not keys:
            problems.append(f"테이블 {table}: 키 필드가 하나 이상 있어야 한다.")
        problems.extend(_key_problems(f"테이블 {table}", schema_path, keys))
        problems.extend(_version_problems(f"테이블 {table}", schema_path, meta))
    return problems


def _sources(root: Path) -> dict[str, dict[str, Any]]:
    return _entries(root, "sources")


# 변경 수집 커넥터가 컬럼 뒤에 붙이는 필드(CDC-R3). 스키마의 끝에 이 순서로 있어야 한다.
CHANGE_METADATA = ["op", "source_lsn", "source_ts_ms"]


def _nullable(kind: Any) -> bool:
    return isinstance(kind, list) and "null" in kind


def _source_problems(source: str, meta: dict[str, Any], root: Path) -> list[str]:
    topic = _topics(root).get(meta["topic"])
    if topic is None:
        return [f"원천 {source}: 싣는 토픽 {meta['topic']}가 topics.toml에 없다."]
    schema_path = root / topic["schema"]
    if not schema_path.is_file():
        return [f"원천 {source}: 토픽의 스키마 파일이 없다({topic['schema']})."]
    problems: list[str] = []
    if meta["primary_key"] != [topic.get("key")]:
        problems.append(f"원천 {source}: 기본 키가 토픽의 메시지 키({topic.get('key')})와 다르다.")
    columns: list[dict[str, Any]] = meta["columns"]
    fields = json.loads(schema_path.read_text("utf-8"))["fields"]
    expected = [*(column["name"] for column in columns), *CHANGE_METADATA]
    if [field["name"] for field in fields] != expected:
        problems.append(
            f"원천 {source}: 스키마의 필드가 컬럼과 변경 정보의 순서와 다르다"
            f"({', '.join(expected)})."
        )
        return problems
    for column, field in zip(columns, fields, strict=False):
        if column["nullable"] != _nullable(field["type"]):
            problems.append(f"원천 {source}: 컬럼 {column['name']}의 null 허용이 스키마와 다르다.")
    return problems


def check_sources(root: Path) -> list[str]:
    """CDC-R3: 원천 테이블의 컬럼이 싣는 토픽의 스키마와 이름·순서·null 허용까지 대응하는지 본다.

    커넥터는 컬럼 순서대로 값을 쓰고 소비자는 스키마로 읽는다. 어긋나면 값이 다른 필드로 읽힌다.
    """
    problems: list[str] = []
    for source, meta in _sources(root).items():
        problems.extend(_source_problems(source, meta, root))
    return problems


def _is_bytes(kind: Any) -> bool:
    return kind == "bytes" or (isinstance(kind, list) and "bytes" in kind)


def _with_bytes(schema: dict[str, Any], datum: Any) -> Any:
    """예시(JSON)의 bytes 필드를 바이트로 바꾼다.

    JSON에는 바이트가 없어 Avro의 JSON 표기대로 글자 하나를 바이트 하나로 적는다(INGEST-R12).
    """
    if not isinstance(datum, dict):
        return datum
    names = {field["name"] for field in schema["fields"] if _is_bytes(field["type"])}
    return {
        name: value.encode("latin-1") if name in names and isinstance(value, str) else value
        for name, value in datum.items()
    }


def validate_datum(schema: dict[str, Any], datum: Any) -> list[str]:
    """메시지 하나를 스키마로 검증한다. 문제 목록이 비어 있으면 통과다.

    Avro 라이브러리는 uuid 논리 타입의 형식을 보지 않으므로 여기서 따로 확인한다(INGEST-R1).
    """
    try:
        datum = _with_bytes(schema, datum)
    except UnicodeEncodeError:
        return ["bytes 필드에 한 바이트로 옮길 수 없는 글자가 있다."]
    try:
        validate(datum, fastavro.parse_schema(json.loads(json.dumps(schema))))
    except ValidationError as error:
        return [str(error)]
    problems: list[str] = []
    for field in schema["fields"]:
        kind = field["type"]
        if isinstance(kind, dict) and kind.get("logicalType") == "uuid":
            try:
                uuid.UUID(datum[field["name"]])
            except ValueError:
                problems.append(f"{field['name']}: UUID 형식이 아니다.")
    return problems


def check_examples(root: Path) -> list[str]:
    """INGEST-R5, GOLD-R13: 토픽과 테이블의 valid 예시는 통과하고 invalid 예시는 거부되는지 본다."""
    targets = [
        *((f"토픽 {name}", name, meta) for name, meta in _topics(root).items()),
        *((f"테이블 {name}", name, meta) for name, meta in _tables(root).items()),
    ]
    problems: list[str] = []
    for label, name, meta in targets:
        schema_path = root / meta["schema"]
        if not schema_path.is_file():
            continue
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        valid = sorted((root / "examples" / name / "valid").glob("*.json"))
        invalid = sorted((root / "examples" / name / "invalid").glob("*.json"))
        if not valid or not invalid:
            problems.append(f"{label}: valid와 invalid 예시가 각각 하나 이상 있어야 한다.")
        for path in valid:
            found = validate_datum(schema, json.loads(path.read_text(encoding="utf-8")))
            if found:
                problems.append(f"{path.relative_to(root)}: 통과해야 하는데 거부됐다({found[0]}).")
        for path in invalid:
            if not validate_datum(schema, json.loads(path.read_text(encoding="utf-8"))):
                problems.append(f"{path.relative_to(root)}: 거부돼야 하는데 통과했다.")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="계약 검사")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--base", default="origin/main", help="호환성 비교 기준")
    args = parser.parse_args(argv)

    problems = [
        *check_schemas(args.root),
        *check_topics(args.root),
        *check_tables(args.root),
        *check_sources(args.root),
        *check_examples(args.root),
        *check_compat(args.root, args.base),
    ]
    for problem in problems:
        print(f"[contracts] {problem}", file=sys.stderr)
    if not problems:
        print("[contracts] 통과")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
