# 트레이스 API (실시간 메시지 타이밍)

> English: [trace_api_en.md](trace_api_en.md)

- **기록:** 모든 CAL Server가 라우팅 단계마다 **트레이스 이벤트** 하나(밀리초 단위 타임스탬프)
- **사용처:** 실시간 모니터 페이지, `lacal trace` 명령, 직접 만든 도구
- **제공:** 관리 포트(기본 `8766`)

## 보는 방법
| 방법 | 내용 |
|---|---|
| `http://127.0.0.1:8766/monitor` | 웹 실시간 모니터: 시퀀스 형태 타임라인, 메시지별 타이밍, 명령→응답 RTT, 이벤트 상세 |
| `.../monitor?admin=http://127.0.0.1:8766,http://127.0.0.1:8776` | 여러 CAL Server를 한 타임라인으로 병합(서버 간 DDS 구간 표시) |
| `uv run python tools/lacal_cli.py --admin http://127.0.0.1:8766 trace` | 터미널에 이벤트 한 줄씩 출력(`--kinds`, `--filter`, `--backlog`) |
| `uv run python tools/run_demo.py --dds --live` | 서버 2개 + 노드 2개 계속 실행, 모니터 열기 |

## 엔드포인트
| 메서드 | 경로 | 반환 |
|---|---|---|
| WS | `/trace/events?since=<seq>` | `{"kind":"hello","server_id":…}` → `seq > since`인 이력 → 실시간 이벤트 |
| GET | `/trace` | 이력: 이 서버의 최근 이벤트 2000건(JSON 배열) |
| GET | `/monitor` | 모니터 페이지 |

## 이벤트
- 공통 필드: `seq`(서버별 증가 번호), `t`(epoch 초, 밀리초 이하 해상도), `server_id`, `kind`
- 나머지 필드: 종류별 상이

| `kind` | 발생 시점 | 추가 필드 |
|---|---|---|
| `connect` | 클라이언트가 `INIT` 완료 | `node_id`, `service`, `remote_addr` |
| `disconnect` | 연결 종료 | `node_id`, `service` |
| `sub` / `unsub` | `SUB` / `UNSUB` 수락 | `service`, `topic`, `message`, `sub_id`, `group` |
| `pub` | `PUB` 수락(OMS JSON→XML→XSD 검증 후) | `service`, `topic`, `message`, `bytes`, `summary`, `validate_ms` |
| `deliver` | 구독자에게 `MSG`를 큐에 넣음 | `service`, `topic`, `message`, `sub_id`, `group`, `bytes`, `origin`(발행 서비스 또는 원격 서버 id) |
| `drop` | 클라이언트 송신 큐가 가득 차 `MSG` 버림 | `deliver`와 같음 |
| `dds_out` | 봉투(envelope)를 DDS로 기록 | `service`, `topic`, `message`, `bytes`, `qos`(`RELIABLE`/`BEST_EFFORT`) |
| `dds_in` | 다른 서버에서 봉투 도착 | `topic`, `message`, `bytes`, `qos`, `from_server`, `from_service_uuid`, `summary` |
| `err` | `-ERR` 반환 | `service`, `op`, `code`, `detail` |

`summary`: 메시지 요약. 아래 필드 중 메시지에 있는 것만 포함
- `id_field`/`id`: CommandID, RxDataPayloadID, SystemID, RequestID 중 처음 발견된 것
- `CommandState`, `CommandProcessingState`, `MessageType`, `SystemState`, `DestinationRouting`
- `header_ts`: MessageHeader.Timestamp

## 모니터의 타이밍 지표
| 지표 | 의미 |
|---|---|
| **Δ ms** | 바로 위에 보이는 행과의 시간 간격 |
| **Hz** | 해당 발행자의 그 메시지 발행 빈도(최근 5초) |
| **평균 Δ / 지터** | 최근 50개 발행 간격의 평균 / 표준편차 |
| **명령 → 응답 RTT** | `…Command`의 `pub` → CommandID가 같은 `…CommandStatus`의 `pub`까지 시간 |
| **DDS 구간** | `dds_in` 행의 ms 값 = 도착 시각 − 다른 서버의 대응 `pub` 시각 |

- RTT: 둘 다 발행된 서버에서 측정 → 서버 2개면 왕복 DDS 구간 포함
- DDS 구간: 두 서버를 모두 모니터링할 때만 표시. 같은 호스트 또는 시계 동기화 시에만 비교 가능
- 뒤처진 모니터는 이벤트 유실 가능(큐 크기 제한) → `GET /trace` 또는 `?since=`로 서버 이력 재조회
