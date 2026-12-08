# DMS 무선 구간: 게이트웨이, IDL, EXI (시험 단계)

> English: [dms_gateway_en.md](dms_gateway_en.md) · [README](../README.md)

* 근거: ICD §8.2.5(DMS ⇄ DMS)
* 실행: `nodes/node_b.py`(모의 DMS) 대신 `nodes/node_dms.py` 실행 → MA 명령이 실제 DDS 구간으로 나감
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <주소>]... [--transport udp|tcp]
```
* 수신 EXI 디코딩: 별도 프로세스("수신 디코딩 분리")
  * `--decoder-memory-mib`: 메모리 상한(기본 1024)
  * `--in-process-decode`: 같은 프로세스에서 디코딩

![DMS 무선 구간 구조](images/dms_over_the_air.svg)

*시스템 A의 MA가 보낸 명령이 무선 구간을 거쳐 시스템 B의 MA에 도착하는 길. 무선으로 받은 EXI는 메모리 상한이 있는 별도 작업 프로세스에서 풂.*

## 게이트웨이 (`dms/gateway.py`)
| 구간 | 동작 |
|---|---|
| CAL 쪽 | `MA_TxDataPayloadCommand`, `MA_MessagingSubscriptionSettingCommand` 처리. `MA_RxDataPayload`, 명령 상태, 1 Hz `MA_MessagingSubscriptionStatus` 발행 |
| 무선 송신 | 메시지 이름 토픽과 `id_<SystemID>` 토픽(RELIABLE)에 `MA_DataPayloadWrapper`(CDR, EXI 페이로드) 기록. Participant·Writer·Reader UserData에 SystemID |
| 무선 수신 | 토픽 경로와 SpecificDestination 경로 중복 제거. 만료·이름 불일치·XSD 위반 메시지 폐기 |

* 제약
  * DDS-Security(mTLS) 미적용: 사용 중인 cyclonedds 패키지에 보안 플러그인 없음
  * 구독 필터(UCI Query), `CommandState` UPDATE/CANCEL, `MA_DataDisseminationPlanMT` 미구현 → 요청 시 REJECTED
  * 메시지 이름 토픽 전송은 DDS 재전송까지만 확인 → `SUCCESS_NO_EXPECTED_ACK`로 보고

## 수신 디코딩 분리 (`dms/exi_worker.py`)
* 디코딩: 별도 작업 프로세스(`IsolatedExiDecoder`)
  * 이유: exip는 입력을 믿는 구조, 무선 수신 데이터는 신뢰 불가
* 인코딩: 같은 프로세스(XSD 검증을 거친 우리 쪽 메시지만 다룸)

| 보호 | 동작 |
|---|---|
| **충돌·멈춤** | 작업 프로세스가 죽거나 무응답(기본 5초) → 그 메시지만 `ExiError`로 폐기, 다음 호출에서 새 작업 프로세스. 게이트웨이는 계속 동작 |
| **메모리 상한** | Windows Job Object(리눅스 `RLIMIT_AS`)로 기본 1 GiB. 지나친 할당은 작업 프로세스 안에서만 실패, PC 전체로 번지지 않음 |
| **주기적 교체** | 1만 건마다 새 작업 프로세스 → 느린 누수 누적 방지 |

* 상태: `IsolatedExiDecoder.stats`(decoded, rejected, crashes, timeouts, restarts, recycled)
* 작업 프로세스 시작: 문법 생성으로 약 2초
* 시험: `tests/test_dms_exi_worker.py`(충돌, 멈춤, 메모리 상한, 교체, 결과 일치, 깨진 입력). 게이트웨이 시험도 이 경로 사용

## IDL (`idl/MA_DataPayloadWrapper.idl`)
* OMG IDL 4.2 + XTypes 주석
* ICD에는 이름과 `EncodedPayload`만 있음 → 나머지 필드는 XSD의 `MA_TxDataPayloadCommandMT` → `MA_RxDataPayloadMT` 대응으로 정함(파일 머리말 표)
* Python 바인딩 재생성: `uv run python tools/gen_idl.py` → `dms/generated/`

## EXI 코덱 (`dms/exi.py`, `native/exi/agra_exi.c`)
* [exip](https://sourceforge.net/projects/exip/) 0.5.4(C) 기반 Schema-informed EXI 코덱(64비트 DLL, ctypes 호출)
* 적용한 ICD 표 8-31 설정: Schema-informed, Strict, 압축 없음, Cookie 생략, Options 포함, UUID·ScaledDecimal·DateTimeTable DTR
* 문법: `ExiCodec` 생성 시 한 번(약 2초). 이후 왕복 1건당 약 0.6 ms
  ```
  uv run python tools/build_exi.py --fetch      # exip를 third_party/에 받고(최초 1회) 빌드 + 스키마 EXI 생성
  ```
* 컴파일러: 개발 의존성 `ziglang`의 `zig cc`(`--cc`로 변경). `third_party/`, `native/exi/build/`는 git 제외
* exip 0.5.4 버그 수정·입력 범위 검사: `tools/build_exi.py`의 `PATCHES`로 빌드 때 적용
  * 스트림의 문자열·바이너리 길이가 남은 입력보다 크면 할당 전 거부(깨진 입력의 거대 할당·누수 방지)
* DTR: ICD에 세부 정의가 없어 해석 구현
  * UUID: EXI String
  * ScaledDecimal: 지정 자릿수로 절삭한 EXI Float. 절삭으로 값이 바뀜(XSD 860종 왕복 중 26종, 위도·경도·방위각만 차이)
  * `ExiCodec(dtr=False)`로 끌 수 있으나 표 8-31과 달라짐
* 헤더에 datatypeRepresentationMap 없음 → 양단 같은 설정 전제
* Dictionary pre-population: ICD에 형식이 없어 미구현

## exip의 특성과 한계 (문제가 생기면 먼저 볼 곳)

### 출처
* **EXIP**(Embeddable EXI Processor in C): 스웨덴 룰레오 공과대학교(Luleå University of Technology) EISLAB의 Rumen Kyusakov가 2010~2014년에 만든 공개 C 라이브러리
  * 배포: [SourceForge](https://sourceforge.net/projects/exip/), 라이선스 BSD 3-Clause
* 사용 중인 0.5.4가 마지막 버전, **2014년 이후 유지보수 없음** → 결함은 `tools/build_exi.py`의 `PATCHES`로 직접 수정
* 선정 사유: [EXI 구현 조사와 선정](exi_survey.md#3-선정과-사유). 유지보수 부재 위험을 알고 선택

### 특성
| 특성 | 내용 |
|---|---|
| **XML 파서 없음** | `dms/exi.py`가 XML을 줄 단위 이벤트로 바꿔 `native/exi/agra_exi.c`에 전달, 디코딩 결과도 이벤트 줄로 받아 XML로 복원 |
| **Python 프로세스 안 DLL**(ctypes) | exip의 메모리 오류·충돌이 게이트웨이·시험 프로세스 전체에 영향 |
| **입력을 믿음** | 스트림의 테이블 번호·길이를 검사 없이 사용. 찾은 곳은 패치로 막았으나 미검사 경로가 남았을 수 있음 |
| **한 핸들에서 호출 중첩 불가** | 스트림 처리 중 공유 스키마 테이블을 고침 → `ExiCodec`이 lock으로 차례 처리 |
| **디버그 모드 미사용** | 디버그 모드는 오류 출력 후 `assert()`로 종료 → 빌드 때 `EXIP_DEBUG` 끔 |
| **제한 문자 집합(Restricted Character Set) 원래 미구현** | 패치로 구현("다른 EXI 구현과의 상호운용 시험") |
| **문자열을 한 글자 1바이트로 저장** | 그대로는 비ASCII 문자를 표준대로 못 씀 → 값은 UTF-8 보관, 스트림에는 코드 포인트(패치). 이름·URI 등 QName 부분은 ASCII만(A-GRA는 모두 ASCII) |
| **헤더에 datatypeRepresentationMap 기록 불가** | DTR 설정은 양단이 따로 맞춤 |

### 알려진 결함과 적용한 패치 (`tools/build_exi.py`의 `PATCHES`)
| 결함 | 증상 | 조치 | ekrich/exip PR |
|---|---|---|---|
| 소수점 아래 초의 0 처리 | 디코딩 시 `.102` → `.012` | 수정 | [#106](https://github.com/ekrich/exip/pull/106) |
| `xs:whiteSpace` 제약(A-GRA 6.0a에 29곳) | 문법 생성 실패 | 무시(EXI 문법과 무관) | - |
| 열거형 번호가 모든 제약에서 증가 | 힙 메모리 넘침 | 열거형에서만 증가 | [#107](https://github.com/ekrich/exip/pull/107) |
| 스트림의 테이블 번호 범위 검사 없음 | 범위 밖 메모리 읽기 | 오류로 거부 | [#109](https://github.com/ekrich/exip/pull/109)(열거형), [#103](https://github.com/ekrich/exip/pull/103)(값 테이블, 다른 기여자) |
| 문자열·바이너리 길이 검사 없이 할당, 실패 시 미해제 | 깨진 입력에서 수십 GB 할당·누수 → `exip error 6`(메모리 할당 실패). 시험 중 PC 느려짐, 다른 프로그램 비정상 종료 | 남은 입력보다 긴 길이는 할당 전 거부, 실패 시 해제 | [#110](https://github.com/ekrich/exip/pull/110), [#111](https://github.com/ekrich/exip/pull/111) |
| 제한 문자 집합 미구현(`TODO`) | 다른 EXI 구현과 860종 모두 비호환 | 구현(`dms/exi_rcs.py`, `agra_rcs_*`), 860종 네 방향 통과 | - |
| 스트림 종료 시 항상 1바이트 추가 기록 | 바이트 경계에서 끝나는 스트림에 이전 버퍼 1바이트가 붙어 송신(860종 중 81종) | 남은 비트가 있을 때만 마지막 바이트 기록 | [#104](https://github.com/ekrich/exip/pull/104) |
| 문자열 테이블 miss 때 공유 테이블에 추가, 복원 불안정 | 깨진 데이터 시험에서 힙 손상 | Strict 스키마 스트림의 miss는 잘못된 입력으로 거부 | - |
| 음수 하한 정수를 부호 없이 더함 | `xs:byte` -128 → 4294967168 | 부호 있는 합 | - |
| 문자열을 1바이트 단위로 읽고 씀 | 비ASCII 문자가 든 값을 다른 구현과 교환 불가 | 값은 UTF-8 보관, 스트림에는 코드 포인트와 코드 포인트 수 | - |
| Strict에서 `xsi:type` 뒤 타입 문법에도 2단계 코드(`xsi:type`) | 하위 타입이 있는 타입으로 바꾼 요소의 첫 이벤트 코드가 1비트 김 | `xsi:type` 직후 첫 이벤트는 2단계 없이 계산(EXI 1.0 8.5.4.4.2) | [#105](https://github.com/ekrich/exip/pull/105) |
| 기본 단순 타입 외 문법이 없는 사용자 스키마를 스트림 종료 시 자체 스키마로 보고 해제 | 단순 타입 전역 요소만 있는 스키마에서 두 번째 스트림이 힙 손상으로 종료(W3C 시험 스위트) | 스트림이 직접 만든 스키마만 해제(`ownSchema`) | [#108](https://github.com/ekrich/exip/pull/108) |

* PR 칸: 같은 결함을 고치는 업스트림 PR(미병합). `-`는 PR 없음(A-GRA 전용 처리이거나 설계 합의 필요)
* DateTimeTable DTR 연결부도 같은 `PATCHES`로 넣음. 결함 수정이 아닌 기능 추가

### 깨진 데이터 시험
**시험의 목적**
* 게이트웨이: 무선 구간으로 받은 EXI를 같은 Python 프로세스에서 디코딩
* 무선 구간 유입 가능: 전송 중 비트 오류, 잘린 패킷, 상대 구현의 결함·설정 차이, 의도적 조작 데이터
* EXI에는 무결성 검사 없음 → 깨진 데이터 거부는 디코더 책임. 반면 exip는 올바른 인코더의 정상 데이터만 가정

**시험 방법**
* `tests/test_dms_exi.py`의 `test_corrupted_streams_do_not_break_the_codec`: 깨진 입력 생성(퍼징)
* 정상 메시지 2종을 EXI로 인코딩 → 고정 시드로 3천 건 손상 → 디코더 입력. 손상 방식 3가지
  * 중간에서 잘라 내기
  * 비트 1~4개 뒤집기
  * 앞 2바이트 뒤를 무작위 바이트로 바꾸기
* 합격 조건: 깨진 입력은 오류로 끝남, 이후 정상 메시지는 그대로 디코딩, `exip error 6`(메모리 할당 실패) 없음

* 이 시험으로 찾은 결함과 경위: [확인 기록의 시험과 조사 경과](VERIFY_LOG.md#시험과-조사-경과)

### 증상별 점검
| 증상 | 먼저 볼 것 |
|---|---|
| `exip error 6`, 시험 중 메모리 급증, PC 버벅임 | 길이 상한 패치가 들어간 DLL인지(`uv run python tools/build_exi.py`로 재빌드). 깨진 입력 유입 여부 |
| `grammar generation failed` | 스키마 EXI 파일 재생성(`tools/build_exi.py`). 스키마가 바뀌었다면 exip가 처리 못 하는 새 제약 여부 |
| 로그에 `EXI decoder process ended while decoding` 또는 `timed out`, `IsolatedExiDecoder.stats`의 crashes·timeouts 증가 | 작업 프로세스 안에서 exip가 죽거나 멈춤. 해당 메시지는 폐기, 작업 프로세스는 재시작. 받은 데이터를 저장해 재현 |
| 게이트웨이나 시험 프로세스가 메시지 없이 갑자기 종료 | DLL 안 범위 밖 접근 가능성. 받은 데이터를 저장해 재현, 깨진 데이터 시험을 여러 시드로 재실행 |
| 다른 구현과 디코딩 불가 또는 결과 차이 | ① `uv run python tools/exi_interop.py`로 EXIficient와 대조 ② DTR 설정(양단 합의 필요) ③ 상대가 예전 exip 방식(`rcs=False`)인지 ④ EXIficient 1.0.7만 실패하면 그 문법 결함([exi_survey.md](exi_survey.md#선택-필드-포함-대조---corpus-rich)) |
| 여러 스레드에서 결과 이상 | 같은 `ExiCodec`(lock) 경유 여부, 별도 핸들 생성 여부 |
| 고친 결함이 다른 PC에서 재발 | `native/exi/build/`는 git에 없음 → 그 PC에서 재빌드했는지 |

### 남은 위험과 운영 규칙
* 이 저장소는 exip 0.5.4 + `PATCHES`로 빌드. exip 변경은 `PATCHES`에 이유 주석과 함께 추가
  * 원본은 2014년 이후 유지보수 없음. 같은 결함의 수정은 포크 [ekrich/exip](https://github.com/ekrich/exip)에 PR로 제출(위 표의 PR 칸)
* 디코더 수정 후
  * 깨진 데이터 시험 실행(`tests/test_dms_exi.py`의 `test_corrupted_streams_do_not_break_the_codec`, 고정 시드 3천 건)
  * 고정 시드 시험은 일부 입력만 확인 → 시드를 바꿔 더 많이 실행, 메모리 사용량도 확인
* 무선 수신 데이터: 메모리 상한이 있는 별도 프로세스에서 디코딩("수신 디코딩 분리"). `--in-process-decode`로 끄면 이 보호 없음

## 다른 EXI 구현과의 상호운용 시험 (`tools/exi_interop.py`)
* **현재 결과**(2026-12-07, `DTR` 끔)
  * **exip(C), EXIficient(Java), rexi(Rust)가 A-GRA 메시지 860종을 9방향 모두 주고받음**
  * **세 인코더 출력이 860종 모두 바이트까지 같음**
  * 구현 조사·선정 사유: [EXI 구현 조사와 선정](exi_survey.md)
* **제한 문자 집합이 필요한 이유**
  * 표준: `xs:pattern`으로 허용 문자가 정해진 문자열은 그 문자 집합 안의 번호로 인코딩. exip 0.5.4는 미구현(`streamEncode.c`, `streamDecode.c`의 `TODO`), 일반 문자열로 인코딩
  * A-GRA 스키마의 `xs:pattern` 173곳(서로 다른 패턴 156개). 모든 메시지 헤더의 `SchemaVersion`이 해당 → 미구현이면 모든 메시지 비호환
  * 현재 결과에 이르기까지의 경과: [확인 기록](VERIFY_LOG.md#시험과-조사-경과)
* **제한 문자 집합 구현**
  * `dms/exi_rcs.py`: 스키마의 패턴마다 문자 집합 계산(규칙은 EXIficient와 같음)
    * 패턴이 만들 수 있는 문자 수집, 코드 포인트 순 정렬
    * 집합 없음: `.`, 부정 클래스, `\d`, `\w`, `\p{..}` 같은 끝이 열린 표현 포함, 255자 초과, 빈 집합
  * `tests/test_exi_rcs.py`: 156개 패턴 모두 EXIficient `EXIRegularExpression` 결과와 대조(`tools/exificient/RcsDump.java`)
  * C 쪽: `native/exi/agra_exi.c`의 `agra_rcs_*`, `tools/build_exi.py`의 `PATCHES`가 exip에 연결 호출 삽입
    * 제한 타입은 기반 타입의 집합 상속, 자기 패턴이 있으면 그것 사용, 패턴이 여러 개면 집합 합침(A-GRA에 3곳)
  * `ExiCodec(rcs=False)`: 예전 exip 방식(표준과 다름) 재현. 표준 방식으로 바뀌어 이전 방식 EXI 데이터와는 비호환
* **자동 시험**
  * `tests/test_exi_interop.py`: 준비된 기준 구현(EXIficient, rexi)으로 860종 모든 방향과 바이트 일치 확인, 둘 다 없으면 건너뜀
  * `tests/test_exi_rcs.py`: Java 없이 EXIficient가 만든 기준 파일(`tests/fixtures/exificient/`, 5종)과 바이트·내용 일치 확인
* **다시 돌리기:** `uv run python tools/exi_interop.py [--impls cjr]`. JDK, EXIficient, Rust, rexi 준비는 [EXI 구현 조사와 선정 6장](exi_survey.md#6-다시-돌리기)
  * 브리지: `tools/exificient/ExiBridge.java`(Java), `tools/rexi_bridge/`(Rust). 같은 문법용 XSD(`grammar_xsd`)와 같은 설정(Strict, 비트 단위, 헤더에 옵션, 쿠키 없음)으로 폴더 단위 처리
* **원본 IDL:** A-GRA ICD에는 `MA_DataPayloadWrapper` 이름과 `EncodedPayload` 필드만 있음
  * IDL 파일은 Open Arsenal 저장소 25곳 어디에도 없음(2026-12-07 파일 이름 검색) → 대조 상대가 없어 여전히 확인 불가

## 제약
* 다른 EXI 구현과의 호환: EXIficient, rexi와 `DTR`을 끈 상태로만 확인
  * DateTimeTable DTR은 ICD 고유 방식이라 두 구현에 없음
  * 원본 IDL과의 상호운용: 대조할 원본이 없어 미확인
* 선택 필드까지 채운 2,580건: rexi와 바이트까지 같음. EXIficient 1.0.7과는 119건 불일치(EXIficient 문법 결함, [exi_survey.md](exi_survey.md#선택-필드-포함-대조---corpus-rich))
* EXI에는 무결성 검사 없음 → 손상된 스트림도 복호될 수 있어 복호 결과는 XSD 검증 필요
* Strict가 아닌 스트림과 스키마에 없는 QName은 거부
