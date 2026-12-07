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

## 이력

- 2026-12-07: 처음 만듦(doc-sync init). 적합성 확인서(`cb27e18`)의 공식 시험·자체 시험 근거를 옮김
