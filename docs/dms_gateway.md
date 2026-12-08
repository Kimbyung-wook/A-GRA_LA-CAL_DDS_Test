# DMS 무선 구간: 게이트웨이, IDL, EXI (시험 단계)

> English: [dms_gateway_en.md](dms_gateway_en.md) · [README](../README.md)

* 근거: ICD §8.2.5(DMS ⇄ DMS)
* 실행: `nodes/node_b.py`(모의 DMS) 대신 `nodes/node_dms.py`를 실행하면 MA의 명령이 실제 DDS 구간으로 나갑니다.
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <주소>]... [--transport udp|tcp]
```
* 무선으로 받은 EXI는 별도 디코딩 프로세스에서 풉니다(아래 "수신 디코딩 분리"). 메모리 상한은 `--decoder-memory-mib`(기본 1024), 같은 프로세스에서 풀려면 `--in-process-decode`.

![DMS 무선 구간 구조](images/dms_over_the_air.svg)

*시스템 A의 MA가 보낸 명령이 무선 구간을 거쳐 시스템 B의 MA에 도착하는 길. 무선으로 받은 EXI는 메모리 상한이 있는 별도 작업 프로세스에서 풉니다.*

## 게이트웨이 (`dms/gateway.py`)
* CAL 쪽에서 `MA_TxDataPayloadCommand`, `MA_MessagingSubscriptionSettingCommand`를 처리하고 `MA_RxDataPayload`, 명령 상태, 1 Hz `MA_MessagingSubscriptionStatus`를 발행합니다.
* 무선 쪽은 메시지 이름 토픽과 `id_<SystemID>` 토픽(RELIABLE)에 `MA_DataPayloadWrapper`(CDR, EXI 페이로드)를 쓰고, Participant·Writer·Reader의 UserData에 SystemID를 넣습니다.
* 수신 시 토픽 경로와 SpecificDestination 경로의 중복을 제거하고, 만료·이름 불일치·XSD 위반 메시지는 버립니다.
* 제약: DDS-Security(mTLS)는 사용 중인 cyclonedds 패키지에 보안 플러그인이 없어 미적용입니다. 구독 필터(UCI Query), `CommandState` UPDATE/CANCEL, `MA_DataDisseminationPlanMT`는 미구현이며 요청하면 REJECTED로 응답합니다. 메시지 이름 토픽 전송은 DDS 재전송까지만 확인하므로 `SUCCESS_NO_EXPECTED_ACK`로 보고합니다.

## 수신 디코딩 분리 (`dms/exi_worker.py`)
* exip는 입력을 믿는 구조라, 무선으로 받은 신뢰할 수 없는 데이터는 게이트웨이 프로세스가 아니라 별도 작업 프로세스(`IsolatedExiDecoder`)에서 디코딩합니다. 인코딩은 이미 XSD 검증을 거친 우리 쪽 메시지만 다루므로 같은 프로세스에서 합니다.
* **충돌·멈춤:** 작업 프로세스가 죽거나 응답이 없으면(기본 5초) 그 메시지만 `ExiError`로 버리고, 다음 호출에서 새 작업 프로세스를 띄웁니다. 게이트웨이는 계속 동작합니다.
* **메모리 상한:** 작업 프로세스의 메모리를 Windows Job Object(리눅스는 `RLIMIT_AS`)로 기본 1 GiB로 제한합니다. 지나친 할당은 작업 프로세스 안에서만 실패하고 PC 전체로 번지지 않습니다.
* **주기적 교체:** 1만 건마다 작업 프로세스를 새로 띄워 느린 누수도 쌓이지 않게 합니다.
* 상태는 `IsolatedExiDecoder.stats`(decoded, rejected, crashes, timeouts, restarts, recycled)로 봅니다. 작업 프로세스는 시작할 때 문법을 만드느라 약 2초가 걸립니다.
* 시험: `tests/test_dms_exi_worker.py`(충돌, 멈춤, 메모리 상한, 교체, 결과 일치, 깨진 입력), 게이트웨이 시험도 이 경로를 씁니다.

## IDL (`idl/MA_DataPayloadWrapper.idl`)
* OMG IDL 4.2 + XTypes 주석. ICD에는 이름과 `EncodedPayload`만 나오므로 나머지 필드는 XSD의 `MA_TxDataPayloadCommandMT` → `MA_RxDataPayloadMT` 대응에서 정했습니다(파일 머리말 표).
* Python 바인딩 재생성: `uv run python tools/gen_idl.py` → `dms/generated/`

## EXI 코덱 (`dms/exi.py`, `native/exi/agra_exi.c`)
* [exip](https://sourceforge.net/projects/exip/) 0.5.4(C) 기반 Schema-informed EXI 코덱입니다(64비트 DLL을 ctypes로 호출).
* ICD 표 8-31 설정 중 Schema-informed, Strict, 압축 없음, Cookie 생략, Options 포함, UUID·ScaledDecimal·DateTimeTable DTR을 적용했습니다.
* 문법은 `ExiCodec` 생성 시 한 번만 만듭니다(약 2초). 이후 왕복은 1건당 약 0.6 ms입니다.
  ```
  uv run python tools/build_exi.py --fetch      # exip를 third_party/에 받고(최초 1회) 빌드 + 스키마 EXI 생성
  ```
* 컴파일러는 개발 의존성 `ziglang`의 `zig cc`를 씁니다(`--cc`로 변경 가능). `third_party/`, `native/exi/build/`는 git에 넣지 않습니다.
* exip 0.5.4의 버그 수정과 입력 범위 검사는 `tools/build_exi.py`의 `PATCHES`로 빌드 때 적용합니다.
  * 스트림에서 읽은 문자열·바이너리 길이가 남은 입력 크기보다 크면 할당 전에 거부합니다. 예전에는 깨진 입력이 수십 GB 할당을 일으키고 해제되지 않아, 같은 프로세스에서 다음 `ExiCodec` 생성이 `exip error 6`(메모리 할당 실패)로 간헐적으로 실패했습니다(2026-12-07 수정).
* DTR은 ICD에 세부 정의가 없어 해석해 구현했습니다. UUID는 EXI String, ScaledDecimal은 지정 자릿수로 절삭한 EXI Float입니다.
  절삭은 값을 바꿉니다(XSD 860종 왕복 중 26종에서 위도·경도·방위각만 차이). `ExiCodec(dtr=False)`로 끌 수 있지만 표 8-31과 달라집니다.
* 헤더에 datatypeRepresentationMap을 넣지 않으므로 양단이 같은 설정을 쓴다고 전제합니다. Dictionary pre-population은 ICD에 형식이 없어 미구현입니다.

## exip의 특성과 한계 (문제가 생기면 먼저 볼 곳)

### 출처
* **EXIP**(Embeddable EXI Processor in C): 스웨덴 룰레오 공과대학교(Luleå University of Technology) EISLAB의 Rumen Kyusakov가 2010~2014년에 만든 공개 C 라이브러리입니다. [SourceForge](https://sourceforge.net/projects/exip/)에서 배포되며 라이선스는 BSD 3-Clause입니다.
* 우리가 쓰는 0.5.4가 마지막 버전이고, **2014년 이후 유지보수가 없습니다.** 결함은 우리가 `tools/build_exi.py`의 `PATCHES`로 직접 고쳐 씁니다.
* 2026-11-08 EXI 구현 후보로 Java(EXIficient)와 C(exip)를 비교했고, Java를 잘 쓰지 않는다는 이유로 exip를 골랐습니다. 유지보수가 없다는 위험은 그때 알고 고른 것입니다.

### 특성
* **XML 파서가 없습니다.** `dms/exi.py`가 XML을 줄 단위 이벤트로 바꿔 `native/exi/agra_exi.c`에 넘기고, 디코딩 결과도 이벤트 줄로 받아 XML로 되돌립니다.
* **Python 프로세스 안에서 DLL로 돕니다**(ctypes). exip의 메모리 오류나 충돌은 게이트웨이와 시험 프로세스 전체에 그대로 영향을 줍니다.
* **입력을 믿도록 만들어졌습니다.** 스트림에 적힌 테이블 번호와 길이를 검사하지 않고 씁니다. 지금까지 찾은 곳은 패치로 막았지만, 검사하지 않은 경로가 더 남아 있을 수 있습니다.
* **한 핸들에서 호출이 겹치면 안 됩니다.** 스트림을 처리하는 동안 공유 스키마 테이블을 고치기 때문입니다. `ExiCodec`이 lock으로 호출을 차례로 처리합니다.
* **디버그 모드는 쓰지 않습니다.** exip의 디버그 모드는 오류를 출력하고 `assert()`로 프로세스를 끝내므로, 빌드 때 `EXIP_DEBUG`를 끕니다.
* **제한 문자 집합(Restricted Character Set)을 원래 구현하지 않았습니다.** 2026-12-07 패치로 구현했습니다("다른 EXI 구현과의 상호운용 시험").
* **문자열을 한 글자 1바이트로 저장합니다.** 그대로는 ASCII가 아닌 문자를 표준대로 쓰지 못해, 값은 UTF-8로 보관하고 스트림에는 코드 포인트로 쓰도록 패치했습니다(2026-12-07). 이름·URI 같은 QName 부분은 ASCII만 다룹니다(A-GRA는 모두 ASCII).
* **헤더에 datatypeRepresentationMap을 쓰지 못합니다.** 그래서 DTR 설정은 양단이 따로 맞춰야 합니다.

### 알려진 결함과 적용한 패치 (`tools/build_exi.py`의 `PATCHES`)
| 결함 | 증상 | 조치 |
|---|---|---|
| 소수점 아래 초의 0 처리 | 디코딩하면 `.102`가 `.012`로 바뀜 | 수정 |
| `xs:whiteSpace` 제약(A-GRA 6.0a에 29곳) | 문법 생성 실패 | 무시하도록 수정(EXI 문법과 무관) |
| 열거형 번호가 모든 제약에서 증가 | 힙 메모리 넘침 | 열거형에서만 증가하도록 수정 |
| 스트림의 테이블 번호 범위 검사 없음 | 범위 밖 메모리 읽기 | 오류로 거부 |
| 문자열·바이너리 길이 검사 없이 할당, 실패 시 해제 안 함 | 깨진 입력에서 수십 GB 할당과 누수, 이어서 `exip error 6`(메모리 할당 실패). 시험 중 PC가 느려지고 다른 프로그램이 비정상 종료 | 남은 입력보다 긴 길이는 할당 전에 거부, 실패 시 해제(2026-12-07) |
| 제한 문자 집합 미구현(`TODO`) | 다른 EXI 구현과 860종 모두 비호환(2026-12-07 EXIficient로 확인) | 구현(`dms/exi_rcs.py`, `agra_rcs_*`), 860종 네 방향 통과 |
| 스트림을 닫을 때 항상 1바이트를 더 씀 | 바이트 경계에서 끝나는 스트림에 이전 버퍼 내용 1바이트가 붙어 무선으로 나감(860종 중 81종) | 남은 비트가 있을 때만 마지막 바이트를 씀 |
| 문자열 테이블 miss 때 공유 테이블에 추가하고 복원이 불안정 | 깨진 데이터 시험에서 힙 손상 | Strict 스키마 스트림의 miss는 잘못된 입력으로 거부 |
| 음수 하한 정수를 부호 없이 더함 | `xs:byte` -128이 4294967168로 디코딩 | 부호 있는 합으로 수정(2026-12-07) |
| 문자열을 1바이트 단위로 읽고 씀 | ASCII가 아닌 문자가 든 값을 다른 구현과 주고받지 못함 | 값은 UTF-8로 보관, 스트림에는 코드 포인트와 코드 포인트 수(2026-12-07) |
| Strict에서 `xsi:type` 뒤 타입 문법에도 2단계 코드(`xsi:type`)를 둠 | 하위 타입이 있는 타입으로 바꾼 요소의 첫 이벤트 코드가 1비트 김 | `xsi:type` 직후 첫 이벤트는 2단계 없이 계산(EXI 1.0 8.5.4.4.2, 2026-12-07) |
| 스키마에 기본 단순 타입 외 문법이 없으면 스트림을 닫을 때 사용자 스키마를 자체 스키마로 보고 해제 | 단순 타입 전역 요소만 있는 스키마에서 두 번째 스트림이 힙 손상으로 종료(W3C 시험 스위트) | 스트림이 직접 만든 스키마만 해제(`ownSchema`, 2026-12-08) |

DateTimeTable DTR 연결부도 같은 `PATCHES`로 넣지만, 이것은 결함 수정이 아니라 기능 추가입니다.

### 깨진 데이터 시험과 결함 발견 경위
**시험의 목적**
* 게이트웨이는 기체 사이 무선 구간으로 받은 EXI 데이터를 같은 Python 프로세스에서 디코딩합니다.
* 무선 구간에서는 전송 중 비트 오류, 잘린 패킷, 상대 구현의 결함이나 설정 차이, 일부러 조작한 데이터가 들어올 수 있습니다.
* EXI에는 무결성 검사가 없어 깨진 데이터를 걸러 내는 책임이 디코더에 있습니다. 반면 exip는 올바른 인코더가 만든 정상 데이터만 들어온다고 가정합니다.

**시험 방법**
* `tests/test_dms_exi.py`의 `test_corrupted_streams_do_not_break_the_codec`이 깨진 입력을 일부러 만듭니다(퍼징). 2026-11-08 EXI 코덱을 만들 때 함께 작성했습니다.
* 정상 메시지 2종을 EXI로 인코딩한 뒤, 고정 시드로 3천 건을 망가뜨려 디코더에 넣습니다. 방식은 세 가지입니다.
  * 중간에서 잘라 내기
  * 비트 1~4개 뒤집기
  * 앞 2바이트 뒤를 무작위 바이트로 바꾸기
* 깨진 입력은 오류로 끝나야 하고, 그 뒤에도 정상 메시지는 그대로 디코딩돼야 합니다.

**발견한 결함**
| 발견일 | 결함 | 어떻게 드러났나 | 영향 |
|---|---|---|---|
| 2026-11-08 | 스트림의 테이블 번호를 범위 검사 없이 사용, 문자열 테이블 miss 처리 중 힙 손상 | 퍼징 중 프로세스가 충돌함 | 깨진 데이터 하나로 프로그램 전체가 죽음. 패치 후 약 1만 5천 건에서 충돌 없음 |
| 2026-12-07 | 문자열·바이너리 길이를 검사 없이 할당하고 실패 시 해제하지 않음 | 문서 점검(`/doc-sync`) 중 전체 자동 시험이 4번 중 1번 `71 passed, 50 errors`로 실패. EXI 시험만 따로 돌리면 통과해 원인 조사 세션을 열었고, 퍼징 3천 건 뒤 프로세스 커밋 메모리가 0.23 GiB에서 77.97 GiB로 늘어난 것을 측정 | 아래 참조 |

**2026-12-07 누수의 영향**
* **시험 실패:** 같은 프로세스에서 다음에 만드는 `ExiCodec`(`tests/test_dms_gateway.py`)이 메모리 부족으로 `exip error 6`을 냈고, 이 코덱을 쓰는 시험 50개가 오류로 끝났습니다. PC의 남은 메모리에 따라 실패 여부가 달라져 간헐적으로 보였습니다.
* **PC 전체:** 시험이 도는 동안 시스템 커밋 한도가 바닥나 PC가 느려졌습니다. 같은 PC의 다른 프로그램이 비정상 종료한 일도 있었습니다(스레드 스택 오버플로, `MemoryError` 2회 관찰).
* **범위:** 시험 프로세스가 끝나면 메모리는 회수됐습니다. 시연과 운용에서는 우리 인코더가 만든 정상 데이터만 오가므로 누수가 일어나지 않았습니다.
* **막은 위험:** 실제 무선 구간에서 깨진 데이터가 계속 들어왔다면 게이트웨이 프로세스의 메모리가 쌓여 멈췄을 것입니다.
* **놓친 이유:** 11월 시험은 프로그램이 죽지 않는지만 확인했고 메모리 증가는 보지 않았습니다. 그래서 지금은 `exip error 6`이 나오면 실패하도록 조건을 더했고, 디코더를 고칠 때 메모리 사용량도 함께 봅니다.

### 증상별 점검
| 증상 | 먼저 볼 것 |
|---|---|
| `exip error 6`, 시험 중 메모리 급증, PC가 버벅임 | 길이 상한 패치가 들어간 DLL인지 확인(`uv run python tools/build_exi.py`로 재빌드). 깨진 입력이 들어오는지 확인 |
| `grammar generation failed` | 스키마 EXI 파일 재생성(`tools/build_exi.py`). 스키마가 바뀌었다면 exip가 처리하지 못하는 새 제약이 있는지 확인 |
| 로그에 `EXI decoder process ended while decoding` 또는 `timed out`, `IsolatedExiDecoder.stats`의 crashes·timeouts 증가 | 작업 프로세스 안에서 exip가 죽거나 멈춘 것. 해당 메시지는 버려지고 작업 프로세스는 다시 뜸. 받은 데이터를 저장해 재현 |
| 게이트웨이나 시험 프로세스가 메시지 없이 갑자기 종료 | DLL 안의 범위 밖 접근 가능성. 받은 데이터를 저장해 재현하고, 깨진 데이터 시험을 여러 시드로 다시 실행 |
| 다른 구현과 디코딩이 안 되거나 결과가 다름 | 먼저 `uv run python tools/exi_interop.py`로 EXIficient와 대조. 그다음 DTR 설정(양단 합의 필요), 상대가 예전 exip 방식(`rcs=False`)인지, EXIficient 1.0.7만 실패하면 그 문법 결함인지([exi_survey.md](exi_survey.md#선택-필드-포함-대조---corpus-rich)) |
| 여러 스레드에서 쓸 때 결과가 이상함 | 같은 `ExiCodec`을 거치는지(lock), 핸들을 따로 만들지 않았는지 |
| 고친 결함이 다른 PC에서 다시 나타남 | `native/exi/build/`는 git에 없으므로 그 PC에서 다시 빌드했는지 확인 |

### 남은 위험과 운영 규칙
* 업스트림 수정은 기대할 수 없습니다. exip를 바꿀 일이 생기면 `PATCHES`에 이유를 주석으로 남기고 추가합니다.
* 디코더를 고치면 깨진 데이터 시험(`tests/test_dms_exi.py`의 `test_corrupted_streams_do_not_break_the_codec`, 고정 시드 3천 건)을 돌리고, 시드를 바꿔 더 많이 돌리면서 메모리 사용량도 함께 봅니다. 고정 시드 시험은 일부 입력만 확인합니다.
* 무선 구간에서 받은 데이터는 2026-12-07부터 메모리 상한이 있는 별도 프로세스에서 디코딩합니다("수신 디코딩 분리"). `--in-process-decode`로 끄면 이 보호가 없어집니다.

## 다른 EXI 구현과의 상호운용 시험 (`tools/exi_interop.py`)
* **현재 결과: exip(C), EXIficient(Java), rexi(Rust)가 A-GRA 메시지 860종을 서로 9방향 모두 주고받고, 세 인코더의 출력이 860종 모두 바이트까지 같음**(2026-12-07, `DTR` 끔). 구현 조사와 선정 사유는 [EXI 구현 조사와 선정](exi_survey.md).
* **경과:**
  * 처음 시험(2026-12-07)에서는 C→Java, Java→C 모두 0/860이었습니다.
  * 원인은 exip 0.5.4가 EXI 표준의 제한 문자 집합(Restricted Character Set)을 구현하지 않은 것입니다(`streamEncode.c`, `streamDecode.c`의 `TODO`). 표준은 `xs:pattern`으로 허용 문자가 정해진 문자열을 그 문자 집합 안의 번호로 인코딩하라고 정하지만, exip는 일반 문자열로 인코딩했습니다. A-GRA 스키마에는 `xs:pattern`이 173곳(서로 다른 패턴 156개) 있고, 모든 메시지 헤더의 `SchemaVersion`이 여기에 해당해 모든 메시지가 영향을 받았습니다.
  * 제한 문자 집합을 구현한 뒤 860/860이 됐고, 바이트 비교에서 81종이 끝 1바이트만 다른 것을 추가로 찾았습니다. exip가 바이트 경계에서 끝나는 스트림에도 이전 버퍼 내용이 남은 바이트를 하나 더 쓰고 있었습니다. 이를 고쳐 860종 모두 바이트까지 같아졌습니다.
* **제한 문자 집합 구현:**
  * `dms/exi_rcs.py`가 스키마의 패턴마다 문자 집합을 계산합니다. 규칙은 EXIficient와 같습니다. 패턴이 만들 수 있는 문자를 모으고, `.`, 부정 클래스, `\d`, `\w`, `\p{..}`처럼 끝이 열린 표현이 있거나 255자를 넘거나 비어 있으면 집합 없음으로 봅니다. 코드 포인트 순으로 정렬합니다.
  * 156개 패턴 모두 EXIficient의 `EXIRegularExpression` 결과와 같은지 `tests/test_exi_rcs.py`가 대조합니다(`tools/exificient/RcsDump.java`).
  * C 쪽은 `native/exi/agra_exi.c`의 `agra_rcs_*`가 맡고, `tools/build_exi.py`의 `PATCHES`가 exip에 연결 호출을 넣습니다. 제한 타입은 기반 타입의 집합을 물려받고, 자기 패턴이 있으면 그것을 쓰며, 패턴이 여러 개면 집합을 합칩니다(A-GRA에 3곳).
  * `ExiCodec(rcs=False)`는 예전 exip 방식(표준과 다름)을 재현합니다. 표준 방식으로 바뀌었으므로 이전 방식으로 만든 EXI 데이터와는 통하지 않습니다.
* **자동 시험:**
  * `tests/test_exi_interop.py`: 준비된 기준 구현(EXIficient, rexi)으로 860종 모든 방향과 바이트 일치를 확인하고, 둘 다 없으면 건너뜁니다.
  * `tests/test_exi_rcs.py`: Java 없이도 EXIficient가 만든 기준 파일(`tests/fixtures/exificient/`, 5종)과 바이트·내용이 같은지 확인합니다.
* **다시 돌리기:** `uv run python tools/exi_interop.py [--impls cjr]`. JDK, EXIficient, Rust, rexi 준비 방법은 [EXI 구현 조사와 선정 6장](exi_survey.md#6-다시-돌리기).
  * 브리지: `tools/exificient/ExiBridge.java`(Java), `tools/rexi_bridge/`(Rust). 같은 문법용 XSD(`grammar_xsd`)와 같은 설정(Strict, 비트 단위, 헤더에 옵션, 쿠키 없음)으로 폴더 단위 처리
* **원본 IDL:** A-GRA ICD에는 `MA_DataPayloadWrapper`라는 이름과 `EncodedPayload` 필드만 있고, IDL 파일은 Open Arsenal 저장소 25곳 어디에도 없습니다(2026-12-07 파일 이름 검색). 대조할 상대가 없어 여전히 확인할 수 없습니다.

## 제약
* 다른 EXI 구현과의 호환은 EXIficient, rexi와 `DTR`을 끈 상태로만 확인했습니다. DateTimeTable DTR은 ICD 고유 방식이라 두 구현에 없습니다. 원본 IDL과의 상호운용은 대조할 원본이 없어 확인하지 못했습니다.
* 선택 필드까지 채운 2,580건은 rexi와 바이트까지 같습니다. EXIficient 1.0.7과는 119건이 어긋나는데, EXIficient의 문법 결함 때문입니다([exi_survey.md](exi_survey.md#선택-필드-포함-대조---corpus-rich)).
* EXI에는 무결성 검사가 없어 손상된 스트림도 복호될 수 있으므로 복호 결과는 XSD로 검증해야 합니다. Strict가 아닌 스트림과 스키마에 없는 QName은 거부합니다.
