# 그래프 API (rqt_graph 스타일 뷰어를 위한 계약)

> English: [graph_api_en.md](graph_api_en.md)

- **제공:** 모든 CAL Server의 **관리 포트**(기본 `8766`, OWP 포트와 별도)
- **버전:** `api_version` = `1`. 항목 추가는 버전 유지, 삭제·이름 변경은 버전 올림

## 엔드포인트

| 메서드 | 경로 | 반환 |
|---|---|---|
| GET | `/graph` | 병합 스냅샷: 이 서버 + DDS로 받은 다른 서버 그래프 |
| GET | `/graph/local` | 이 서버만의 그래프. DDS 토픽 `lacal/graph`로 발행하는 문서와 동일 |
| GET | `/graph.dot` | `/graph`의 Graphviz DOT(`dot -Tpng`으로 렌더링) |
| GET | `/services`, `/topics` | `/graph` 중 서비스 노드 / 토픽 노드 |
| GET | `/stats` | 라우터 카운터: `published`, `delivered`, `dropped`, `remote_in`, `remote_out`, `sessions` |
| GET | `/healthz` | `ok` |
| WS | `/graph/events` | `snapshot` 먼저, 이후 증분 이벤트(아래) |
| WS | `/tap?topic=T&msg=M` | 서버가 라우팅하는 모든 메시지. 필터 선택(`topic echo`에 해당) |

- HTTP 응답에 `Access-Control-Allow-Origin: *` 부착 → 브라우저 페이지를 뷰어로 사용 가능

## 스냅샷 (`GET /graph`)

```json
{
  "api_version": 1,
  "generated_at": 1790000000.0,
  "servers": [{"server_id": "calsrv-a", "system_label": "AGRA-Demo-ACP-1",
               "system_uuid": "8159a223-...", "local": true}],
  "nodes": [
    {"kind": "service", "id": "svc:calsrv-a:1", "label": "ma_core", "service_id": "ma_core",
     "server_id": "calsrv-a", "system_label": "AGRA-Demo-ACP-1",
     "uuids": {"system": "...", "service": "...", "subsystem": "...", "components": {"name": "uuid"}},
     "connected_at": 1790000000.0, "remote_addr": "127.0.0.1:61569", "invalid_count": 0,
     "declared": {"pub": ["MA_TxDataPayloadCommand@ms.dms"], "sub": ["..."]}},
    {"kind": "topic", "id": "topic:ms.dms/MA_TxDataPayloadCommand", "label": "MA_TxDataPayloadCommand@ms.dms",
     "topic": "ms.dms", "message_name": "MA_TxDataPayloadCommand", "primitive": "Command-2"}
  ],
  "edges": [
    {"kind": "pub", "id": "pub:svc:calsrv-a:1:topic:ms.dms/MA_TxDataPayloadCommand",
     "source": "svc:calsrv-a:1", "target": "topic:ms.dms/MA_TxDataPayloadCommand", "server_id": "calsrv-a",
     "first_seen": 0.0, "last_seen": 0.0, "msg_count": 5, "byte_count": 9120, "rate_hz": 1.0,
     "invalid_count": 0, "drop_count": 0, "active": true, "sub_id": null, "group": null},
    {"kind": "sub", "id": "sub:svc:calsrv-b:1:s2", "source": "topic:ms.dms/MA_TxDataPayloadCommand",
     "target": "svc:calsrv-b:1", "sub_id": "s2", "group": null, "active": true, "...": "같은 카운터"}
  ]
}
```

의미:

* **서비스 노드:** `INIT`에 성공한 OWP 연결 하나. 연결 종료 시 제거
* **토픽 노드:** *(CAL 토픽, 메시지 이름)* 쌍(OWP 구독의 key가 두 값이므로)
  * 병합 뷰에서 id가 같은 토픽 노드는 여러 서버가 공유
  * 참조하는 엣지가 없으면 소멸
* **pub 엣지:** 서비스의 **첫 번째 정상 PUB** 때 생성(OWP에 advertise 명령 없음)
  * `graph.inactive_after_s`(기본 10초) 동안 발행 없으면 `active` = `false`
* **sub 엣지:** `SUB`부터 `UNSUB` 또는 연결 종료까지 존재
  * `group`: Subscription Group
  * 카운터: 전달 횟수(`drop_count`는 송신 큐 가득 참으로 버린 건수)
* `rate_hz`: 최근 5초 메시지 수 ÷ 5
* `declared`: 서버 설정의 Service Contract 관점 pub/sub 목록. 실제 관측과 비교용

## 이벤트 (`WS /graph/events`)

- 첫 프레임: `{"type": "snapshot", "graph": <스냅샷>}`
- 이후 이벤트:

| `type` | 내용 |
|---|---|
| `node_added` | `node` (스냅샷과 같은 형식) |
| `node_removed` | `id` |
| `edge_added` | `edge` |
| `edge_removed` | `id` |
| `remote_updated` / `remote_removed` | `remote_server_id`. 병합 뷰는 `GET /graph`로 재조회 |
| `stats` | `edges: [{id, msg_count, byte_count, rate_hz, drop_count, active}]`. 약 1초마다, 로컬 엣지만 |

- 모든 이벤트에 `server_id`, `t`(epoch 초) 포함
- 큐 크기 제한 → 느린 관찰자는 이벤트 유실 가능. `GET /graph`로 재동기화

## 권장 렌더링 (향후 뷰어)

- 도구: Cytoscape.js 등
- 모양: 서비스는 타원, 토픽은 사각형
- 엣지: 굵기는 `rate_hz`에 따름, 비활성은 회색
- 서버별 서비스를 묶는 복합 박스
- 필터 기준: 메시지 이름, 서비스, `primitive`
