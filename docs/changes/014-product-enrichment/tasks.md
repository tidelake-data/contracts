---
spec: 014   # 메인 레포 docs/changes/014-product-enrichment/spec.md
repo: contracts
---

# 014 작업 목록 (contracts)

이 파일은 작업하는 레포의 `docs/changes/NNN-<slug>/tasks.md`에 둔다. 작업 목록과 상태만 적는다.
작업 하나는 요구사항 하나의 TDD 사이클(실패하는 테스트 → 구현 → 정리)이다.
결정과 이유는 design이나 ADR에, 벗어난 점과 발견한 문제는 PR 본문에, 후속 작업은 이슈나 메인 `docs/STATUS.md`에 쓴다.

| 작업 | 요구사항 | 통과해야 할 테스트 | 상태 |
| --- | --- | --- | --- |
| T1 | ENRICH-R1 | `tests/test_gold_tables.py::test_enrich_r1_category_activity_table_points_to_its_record_and_keys` | 완료 |
| T2 | ENRICH-R1 | `tests/test_gold_tables.py::test_enrich_r1_columns_are_keys_then_values`, `::test_enrich_r1_field_types_follow_the_design`, `::test_enrich_r1_every_field_says_why_it_exists` | 완료 |
| T3 | ENRICH-R1 | `tests/test_gold_tables.py::test_enrich_r1_valid_examples_pass`, `::test_enrich_r1_invalid_examples_are_rejected` | 완료 |
| T4 | ENRICH-R10 | `tests/test_gold_tables.py::test_enrich_r10_category_activity_versions_by_emitted_at`, `::test_enrich_r10_other_tables_keep_the_default_version` | 완료 |
| T5 | ENRICH-R10 | `tests/test_contract_check.py::test_enrich_r10_version_must_be_a_required_long_field`, `::test_enrich_r10_version_as_long_or_timestamp_is_accepted`, `::test_enrich_r10_version_defaults_to_event_count` | 완료 |
| T6 | ENRICH-R1 | `tests/test_gold_tables.py::test_enrich_r1_version_is_raised_for_the_new_schema`, `tools/contract_check.py` | 완료 |

## 마무리

- [ ] 이 레포의 작업이 모두 끝났다
- [ ] 이 파일에 섞여 든 메모를 제자리로 옮겼다
- [ ] 이 변경 폴더를 삭제했다(마지막 PR에 포함)
