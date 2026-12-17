# etl-contracts

커머스 ETL 플랫폼의 데이터 계약이다. 이벤트와 테이블의 스키마(Avro), 토픽과 테이블 정의, 예시를 담는다.

| 토픽 | 스키마 | 키 |
| --- | --- | --- |
| `commerce.behavior.v1` | `schemas/avro/commerce/behavior/UserBehaviorEvent.avsc` | `user_id` |
| `commerce.behavior.dlq.v1` | `schemas/avro/commerce/behavior/QuarantinedRecord.avsc` | 없음 |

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
