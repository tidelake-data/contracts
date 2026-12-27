---
spec: 015   # 메인 레포 docs/changes/015-cdc-robustness/spec.md
repo: contracts
---

# 015 작업 목록 (contracts)

이 파일은 작업하는 레포의 `docs/changes/NNN-<slug>/tasks.md`에 둔다. 작업 목록과 상태만 적는다.
작업 하나는 요구사항 하나의 TDD 사이클(실패하는 테스트 → 구현 → 정리)이다.
결정과 이유는 design이나 ADR에, 벗어난 점과 발견한 문제는 PR 본문에, 후속 작업은 이슈나 메인 `docs/STATUS.md`에 쓴다.

| 작업 | 요구사항 | 통과해야 할 테스트 | 상태 |
| --- | --- | --- | --- |
| T1 | CDCOPS-R1 | `tests/test_quarantined_record.py::test_cdcops_r1_cdc_dlq_topic_shares_the_quarantine_schema_without_key` | 완료 |
| T2 | CDCOPS-R1 | `tests/test_quarantined_record.py::test_cdcops_r1_undecodable_cdc_example_carries_original_bytes` | 완료 |
| T3 | CDCOPS-R2 | `tests/test_quarantined_record.py::test_cdcops_r2_rule_violation_cdc_examples_carry_original_bytes` | 완료 |
| T4 | CDCOPS-R1 | `tests/test_quarantined_record.py::test_cdcops_r1_incomplete_cdc_quarantine_records_are_rejected` | 완료 |
| T5 | CDCOPS-R1 | `tests/test_quarantined_record.py::test_cdcops_r1_schema_doc_covers_change_records` | 완료 |
| T6 | CDCOPS-R7 | `tests/test_cdc_sources.py::test_cdcops_r7_adding_a_nullable_column_is_minor` | 완료 |
| T7 | CDCOPS-R7 | `tests/test_cdc_sources.py::test_cdcops_r7_adding_a_non_null_column_is_major` | 완료 |
| T8 | CDCOPS-R1 | `tests/test_quarantined_record.py::test_cdcops_r1_version_is_raised_for_the_new_topic`, `tools/contract_check.py` | 완료 |

## 마무리

- [ ] 이 레포의 작업이 모두 끝났다
- [ ] 이 파일에 섞여 든 메모를 제자리로 옮겼다
- [ ] 이 변경 폴더를 삭제했다(마지막 PR에 포함)
