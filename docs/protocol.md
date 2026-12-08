# 규격과 전송 형태

> English: [protocol_en.md](protocol_en.md) · [README](../README.md)

## LA-CAL을 선택한 이유
* A-GRA(ICD §3.3, §11): 온보드 구간(MS, VI, MA L2)에 OMS CAL/ASB 요구
  * CAL 구현, 직렬화 방식, ASB는 미지정
* OMS(OMSC-STD-001 §6.5.2): CAL을 두 계열로 정의
  * Language-Agnostic CAL = Python 같은 언어를 쓰는 공식 경로
  * 플랫폼 필수 요소 아님, C++/Java CAL 대체 아님
* 버전: A-GRA ICD는 OMS v2.3 참조, 사용한 LA-CAL 규격은 OMS v2.5 문서
* 구현 기준: OMSC-SPC-013 RevB, OWP 1.0, A-GRA 6.0a 메시지 세트(`A-GRA_MessageDefinitions_v6_0_a.xsd`, 스키마 버전 `006.0.ASK`)

## 구간별 전송 형태
| 구간 | 형식 |
|---|---|
| 클라이언트 ⇄ CAL Server | WebSocket 텍스트 프레임. OWP 명령 `INIT/PUB/SUB/UNSUB`, `INFO/MSG/+OK/-ERR`. 메시지는 **OMS JSON**(규격 §6.1) |
| 서버 내부 | OMS JSON → XML 변환(content model 순서 정렬, `$type`→`xsi:type`, UUID→hexBinary) → **XSD 검증**(lxml). 무효 시 `-ERR Invalid-Message` |
| CAL Server ⇄ CAL Server | DDS/RTPS 위 **CDR 바이너리** 구조체 `lacal::CalEnvelope {message_name, cal_topic, src_system, src_service, server_id, encoding, sequence<octet> payload}`. payload는 정규화된 OMS JSON(encoding 1). DDS 토픽 `cal/r/<topic>`(RELIABLE)·`cal/b/<topic>`(BEST_EFFORT), MS L1 Volume §1.2.5.5에 따라 UCI primitive로 선택. UserData QoS에 SystemID UUID |
| `MA_TxDataPayloadCommand`/`MA_RxDataPayload`의 `EncodedPayload` | 내부 UCI 메시지의 UTF-8 XML을 hexBinary로 표현(MS L1 Volume, L1 경계 규정) |

메시지별 IDL 대신 범용 봉투(Envelope) 하나를 쓴 이유:
- CAL 규격이 ASB 내부 포맷을 자유롭게 둠
- 메시지 추가·확장 시 코드 재생성 불필요(MA-L2-002)
- A-GRA L1의 `MA_DataPayloadWrapper`와 같은 구조

## 서버 설정 (Network Configuration)
* 파일: `config/*.yaml`
* 항목: 서비스(UUID), 허용 토픽(`allowed_topics`), 토픽별 메시지(`topic_messages`), 백엔드
* 사용법: [길잡이 5장](guide.md#5-자주-하는-작업)

## 규격 해석과 알려진 제약
| 항목 | 해석·제약 |
|---|---|
| **필드 분리** | OWP는 공백·탭으로 필드 분리, JSON 안에도 공백 가능 → `INIT`, `PUB`, `MSG`의 마지막 필드는 "프레임의 나머지 전체"로 읽음 |
| **INIT 실패** | `-ERR` 전송 후 종료 코드 1008로 연결 닫음("fail the connection") |
| **토픽별 메시지** | `topic_messages`에 묶인 토픽: 목록에 없는 메시지의 PUB/SUB를 `-ERR Illegal-State`로 거부(Network Configuration이 유효한 CAL Topic을 정함, LACAL-000008/009). 묶이지 않은 토픽(`test.*` 등): 스키마의 모든 메시지 허용 |
| **XML에 쓸 수 없는 문자** | 제어 문자·NUL이 든 값은 `-ERR Invalid-Message`로 거부(LACAL-000006) |
| **Subscription Group** | 서버 단위 분배. 멤버가 여러 서버에 흩어지면 서버마다 한 번씩 전달(서버 간 조정은 향후 과제) |
| **payload 인코딩** | 서버 간 `CalEnvelope`는 OMS JSON만 사용(`encoding` 3 미구현). EXI는 DMS 게이트웨이 무선 구간에서만 사용. DDS-Security(mTLS) 미구현 |
| **Decimal** | `xs:decimal` 값은 Python float로 변환. A-GRA 스키마는 실제로 `double`/`int` 계열만 사용 |
| **Windows** | 서버는 Selector 이벤트 루프 사용. 기본 Proactor 루프는 accept 한 번 중단(WinError 64)에도 수신 대기 중단 |
| **DDS 스레딩** | DDS reader는 listener 대신 WaitSet 스레드로 처리. Python listener는 GIL·Cyclone 내부 락 때문에 `DataWriter.write()`와 교착 |
