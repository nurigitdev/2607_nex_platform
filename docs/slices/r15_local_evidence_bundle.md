# R15 로컬 증거 묶음 생성기

상태: **오프라인 준비 도구**. R15-S02·S03 운영 acceptance는 **미완료**,
R15-S04는 **NOT_READY**로 유지한다. Oracle 28a949e, Core 8352c9e와 동결된
parity lock·기존 admission·운영 설정은 변경하지 않는다.

## 소유권과 고정된 수집 목록

생성기는 독립된 `scripts/quality/r15_evidence_bundle`에 추가했다.
기존 Runtime·provider·설정·두 오프라인 도구의 구현과 원본 660/701개 admission
소스 목록은 보존한다. Python stdlib만 사용하고 새 의존성·lock 변경은 없다.
검증 ID는 **R15-EVIDENCE-BUNDLE-01**이다. BASE-003·CUT-006/007/008의
기존 근거 보존을 지원하며 운영 요구사항이나 Slice의 완료를 승격하지 않는다.

수집 대상은 다음 네 파일로 고정한다. 디렉터리를 탐색하거나 문서 안의 URL·
경로·해시를 따라 추가 파일을 읽지 않는다. 허용한 파일도 독립적으로 고정된
SHA-256과 일치해야 하며, 기록이 자기 자신의 변경을 승인할 수 없다.

| 저장소의 입력 | ZIP 멤버 |
| --- | --- |
| `reports/r15-local-evidence/review.json` | `reports/local-evidence-review.json` |
| `reports/r15-input-form/first.json` | `reports/synthetic-input-form-review.json` |
| `docs/slices/r15_local_evidence_review_validation.json` | `validation/local-evidence-review.json` |
| `docs/slices/r15_offline_operating_input_form_validation.json` | `validation/input-form-review.json` |

두 검증 기록은 각각 기존 commit 399a8354·81ead3da의 바이트로 고정한다.
입력 양식 보고서는 기존 CI로 검증된 **합성 자료의 결과**만 허용한다.
실제 전달 양식, 임의 form 결과, 로그, 환경·운영 설정, 바이너리·패키지, 원본
archive와 기록 안의 첨부 참조는 포함하지 않는다.

inventory 보고서는 기존 검증에서 고정한 두 바이트 변형만 허용한다.
원본 binary cache 4개가 모두 있는 로컬 보고서와 모두 없는 CI 보고서다.
둘의 바이트·SHA-256은 구분하며, 일부 cache만 있거나 새 해시가 나오는
보고서를 자동 채택·정규화하지 않는다. 새 자료 수집은 명시적 검토와
allowlist 갱신이 필요하다.

NSL 저장소의 Oracle/parity lock 두 파일은 원래 SHA-256인지 확인한다.
그 내용은 ZIP에 복사하지 않고 매니페스트에 고정 식별자와 해시를 기록한다.
생성기가 검사기·runtime·provider·외부 명령을 실행하거나 누락 자료를
자동 생성·다운로드하지 않는다. 필요한 보고서는 호출자가 미리 준비한다.

## 결과와 무결성

ZIP은 위 네 파일과 `MANIFEST.json`만 담는다. payload 원본 바이트를
그대로 보존하며 매니페스트는 각 멤버의 고정 경로·크기·SHA-256·검증 범위를
기록한다. 절대 경로·호스트명·현재 시각·mtime·사용자 이름은 추가하지 않는다.

순서는 고정하고 ZIP_STORED, 1980-01-01 00:00:00, creator OS=3,
regular file 0644, 빈 extra/comment를 명시한다. 같은 입력은 OS·출력 이름과
무관하게 같은 ZIP을 만든다. 입력 보고서의 cache 변형이 다르면 ZIP도 다르다.

매니페스트는 자기 자신을 해시 목록에 넣지 않는다. stdout의 JSON receipt가
매니페스트 SHA-256과 전체 ZIP SHA-256을 따로 제공한다. 해시는 신뢰된 기대
해시와 비교할 때의 무결성 근거이며 서명·운영 admission·최신 원격 CI 확인을
제공하지 않는다. 현재 생성기의 검증 기록은 수집 목록 밖에 두어 재귀적인
자기 포함이나 순환 해시가 생기지 않게 한다.

`CREATED`는 파일 생성 성공만 뜻한다. receipt와 manifest는 항상 운영
상태 미완료·NOT_READY와 `production_authorization=false`를 포함한다.
과거 품질 PASS나 합성 양식의 FORMAT_VALID는 운영 acceptance로 승계하지 않는다.

## 읽기·저장 경계

명시된 로컬 workspace만 사용한다. URI·UNC·상대 root·부모 경로와 input/output의
symlink·junction·특수 파일·경로 탈출을 거부한다. 실제 보호된 설정 참조를
해석하지 않으며 네트워크·DB·provider·Git·환경 변수 조회 기능이 없다.
로컬 root는 신뢰할 수 있는 작업 공간을 사용하고 생성 중 동시 변경을 피한다.

파일당 최대 512 KiB, 저장소별 읽기 예산 2 MiB, ZIP 최대 3 MiB다.
읽기 전·후 크기와 파일 identity를 확인하고 원본 해시를 확인한 다음에만
JSON을 검사한다. JSON 중복 key·비유한 숫자·깊이 64 초과·노드 30,000 초과와
운영 상태/기준물 모순을 거부한다.

