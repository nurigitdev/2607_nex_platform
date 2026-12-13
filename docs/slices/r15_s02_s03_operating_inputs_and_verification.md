# R15-S02·S03 운영 입력 전달 및 검증 순서

## 현재 상태와 작업 경계

| 항목 | 유지할 상태 |
| --- | --- |
| R15-S02 운영 acceptance | **미완료 — INCOMPLETE** |
| R15-S03 운영 acceptance | **미완료 — DEFERRED**; 개발·격리 검증만 완료 |
| R15-S04 Production Cutover Full Gate | **NOT_READY** |
| 운영 활성화 | 시작하지 않음 |

이 문서는 운영 입력을 준비하고 후속 검증 순서를 확인하기 위한 문서다.
**운영 입력이 준비될 때까지 실제 운영 접속, 설정 변경, 운영 migration,
rollout 활성화, 실제 업무 provider 호출을 수행하지 않는다.** 문서 저장은
운영 전환이나 Python 운영 경로 제거를 승인하거나 실행하지 않는다.

우선 필요한 핵심 입력은 실제 운영 tenant ID와 보호된 운영 설정의 참조다.
나머지는 해당 설정에서 먼저 확인하고, 없는 항목만 추가로 준비한다.

## 이미 확인된 항목

| 항목 | 확인된 내용 |
| --- | --- |
| Behavioral Oracle | `28a949ec96581cbdc52c8133527b23bb5b72ee0a` 유지 |
| Rust Core / parity | Core `8352c9eefd89d28ca242198fc2d14316a342b5fd` 및 동결된 parity lock 유지 |
| 대상 Skill | `MYBEE.D12.PROJECT_WORK_CODE_CONTEXT@1.0.0` |
| 서명된 패키지 | `domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v3.nsp`; 저장소 기준 서명·해시 검증 완료 |
| READ Tool Contract | `PROJECT.WORK_CODE_SET.GET@1.0.0`; required scope `project:work-code:read` |
| 최초 운영 범위 | **READ 전용, 최대 30분, 신규 Job 최대 10건, 동시 실행 1건**; 활성화 전 |
| 보존·롤백 원칙 | 기존 Rust 실행의 소유권·결과·증거 보존; 롤백은 이후 미배정 작업에 적용; 자동 WRITE 재시도 0회 |
| S02 준비 | 격리용 READ host·admission과 원본 artifact 검증 완료; 운영 realm은 허용하지 않음 |
| S03 준비 | 개발·격리 Watch와 원본 compiler/기록 Replay/오프라인 비교 검증 완료 |
| 기존 품질 근거 | 개발·격리 범위의 품질·Rust 커버리지·Linux/Windows CI 완료; 운영 acceptance로 간주하지 않음 |
| Python 기준물 | 승인된 `d53658e` wheel과 SHA-256 고정·보존 완료 |

정확한 패키지·서명키·계약·artifact 해시는
[운영 입력 발견 기록](r15_s02_operating_input_discovery.json)에 있다.
기존 패키지 파일이나 해시를 사용자가 다시 생성할 필요는 없다.
실제 운영 환경의 현재 신뢰 정책이 이 패키지·서명키를 허용하는지는
추가 확인 대상이다.

## 사용자가 준비하거나 운영 설정에서 확인할 항목

이미 보호된 설정에 있는 값은 별도로 중복 전달하지 않는다.

| 운영 입력 | 준비·확인할 내용 |
| --- | --- |
| **실제 tenant** | 정확한 tenant ID와 운영 tenant임을 확인할 OA/등록부 참조. 기존 `VO00`는 문서상 Demo이므로 실제 운영 tenant를 별도로 확인한다. |
| **보호된 설정 참조** | 실행 환경에서 읽을 수 있는 보호 파일의 절대 경로 또는 승인된 외부 설정 resolver 참조 |
| 운영 실행 환경 | 배포/호스트 참조, OS·아키텍처, 실제 서비스·저장소 구성. 개발 환경의 Ubuntu 20.04 실행 검증만으로 운영 대상의 구성을 추정하지 않는다. |
| 실행 주체·권한 | OA principal 참조와 현재 `nsl:skill:execute`, `project:work-code:read` 권한 |
| Replay 권한·데이터 정책 | 비교 주체의 `nsl:replay:read` 승인 여부, 허용 데이터 분류, 암호화 저장소·키 참조, 보존기간·TTL |
| READ 검증 사례 | 조회가 허용된 실제 프로젝트 ID 또는 보호된 사례 목록 참조, 정상 결과와 예상 거부 사례 |
| 운영 창·담당자 | 가능한 시작·종료 시각(KST), 실행 담당자, 중지·롤백 권한자 |
| 복구 기준 | 현재 정상 운영 release/profile 참조와 신규 Rust 할당을 중지할 실제 제어 경로 |

연결 정보는 현재 OA 권한 확인, 실제 READ provider/EOS 접근, AE 내구성 저장과
증거 보존을 해결할 수 있어야 한다. 필요한 항목은 해당 READ 구성에 맞춰
확인하며, 다른 Platform staging 절차의 전체 의존성을 일괄 요구하지 않는다.

DB URL·토큰·비밀번호·개인키 값 대신 **설정 경로와 참조 키**를 전달한다.
업무 Tool은 READ만 호출하지만 실행 소유권·Result·Replay 증거를 위한
AE 내부 저장 권한은 필요하다. 개발·테스트 권한 부여 기록은 운영 권한
부여로 승계하지 않는다.

## 전달 양식

다음은 **정보 전달용 양식**이다. 실행 가능한 runtime 설정 파일 스키마가 아니다.
실제 비밀값이나 토큰을 포함한 URL을 넣지 않는다.

