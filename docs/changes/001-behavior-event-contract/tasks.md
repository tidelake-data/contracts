---
spec: 001   # 메인 레포 docs/changes/001-behavior-event-contract/spec.md
repo: contracts
---

# 001 작업 목록 (contracts)

| 작업 | 요구사항 | 통과해야 할 테스트 | 상태 |
| --- | --- | --- | --- |
| T1 | INGEST-R1 | `tests/test_behavior_event.py::test_ingest_r1_event_id_is_a_required_uuid` | 완료 |
| T2 | INGEST-R2 | `tests/test_behavior_event.py::test_ingest_r2_occurred_at_is_required_epoch_millis` | 완료 |
| T3 | INGEST-R3 | `tests/test_behavior_event.py::test_ingest_r3_topic_key_is_non_null_user_id` | 완료 |
| T4 | INGEST-R4 | `tests/test_behavior_event.py::test_ingest_r4_*` | 완료 |
| T5 | INGEST-R5 | `tests/test_behavior_event.py::test_ingest_r5_all_examples_match_their_expectation` | 완료 |
| T6 | INGEST-R6 | `tests/test_contract_check.py::test_ingest_r6_*` | 완료 |

## 마무리

- [x] 이 레포의 작업이 모두 끝났다
- [ ] 이 파일에 섞여 든 메모를 제자리로 옮겼다
- [ ] 이 변경 폴더를 삭제했다(사용자 검토 후)
