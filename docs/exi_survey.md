# EXI 구현 조사와 선정

> English: [exi_survey_en.md](exi_survey_en.md) · [README](../README.md) · [DMS 무선 구간](dms_gateway.md)

- **코덱:** exip 0.5.4(C) + 우리 패치(`tools/build_exi.py`의 `PATCHES`)
- **기준 구현:** EXIficient 1.0.7(Java), rexi 0.3.1(Rust)
- **결과 (DTR 끔, 2026-12-07):**
  - 필수 필드만 채운 860종: 세 구현이 9방향 모두 주고받고, 인코더 출력이 바이트까지 같음
  - 선택 필드까지 채운 문서를 더한 2,580건: exip와 rexi가 4방향 모두 주고받고 바이트까지 같음. EXIficient는 자체 문법 결함으로 119건 실패(4절)

## 1. 요구 조건

| 항목 | 내용 | 근거 |
|---|---|---|
| EXI 설정 | Schema-informed, Strict, 비트 단위(압축 없음), 헤더에 옵션, 쿠키 없음 | A-GRA ICD 표 8-31 |
| DTR | UUID, ScaledDecimal, DateTimeTable | A-GRA ICD 표 8-31 |
| 언어 | C (Java는 쓰지 않는 방침) | 사용자 결정, 2026-11-08 |
| 사용 형태 | Python 프로세스에서 공유 라이브러리로 호출 | `dms/exi.py` |
| 라이선스 | 상업 사용 가능한 공개 라이선스 | 저장소 정책 |

## 2. 조사한 구현 (2026-12-07)

| 구현 | 언어 | 라이선스 | 최근 활동 | 스키마 기반·Strict | 비고 |
|---|---|---|---|---|---|
| exip (원본) | C | BSD-3 | 2014 중단 | 지원 | 사용 중. 제한 문자 집합 `TODO`, 끝 쓰레기 바이트 결함 → 우리가 패치 |
| ekrich/exip (포크) | C | Apache-2.0 | 2026-10 | 지원 | 유지 중이나 위 두 결함 그대로 |
| rwl/exip (포크) | C | 미표기 | 2026-11 | 지원 | 빌드 환경 갱신 위주, 위 두 결함 그대로 |
| EXIficient | Java | MIT | 2025-01 | 지원 | 가장 성숙한 공개 구현 |
| rexi | Rust + C API | BSD-3 | 2026-11 (v0.3.1) | 지원 | 제한 문자 집합 일부 지원, `datatypeRepresentationMap` 미지원 |
| Nagasena (OpenEXI) | Java, C# | Apache-2.0 | 미확인 | 지원 | Fujitsu 연구소 개발 |
| Efficient XML (AgileDelta) | Java, .NET, C/C++ | 상용 | 미확인 | 지원 | EXI 형식의 원형. 미 국방부 인증·배치는 업체 주장 |
| erxi | Rust | 미표기 | 2026-02 | 지원 | DTR 매핑, 압축 지원 |
| exi (arcriley) | Rust | Apache-2.0/MIT | 2026-11 (v0.0.1) | 지원 | 압축 포함 전체 기능 목표 |
| free-exi-proc | C++ | Apache-2.0 | 2026-01 | 미확인 | 근거 자료 부족 |
| go-exi | Go | MIT | 2026-07 | 일부 | 알파 |
| cbExiGen / OpenV2G | C 코드 생성 | Apache-2.0 | 2026-10 | 스키마 전용 | 전기차 충전(ISO 15118)용 |
| pyexi, pyexip | Python | 미표기 | 2012 무렵 | - | 중단 |

## 3. 선정과 사유

| 역할 | 선정 | 사유 |
|---|---|---|
| 운용 코덱 | exip 0.5.4 + 패치 | C, BSD-3, 스키마 기반·Strict 지원. 포크도 표준 호환 결함이 그대로라 패치한 원본이 앞섬 |
| 기준 구현 1 | EXIficient 1.0.7 | 가장 성숙한 공개 구현. 다른 구현들이 기준으로 씀 |
| 기준 구현 2 | rexi 0.3.1 | EXIficient와 독립된 구현(Rust). Strict 스키마 기반을 명시 지원, C API 제공 |

