# 확인 기록

- 확인 대상(공식 시험 도구, 자체 시험)에서 본 결과를 모은 곳. [적합성 확인서](compliance.md) CERT 추적표의 결과 칸("충족")은 이 기록이 근거
- 행은 고치지 않고 더함. 같은 식별자·대상을 다시 보면 새 행. 순서는 날짜순
- 칸 규칙
  - 날짜: `YYYY-MM-DD`, 모르면 `이전`
  - 대상: `doc-sync.toml`의 `targets.names` 정식 이름 하나
    - `la-cal-harness`: Open Arsenal 공식 LA-CAL 시험 도구(서버 1대, PC 1대 구성)
    - `pytest`: 자체 시험(`uv run pytest`)
  - REQ: CERT 식별자(`LACAL-000001` 형식) 하나, 또는 `, `로 여러 개
  - 결과: `통과`, `부분`, `실패` 중 하나. 일부만 봤으면 `부분`
  - 범위·근거: 자유(무엇을 봤나, 버전·커밋·누가)

## 기록

| 날짜 | 대상 | REQ | 범위 | 결과 | 근거 |
|---|---|---|---|---|---|
| 2026-12-07 | la-cal-harness | LACAL-000001, LACAL-000002, LACAL-000003, LACAL-000004, LACAL-000005, LACAL-000006, LACAL-000007, LACAL-000008, LACAL-000009, LACAL-000010, LACAL-000011, LACAL-000012, LACAL-000013, LACAL-000014 | `tests/cert` `standard` 단계 72/72 통과(실패·오류·건너뜀 0, 메시지 변형 48개), CERT 14/14. 서버 1대(`config/server_a.yaml`), PC 1대 | 통과 | 시험 도구 커밋 `c28a612`, 서버 커밋 `4f77382`. 증빙 `docs/compliance/harness_standard_report.md`, `harness_standard_junit.xml`, `harness_standard_tests.txt`, `harness_preflight.txt` |
| 2026-12-07 | la-cal-harness | LACAL-000001, LACAL-000002, LACAL-000003, LACAL-000004, LACAL-000005, LACAL-000006, LACAL-000007, LACAL-000008, LACAL-000009, LACAL-000010, LACAL-000011, LACAL-000012, LACAL-000013, LACAL-000014 | `tests/cert` `exhaustive` 단계 72/72 통과(실패·오류·건너뜀 0, 메시지 변형 395개), CERT 14/14. 서버 1대(`config/server_a.yaml`), PC 1대 | 통과 | 시험 도구 커밋 `c28a612`, 서버 커밋 `4f77382`. 증빙 `docs/compliance/harness_exhaustive_report.md`, `harness_exhaustive_junit.xml`, `harness_exhaustive_tests.txt` |
| 2026-12-07 | pytest | LACAL-000001, LACAL-000002, LACAL-000003, LACAL-000004, LACAL-000005, LACAL-000006, LACAL-000007, LACAL-000008, LACAL-000009, LACAL-000010, LACAL-000011, LACAL-000012, LACAL-000013, LACAL-000014 | 자체 시험 121개 모두 통과. CERT별 시험 `tests/test_session_certs.py`, 메시지 형식 시험 `tests/test_omsjson.py` | 통과 | 서버 커밋 `4f77382`. [적합성 확인서](compliance.md) 2·3절 |

## 시험과 조사 경과

- 설계 문서에서 뺀 경과. 문서에는 현재 상태만 둠
- 확인 대상(`targets.names`) 결과가 아니므로 위 표에 넣지 않음

### 2026-11-08 EXI 코덱 도입
- Java(EXIficient)와 C(exip) 비교 후 exip 0.5.4 선택(Java 미사용 방침). 2014년 이후 유지보수 없음을 알고 선택
- 깨진 데이터 시험(`tests/test_dms_exi.py`의 `test_corrupted_streams_do_not_break_the_codec`) 작성
- 발견: 스트림의 테이블 번호를 범위 검사 없이 사용, 문자열 테이블 miss 처리 중 힙 손상
  - 드러난 방식: 퍼징 중 프로세스 충돌. 깨진 데이터 하나로 프로그램 전체 종료
  - 조치: 패치. 이후 약 1만 5천 건에서 충돌 없음

