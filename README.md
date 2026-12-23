# contracts

[tidelake-data/platform](https://github.com/tidelake-data/platform)의 데이터 계약이다. 이벤트와 테이블의 스키마(Avro), 토픽과 테이블 정의, 예시를 담는다.

레포 사이의 유일한 결합 지점이다. 생산자([loadgen](https://github.com/tidelake-data/loadgen)), 처리([streaming](https://github.com/tidelake-data/streaming)), 클러스터([infra](https://github.com/tidelake-data/infra))는 서로를 참조하지 않고, 각자의 `contracts.lock`에 이 레포의 버전과 커밋을 적어 같은 스키마를 쓴다.

## 담긴 계약

| 토픽 | 스키마 | 키 |
| --- | --- | --- |
| `commerce.behavior.v1` | `schemas/avro/commerce/behavior/UserBehaviorEvent.avsc` | `user_id` |
| `commerce.behavior.dlq.v1` | `schemas/avro/commerce/behavior/QuarantinedRecord.avsc` | 없음 |
| `commerce.cdc.products.v1` | `schemas/avro/commerce/cdc/ProductChange.avsc` | `product_id` |

| 원천 테이블 | 싣는 토픽 | 기본 키 |
| --- | --- | --- |
| `commerce.public.products` | `commerce.cdc.products.v1` | `product_id` |

| 테이블 | 스키마 | 키 |
| --- | --- | --- |
| `gold.behavior_counts_1m` | `schemas/avro/commerce/behavior/BehaviorCount1m.avsc` | `window_start`, `event_type`, `platform` |
| `gold.product_activity_1m` | `schemas/avro/commerce/behavior/ProductActivity1m.avsc` | `window_start`, `product_id` |
| `gold.session_funnel` | `schemas/avro/commerce/behavior/SessionFunnel.avsc` | `session_id` |

## 검사

```bash
uv sync
uv run pytest
uv run python tools/contract_check.py
```

`contract_check.py`는 스키마 유효성, 토픽·테이블과 스키마의 일치, 예시 검증, 그리고 `origin/main` 대비 변경 수준에 맞게
`VERSION`이 올랐는지를 본다. 규칙은 `CLAUDE.md`의 "계약 규칙"에 있다.

## 버전 규칙

스키마를 바꾸면 `VERSION`(major.minor.patch)을 변경 수준만큼 올린다. 수준은 검사 도구가 판정한다.

| 변경 | 올리는 자리 |
| --- | --- |
| 필드 삭제, 타입 변경, 기본값 없는 필드 추가 | major |
| 기본값 있는 필드, enum 값, 새 스키마 추가 | minor |
| 설명(`doc`)만 변경 | patch |

새 필드에는 기본값을 두고, enum은 `UNKNOWN`을 첫 값이자 기본값으로 둔다. 소비자가 자기보다 새 계약의 메시지를 받아도 멈추지 않게 하기 위해서다.

## 구조

| 경로 | 내용 |
| --- | --- |
| `schemas/avro/<도메인>/<묶음>/<레코드>.avsc` | Avro 스키마 |
| `topics.toml`, `tables.toml` | 토픽과 테이블의 이름, 스키마, 키 |
| `sources.toml` | 원천 DB 테이블의 컬럼, 기본 키, 변경을 싣는 토픽 |
| `examples/<토픽 또는 테이블>/valid`, `invalid` | 통과해야 하는 예시와 거부돼야 하는 예시 |
| `tools/contract_check.py` | 구조 검사와 호환성·버전 검사 |
| `tools/register_schemas.py` | 토픽의 값 스키마를 스키마 레지스트리에 등록(다시 실행해도 결과가 같다) |
