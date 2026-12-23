# etl-contracts

레포 사이의 유일한 결합 지점이다. Avro 스키마, 토픽과 테이블 정의, 예시와 이를 검사하는 도구를 둔다.
다른 레포는 이 레포의 버전만 참조한다. 요구사항과 추적 색인은 메인 레포(`../../docs/capabilities/`, `../../docs/trace/`)에 있다.

## 구조

| 경로 | 내용 |
| --- | --- |
| `schemas/avro/<도메인>/<묶음>/<레코드>.avsc` | Avro 스키마. 네임스페이스 끝에 `v<n>`을 둔다 |
| `topics.toml` | 토픽 이름, 스키마, 메시지 키 필드 |
| `tables.toml` | 테이블 이름, 스키마, 키 필드들. 스키마의 필드 순서가 테이블의 컬럼 순서다(GOLD-R13) |
| `sources.toml` | 원천 DB 테이블의 컬럼(이름, PostgreSQL 타입, null 허용), 기본 키, 변경을 싣는 토픽. 컬럼 순서가 토픽 스키마의 앞쪽 필드 순서다(CDC-R3) |
| `examples/<토픽 또는 테이블>/valid`, `invalid` | 통과해야 하는 예시와 거부돼야 하는 예시 |
| `VERSION` | 계약 묶음 버전(major.minor.patch) |
| `tools/contract_check.py` | 구조 검사와 호환성·버전 검사 |
| `tools/register_schemas.py` | 토픽의 값 스키마를 레지스트리의 `<토픽>-value`에 등록(멱등) |
| `docs/changes/NNN-<slug>/tasks.md` | 진행 중인 변경의 이 레포 작업 목록. spec은 메인 레포에 있고, 끝나면 이 폴더를 삭제한다 |

## 명령

```bash
uv run pytest                                   # 테스트와 커버리지 하한 검사
uv run mypy && ruff check . && ruff format --check .
uv run python tools/contract_check.py           # 스키마·토픽·테이블·예시 + origin/main 대비 호환성·VERSION
python3 .claude/harness/check.py                # 하네스 배포 파일이 고쳐지지 않았는지
uv run python tools/register_schemas.py         # 레지스트리에 등록(환경변수는 .env.example)
```

작업을 끝내기 전에 모두 돌리고 결과를 그대로 보고한다.

## 계약 규칙

- 스키마를 바꾸면 `VERSION`을 변경 수준만큼 올린다. 검사 도구가 수준을 판정한다.
  - 깨지는 변경(필드 삭제, 타입 변경, 기본값 없는 필드 추가): major
  - 추가(기본값 있는 필드, enum 값, 새 스키마): minor
  - 설명(`doc`)만: patch
- 스테이징 환경이 생기기 전에는 깨지는 변경을 major로 바로 올린다. 생긴 뒤에는 추가 → 소비자 이전 → 제거의 세 단계로 나눈다.
- 새 필드는 기본값을 둔다. enum은 `UNKNOWN`을 첫 값이자 기본값으로 두고 새 값은 끝에 추가한다.
- 스키마를 추가하거나 바꾸면 valid·invalid 예시를 같이 고친다. 요구사항을 검증하는 테스트는 설명에 `[INGEST-R1]`처럼 ID를 적는다.
- 필드의 `doc`에는 그 필드가 왜 있는지 쓴다. 근거가 요구사항이면 ID를 적는다.
- 토픽 이름은 `<도메인>.<묶음>.v<n>`이다. 메시지 키 필드는 null이 될 수 없다.
- 테이블 이름은 `<계층>.<테이블>`이다. 키 필드는 하나 이상이고 null이 될 수 없다. 테이블 스키마는 레지스트리에 등록하지 않는다.
- 스키마는 이 레포의 등록 도구로만 레지스트리에 들어간다. 생산자는 등록하지 않는다(INGEST-R7, R8).

## 작업 규칙

공통 작업 규칙(품질 기준, 비밀값, 커밋, 언어)은 메인 레포 `CLAUDE.md`에 있고 상위 폴더에서 함께 실린다. 여기에는 이 레포에만 해당하는 것을 적는다.

- 구조와 테스트는 `.claude/rules/`의 `code-structure.md`, `python.md`, `testing.md`를 따른다.
- `.harness.lock`에 적힌 파일(`.claude/`, `CONSTRAINTS.md`, `ruff.toml`, CI 워크플로, `lefthook.yml` 등)은 메인 레포에서 배포된 것이다. 여기서 고치지 않는다.
- 계약 변경은 사용자 확인이 필요한 변경이다. 요청받은 범위 밖의 스키마는 바꾸지 않는다.
- 커밋 본문 끝에 `Refs: <요구사항 ID>`를 적는다.