출력은 `reports/r15-evidence-bundle/<이름>.zip` 하나로 제한한다.
이름은 ASCII 영숫자로 시작하는 최대 80자 stem이며 영숫자·점·밑줄·하이픈만
허용한다. Windows 예약 장치명도 거부한다. 원본 보고서·소스·설정 위치는
출력 경로로 지정할 수 없다.

전체 검증 후 같은 폴더의 임시 파일에 쓰고 원자적으로 교체한다. 수집이나
저장이 실패하면 이전 ZIP을 유지한다. 정리 실패는 고정 오류로 보고하며 남은
임시 파일이 있을 수 있다. stdout 기록 실패 시 ZIP은 이미 생성됐을 수 있다.
여러 파일의 동시 교체를 피하기 위해 외부 sidecar를 자동 작성하지 않는다.
아카이브 추출 기능도 없다.

## 실행

Platform 저장소 루트에서 기존 Python 3.12 환경을 사용한다.

```bash
.venv-qualified/bin/python -I -B scripts/quality/r15_evidence_bundle/bundle.py \
  --nsl-root /ddrive/2608_nsl \
  --output reports/r15-evidence-bundle/local.zip
```

`--platform-root`는 선택 사항이며 기본값은 이 도구가 있는 저장소다.
출력 디렉터리 외 설정 변경이나 운영 접속은 하지 않는다.

- 종료 코드 0: ZIP 생성 및 receipt 기록 성공.
- 종료 코드 1: 누락·변조·범위·경로·저장 등 통제된 실패.
- 종료 코드 2: stdout 기록 실패.

receipt/error에는 임의 입력 경로·본문·오류 exception을 포함하지 않는다.
`--help`는 고정된 도움말을 출력한다.

## 검증

기존 보존 테스트를 먼저 수행했다. 새 테스트는 고정 수집 목록과 추가 파일 제외,
허용되지 않은 바이트의 파싱 전 거부, 기준물 불일치, scope·정확한 타입 모순,
cache 두 변형, 경로/파일 크기/읽기 예산/JSON 경계, 링크·junction·파일 변경,
원자적 교체·정리 실패·기존 결과 보존, CLI·양 OS의 ZIP/receipt 재현성을 확인한다.

| 검증 | 결과 |
| --- | --- |
| 새 생성기 테스트 | 로컬·Linux·Windows 각각 **74 passed**, 0 skipped |
| 새 생성기 커버리지 | statement **99.61%** (258/259), branch **98.81%** (83/84), 제외 0행 |
| 기존 두 도구·admission 보존 CI | 각 OS **185 passed**, 0 skipped |
| 기존 NSL Python 품질 | 정확히 1회, **2,391 passed**, statement **99.28%**, branch **98.11%** |
| Platform 전체 checkpoint | **24,398 passed**, 247 skipped, statement **98.25%**, branch **96.77%**, 계약·아키텍처 감사 포함 **5/5 PASS** |
| 최종 새 도구 CI | [Linux·Windows PASS](https://github.com/nurigitdev/2607_nex_platform/actions/runs/49077693505), 소스 `30062b1f55db1af878f8b648fe4eccf651b1c3a3` |

로컬에서 두 번 생성한 ZIP과 receipt는 각각 바이트 단위로 같다. ZIP SHA-256:

```text
302ab0313621836271cdea78b7aa34b5378b4327cf99baa4edec0f66729a3eb0
```

CI에서도 OS별 2회 생성이 일치하고, 내려받은 Linux·Windows ZIP도 바이트 단위로
같다. CI ZIP SHA-256:

```text
80616c10e1076f78748bcb31706e4ac4a07dc037d53ab60c31b96d8e4e580223
```

로컬/CI 입력 보고서는 원본 binary cache 누락 0개/4개인 서로 다른 고정 자료다.
이 차이 때문에 ZIP도 다르며, manifest가 각 멤버의 원본 해시와 크기를 보존한다.

첫 CI `49077426986`은 실행 명령이 상대 `frozen-nsl` root를 전달해 거부됐다.
새 생성기·기존 도구 테스트는 양 OS에서 통과했다. 이후 workflow 호출만 기존
절대 workspace 환경 값으로 수정했다. root의 절대 경로 검사·입력 핀·원본 바이트
비교는 유지했다. 생성기·테스트 코드는 `c84cdddc`와 동일하며 최종 workflow와
함께 `30062b1f`에서 CI가 통과했다.

상세 근거: [생성기 검증 기록](r15_local_evidence_bundle_validation.json).
로컬 검토용 결과는 `reports/r15-evidence-bundle/first.zip`과
`reports/r15-evidence-bundle/first-receipt.json`에 있다. 이번 작업에서 Rust 코드는
변경하지 않았고 새 Rust 커버리지 측정이나 운영 acceptance를 수행하지 않았다.

기존 checkpoint는 표준 `test_s*_closure.py` 제외 규칙을 사용하며 services/providers의
커버리지를 측정한다. 운영·보호된 PostgreSQL rehearsal 및 별도 원본 artifact/Oracle
qualification의 조건부 테스트는 활성화하지 않았고, 건너뜀을 운영 acceptance 근거로
사용하지 않는다. 새 도구 CI는 증거 수집·무결성·경계·출력 재현성의 검증 범위다.