### 2026-12-07 exip 길이 할당 누수
- 드러난 방식: 문서 점검(`/doc-sync`) 중 전체 자동 시험이 4번 중 1번 `71 passed, 50 errors`. EXI 시험만 따로 돌리면 통과
- 원인 조사: 퍼징 3천 건 뒤 프로세스 커밋 메모리 0.23 GiB → 77.97 GiB
- 원인: 문자열·바이너리 길이를 검사 없이 할당, 실패 시 미해제
- 영향
  - 시험: 같은 프로세스에서 다음에 만든 `ExiCodec`(`tests/test_dms_gateway.py`)이 `exip error 6` → 시험 50개 오류. 남은 메모리에 따라 간헐적
  - PC 전체: 시스템 커밋 한도 소진, PC 느려짐. 다른 프로그램 비정상 종료(스레드 스택 오버플로, `MemoryError` 2회)
  - 범위: 시험 프로세스 종료 시 회수. 시연·운용은 우리 인코더의 정상 데이터만 오가 누수 없음
  - 막은 위험: 무선 구간에 깨진 데이터가 계속 들어왔다면 게이트웨이 프로세스가 메모리 누적으로 멈췄을 것
- 놓친 이유: 11월 시험은 충돌 여부만 확인, 메모리 증가는 안 봄
- 조치: 길이 상한 패치, `exip error 6`이면 시험 실패, 디코더 수정 시 메모리 확인, 무선 수신 디코딩을 메모리 상한 있는 별도 프로세스로 분리

### 2026-12-07 다른 EXI 구현과 상호운용 (필수 필드 860종)
- EXIficient 1.0.7과 첫 시험: C→Java, Java→C 모두 0/860
  - 원인: exip 0.5.4 제한 문자 집합 미구현. A-GRA `xs:pattern` 173곳에 모든 메시지 헤더의 `SchemaVersion` 포함
- 제한 문자 집합 구현 후 860/860. 바이트 비교에서 81종이 끝 1바이트만 다름
  - 원인: 바이트 경계에서 끝나는 스트림에도 이전 버퍼 1바이트를 더 씀 → 수정 후 860종 바이트 일치
- rexi 0.3.1(Rust) 추가 → 세 구현 9방향 통과, 인코더 출력 바이트 일치

### 2026-12-07 선택 필드 포함 대조 (`--corpus rich`, 2,580건)
- exip 결함 3종 발견·패치: 음수 `xs:byte`, 비ASCII 문자열, Strict `xsi:type` 뒤 이벤트 코드 1비트 초과
- EXIficient 1.0.7 `maxOccurs` 문법 결함으로 119건 불일치(미수정, 기준 구현 쪽 결함)
- 시험 문서 생성기의 `collapse` 값 연속 공백 수정

### 2026-12-08 W3C EXI 시험 스위트 대조
- 우리 설정 스트림 550건 중 양방향 일치 244건
- exip 결함 발견·패치: 단순 타입 전역 요소만 있는 스키마에서 두 번째 스트림 힙 손상 종료(`ownSchema`)
- 사용자 결정: A-GRA에 없는 XSD 기능의 불일치는 범위 밖, 조치 안 함

### 2026-12-08 exip 업스트림 PR
- 포크 [ekrich/exip](https://github.com/ekrich/exip)에 같은 결함의 수정 PR 8건 제출(사용자). 2026-12-08 기준 모두 미병합

| PR | 내용 |
|---|---|
| #104 | 스트림 종료 시 끝 1바이트 추가 기록 |
| #105 | Strict `xsi:type` 뒤 2단계 코드 |
| #106 | 소수점 아래 초의 0 |
| #107 | 열거형 번호가 다른 제약에서도 증가(힙 넘침) |
| #108 | 단순 타입만 있는 사용자 스키마 해제(`ownSchema`) |
| #109 | 열거 값 인덱스 범위 검사 |
| #110 | 문자열·바이너리 길이 상한 |
| #111 | 오류 시 디코딩한 값 해제 |

- 값 테이블 인덱스 범위 검사는 다른 기여자의 #103이 포함 → 중복 PR 안 보냄
- 업스트림 PR은 업스트림 코드에 맞춰 다시 만든 것. 이 저장소 빌드(`PATCHES`)와 세부 구현이 다를 수 있음(예: 길이 상한 기준)

## 이력

- 2026-12-07: 처음 만듦(doc-sync init). 적합성 확인서(`cb27e18`)의 공식 시험·자체 시험 근거를 옮김
- 2026-12-08: "시험과 조사 경과" 절 추가. `dms_gateway.md`, `exi_survey.md`의 경과 서술을 옮김
