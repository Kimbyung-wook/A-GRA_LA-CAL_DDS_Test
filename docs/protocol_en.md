# Protocol and wire formats

> 한국어(메인): [protocol.md](protocol.md) · [README](../README_en.md)

## Why LA-CAL
* A-GRA (ICD 3.3, 11): requires the OMS CAL/ASB onboard (MS, VI, MA L2)
  * CAL implementation, serialization and ASB left open
* OMS (OMSC-STD-001 6.5.2): defines two CAL families
  * Language-Agnostic CAL = official path for languages such as Python
  * Optional for a Platform; does not replace the C++/Java CALs
* Version: A-GRA ICD references OMS v2.3; the LA-CAL spec used here is from the OMS v2.5 document set
* Implemented against: OMSC-SPC-013 RevB, OWP 1.0, A-GRA 6.0a message set (`A-GRA_MessageDefinitions_v6_0_a.xsd`, schema version `006.0.ASK`)

## What is on the wire
| Hop | Format |
|---|---|
| Client ⇄ CAL Server | WebSocket text frames. OWP operations `INIT/PUB/SUB/UNSUB`, `INFO/MSG/+OK/-ERR`. Messages in **OMS JSON** (spec 6.1) |
| Inside the server | OMS JSON → XML (content-model order, `$type`→`xsi:type`, UUID → hexBinary) → **XSD validation** (lxml). Invalid: `-ERR Invalid-Message` |
| CAL Server ⇄ CAL Server | DDS/RTPS carrying a **CDR binary** `lacal::CalEnvelope {message_name, cal_topic, src_system, src_service, server_id, encoding, sequence<octet> payload}`. Payload: canonical OMS JSON (encoding 1). DDS topics `cal/r/<topic>` (RELIABLE) / `cal/b/<topic>` (BEST_EFFORT), chosen by UCI primitive per MS L1 Volume 1.2.5.5. SystemID UUID in UserData QoS |
| `EncodedPayload` inside `MA_TxDataPayloadCommand`/`MA_RxDataPayload` | UTF-8 XML of the inner UCI message as hexBinary (MS L1 Volume, L1 boundary) |

One generic envelope instead of per-message IDL:
- CAL spec leaves the ASB format open
- New or extended messages need no regeneration (MA-L2-002)
- Mirrors the A-GRA L1 `MA_DataPayloadWrapper`

## Server configuration (Network Configuration)
* File: `config/*.yaml`
* Settings: services (UUIDs), allowed topics (`allowed_topics`), per-topic messages (`topic_messages`), backend
* How to use: [guide section 5](guide_en.md#5-common-tasks)

## Interpretations and known limits
| Item | Interpretation / limit |
|---|---|
| **Field splitting** | OWP splits fields on spaces and tabs; JSON can contain spaces → last field of `INIT`, `PUB`, `MSG` read as "the rest of the frame" |
| **INIT failures** | `-ERR`, then close with code 1008 ("fail the connection") |
| **Per-topic messages** | Topics bound in `topic_messages`: PUB/SUB of unlisted messages rejected with `-ERR Illegal-State` (the Network Configuration defines valid CAL Topics, LACAL-000008/009). Unbound topics (`test.*` etc.): any schema message accepted |
| **Characters XML cannot hold** | Values with control characters or NUL rejected with `-ERR Invalid-Message` (LACAL-000006) |
| **Subscription groups** | Balanced per server. Members on different servers: one delivery per server (cross-server coordination is future work) |
| **Payload encoding** | Server-to-server `CalEnvelope` uses OMS JSON only (`encoding` 3 not implemented). EXI only on the DMS gateway's over-the-air hop. DDS-Security (mTLS) not implemented |
| **Decimals** | `xs:decimal` values mapped through Python floats. A-GRA schema uses only `double`/`int` types in practice |
| **Windows** | Server uses the Selector event loop. Default Proactor loop stops listening after a single aborted accept (WinError 64) |
| **DDS threading** | DDS readers served by a WaitSet thread, not listeners. Python listeners deadlock against `DataWriter.write()` (GIL + Cyclone internal locks) |
