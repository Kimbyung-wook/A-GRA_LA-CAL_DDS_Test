# 변경 기록

### 양식 규칙 (검사 도구가 읽음)

- 맨 위 `## 미출시` 절 하나, 그 아래 `## <버전> (<YYYY-MM-DD>)`
- `## 미출시` 항목 한 줄 형식: `- [영역] 변경 한 줄 — 문서 영향: 경로#앵커, 경로 — 반영: ☐`
  - `[영역]`: 프로젝트 영역 이름, 그리고 `확인`(실기 확인 결과·사용자 결정. 코드 변경 아님)
  - `문서 영향:` 고쳐야 할 문서. 없으면 `없음`
  - `반영:` `☐` 아직, `☑` 문서까지 고침. 출시 전 모두 `☑`
- `[확인]` 줄은 사용자가 결과·결정을 말한 그 자리에서 PM이 씀
  - 예: `- [확인] 2026-12-04 TARGET_A 로그인 통과(사용자) — 문서 영향: docs/VERIFY_LOG.md#기록 — 반영: ☐`

## 미출시

- [기능] 2026-12-09 `client/`를 서버 코드와 분리(`client/owp.py` 서버 프레임 해석, `client/messages.py` 메시지 공통 머리, `server/owp_codec.py`의 클라이언트용 해석 제거, `nodes/common.py`는 `client.messages` 사용). `examples/hello_node.py` 추가. 시험 4개 추가(예제 실행, 설명서 코드와 예제 파일 일치, `client/` 단독 동작, 서버 형식과 클라이언트 해석 일치), 전체 155개 — 문서 영향: docs/node_guide.md, README.md, docs/guide.md#저장소-구성, docs/setup.md, CLAUDE.md — 반영: ☑
- [문서] 2026-12-08 노드 만들기 설명서 추가(서버만 가져다 내 서비스를 붙이는 절차, Python·WebSocket 예제, 오류별 대처. 예제는 로컬 서버에서 실행 확인)(사용자 요청) — 문서 영향: docs/node_guide.md, README.md#어디서부터-읽을까, docs/guide.md#새-노드서비스-추가 — 반영: ☑
- [확인] 2026-12-08 사용자 결정: W3C EXI 시험 스위트에서 A-GRA에 없는 XSD 기능의 불일치는 범위 밖, 조치 안 함 — 문서 영향: docs/exi_survey.md#w3c-exi-시험-스위트-대조-toolsexi_w3cpy-2026-12-08, docs/VERIFY_LOG.md#시험과-조사-경과 — 반영: ☑
- [확인] 2026-12-08 exip 업스트림(ekrich/exip)에 같은 결함의 수정 PR 8건 제출(#104~#111, 사용자, 미병합) — 문서 영향: docs/dms_gateway.md#알려진-결함과-적용한-패치-toolsbuild_exipy의-patches, docs/exi_survey.md, docs/VERIFY_LOG.md#시험과-조사-경과 — 반영: ☑
- [문서] 2026-12-08 README 후속 문서 9종 개조식 정리, 경과 서술은 확인 기록으로 이동(문서는 현재 상태만), README 읽기 표에 한 줄 답 추가(사용자 요청) — 문서 영향: README.md, docs/*.md, docs/VERIFY_LOG.md#시험과-조사-경과 — 반영: ☑
- [기능] 2026-12-08 W3C EXI 시험 스위트 대조(`tools/exi_w3c.py`, 우리 설정 스트림 550건: EfficientXML 5.0, Canon, canonical EXI): 양방향 일치 244건, 나머지는 exip 문법 생성 미지원 174, 반복 횟수 붙은 sequence·choice 34 등 A-GRA에 없는 기능이 대부분. exip 결함 수정: 단순 타입 전역 요소만 있는 스키마에서 두 번째 스트림 힙 손상 종료(`ownSchema`). `ExiCodec(sources=...)` 추가. 시험 2개 추가, 전체 151개 — 문서 영향: docs/exi_survey.md#w3c-exi-시험-스위트-대조-toolsexi_w3cpy-2026-12-08, docs/dms_gateway.md#알려진-결함과-적용한-패치-toolsbuild_exipy의-patches, README.md, docs/setup.md — 반영: ☑
- [기능] 2026-12-07 exip 결함 3종 수정(`tools/build_exi.py` PATCHES, `agra_rcs_*`): 음수 `xs:byte` 디코딩, 비ASCII 문자열(값은 UTF-8, 스트림은 코드 포인트), Strict `xsi:type` 뒤 이벤트 코드 1비트 초과(EXI 1.0 8.5.4.4.2). 시험 문서 생성기의 `collapse` 공백 수정. 2,580건 exip↔rexi 4방향·바이트 일치, EXIficient는 자체 문법 결함으로 119건 불일치. 깨진 데이터 5만 건 충돌·할당 오류 없음. 자동 시험에 2,580건 exip·rexi 대조 추가, 전체 시험 149개 통과 — 문서 영향: docs/exi_survey.md#선택-필드-포함-대조---corpus-rich, docs/dms_gateway.md#알려진-결함과-적용한-패치-toolsbuild_exipy의-patches, README.md, docs/setup.md — 반영: ☑
- [확인] 2026-12-07 선택 필드 포함 EXI 대조(`tools/exi_interop.py --corpus rich`, 2,580건, 제한 문자 집합 패턴 150/150): exip 음수 `xs:byte` 디코딩·비ASCII 문자열 결함, EXIficient↔rexi dateTime 불일치, 같은 구현 내 내용 차이 발견. 자동 시험은 필수 필드 문서로 유지 — 문서 영향: docs/exi_survey.md#선택-필드-포함-대조---corpus-rich, docs/dms_gateway.md#제약 — 반영: ☑
- [확인] 2026-12-07 LACAL-000006 수정: XML에 쓸 수 없는 문자(제어 문자, NUL)가 든 값을 `-ERR Invalid-Message`로 응답(서버 커밋 `4f77382`) — 문서 영향: docs/compliance.md#4-해석과-설정에-따른-동작 — 반영: ☑
- [확인] 2026-12-07 LACAL-000008/009 주제별 메시지 묶음(`topic_messages`): 묶인 주제는 목록에 없는 메시지의 PUB·SUB를 `-ERR Illegal-State`로 거부, 묶지 않은 주제는 모든 메시지 허용(서버 커밋 `4f77382`) — 문서 영향: docs/compliance.md#4-해석과-설정에-따른-동작 — 반영: ☑
- [확인] 2026-12-07 la-cal-harness(`c28a612`) `standard`·`exhaustive` 72/72 통과, CERT 14/14(서버 `4f77382`, 서버 1대·PC 1대), 적합성 확인서 작성(`cb27e18`) — 문서 영향: docs/compliance.md, docs/VERIFY_LOG.md#기록 — 반영: ☑
- [확인] 2026-11-08/09 사용자 결정: HLA 연동과 서버 간 연동 설계는 보류 — 문서 영향: docs/guide.md#7-남은-과제, README.md#지금-상태 — 반영: ☑
- [확인] 2026-11-09 사용자 확인: 다른 EXI 구현과 원본 IDL은 구하지 못해 DMS 게이트웨이 상호운용은 미확인 — 문서 영향: docs/guide.md#7-남은-과제, docs/dms_gateway.md#제약 — 반영: ☑
- [확인] 2026-12-07 EXI 구현 조사(13종)와 선정 사유 문서화. rexi 0.3.1(Rust)을 두 번째 기준 구현으로 추가(`tools/rexi_bridge/`): exip·EXIficient·rexi 860종 9방향 모두 통과, 세 인코더 출력 바이트 일치 — 문서 영향: docs/exi_survey.md, docs/dms_gateway.md#다른-exi-구현과의-상호운용-시험-toolsexi_interoppy, README.md#지금-상태 — 반영: ☑
- [문서] 2026-12-07 문서 작성 규칙 점검: 제목·머리말의 독자 안내 문구 제거, 줄글을 목록·표로 정리(README, guide, setup, running, protocol, dms_gateway, compliance, graph_api, trace_api; 국문·영문) — 문서 영향: README.md, docs/guide.md — 반영: ☑
- [문서] 2026-12-07 README에 CAL 설명(용어 표, 표준 문서 링크)과 그림 추가: OMS CAL 구조(OMSC-SPC-013 그림 4.0-1, 4.7-1을 다시 그림), 본 프로젝트 LA-CAL의 시험 구조, 개요 Mermaid. DMS 문서에 무선 구간 구조 그림. 그림은 archify로 작성(`docs/images/*.svg`) — 문서 영향: README.md#cal이란, docs/dms_gateway.md — 반영: ☑
- [기능] 2026-12-07 exip에 제한 문자 집합(Restricted Character Set) 구현(`dms/exi_rcs.py`, `agra_rcs_*`)과 스트림 끝 쓰레기 바이트 수정. EXIficient와 860종 C↔C·Java↔Java·C→Java·Java→C 모두 통과, 바이트 860/860 일치. 깨진 데이터 5만 건 오류 6 없음, 메모리 0.23 GiB 유지. 전체 시험 148개 3회 연속 통과 — 문서 영향: docs/dms_gateway.md#다른-exi-구현과의-상호운용-시험-toolsexi_interoppy, README.md#지금-상태, docs/guide.md#7-남은-과제 — 반영: ☑
- [확인] 2026-12-07 EXI 상호운용 시험(`tools/exi_interop.py`, EXIficient 1.0.7, Temurin JDK 25.0.5.1): 860종 C→Java·Java→C 모두 0/860. 원인은 exip의 제한 문자 집합(Restricted Character Set) 미구현 — 문서 영향: docs/dms_gateway.md#다른-exi-구현과의-상호운용-시험-toolsexi_interoppy, README.md#지금-상태, docs/guide.md#7-남은-과제 — 반영: ☑
- [기능] 2026-12-07 무선 수신 EXI 디코딩을 메모리 상한(기본 1 GiB)이 있는 별도 프로세스로 분리(`dms/exi_worker.py`), 충돌·멈춤 시 메시지만 버리고 작업 프로세스 재시작, 1만 건마다 교체. 전체 시험 128개 3회 연속 통과 — 문서 영향: docs/dms_gateway.md#수신-디코딩-분리-dmsexi_workerpy — 반영: ☑
- [문서] 2026-12-07 exip 깨진 데이터 시험의 목적·방법, 결함 발견 경위와 영향 추가(사용자 요청) — 문서 영향: docs/dms_gateway.md#깨진-데이터-시험, docs/VERIFY_LOG.md#시험과-조사-경과 — 반영: ☑
- [문서] 2026-12-07 exip 출처·특성·알려진 결함과 패치·증상별 점검·남은 위험 정리(사용자 요청) — 문서 영향: docs/dms_gateway.md#exip의-특성과-한계-문제가-생기면-먼저-볼-곳, docs/guide.md#6-겪었던-문제와-교훈 — 반영: ☑
- [확인] 2026-12-07 EXI 간헐 실패 수정: 깨진 스트림의 거대 길이 할당이 누수돼 다음 `ExiCodec` 생성이 `exip error 6`으로 실패. 스트림 길이를 남은 입력 크기로 제한(`tools/build_exi.py` PATCHES), 퍼징 5만 건 오류 0, 전체 시험 13회 연속 121 통과 — 문서 영향: docs/dms_gateway.md#exi-코덱-dmsexipy-nativeexiagra_exic — 반영: ☑
