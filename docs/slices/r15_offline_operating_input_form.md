# R15 운영 입력 전달 양식 — 오프라인 검증기

상태: **오프라인 준비 도구**. R15-S02·S03 운영 acceptance는 **미완료**,
R15-S04는 **NOT_READY**로 유지한다. Oracle 28a949e, Core 8352c9e와 동결된
parity lock, 기존 admission·운영 정책·runtime 코드는 변경하지 않는다.
새 Slice나 운영 활성화를 완료한 것으로 판정하지 않는다.

## 소유권과 검사 범위

기준은 [기존 전달 양식](r15_s02_s03_operating_inputs_and_verification.md)이다.
기존 양식은 정보 전달용이며 실행 가능한 runtime 설정 스키마가 아니다.
새 코드는 독립된 `scripts/quality/r15_input_form`에 두어 기존 660/701개
admission 소스 목록과 고정된 원본을 보존한다. NSL·host·provider·설정 loader를
import하지 않는다. 새 runtime 의존성이나 dependency lock 변경이 없다.
기존에 검토된 PyYAML 6.0.4를 사용하며 CI도 같은 버전을 설치한다.

검증기는 stdin의 UTF-8 자료 하나만 읽고 stdout에 JSON 하나를 쓴다.
파일 입력·출력 옵션, 환경 변수 해석, 경로 정규화·존재 확인, resolver 호출,
설정 파일 접근, 네트워크·DB·provider·runtime 실행 기능이 없다. 전달받은
경로·URI·참조는 메모리 안의 문자열로만 검사한다. URL 다운로드나 참조 추적,
현재 tenant·권한·패키지 신뢰 정책 확인, 활성화·rollout 변경을 수행하지 않는다.
참조의 스킴·경로 문법이나 해당 resolver의 승인 여부도 이 형식 검사로 인증하지 않는다.

CLI의 shell redirection으로 읽는 파일은 사용자가 명시한 **전달 양식 파일**이다.
그 안의 `protected_config_ref`가 가리키는 대상 파일은 열지 않는다.

## 허용하는 전달 정보

UTF-8 YAML/JSON의 단일 평면 mapping이며 값은 모두 문자열이어야 한다.
YAML의 기본 scalar 분류를 사용하므로 숫자처럼 보이는 ID는 따옴표로 감싼다.
JSON 문자열 mapping도 같은 YAML parser를 통과한다.

| 필드 | 형식 검사에서의 취급 |
| --- | --- |
| `tenant_id` | 필수. 실제 운영 tenant 여부는 추가 확인 |
| `protected_config_ref` | 필수. 참조 문자열만 검사 |
| `tenant_authority_ref` | 선택. 없으면 향후 보호된 설정/운영 확인 대상 |
| `deployment_ref` | 선택 |
| `execution_principal_ref` | 선택 |
| `read_cases_ref` | 선택 |
| `operator_ref` | 선택 |
| `requested_window_kst` | 선택. 기존 문서의 전달용 문자열 그대로 취급 |

`requested_window_kst`에 새 날짜 문법이나 활성화 시각 계약을 부과하지 않는다.
실제 시작·종료·KST·30분 한도는 운영 입력 해석 단계에서 확인할 대상이다.
같은 이유로 `VO00` 같은 ID가 형식 검사를 통과해도 실제 운영 tenant라고
인증하지 않는다. 기존 문서는 VO00를 Demo로 분류하며 실제 운영 tenant의
신원 확인을 별도로 요구한다.

승인된 READ 전용·30분·신규 Job 10건·동시 1건의 범위는 유지한다. 양식에
operations·budget·admission·acceptance 상태를 바꾸는 필드는 없다.
문서에 없는 필드는 거부한다. 누락된 선택 정보가 보호된 설정에 이미 있을 수
있으므로 양식 검증기가 이를 새로운 필수 입력으로 승격하지 않는다.

## 거부 규칙과 자원 한도

- 입력 1~32,768바이트, 필드 값 최대 2,048 UTF-8 바이트, 필드 최대 8개.
- 빈 필수 항목·제공된 빈 선택 항목·꺾쇠 예시값과 TODO/TBD 등 미입력 표식은
  `INCOMPLETE`. 필수 항목 누락도 같은 상태로 보고한다.
- 중복/미등록 필드, 문자열이 아닌 값, 중첩·복합 자료, 다중 문서, YAML
  alias·anchor·tag·directive·merge와 잘못된 UTF-8을 거부한다.
- Cc/Cf/Cs 제어·방향·surrogate 문자와 과도한 크기를 거부한다.
- 알려진 credential key/value·Bearer/Basic·JWT·개인키 header·URI userinfo와
  토큰 query 등의 표식을 거부한다. 주석도 검사하고 YAML 문자열 escape를
  해제한 값도 다시 검사한다. percent escape 검사는 메모리 안에서 최대 5회로
  제한하며 잘못된 UTF-8 escape와 더 깊은 중첩 encoding은 거부한다.

자격 증명 검사는 Core `data_protection.py`의 알려진 표식을 참고한 양식 전용
검사다. URI userinfo와 percent escape 검사도 추가했다. `secret://...`처럼
자격 증명 없는 참조 URI를 credential assignment로 오인하지 않는다.
Core 규칙·Oracle을 변경하거나 모든 규칙이 동일하다고 주장하지 않는다.
표식 없는 임의 문자열이 실제 비밀인지 자동 판별할 수 없으므로 사용자는
기존 전달 규칙대로 비밀값 대신 참조만 전달해야 한다.

