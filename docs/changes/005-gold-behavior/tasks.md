---
spec: 005   # 메인 레포 docs/changes/005-gold-behavior/spec.md
repo: contracts
---

# 005 작업 목록 (contracts)

| 작업 | 요구사항 | 통과해야 할 테스트 | 상태 |
| --- | --- | --- | --- |
| T1 | GOLD-R13 | `tests/test_contract_check.py::test_gold_r13_*`(`tables.toml`의 테이블마다 스키마가 있고, 키 필드가 스키마에 있으며 null이 될 수 없다. 테이블의 예시도 토픽과 같은 방식으로 검사한다) | 대기 |
| T2 | GOLD-R13 | `tests/test_gold_tables.py::test_gold_r13_*`(`BehaviorCount1m`, `ProductActivity1m`, `SessionFunnel`의 통과 예시와 거부 예시), 계약 검사가 `VERSION` 0.3.0을 요구한다 | 대기 |

스키마의 필드는 메인 설계의 "계약 변경" 표를 따른다. 테이블 스키마는 레지스트리에 등록하지 않는다(등록 도구는 `topics.toml`만 읽는다).

## 마무리

- [ ] 이 레포의 작업이 모두 끝났다
- [ ] 이 파일에 섞여 든 메모를 제자리로 옮겼다
- [ ] 이 변경 폴더를 삭제했다(마지막 PR에 포함)
