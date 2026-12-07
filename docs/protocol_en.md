# Protocol and wire formats

> 한국어(메인): [protocol.md](protocol.md) · New here? Start with the [README](../README_en.md)

## Why LA-CAL
* A-GRA (ICD 3.3, 11) requires the OMS CAL/ASB onboard (MS, VI, MA L2) but leaves the CAL implementation, serialization and ASB open.
* OMS (OMSC-STD-001 6.5.2) defines two CAL families. The Language-Agnostic CAL is the official way to use languages such as Python. It is optional for a Platform and does not replace the C++/Java CALs.
* Version note: the A-GRA ICD references OMS v2.3, while the LA-CAL spec used here comes from the OMS v2.5 document set.
* Implemented against: OMSC-SPC-013 RevB, OWP 1.0, A-GRA 6.0a message set (`A-GRA_MessageDefinitions_v6_0_a.xsd`, schema version `006.0.ASK`).

## What is on the wire
| Hop | Format |
|---|---|
| Client ⇄ CAL Server | WebSocket text frames. OWP operations `INIT/PUB/SUB/UNSUB` and `INFO/MSG/+OK/-ERR`. Messages are **OMS JSON** (spec 6.1) |
| Inside the server | OMS JSON → XML (content-model order, `$type`→`xsi:type`, UUID → hexBinary) → **XSD validation** (lxml). Invalid messages get `-ERR Invalid-Message` |
| CAL Server ⇄ CAL Server | DDS/RTPS carrying a **CDR binary** `lacal::CalEnvelope {message_name, cal_topic, src_system, src_service, server_id, encoding, sequence<octet> payload}`. The payload is canonical OMS JSON (encoding 1). DDS topics are `cal/r/<topic>` (RELIABLE) and `cal/b/<topic>` (BEST_EFFORT), chosen by UCI primitive as in MS L1 Volume 1.2.5.5. UserData QoS carries the SystemID UUID |
| `EncodedPayload` inside `MA_TxDataPayloadCommand`/`MA_RxDataPayload` | UTF-8 XML of the inner UCI message as hexBinary (MS L1 Volume, L1 boundary) |

The design uses one generic envelope instead of per-message IDL:
- The CAL spec leaves the ASB format open.
- New or extended messages need no regeneration (MA-L2-002).
- It mirrors the A-GRA L1 `MA_DataPayloadWrapper`.

## Server configuration (Network Configuration)
`config/*.yaml` sets the services (UUIDs), allowed topics (`allowed_topics`), per-topic messages (`topic_messages`) and the backend. See [guide section 5](guide_en.md#5-common-tasks).

## Interpretations and known limits
* **Field splitting:** OWP splits fields on spaces and tabs, but JSON can contain spaces. The last field of `INIT`, `PUB` and `MSG` is therefore read as "the rest of the frame".
* **INIT failures:** the server sends `-ERR` and then closes with code 1008 ("fail the connection").
* **Per-topic messages:** topics bound in `topic_messages` reject PUB/SUB of unlisted messages with `-ERR Illegal-State` (the Network Configuration defines valid CAL Topics, LACAL-000008/009). Unbound topics (`test.*` etc.) accept any schema message.
* **Characters XML cannot hold:** values with control characters or NUL are rejected with `-ERR Invalid-Message` (LACAL-000006).
* **Subscription groups:** they are balanced per server. Groups whose members sit on different servers each receive the message once per server (cross-server coordination is future work).
* **Payload encoding:** the server-to-server `CalEnvelope` uses only OMS JSON (`encoding` 3 is not implemented). EXI is used only on the DMS gateway's over-the-air hop. DDS-Security (mTLS) is not implemented yet.
* **Decimals:** `xs:decimal` values are mapped through Python floats. The A-GRA schema uses `double`/`int` types in practice.
* **Windows:** the server uses the Selector event loop. The Proactor loop stops listening after a single aborted accept (WinError 64).
* **DDS threading:** DDS readers are served by a WaitSet thread, not listeners. Python listeners deadlock against `DataWriter.write()` because of the GIL and Cyclone's internal locks.