오류에는 고정된 필드 경로와 코드만 포함한다. 미등록 필드명, 원문 값,
parser exception, tenant·경로·URI의 원문이나 해시를 보고서에 포함하지 않는다.
형식이 유효한 입력은 필드 순서·YAML/JSON 표기가 달라도 같은 필드 제공 상태라면
같은 결과 바이트를 출력한다. 거부 입력은 최초 검출 단계의 안전한 오류를 보고한다. 출력은 Windows에서도 UTF-8/LF 바이트다.

## 실행과 결과

Platform 저장소 루트의 기존 Python 3.12 환경에서 실행한다.

```bash
.venv-qualified/bin/python -I -B scripts/quality/r15_input_form/validate_form.py \
  < handoff.yaml
```

저장소의 합성 자료로 기능만 확인하려면 다음을 사용한다.

```bash
.venv-qualified/bin/python -I -B scripts/quality/r15_input_form/validate_form.py \
  < tests/r15_input_form/fixtures/synthetic.yaml
```

이 예시에는 실제 tenant·보호된 설정·운영 신원이 없다.

| 결과 / 종료 코드 | 의미 |
| --- | --- |
| `FORMAT_VALID` / 0 | 전달 양식의 제한된 형식 검사 통과 |
| `INCOMPLETE` / 1 | 필수 항목 누락 또는 미입력 항목 |
| `INVALID` / 1 | 문법·타입·중복·허용 범위·자격 증명 표식 등 거부 |
| `ERROR` / 2 | stdin 읽기 실패 또는 잘못된 CLI 인수 |
| 출력 실패 / 2 | stdout 기록 실패. 원문을 다른 채널로 재출력하지 않음 |

`--help`/`-h`는 고정된 도움말을 출력한다. 그 외 CLI 인수는 값의 노출 없이
거부한다. 결과는 `production_authorization=false`와 기존 운영 상태를 항상
포함한다. 모든 형식 검사를 통과해도 실제 신원·현재 권한·설정·신뢰·admission·
관측·복구 근거는 별도 운영 검증 대상이다.

이 도구는 이전의 [로컬 증거 점검기](r15_local_evidence_review.md)를 대체하지
않는다. 양식 내용 검사와 고정 증거/소스의 바이트 정합성은 서로 다른 검사다.

## 검증 근거

검증 ID: **R15-INPUT-FORM-01**. NSL-RUST-BASE-003 및 CUT-002/008의 기존
근거·상태 보존을 지원하는 준비 작업이며 운영 요구사항의 IMPLEMENTED 승격이나
traceability fingerprint 변경은 없다.

기존 소스·lock 보존 회귀 2개를 먼저 확인했다. 경계 테스트는 빈/단일/최대 전후
입력, 필드 수·UTF-8 바이트 한도, 임의 타입·깊은 중첩·YAML 실행 표식, duplicate,
secret/encoded secret·unknown key의 원문 비노출, stdin/stdout 오류와 반복 생성,
실제 파일/네트워크 함수 차단 상태에서의 참조 검사를 포함한다.

| 검증 | 결과 |
| --- | --- |
| 새 검증기 경계 테스트 | 로컬·Linux·Windows 각각 **112 passed**, 0 skipped |
| 새 검증기 커버리지 | statement **99.31%** (144/145), branch **98.08%** (51/52), 제외 0행 |
| 기존 증거·admission 보존 CI 테스트 | 각 OS **73 passed**, 0 skipped |
| 기존 NSL Python 품질 | 정확히 1회, **2,391 passed**, statement **99.28%**, branch **98.11%** |
| Platform 전체 checkpoint | **24,324 passed**, 247 skipped, statement **98.25%**, branch **96.77%**, 계약·아키텍처 감사 포함 **5/5 PASS** |
| Linux·Windows 새 도구 CI | [양 OS PASS](https://github.com/nurigitdev/2607_nex_platform/actions/runs/49074221592), 소스 `25134786c21c15e7560d45dcc8b07962a737b7a3` |

원본 소스·lock 정합성은 기존 점검기의 **1,562개 경로, CONSISTENT, finding 0개**로
확인했다. 새 도구는 보호된 설정을 참조하지 않았고, Runtime·Rust 코드와 원본
Oracle/parity lock을 변경하지 않았다. Rust의 새 측정은 수행하지 않았다.

합성 양식의 반복 출력과 로컬·Linux·Windows의 출력은 바이트 단위로 일치한다.
SHA-256:

```text
1070ab2ecb5a44f202a0296088d38a633d4ae892f2c7f74e4da82bf9a83cd38b
```

상세 검증 기록: [오프라인 양식 검증 근거](r15_offline_operating_input_form_validation.json).
실제 운영 입력이나 비밀값은 이 문서·검증 기록·합성 fixture에 포함하지 않는다.

기존 checkpoint는 표준 `test_s*_closure.py` 제외 규칙을 사용하며 services/providers의
커버리지를 측정한다. 운영·보호된 PostgreSQL rehearsal 및 별도 원본 artifact/Oracle
qualification의 조건부 테스트는 활성화하지 않았다. 건너뜀은 운영 acceptance의
통과 근거로 사용하지 않는다. 새 도구 CI는 형식·보안 경계·증거 보존·출력 재현성의
검증이며 실제 운영 접속·권한·admission 검증이나 새로운 Rust 품질 실행이 아니다.
