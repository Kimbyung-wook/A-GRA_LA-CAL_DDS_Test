# DMS over-the-air: gateway, IDL and EXI (trial stage)

> 한국어(메인): [dms_gateway.md](dms_gateway.md) · New here? Start with the [README](../README_en.md)

An implementation of ICD 8.2.5 (DMS <-> DMS). Run `nodes/node_dms.py` instead of `nodes/node_b.py` (the DMS mock) and MA commands go out over a real DDS hop.
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <address>]... [--transport udp|tcp]
```

## Gateway (`dms/gateway.py`)
* On the CAL side it handles `MA_TxDataPayloadCommand` and `MA_MessagingSubscriptionSettingCommand` and publishes `MA_RxDataPayload`, command status and `MA_MessagingSubscriptionStatus` at 1 Hz.
* Over the air it writes `MA_DataPayloadWrapper` (CDR, EXI payload) on the message-name topics and on `id_<SystemID>` topics (RELIABLE), with the SystemID as UserData on participants, writers and readers.
* On receive it removes duplicates between the topic and SpecificDestination paths and drops expired messages, name mismatches and XSD violations.
* Limits: DDS-Security (mTLS) is not applied because the cyclonedds package in use ships no security plugins. Subscription filters (UCI Query), `CommandState` UPDATE/CANCEL and `MA_DataDisseminationPlanMT` are not implemented; such requests get REJECTED. Message-name topic delivery is confirmed only up to DDS retransmission, so it is reported as `SUCCESS_NO_EXPECTED_ACK`.

## IDL (`idl/MA_DataPayloadWrapper.idl`)
* OMG IDL 4.2 with XTypes annotations. The ICD names only the type and `EncodedPayload`; the other members follow the XSD mapping `MA_TxDataPayloadCommandMT` -> `MA_RxDataPayloadMT` (table in the file header).
* Regenerate the Python bindings: `uv run python tools/gen_idl.py` -> `dms/generated/`

## EXI codec (`dms/exi.py`, `native/exi/agra_exi.c`)
* Schema-informed EXI codec on [exip](https://sourceforge.net/projects/exip/) 0.5.4 (C), a 64-bit DLL called through ctypes.
* Applies these ICD Table 8-31 settings: schema-informed, strict, no compression, no cookie, options in header, and the UUID, ScaledDecimal and DateTimeTable DTRs.
* Grammars are built once when `ExiCodec` is created (about 2 s); a round trip then takes about 0.6 ms.
  ```
  uv run python tools/build_exi.py --fetch      # fetch exip into third_party/ (first time), build, make schema EXI
  ```
* The compiler is `zig cc` from the `ziglang` dev dependency (`--cc` overrides it). `third_party/` and `native/exi/build/` stay out of git.
* Bug fixes and input bounds checks for exip 0.5.4 are applied at build time from `PATCHES` in `tools/build_exi.py`.
  * Lengths of strings and binaries read from the stream are checked against the remaining input before allocation. Corrupted input previously caused multi-GB allocations that leaked, so a later `ExiCodec` in the same process intermittently failed grammar generation with `exip error 6` (memory allocation failure); fixed 2026-12-07.
* The ICD does not define the DTRs in detail, so these are interpretations: UUID is an EXI String, ScaledDecimal is an EXI Float truncated to the specified places.
  Truncation changes values (in the 860-message round trip 26 messages differ, only in latitude, longitude and azimuth). `ExiCodec(dtr=False)` turns the DTRs off but departs from Table 8-31.
* The header carries no datatypeRepresentationMap, so both ends must use the same settings. Dictionary pre-population is not implemented because the ICD gives no format for it.

## Limits
* Interoperability with other EXI implementations and with the original IDL is not verified (neither could be obtained for comparison).
* EXI has no integrity check, so a corrupted stream can still decode: validate the result against the XSD. Non-strict streams and QNames outside the schema are rejected.
