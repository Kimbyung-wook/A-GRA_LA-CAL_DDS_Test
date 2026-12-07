# 실행과 모니터링

> English: [running_en.md](running_en.md) · [README](../README.md)

## 시연
```
uv run python tools/run_demo.py              # 서버 1대, 로컬 라우팅
uv run python tools/run_demo.py --dds        # DDS로 연결된 서버 2대, 서버 간 병합 그래프 출력
uv run python tools/run_demo.py --dds --live # 계속 실행하면서 실시간 모니터 열기 (Ctrl+C로 종료)
```
* 서버 1대 시연은 끝에 `commands accepted: 6/6`과 RTT(명령→응답 왕복 시간)를 출력합니다.
* 로그는 임시 폴더의 `lacal_demo`에 남습니다.

## 수동 실행 (터미널 3개)
```
uv run python -m server --config config/server_a.yaml
uv run python nodes/node_b.py
uv run python nodes/node_a.py --count 5 --linger 30
uv run python tools/lacal_cli.py graph            # node_a가 연결을 유지하는 동안 실행, Graphviz 출력은 --dot
```
| 서버 | OWP | 관리 |
|---|---|---|
| A (`config/server_a.yaml`, `server_a_dds.yaml`) | 8765 | 8766 |
| B (`config/server_b_dds.yaml`) | 8775 | 8776 |

* 실제 무선 구간: `node_b`(모의 DMS) 대신 [DMS 무선 구간](dms_gateway.md)의 `node_dms`를 실행합니다.

## 실시간 모니터링
* **기록:** 모든 라우팅 단계(PUB, MSG 전달, DDS 송/수신, 오류, 연결/구독)가 타임스탬프가 붙은 트레이스 이벤트로 남습니다.
* **웹:** `http://127.0.0.1:8766/monitor`에서 시퀀스 형태 타임라인, 메시지별 빈도·간격·지터, 명령→응답 RTT를 볼 수 있습니다. `?admin=http://127.0.0.1:8766,http://127.0.0.1:8776`을 붙이면 두 서버를 합쳐 봅니다.
* **터미널:** `uv run python tools/lacal_cli.py --admin http://127.0.0.1:8766 trace`
* 이벤트 형식은 [트레이스 API](trace_api.md)에 정리했습니다.

## 그래프와 명령줄 도구
* pub/sub 그래프: `uv run python tools/lacal_cli.py graph [--dot]`, 웹 `http://127.0.0.1:8766/graph`. 형식은 [그래프 API](graph_api.md).
* `tools/lacal_cli.py`의 명령: `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub`
* 메시지 내용 보기: `uv run python tools/lacal_cli.py topic echo --topic ms.dms`
* 손으로 OWP 입력: `websocat --protocol owp ws://127.0.0.1:8765` 후 `INIT {...}`, `SUB`, `PUB`
* 최소 유효 메시지 만들기: `uv run python tools/json_skeleton.py <메시지명> --check`

## 공식 LA-CAL 시험 도구
* Open Arsenal la-cal-harness가 서버 밖에서 사양서 준수 여부를 확인합니다.
* 실행 방법과 최근 결과: [적합성 확인서](compliance.md) 6장, 7장
