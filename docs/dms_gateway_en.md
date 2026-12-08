# DMS over-the-air: gateway, IDL and EXI (trial stage)

> 한국어(메인): [dms_gateway.md](dms_gateway.md) · [README](../README_en.md)

* Basis: ICD 8.2.5 (DMS <-> DMS)
* Run: `nodes/node_dms.py` instead of `nodes/node_b.py` (the DMS mock) -> MA commands go out over a real DDS hop
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <address>]... [--transport udp|tcp]
```
* Decoding of received EXI: separate process ("Isolated receive decoding")
  * `--decoder-memory-mib`: memory limit (default 1024)
  * `--in-process-decode`: decode in-process

![DMS over-the-air structure](images/dms_over_the_air.svg)

*A command from the MA on system A crosses the over-the-air hop to the MA on system B. EXI received over the air is decoded in a separate, memory-capped worker process. Diagram labels are in Korean.*

## Gateway (`dms/gateway.py`)
| Side | Behavior |
|---|---|
| CAL side | Handles `MA_TxDataPayloadCommand`, `MA_MessagingSubscriptionSettingCommand`. Publishes `MA_RxDataPayload`, command status, `MA_MessagingSubscriptionStatus` at 1 Hz |
| Over-the-air send | Writes `MA_DataPayloadWrapper` (CDR, EXI payload) on message-name topics and `id_<SystemID>` topics (RELIABLE). SystemID as UserData on participants, writers, readers |
| Over-the-air receive | Removes duplicates between topic and SpecificDestination paths. Drops expired messages, name mismatches, XSD violations |

* Limits
  * No DDS-Security (mTLS): the cyclonedds package in use ships no security plugins
  * Subscription filters (UCI Query), `CommandState` UPDATE/CANCEL, `MA_DataDisseminationPlanMT` not implemented -> REJECTED on request
  * Message-name topic delivery confirmed only up to DDS retransmission -> reported as `SUCCESS_NO_EXPECTED_ACK`

## Isolated receive decoding (`dms/exi_worker.py`)
* Decoding: separate worker process (`IsolatedExiDecoder`)
  * Reason: exip trusts its input; data received over the air is untrusted
* Encoding: in-process (only our own messages, already XSD-validated)

| Protection | Behavior |
|---|---|
| **Crashes and hangs** | Worker dies or does not answer (5 s by default) -> only that message dropped with `ExiError`, fresh worker on the next call. Gateway keeps running |
| **Memory cap** | 1 GiB by default via Windows Job Object (`RLIMIT_AS` on Linux). Runaway allocation fails inside the worker, not across the whole PC |
| **Recycling** | Fresh worker every 10,000 decodes -> no accumulation of slow leaks |

* State: `IsolatedExiDecoder.stats` (decoded, rejected, crashes, timeouts, restarts, recycled)
* Worker start: about 2 s, building the grammars
* Tests: `tests/test_dms_exi_worker.py` (crash, hang, memory cap, recycling, identical results, corrupted input). Gateway tests use this path too

## IDL (`idl/MA_DataPayloadWrapper.idl`)
* OMG IDL 4.2 with XTypes annotations
* ICD names only the type and `EncodedPayload` -> other members follow the XSD mapping `MA_TxDataPayloadCommandMT` -> `MA_RxDataPayloadMT` (table in the file header)
* Regenerate the Python bindings: `uv run python tools/gen_idl.py` -> `dms/generated/`

## EXI codec (`dms/exi.py`, `native/exi/agra_exi.c`)
* Schema-informed EXI codec on [exip](https://sourceforge.net/projects/exip/) 0.5.4 (C) (64-bit DLL, called through ctypes)
* Applied ICD Table 8-31 settings: schema-informed, strict, no compression, no cookie, options in header, UUID, ScaledDecimal and DateTimeTable DTRs
* Grammars: built once at `ExiCodec` creation (about 2 s). Round trip then about 0.6 ms
  ```
  uv run python tools/build_exi.py --fetch      # fetch exip into third_party/ (first time), build, make schema EXI
  ```
* Compiler: `zig cc` from the `ziglang` dev dependency (`--cc` overrides). `third_party/`, `native/exi/build/` kept out of git
* exip 0.5.4 bug fixes and input bounds checks: applied at build time from `PATCHES` in `tools/build_exi.py`
  * String and binary lengths from the stream above the remaining input rejected before allocation (prevents huge allocations and leaks on corrupted input)
* DTRs: interpretations, as the ICD does not define them in detail
  * UUID: EXI String
  * ScaledDecimal: EXI Float truncated to the specified places. Truncation changes values (26 of 860 messages in the round trip, only latitude, longitude, azimuth)
  * `ExiCodec(dtr=False)` turns them off but departs from Table 8-31
* No datatypeRepresentationMap in the header -> both ends assumed to use the same settings
* Dictionary pre-population: not implemented, no format in the ICD

## exip: characteristics and limits (look here first when something goes wrong)

### Origin
* **EXIP** (Embeddable EXI Processor in C): open C library written 2010-2014 by Rumen Kyusakov at EISLAB, Luleå University of Technology (Sweden)
  * Distribution: [SourceForge](https://sourceforge.net/projects/exip/), BSD 3-Clause license
* Version 0.5.4 in use is the last release, **unmaintained since 2014** -> defects fixed by us through `PATCHES` in `tools/build_exi.py`
* Selection reasons: [EXI implementation survey](exi_survey_en.md#3-selection-and-reasons). Chosen knowing it is unmaintained

### Characteristics
| Characteristic | Details |
|---|---|
| **No XML parser** | `dms/exi.py` turns XML into line-based events for `native/exi/agra_exi.c`, and decoded events back into XML |
| **DLL inside the Python process** (ctypes) | A memory error or crash in exip affects the whole gateway or test process |
| **Trusts its input** | Table indices and lengths from the stream used unchecked. Paths found so far patched; unchecked paths may remain |
| **No overlapping calls on one handle** | Stream processing modifies the shared schema tables -> `ExiCodec` serializes calls with a lock |
| **No debug mode** | Debug mode prints errors and ends the process through `assert()` -> `EXIP_DEBUG` off in the build |
| **Restricted Character Sets never implemented** | Added by patch (see "Interoperability check") |
| **One byte per character in strings** | Cannot write non-ASCII characters as the standard requires -> values kept as UTF-8, written as code points (patched). QName parts such as names and URIs ASCII only (all of A-GRA is ASCII) |
| **No datatypeRepresentationMap in the header** | DTR settings agreed by both ends out of band |

### Known defects and applied patches (`PATCHES` in `tools/build_exi.py`)
| Defect | Symptom | Fix | ekrich/exip PR |
|---|---|---|---|
| Zeros in fractional seconds | Decoding: `.102` -> `.012` | Fixed | [#106](https://github.com/ekrich/exip/pull/106) |
| `xs:whiteSpace` facets (29 in A-GRA 6.0a) | Grammar generation failure | Ignored (irrelevant to EXI grammars) | - |
| Enumeration index advanced on every facet | Heap overrun | Advance only on enumerations | [#107](https://github.com/ekrich/exip/pull/107) |
| No range check on table indices from the stream | Out-of-bounds reads | Rejected as errors | [#109](https://github.com/ekrich/exip/pull/109) (enumerations), [#103](https://github.com/ekrich/exip/pull/103) (value tables, another contributor) |
| String and binary lengths allocated unchecked, leaked on failure | Tens of GB allocated and leaked on corrupted input -> `exip error 6` (memory allocation failure). PC slowdown, other programs crashing during tests | Lengths above the remaining input rejected before allocation, buffer freed on failure | [#110](https://github.com/ekrich/exip/pull/110), [#111](https://github.com/ekrich/exip/pull/111) |
| Restricted Character Sets not implemented (`TODO`) | Incompatible with other EXI implementations on all 860 messages | Implemented (`dms/exi_rcs.py`, `agra_rcs_*`); 860 messages pass in four directions | - |
| One extra byte always written on stream close | Streams ending on a byte boundary sent with one byte of stale buffer (81 of 860 messages) | Last byte written only when it holds bits | [#104](https://github.com/ekrich/exip/pull/104) |
| String-table misses added to shared tables, unreliable restore | Heap corruption under fuzzing | A miss in a strict schema-informed stream is rejected as invalid input | - |
| Integers with a negative lower bound added without sign | `xs:byte` -128 -> 4294967168 | Signed sum | - |
| Strings read and written byte by byte | Values with non-ASCII characters not exchangeable with other implementations | Values kept as UTF-8, written as code points with code-point lengths | - |
| Strict: second-level code (`xsi:type`) also in the type grammar after `xsi:type` | First event code of an element cast to a type with sub-types one bit longer | First event after `xsi:type` coded without the second level (EXI 1.0 8.5.4.4.2) | [#105](https://github.com/ekrich/exip/pull/105) |
| User schema without grammars beyond the built-in simple types freed on stream close, taken for the stream's own | Schema with only simple-typed global elements: second stream crashes with heap corruption (W3C test suite) | Only a schema the stream allocated freed (`ownSchema`) | [#108](https://github.com/ekrich/exip/pull/108) |

* PR column: upstream PR fixing the same defect (not merged). `-`: no PR (A-GRA-specific handling, or the design needs agreement first)
* DateTimeTable DTR hooks also in `PATCHES`. A feature addition, not a defect fix

### Corrupted-stream testing
**Purpose**
* Gateway: decodes EXI received over the air inside the same Python process
* Possible over the air: bit errors, truncated packets, defects or setting differences of the other implementation, deliberate tampering
* No integrity check in EXI -> rejecting corrupted data is the decoder's job. exip, however, assumes only valid data from a correct encoder

**Method**
* `test_corrupted_streams_do_not_break_the_codec` in `tests/test_dms_exi.py`: deliberately corrupted input (fuzzing)
* Two valid messages encoded to EXI -> corrupted 3,000 times with a fixed seed -> decoded. Three methods
  * truncating
  * flipping 1-4 bits
  * replacing everything after the first two bytes with random bytes
* Pass criteria: corrupted input ends in an error, valid messages still decode afterwards, no `exip error 6` (memory allocation failure)

* Defects this test found and how: [verification log, test and investigation history](VERIFY_LOG.md#시험과-조사-경과) (Korean)

### Troubleshooting by symptom
| Symptom | Check first |
|---|---|
| `exip error 6`, memory surge during tests, PC slowdown | Whether the DLL includes the length bound (rebuild with `uv run python tools/build_exi.py`). Whether corrupted input arrives |
| `grammar generation failed` | Regenerate the schema EXI files (`tools/build_exi.py`). If the schema changed, a new facet exip cannot handle |
| `EXI decoder process ended while decoding` or `timed out` in the log, crashes or timeouts rising in `IsolatedExiDecoder.stats` | exip crashed or hung inside the worker. Message dropped, worker restarts. Save the received data to reproduce |
| Gateway or test process exits suddenly without a message | Possible out-of-bounds access inside the DLL. Save the received data to reproduce, rerun the corrupted-stream test with several seeds |
| Another implementation cannot decode, or results differ | (1) compare with EXIficient (`uv run python tools/exi_interop.py`) (2) DTR settings (both ends must agree) (3) peer on the old exip encoding (`rcs=False`) (4) only EXIficient 1.0.7 fails: its grammar defect ([exi_survey_en.md](exi_survey_en.md#run-with-optional-members---corpus-rich)) |
| Odd results from several threads | All calls through the same `ExiCodec` (lock), no separate handles |
| A fixed defect returns on another PC | `native/exi/build/` is not in git -> whether that PC rebuilt it |

### Remaining risks and operating rules
* This repository builds exip 0.5.4 + `PATCHES`. exip changes go into `PATCHES` with a comment giving the reason
  * Original unmaintained since 2014. Fixes for the same defects submitted as PRs to the fork [ekrich/exip](https://github.com/ekrich/exip) (PR column above)
* After changing the decoder
  * Run the corrupted-stream test (`test_corrupted_streams_do_not_break_the_codec` in `tests/test_dms_exi.py`, 3,000 cases with a fixed seed)
  * Fixed-seed test covers only part of the input -> more cases with other seeds, watching memory use
* Data received over the air: decoded in a separate, memory-capped process ("Isolated receive decoding"). `--in-process-decode` turns this protection off

## Interoperability check with another EXI implementation (`tools/exi_interop.py`)
* **Current result** (2026-12-07, DTRs off)
  * **exip (C), EXIficient (Java), rexi (Rust) exchange all 860 A-GRA messages in all nine directions**
  * **Byte-identical output from the three encoders for all 860**
  * Implementation survey and selection reasons: [EXI implementation survey](exi_survey_en.md)
* **Why Restricted Character Sets are needed**
  * Standard: strings whose characters are limited by `xs:pattern` encoded as indices into that set. Not implemented in exip 0.5.4 (`TODO` in `streamEncode.c`, `streamDecode.c`), plain strings written instead
  * A-GRA schema: 173 `xs:pattern` facets (156 distinct patterns). `SchemaVersion` in every message header among them -> without them every message incompatible
  * How the current result was reached: [verification log](VERIFY_LOG.md#시험과-조사-경과) (Korean)
* **Restricted Character Set implementation**
  * `dms/exi_rcs.py`: set derived per schema pattern (EXIficient's rules)
    * Collects every character the pattern can match, ordered by code point
    * No set: open-ended expression (`.`, a negated class, `\d`, `\w`, `\p{..}`, ...), more than 255 characters, or nothing collected
  * `tests/test_exi_rcs.py`: all 156 patterns compared with EXIficient's `EXIRegularExpression` (`tools/exificient/RcsDump.java`)
  * C side: `agra_rcs_*` in `native/exi/agra_exi.c`; `PATCHES` in `tools/build_exi.py` add the calls to exip
    * A restriction inherits its base type's set, uses its own pattern if it has one, unites the sets of several patterns (3 places in A-GRA)
  * `ExiCodec(rcs=False)`: reproduces the old, non-conforming exip encoding. Streams made the old way incompatible with the new standard encoding
* **Automated tests**
  * `tests/test_exi_interop.py`: with whichever references are set up (EXIficient, rexi), all 860 messages in every direction plus byte equality; skipped when neither is
  * `tests/test_exi_rcs.py`: without Java, bytes and content must match EXIficient-encoded fixtures (`tests/fixtures/exificient/`, 5 messages)
* **Running it again:** `uv run python tools/exi_interop.py [--impls cjr]`. JDK, EXIficient, Rust and rexi setup in [EXI implementation survey section 6](exi_survey_en.md#6-running-it-again)
  * Bridges: `tools/exificient/ExiBridge.java` (Java), `tools/rexi_bridge/` (Rust). Whole folders with the same grammar XSD (`grammar_xsd`) and settings (strict, bit-packed, options in header, no cookie)
* **Original IDL:** the A-GRA ICD gives only the name `MA_DataPayloadWrapper` and the `EncodedPayload` field
  * No IDL file in any of the 25 Open Arsenal repositories (file-name search, 2026-12-07) -> still nothing to compare against

## Limits
* Compatibility with other EXI implementations: verified only against EXIficient and rexi with DTRs off
  * DateTimeTable DTR specific to the ICD, absent from both
  * Interoperability with the original IDL: not verified, no original to compare against
* All 2,580 documents with optional members: byte-identical with rexi. 119 differ from EXIficient 1.0.7 (EXIficient's grammar defect, [exi_survey_en.md](exi_survey_en.md#run-with-optional-members---corpus-rich))
* No integrity check in EXI -> a corrupted stream can still decode; validate the result against the XSD
* Non-strict streams and QNames outside the schema rejected