| 제외 | 사유 |
|---|---|
| AgileDelta Efficient XML | 상용, 평가판 필요. 국방 상대 시스템이 쓸 가능성이 있어 추후 시험 후보 |
| Nagasena | 유지 상태 미확인. 추후 시험 후보 |
| erxi | 라이선스 미표기 |
| exi (arcriley) | v0.0.1, 공개 직후 |
| free-exi-proc | 스키마 기반 지원 근거 부족 |
| go-exi | 알파 |
| cbExiGen / OpenV2G | 충전 표준 전용 코드 생성기 |
| pyexi, pyexip | 유지 중단 |

## 4. 검증 결과 (`tools/exi_interop.py`, 2026-12-07)

| 인코더 ↓ / 디코더 → | C (exip) | Java (EXIficient) | Rust (rexi) |
|---|---|---|---|
| C (exip) | 860/860 | 860/860 | 860/860 |
| Java (EXIficient) | 860/860 | 860/860 | 860/860 |
| Rust (rexi) | 860/860 | 860/860 | 860/860 |

- **바이트 일치:** C–Java, C–Rust, Java–Rust 모두 860/860
- **경과:**
  - 처음 EXIficient와 시험: 0/860 (exip의 제한 문자 집합 미구현)
  - 제한 문자 집합 구현 뒤: 860/860, 81종이 끝 1바이트만 다름
  - 끝 쓰레기 바이트 수정 뒤: 바이트까지 860/860
- **한계:** DTR을 켠 상태는 확인 못 함(DateTimeTable은 ICD 고유라 기준 구현에 없음)

### 선택 필드 포함 대조 (`--corpus rich`)
- **문서:** 메시지마다 선택 필드, 선택지, 배열 2개, 패턴에 맞는 다양한 문자열을 채운 문서 2건(seed 1, 2) → 1,720건, 제한 문자 집합 패턴 150/150 사용
- **결과 (필수 필드 문서 860건 포함 2,580건, 결함 수정 뒤):**

| 인코더 ↓ / 디코더 → | C (exip) | Java (EXIficient) | Rust (rexi) |
|---|---|---|---|
| C (exip) | 2580/2580 | 2461/2580 | 2580/2580 |
| Java (EXIficient) | 2461/2580 | 2580/2580 | 2461/2580 |
| Rust (rexi) | 2580/2580 | 2461/2580 | 2580/2580 |

- **바이트 일치:** C–Rust 2580/2580, C–Java·Java–Rust 2461/2580
- **남은 실패 119건:** 모두 EXIficient가 낀 방향. EXIficient 결함(아래 4번)
- **발견한 결함과 조치:**

| # | 결함 | 책임 | 조치 |
|---|---|---|---|
| 1 | 음수 `xs:byte`를 큰 양수로 디코딩(-128 → 4294967168). `int + unsigned int`가 부호 없는 계산 | exip | 패치(부호 있는 합) |
| 2 | ASCII가 아닌 문자(예: 패턴 `[ -~\xa0-\xff]`)를 바이트 단위로 처리, 길이를 바이트로 셈 | exip | 패치: 값은 UTF-8로 보관, 스트림에는 코드 포인트와 코드 포인트 수(EXI 1.0 7.1.10) |
| 3 | Strict에서 `xsi:type`으로 바꾼 타입에 하위 타입이 있으면 첫 이벤트 코드가 1비트 김. 표준은 `AT(xsi:type)`을 요소 문법에만 추가(EXI 1.0 8.5.4.4.2) | exip | 패치(`typeCast` 표시) |
| 4 | 선택 요소 뒤의 `maxOccurs` 상한 반복 요소를 상한까지 쓰면 상한이 사라진 문법으로 코드가 어긋남(예: `CapabilityTaxonomyType`의 `EA` 2회). rexi에서 "month 0 out of range" 등으로 드러남 | EXIficient 1.0.7 | 고치지 않음. exip·rexi는 표준대로 같은 바이트 |
| 5 | 같은 구현끼리도 내용 다름 | 시험 문서 생성기 | `collapse` 타입 값에 연속 공백을 넣던 것 수정 |

