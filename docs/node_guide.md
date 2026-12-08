# 노드 만들기: 내 서비스를 LA-CAL 서버에 붙이기

> English: [node_guide_en.md](node_guide_en.md) · [README](../README.md)

**서버 설정에 서비스를 등록하고, WebSocket(`owp`)으로 `INIT` → `SUB`/`PUB` 하면 A-GRA 메시지를 OMS JSON으로 주고받음. 노드 언어는 무관**

```mermaid
flowchart LR
    S1["1 서버 받기·실행<br/>uv sync"] --> S2["2 서비스 등록<br/>config/*.yaml services"]
    S2 --> S3["3 메시지 만들기<br/>json_skeleton.py"]
    S3 --> S4["4 노드 작성<br/>Python LaCalClient<br/>또는 WebSocket owp"]
    S4 --> S5["5 확인<br/>graph · topic echo"]
```

| 단계 | 할 일 | 결과 |
|---|---|---|
| 1 | 저장소 받기, `uv sync`, 서버 실행 | `ws://<호스트>:8765` 대기 |
| 2 | 서버 설정 `services:`에 서비스 이름·UUID 추가 후 서버 재시작 | `INIT` 허용 |
| 3 | 보낼 메시지의 최소 JSON 생성 | XSD 검증을 통과하는 틀 |
| 4 | 노드 작성: 접속 → 구독 → 발행 | 메시지 송수신 |
| 5 | 그래프·토픽 내용으로 확인 | 서비스·토픽 연결 확인 |

