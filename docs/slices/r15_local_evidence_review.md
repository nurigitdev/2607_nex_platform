# R15 로컬 증거 정합성·누락 점검

상태: **로컬 준비 도구**. R15-S02 운영 acceptance는 **INCOMPLETE**, R15-S03
운영 acceptance는 **DEFERRED**, R15-S04는 **NOT_READY**로 유지한다.
이 작업은 R15-S04 구현·운영 전환·새 Slice 완료 판정이 아니다.

## 목적과 소유권

`scripts/quality/review_r15_local_evidence.py`는 기존 증거의 바이트 정합성,
검증 범위와 누락된 운영 근거를 재현 가능하게 보고한다. stdlib만 사용하며
NSL/Platform runtime 어댑터를 import하거나 실행하지 않는다. 기존 소스를
refactor하지 않고 동결된 source/admission 목록 밖에 추가했다.

도구는 저장소의 고정 경로와 로컬 Git 객체만 읽는다. 실제 운영 접속,
provider/runtime 실행, 운영/비밀 설정 참조 해석, 권한 부여, DB migration,
설정 변경, Git fetch/checkout/rebaseline을 수행하지 않는다. Git 객체가
없어도 lazy fetch나 credential prompt로 보충하지 않으며 Git transport는
명시적으로 차단한다. 원격 GitHub CI의 현재 상태도 조회하지 않는다.

## 점검 범위

- 독립적으로 고정한 Oracle/parity lock, R14·S01·S02·S03 acceptance와 입력 발견
  기록의 SHA-256 및 Scope/identity/상태 일치 여부.
- dev/test·rehearsal admission과 양 target manifest의 고정 해시, 660/701개
  소스 목록, 양 target 간 목록 일치, binary metadata 및 Watch 소스 13개.
- 기존 Platform lock 56개, 고정 NSL 증거 commit `3100ccf5`의 Rust/Python 코드와
  품질 workflow 파일, parity lock이 보존하는 원래 Rust bundle 증거 13개,
  재검증 기록과 corpus manifest.
- 알려진 로컬 캐시 경로의 원본 host 바이너리 4개는 **존재할 때만 해시 확인**.
  캐시가 없으면 `NOT_AVAILABLE`로 표시하고 내려받거나 실행하지 않는다.

해시는 원본 바이트로 비교한다. CRLF·공백·JSON 순서의 차이를 정규화해
통과시키지 않는다. metadata의 유한 소수는 정확한 Decimal로 읽으며,
중복 JSON key·NaN/Infinity·과도한 크기/깊이/노드 수를 거부한다. 파일·Git
목록에는 크기·개수·읽기 예산 제한을 적용하고 symlink/junction·경로 탈출·
특수 파일을 거부한다. 보고서에 비밀값이나 원시 증거 본문을 포함하지 않는다.

현재 CI는 Git 원본 바이트를 보존하는 checkout으로 검사한다. 일반 로컬
checkout에서 CRLF 차이가 있으면 그대로 불일치로 보고하며 도구가 파일이나
Git 설정을 자동 수정하지 않는다.

## 실행

Platform 저장소 루트에서 Python 3.12 환경을 사용한다.

```bash
.venv-qualified/bin/python scripts/quality/review_r15_local_evidence.py \
  --nsl-root /ddrive/2608_nsl
```

기본 출력은 stdout의 JSON 한 개이며 파일을 쓰지 않는다. 명시적으로 보고서를
저장하려면 다음 경로 범위만 사용할 수 있다.

```bash
.venv-qualified/bin/python scripts/quality/review_r15_local_evidence.py \
  --nsl-root /ddrive/2608_nsl \
  --output reports/r15-local-evidence/review.json
```

`--platform-root`는 선택 사항이며 기본값은 이 도구가 있는 Platform 저장소다.
출력은 해당 저장소의 `reports/r15-local-evidence/*.json` 아래로 제한한다.
기존 보고서는 임시 파일과 원자적 교체로 갱신하며 소스·설정 파일을 출력
경로로 지정하거나 링크를 따라 쓰는 것은 허용하지 않는다.

## 결과 해석

| 항목 | 의미 |
| --- | --- |
| `local_evidence_status=CONSISTENT` | 고정된 필수 로컬 자료가 일치함. 운영 승인이나 최신 원격 CI 확인을 뜻하지 않음 |
| `INCOMPLETE` | 필요한 로컬 파일/Git 객체가 없음. 자동 다운로드 없음 |
| `INVALID` | 해시 변조·Scope 모순·잘못된 목록·안전하지 않은 참조 등 정합성 실패 |
| `original_binary_cache_missing` | 내려받지 않은 원본 바이너리 캐시 수. 필수 metadata와 별도 표시 |
| `historical_rust_coverage` | 고정된 R15-S03 기록의 기존 측정값. 새 측정값이 아님 |
| `missing_operating_evidence` | 실제 tenant/설정/운영 admission/관측/Watch/rollback/cutover 연결 근거의 공백 |

종료 코드 `0`은 로컬 정합성 성공, `1`은 로컬 증거 누락/불일치, `2`는 사용법
또는 안전한 경로/루트 접근 오류다. **종료 코드 0이어도 S02·S03 운영 acceptance는
미완료이고 S04는 NOT_READY**다. 보고서의 `production_authorization`은 항상
`false`이며 상태 파일을 수정하는 기능은 없다.

CI 기록은 고정된 과거 문서의 범위로만 확인한다. 원본 zip 전체·동적 신뢰
정책·실제 운영 권한·새 측정/원격 CI의 freshness는 이 도구가 인증하지 않는다.
현재 기준물을 정당하게 갱신한 후에는 새 근거와 참조 정책을 명시적으로
검토해야 한다. 도구가 입력 해시를 자동 채택하거나 운영 PASS를 만들어내지 않는다.

## 검증

기존 admission 소스/lock 보존 테스트를 먼저 실행했다. 새 테스트는 다음을
포함한다: 원본 자료의 반복 점검, 필수 파일 누락, 해시 변조, 위조된 운영 상태,
검증 Scope·상태 모순, target/manifest 불일치, source/lock drift, optional 캐시 누락,
경로 탈출·링크·특수 파일 거부, JSON 중복/숫자/깊이/노드 경계, 파일 크기·읽기
예산, Git 객체 누락과 transport 차단, 안전한 보고서 저장·실패 시 원본 보존.

검증 ID: **R15-LOCAL-EVIDENCE-01**. 관련 요구사항은 NSL-RUST-BASE-003,
NSL-RUST-CUT-002/006/007/008의 **기존 근거 보존·누락 보고** 범위다. 운영
요구사항을 IMPLEMENTED로 승격하거나 frozen traceability fingerprint를 바꾸지 않는다.

VALIDATION_PENDING

## 관련 문서

- [운영 입력 전달 양식·검증 순서](r15_s02_s03_operating_inputs_and_verification.md)
- [R15-S02 미완료 상태와 격리 검증](r15_s02_limited_production_admission_proposal.md)
- [R15-S03 개발·격리 Watch와 운영 acceptance 보류](r15_s03_python_compatibility_watch.md)
