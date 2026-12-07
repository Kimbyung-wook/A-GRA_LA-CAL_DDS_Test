# DMS 무선 구간: 게이트웨이, IDL, EXI (시험 단계)

> English: [dms_gateway_en.md](dms_gateway_en.md) · 처음이라면 [README](../README.md)부터

ICD §8.2.5(DMS ⇄ DMS)에 맞춘 구현입니다. `nodes/node_b.py`(모의 DMS) 대신 `nodes/node_dms.py`를 실행하면 MA의 명령이 실제 DDS 구간으로 나갑니다.
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <주소>]... [--transport udp|tcp]
```

## 게이트웨이 (`dms/gateway.py`)
* CAL 쪽에서 `MA_TxDataPayloadCommand`, `MA_MessagingSubscriptionSettingCommand`를 처리하고 `MA_RxDataPayload`, 명령 상태, 1 Hz `MA_MessagingSubscriptionStatus`를 발행합니다.
* 무선 쪽은 메시지 이름 토픽과 `id_<SystemID>` 토픽(RELIABLE)에 `MA_DataPayloadWrapper`(CDR, EXI 페이로드)를 쓰고, Participant·Writer·Reader의 UserData에 SystemID를 넣습니다.
* 수신 시 토픽 경로와 SpecificDestination 경로의 중복을 제거하고, 만료·이름 불일치·XSD 위반 메시지는 버립니다.
* 제약: DDS-Security(mTLS)는 사용 중인 cyclonedds 패키지에 보안 플러그인이 없어 미적용입니다. 구독 필터(UCI Query), `CommandState` UPDATE/CANCEL, `MA_DataDisseminationPlanMT`는 미구현이며 요청하면 REJECTED로 응답합니다. 메시지 이름 토픽 전송은 DDS 재전송까지만 확인하므로 `SUCCESS_NO_EXPECTED_ACK`로 보고합니다.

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

## 제약
* 다른 EXI 구현 및 원본 IDL과의 상호운용은 확인하지 못했습니다(대조할 구현과 원본을 구하지 못함).
* EXI에는 무결성 검사가 없어 손상된 스트림도 복호될 수 있으므로 복호 결과는 XSD로 검증해야 합니다. Strict가 아닌 스트림과 스키마에 없는 QName은 거부합니다.