## 1. 서버 받기와 실행
- 준비: [uv](https://docs.astral.sh/uv/)만 필요(Python 3.12.10은 uv가 받음)
```
git clone https://github.com/Kimbyung-wook/agra_lacal.git
cd agra_lacal
uv sync
uv run python -m server --config config/server_a.yaml
```
- 서버만 쓸 때 필요한 폴더: `server/`, `schema/`, `config/`. Python 노드는 `client/`만 추가
- EXI 코덱 빌드 불필요(DMS 무선 구간 전용). `scripts/setup.ps1`을 쓰면 `-SkipExi`
- 다른 PC의 노드가 접속하려면
  - 설정의 `listen.host`를 `0.0.0.0`(또는 서버 PC 주소)으로 변경
  - 방화벽에서 OWP 포트(기본 8765) 허용
- 서버 2대 이상(DDS 연결): [실행과 모니터링](running.md)

## 2. 서비스 등록
- 서버는 설정에 있는 `service_id`만 받음(`accept_unknown_services: false`). 없으면 `-ERR Unsupported-Service`
- 서버 설정(예: `config/server_a.yaml`)의 `services:`에 추가 후 서버 재시작
```yaml
services:
  my_node:                                   # INIT의 service_id
    service: 2f6c1a8e-0000-4000-8000-000000000001   # 새 UUID: uv run python -c "import uuid; print(uuid.uuid4())"
    declared:                                # 선택: 그래프의 "선언 vs 실제" 비교용
      pub: [MA_MessagingSubscriptionStatus@test.hello]
      sub: [MA_MessagingSubscriptionStatus@test.hello]
```
- 토픽 규칙(같은 설정 파일)

| 설정 | 의미 | 어기면 |
|---|---|---|
| `allowed_topics` | 쓸 수 있는 토픽 패턴(예: `ms.*`, `ma.*`, `test.*`) | `-ERR Illegal-State topic ... is not allowed` |
| `topic_messages` | 토픽별 허용 메시지 목록. 목록에 없는 토픽은 모든 메시지 허용 | `-ERR Illegal-State ... is not allowed on topic ...` |

- 시험용으로는 이미 등록된 `test_client` 서비스와 `test.*` 토픽을 그대로 써도 됨

## 3. 메시지 만들기
- 최소 유효 JSON: `uv run python tools/json_skeleton.py <메시지명> --check`
- 형식: 최상위 키가 메시지 이름(XSD 전역 요소), 값은 OMS JSON
- 모든 A-GRA 메시지의 공통 머리

| 필드 | 값 |
|---|---|
| `SecurityInformation` | 예: `{"Classification": "U", "OwnerProducer": [{"GovernmentIdentifier": "USA"}]}` |
| `MessageHeader.SystemID.UUID` | `INFO`의 `uuids.system`(Python: `client.system_uuid`) |
| `MessageHeader.Timestamp` | UTC ISO 8601(예: `2026-12-08T00:00:00.000000Z`) |
| `MessageHeader.SchemaVersion` | `006.0.ASK` |
| `MessageHeader.Mode` | 예: `LIVE` |
| `MessageData` | 메시지 본문 |

- Python: `client`의 `uci_message(이름, system_uuid, MessageData)`가 머리를 채움
- 서버가 모든 `PUB`를 XSD로 검증. 위반 시 `-ERR Invalid-Message`(위반 위치 포함)
- QoS 지정 불필요: XSD 주석(`UCI_PRIMITIVE`)으로 서버가 결정

## 4. 노드 작성

### Python (`client/`)
- 예제: [`examples/hello_node.py`](../examples/hello_node.py). 서버 실행 중에 저장소 루트에서 `uv run python examples/hello_node.py`
  - 옵션: `--url`(기본 `ws://127.0.0.1:8765`), `--service`(기본 `test_client`)
  - 자동 시험(`tests/test_examples.py`)이 시험 서버로 실행, 아래 코드와 파일이 같은지도 확인
```python
"""hello_node: minimal LA-CAL node. Publishes one message on a topic and receives it back.

Run from the repository root while a CAL Server is running:
    uv run python examples/hello_node.py [--url ws://127.0.0.1:8765] [--service test_client]
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # folder that contains client/

from client import LaCalClient, uci_message  # noqa: E402

TOPIC = "test.hello"                        # must match allowed_topics in the server config
MESSAGE = "MA_MessagingSubscriptionStatus"  # any A-GRA message allowed on the topic


async def run(url: str, service: str, topic: str = TOPIC) -> list[str]:
    received: list[str] = []
    got = asyncio.Event()

    def on_message(name: str, msg: dict) -> None:
        print("received", name)
        received.append(name)
        got.set()

    async with LaCalClient(url, service) as client:  # service must be listed under services:
        print("connected, system", client.system_uuid)
        await client.subscribe(MESSAGE, topic, on_message)
        await client.publish(topic, uci_message(MESSAGE, client.system_uuid, {}))
        await asyncio.wait_for(got.wait(), timeout=5)
    return received


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ws://127.0.0.1:8765")
    ap.add_argument("--service", default="test_client")
    args = ap.parse_args()
    asyncio.run(run(args.url, args.service))


if __name__ == "__main__":
    main()
```
- 정상 출력: `connected, system 8159a223-...` 다음 `received MA_MessagingSubscriptionStatus`
- 다른 저장소에서 쓰기: `client/` 폴더(4개 파일)만 복사 + `websockets` 설치. 서버 코드 불필요(자동 시험으로 확인)

| API | 동작 |
|---|---|
| `LaCalClient(url, service_id, verbose=True)` | 접속 정보. `async with`로 `connect()`·`close()` |
| `await subscribe(메시지명, 토픽, 콜백, group=None)` | 구독, 구독 ID 반환. 콜백 `(메시지명, OMS JSON dict)`, 동기·`async` 모두 가능 |
| `await publish(토픽, 메시지 dict)` | 발행 |
| `await unsubscribe(구독 ID)` | 구독 해제 |
| `system_uuid`, `service_uuid`, `info` | 서버가 `INFO`로 알려 준 값 |
| `uci_message(이름, system_uuid, MessageData)` | 공통 머리를 채운 메시지(`client/messages.py`) |
| `CalError(code, detail)` | `verbose=True`면 해당 호출에서 예외. `False`면 `client.errors`에 쌓임 |

- 더 큰 예: `nodes/node_a.py`(명령 발행·상태 구독), `nodes/node_b.py`(명령 처리·주기 발행)

### 다른 언어 (WebSocket 직접)
- WebSocket 연결, 하위 프로토콜 `owp`, 텍스트 프레임 하나에 연산 하나
- 첫 연산은 반드시 `INIT`. 마지막 필드(JSON)는 프레임의 나머지 전체

| 방향 | 프레임 | 뜻 |
|---|---|---|
| 노드 → 서버 | `INIT {"versions":["1.0"],"schema":"006.0.ASK","service_id":"<이름>","verbose":true}` | 접속 |
| 노드 → 서버 | `SUB <구독ID> <메시지명> <토픽> [그룹]` | 구독 |
| 노드 → 서버 | `UNSUB <구독ID>` | 구독 해제 |
| 노드 → 서버 | `PUB <토픽> <OMS JSON>` | 발행 |
| 서버 → 노드 | `+OK` / `-ERR <코드> <설명>` | 연산 결과(`verbose:true`일 때 연산마다 순서대로) |
| 서버 → 노드 | `INFO {...}` | 서버 ID, `uuids.system`, `uuids.service` 등 |
| 서버 → 노드 | `MSG <구독ID> <OMS JSON>` | 구독한 메시지 도착 |

- 실제 주고받은 예(`>>` 노드, `<<` 서버, JSON 일부 생략)
```
>> INIT {"versions":["1.0"],"schema":"006.0.ASK","service_id":"test_client","verbose":true}
<< +OK
<< INFO {"version":"1.0","server_id":"calsrv-a","uuids":{"system":"8159a223-...","service":"8692549c-..."},...}
>> SUB s1 MA_MessagingSubscriptionStatus test.hello
<< +OK
>> PUB test.hello {"MA_MessagingSubscriptionStatus":{"SecurityInformation":{...},"MessageHeader":{...},"MessageData":{}}}
<< MSG s1 {"MA_MessagingSubscriptionStatus":{...}}
<< +OK
```
- 손으로 시험: `websocat --protocol owp ws://127.0.0.1:8765` 후 위 프레임 입력
- 규격 해석과 구간별 형식: [규격과 전송 형태](protocol.md)

## 5. 확인
| 보고 싶은 것 | 방법 |
|---|---|
| 서비스·토픽 연결 | `uv run python tools/lacal_cli.py graph`, 웹 `http://127.0.0.1:8766/graph` |
| 토픽에 흐르는 메시지 내용 | `uv run python tools/lacal_cli.py topic echo --topic test.hello` |
| 메시지별 지연 | `http://127.0.0.1:8766/monitor` |
| 관리 API 직접 사용 | [그래프 API](graph_api.md), [트레이스 API](trace_api.md) |

## 오류별 대처
| 응답 | 원인 | 대처 |
|---|---|---|
| `-ERR Unsupported-Service <이름>` | 설정 `services:`에 없는 `service_id` | 2단계 등록 후 서버 재시작 |
| `-ERR Unsupported-Schema` / `Unsupported-Version` | `INIT`의 `schema`·`versions`가 서버와 다름 | `"006.0.ASK"`, `["1.0"]` |
| `-ERR Illegal-State topic ... is not allowed` | `allowed_topics`에 없는 토픽 | 토픽 이름 변경 또는 설정 추가 |
| `-ERR Illegal-State ... is not allowed on topic ...` | `topic_messages`에 묶인 토픽에 목록 밖 메시지 | 다른 토픽 사용 또는 목록 추가 |
| `-ERR Illegal-State` (INIT 관련) | 첫 연산이 `INIT`가 아님, `INIT` 두 번 | 접속 직후 `INIT` 한 번 |
| `-ERR Invalid-Message ...` | XSD 위반(필수 필드 누락 등) | `json_skeleton.py --check`로 틀 다시 생성 |
| `-ERR Illegal-Argument` | 프레임 형식 오류(필드 수, JSON, 이름에 허용 안 된 문자) | 위 프레임 표 형식 확인 |
| `-ERR Illegal-Operation` | 모르는 연산 이름 | `INIT`, `SUB`, `UNSUB`, `PUB`만 사용 |
| 접속 자체 실패 | 서버 미실행, `listen.host`가 `127.0.0.1`인데 다른 PC에서 접속, 방화벽 | 1단계 확인 |