- **자동 시험:** `tests/test_exi_interop.py`
  - 필수 필드 문서 860건: 준비된 모든 구현
  - 2,580건 전체: exip와 rexi(EXIficient는 4번 결함 때문에 제외)

### W3C EXI 시험 스위트 대조 (`tools/exi_w3c.py`, 2026-12-08)
- **성격:** W3C EXI WG의 상호운용 시험 틀([w3c/exi-testsuite](https://github.com/w3c/exi-testsuite)). 적합성 인증 도구가 아니며, 다른 구현이 만든 기준 스트림과 exip를 맞춰 본 근거
- **대상:** 우리 설정과 같은 스트림 550건(스키마 기반, Strict, bit-packed, Preserve 없음, DTR 없음)
- **방법:**
  - 디코딩: 기준 스트림을 exip로 디코딩하고 다시 인코딩해 같은 바이트인지 확인(어휘 표기 차이 배제)
  - 인코딩: 원본 XML을 exip로 인코딩해 기준 스트림과 바이트 비교
  - 2010년 스트림(EfficientXML, Canon)은 헤더가 초안(preview) 버전이라 첫 바이트를 정식 버전 1로 바꿔 비교
  - 불일치는 rexi와 EXIficient로 다시 대조: 거의 모두 두 구현이 기준과 같고 exip만 다름

| 기준 스트림 | 건수 | 디코딩 일치 | 인코딩 일치 |
|---|---|---|---|
| AgileDelta EfficientXML 5.0 (2010) | 215 | 91 | 77 |
| 같은 것, 옵션 헤더 포함 | 18 | 0 | 0 |
| Canon (2010) | 189 | 91 | 77 |
| 같은 것, 옵션 헤더 포함 | 18 | 0 | 0 |
| canonical EXI (EXIficient 생성) | 55 | 50 | 47 |
| canonical EXI (OpenEXI 생성) | 55 | 50 | 47 |
| **합계** | **550** | **282** | **248** |

- **양방향 모두 일치:** 244건. 나머지 306건 분류:

| 분류 | 건수 | 원인 | A-GRA 영향 |
|---|---|---|---|
| exip가 문법을 만들지 못함 | 174 | 종합 스키마 `acceptance.xsd` 128, n비트 정수 20, 문자열 외 열거형 10, `xs:list` 10, `xs:union` 4, 대체 그룹 2 | 없음(A-GRA 문법 생성은 성공) |
| 반복 횟수가 붙은 `sequence`·`choice` | 34 | exip 문법 결함 | 없음(A-GRA에 0곳) |
| 날짜·시각 | 28 | g 타입(`gYear`, `gMonthDay` 등) 미지원 24(연결부), `24:00:00` 인코딩 차이 4 | g 타입 없음. `24:00:00`은 미분석 |
| 64비트를 넘는 정수 | 10 | exip 정수 표현 한계 | 없음(A-GRA는 `xs:long`까지) |
| 값 앞뒤 공백, `whiteSpace` 패싯 | 10 | 연결부가 `collapse`·`replace`를 적용하지 않음 | 낮음(OMS JSON에서 만든 XML은 공백을 덧붙이지 않음) |
| `xs:base64Binary` | 10 | 연결부가 hexBinary만 처리 | 없음(A-GRA에 없음) |
| 내용 처리(`contentHandling`) | 6 | 디코딩 오류, 미분석 | 미분석 |
| 제한 문자 집합·패턴 | 6 | BMP 밖 문자(U+10FFF) 2, 패턴 모음 스키마 4, 미분석 | 낮음(A-GRA 패턴은 Latin-1 안, 150/150 rexi와 바이트 일치) |
| Strict `xsi:nil` | 2 | 미분석 | 없음(`nillable` 없음) |
| 원본 XML이 없는 옛 스트림 | 26 | 스위트의 옛 폴더 `restrictedCharacterSets` | 판정 제외 |

- **발견해 고친 결함:** 단순 타입 전역 요소만 있는 스키마로 두 번째 스트림을 처리하면 exip가 힙 손상으로 종료(사용자 스키마를 자체 스키마로 오인해 해제). [dms_gateway.md](dms_gateway.md#알려진-결함과-적용한-패치-toolsbuild_exipy의-patches)
- **자동 시험:** `tests/test_exi_w3c.py`(스위트가 있을 때만. 충돌 0건, 일치 건수가 줄지 않을 것)

## 5. 다시 검토할 조건
- rexi가 `datatypeRepresentationMap`과 제한 문자 집합 전체를 지원하게 될 때: C 코덱 교체 후보
- exip에서 패치로 막기 어려운 결함이 새로 나올 때
- 상대 시스템이 AgileDelta Efficient XML 등 다른 구현을 쓴다는 것이 확인될 때

## 6. 다시 돌리기
기준 구현은 모두 git 제외 폴더 `third_party/`에 둡니다.

| 구성 | 위치 | 준비 |
|---|---|---|
| JDK | `third_party/jdk/` | Eclipse Temurin 25.0.5.1 zip 압축 해제(공식 SHA-256 확인) |
| EXIficient | `third_party/exificient-1.0.7/` | Maven Central jar 8개(공식 SHA-1 확인): `exificient`, `-core`, `-grammars` 1.0.7, `xercesImpl` 2.12.2, `xml-apis` 1.4.01, `slf4j-api`·`slf4j-nop` 2.0.6, `xmlpull` 1.1.3.1 |
| Rust | `third_party/rust/` | 공식 `rustup-init.exe`(SHA-256 확인)로 설치, PATH 변경 없음(`--no-modify-path`) |
| rexi | `third_party/rexi/` | `git clone https://github.com/nhenehan/rexi.git`, v0.3.1(`50063e9`) |
| rexi 브리지 | `tools/rexi_bridge/` → `third_party/rexi_bridge_target/` | 아래 명령으로 빌드 |
| W3C EXI 시험 스위트 | `third_party/exi-testsuite-dl/exi-testsuite-master/` | GitHub `w3c/exi-testsuite` master zip 압축 해제(데이터만 읽음, 스크립트·jar 실행 안 함) |

```
$env:RUSTUP_HOME="third_party\rust\rustup"; $env:CARGO_HOME="third_party\rust\cargo"; $env:CARGO_TARGET_DIR="third_party\rexi_bridge_target"
third_party\rust\cargo\bin\cargo.exe build --release --manifest-path tools\rexi_bridge\Cargo.toml
uv run python tools/exi_interop.py [--corpus minimal|rich|all] [--impls cjr] [--limit N] [--keep]
uv run python tools/exi_w3c.py [--impl EfficientXML5.0,Canon,canonical] [--json 결과.json]
```

- 자동 시험: `tests/test_exi_interop.py`(준비된 구현으로 실행, 없으면 건너뜀. 범위는 4절), `tests/test_exi_rcs.py`(Java 없이 기준 파일로 확인), `tests/test_exi_w3c.py`(스위트가 있을 때)

## 출처
- [W3C EXI 구현 목록](https://www.w3.org/XML/EXI/), [EXI 1.0 2판](https://www.w3.org/TR/exi/)
- [exip](https://exip.sourceforge.net/), [ekrich/exip](https://github.com/ekrich/exip), [rwl/exip](https://github.com/rwl/exip)
- [EXIficient](https://github.com/EXIficient/exificient), [rexi](https://github.com/nhenehan/rexi), [OpenEXI/Nagasena](https://openexi.sourceforge.net/)
- [AgileDelta Efficient XML SDK](https://www.agiledelta.com/product_efxsdk.html), [국방부 AgileDelta 사례](https://media.defense.gov/2023/Jan/27/2003150923/-1/-1/0/AGILEDELTA_STORY.PDF)
- [erxi](https://github.com/schachmadinejad/erxi), [exi (arcriley)](https://github.com/arcriley/exi), [free-exi-proc](https://github.com/cepsdev/free-exi-proc), [go-exi](https://github.com/sderkacs/go-exi), [cbExiGen](https://github.com/EVerest/cbexigen)