```yaml
tenant_id: <실제 운영 tenant ID>
tenant_authority_ref: <OA 또는 등록부 참조>
protected_config_ref: <보호 파일 절대 경로 또는 resolver 참조>

# 보호된 설정에 없다면 추가
deployment_ref: <운영 실행 환경 참조>
execution_principal_ref: <실행 주체 참조>
read_cases_ref: <승인된 조회 사례 참조>
operator_ref: <실행·중지·롤백 담당자 참조>
requested_window_kst: <희망 시작·종료 시각과 +09:00>
```

처음에는 `tenant_id`와 `protected_config_ref`를 기준으로 나머지 입력의
존재 여부부터 확인할 수 있다. 설정에 없는 항목만 추가로 받는다.

## 구현·검증 측에서 준비할 산출물

운영용 host·admission 생성, 필요한 어댑터·증거 수집 경계 구현, 해시 고정과
품질·CI 보고서는 구현·검증 작업으로 준비한다. 사용자가 admission JSON이나
바이너리 해시를 수작업으로 작성해 PASS를 만들지 않는다.
기존 test/rehearsal admission은 원래 scope로 보존하고, 운영용 artifact와
그 admission은 별도로 생성·검증한다. Oracle·Core·parity lock·Python 기준물의
동결된 식별자는 유지한다.

운영 Watch 방식과 완료 기준은 아직 확정 대상이다. 권장 방식은
**Rust READ 응답을 검증·보호 저장한 뒤 Python에서 기록 재생으로 비교**하는
것이다. 실제 운영 적용 방식, 비교 주체의 데이터 접근 권한, 관측할 사례와
종료·중지 기준을 실행 전에 확정한다. 10건은 상한이며 소진 자체가 완료
조건은 아니다.

## 검증 순서

### 1. 운영 입력 해석과 신원 확인

실제 tenant·보호된 설정·실행 환경을 연결한다. 현재 OA 권한, 서비스 연결과
패키지 신뢰 정책을 확인하고 미확인 항목을 정리한다. 입력이 없거나 운영
환경 여부를 확인하지 못하면 다음 단계로 진행하지 않는다.

### 2. 운영 Watch 방식과 완료 기준 확정

READ 관측 사례, 비교 방식, 데이터 접근·보존 정책, 운영 창과 종료·중지
기준을 확정한다. 권장 기록 Replay 방식은 추가 업무 READ 호출을 줄일 수 있다.
비교 실패가 Primary 결과·상태를 바꾸거나 자동 WRITE 재시도를 유발하지 않는
기존 원칙을 유지한다.

### 3. 운영 후보 구현 및 격리 검증

별도 운영 host/admission과 저장·증거 수집 경계를 준비한다.
**S03에서 사용할 증거를 운영 창을 열기 전부터 수집할 수 있어야 한다.**
현재 S02 Result 저장소를 기존 S01 Audit/Replay feed로 임의 간주하지 않는다.

변경된 후보에 대해 보안·품질·커버리지·Linux/Windows CI를 확인하고
Oracle·parity lock 및 보존할 기존 artifact 식별자를 재대조한다.
새로운 중요한 실행·저장·권한 계약 결정이 필요하면 해당 변경 전에 중지하여
확인한다.

### 4. 활성화 전 점검

실제 적용 후보의 소스·바이너리·패키지·계약 해시, DB migration/저장소 구성,
보존 정책, 현재 권한과 롤백 경로를 확인한다. 후보가 바뀌면 해당 근거도
다시 검증한다. 실제 운영 변경은 운영 입력과 구체적인 적용 계획이 준비된
후에만 다룬다.

### 5. 제한된 운영 관측

승인한 **한 번의 최대 30분 창·신규 Job 최대 10건·동시 실행 1건** 범위에서
수행한다. S02와 S03은 같은 실행 증거를 사용하도록 구성하며, 두 Slice에
각각 별도의 10건 예산이 자동 부여되는 것으로 해석하지 않는다.

실행 소유권, Result, provider 호출과 재전달을 추적한다. 예상 거부 사례와
설명되지 않은 오류·분기를 구분하고, 정의한 중지 기준에 따라 신규 Rust
할당을 중지한다. 기존 실행·결과·증거는 보존하고 실제 업무 WRITE와 자동
WRITE 재시도는 0회로 유지한다. 관측량이나 증거가 부족하면 자동 연장하거나
새 운영 Job을 추가하지 않고 미완료로 남긴다.

### 6. S02·S03 acceptance를 각각 확정

S02 보고서는 실제 운영 신원·admission·실행·중지/복구 근거를 정리한다.
S03 보고서는 같은 실행에 대한 비교 결과, 누락·오류·중복을 구분한 분모와
mismatch를 기록한다. 필요한 사례나 증거가 빠진 상태를 성공 또는
zero-mismatch acceptance로 처리하지 않는다.

운영 근거가 갖춰졌을 때만 각 acceptance의 완료 여부를 판단한다.
그 후 R15-S04의 필수 9개 조건을 다시 평가한다. 그 전까지 S02·S03 운영
acceptance는 미완료, R15-S04는 **NOT_READY**로 유지한다.

## 관련 근거

- [R15-S02 준비·격리 검증 및 남은 운영 입력](r15_s02_limited_production_admission_proposal.md)
- [R15-S02 격리 검증 근거](r15_s02_read_isolation_evidence.json)
- [R15-S03 Watch 구현·검증 및 운영 acceptance 보류](r15_s03_python_compatibility_watch.md)
- [R15-S03 격리 acceptance 근거](r15_s03_isolated_watch_acceptance.json)
- [현재 운영 환경 정책](../../deployment/environments/production.yaml)
- [운영 설정 참조 매핑](../../deployment/security/production-configuration.yaml)
