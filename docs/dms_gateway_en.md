# DMS over-the-air: gateway, IDL and EXI (trial stage)

> 한국어(메인): [dms_gateway.md](dms_gateway.md) · [README](../README_en.md)

* Basis: ICD 8.2.5 (DMS <-> DMS)
* Run: with `nodes/node_dms.py` instead of `nodes/node_b.py` (the DMS mock), MA commands go out over a real DDS hop.
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <address>]... [--transport udp|tcp]
```
* EXI received over the air is decoded in a separate process (see "Isolated receive decoding"). Set its memory limit with `--decoder-memory-mib` (default 1024), or decode in-process with `--in-process-decode`.

![DMS over-the-air structure](images/dms_over_the_air.svg)

*A command from the MA on system A crosses the over-the-air hop to the MA on system B. EXI received over the air is decoded in a separate, memory-capped worker process. Diagram labels are in Korean.*

## Gateway (`dms/gateway.py`)
* On the CAL side it handles `MA_TxDataPayloadCommand` and `MA_MessagingSubscriptionSettingCommand` and publishes `MA_RxDataPayload`, command status and `MA_MessagingSubscriptionStatus` at 1 Hz.
* Over the air it writes `MA_DataPayloadWrapper` (CDR, EXI payload) on the message-name topics and on `id_<SystemID>` topics (RELIABLE), with the SystemID as UserData on participants, writers and readers.
* On receive it removes duplicates between the topic and SpecificDestination paths and drops expired messages, name mismatches and XSD violations.
* Limits: DDS-Security (mTLS) is not applied because the cyclonedds package in use ships no security plugins. Subscription filters (UCI Query), `CommandState` UPDATE/CANCEL and `MA_DataDisseminationPlanMT` are not implemented; such requests get REJECTED. Message-name topic delivery is confirmed only up to DDS retransmission, so it is reported as `SUCCESS_NO_EXPECTED_ACK`.

## Isolated receive decoding (`dms/exi_worker.py`)
* exip trusts its input, so untrusted data received over the air is decoded in a separate worker process (`IsolatedExiDecoder`), not in the gateway process. Encoding stays in-process because it only handles our own messages that already passed XSD validation.
* **Crashes and hangs:** if the worker dies or does not answer (5 s by default), only that message is dropped with an `ExiError`, and the next call starts a fresh worker. The gateway keeps running.
* **Memory cap:** the worker's memory is limited to 1 GiB by default with a Windows Job Object (`RLIMIT_AS` on Linux). A runaway allocation fails inside the worker instead of spreading to the whole PC.
* **Recycling:** the worker is restarted every 10,000 decodes, so slow leaks cannot accumulate.
* `IsolatedExiDecoder.stats` (decoded, rejected, crashes, timeouts, restarts, recycled) shows its state. A worker takes about 2 s to start because it builds the grammars.
* Tests: `tests/test_dms_exi_worker.py` (crash, hang, memory cap, recycling, identical results, corrupted input); the gateway tests use this path too.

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

## exip: characteristics and limits (look here first when something goes wrong)

### Origin
* **EXIP** (Embeddable EXI Processor in C) is an open C library written in 2010-2014 by Rumen Kyusakov at EISLAB, Luleå University of Technology (Sweden). It is distributed on [SourceForge](https://sourceforge.net/projects/exip/) under the BSD 3-Clause license.
* Version 0.5.4, which we use, is the last release; **it has not been maintained since 2014.** We fix defects ourselves through `PATCHES` in `tools/build_exi.py`.
* On 2026-11-08 Java (EXIficient) and C (exip) were compared as EXI implementations, and exip was chosen because Java is rarely used here. The lack of maintenance was a known risk at that time.

### Characteristics
* **No XML parser.** `dms/exi.py` turns XML into line-based events for `native/exi/agra_exi.c` and turns decoded events back into XML.
* **Runs inside the Python process** as a DLL (ctypes). A memory error or crash in exip affects the whole gateway or test process.
* **Trusts its input.** Table indices and lengths read from the stream are used unchecked. The paths found so far are patched, but unchecked paths may remain.
* **No overlapping calls on one handle.** Stream processing modifies the shared schema tables, so `ExiCodec` serializes calls with a lock.
* **No debug mode.** exip's debug mode prints errors and ends the process through `assert()`, so the build turns `EXIP_DEBUG` off.
* **Restricted Character Sets were never implemented.** Added by patch on 2026-12-07 (see "Interoperability check").
* **Strings hold one byte per character.** On its own exip cannot write non-ASCII characters as the standard requires, so values are kept as UTF-8 and written to the stream as code points (patched 2026-12-07). QName parts such as names and URIs handle ASCII only (all of A-GRA is ASCII).
* **Cannot write a datatypeRepresentationMap** in the header, so both ends must agree on the DTR settings out of band.

### Known defects and applied patches (`PATCHES` in `tools/build_exi.py`)
| Defect | Symptom | Fix |
|---|---|---|
| Zeros in fractional seconds | Decoding turns `.102` into `.012` | Fixed |
| `xs:whiteSpace` facets (29 in A-GRA 6.0a) | Grammar generation fails | Ignored (irrelevant to EXI grammars) |
| Enumeration index advanced on every facet | Heap overrun | Advance only on enumerations |
| No range check on table indices from the stream | Out-of-bounds reads | Rejected as errors |
| String and binary lengths allocated unchecked and leaked on failure | Corrupted input allocated tens of GB and leaked, then `exip error 6` (memory allocation failure); the PC slowed down and other programs crashed during tests | Lengths above the remaining input rejected before allocation, buffer freed on failure (2026-12-07) |
| Restricted Character Sets not implemented (`TODO`) | Incompatible with other EXI implementations on all 860 messages (found with EXIficient, 2026-12-07) | Implemented (`dms/exi_rcs.py`, `agra_rcs_*`); 860 messages pass in four directions |
| Closing a stream always wrote one more byte | Streams ending on a byte boundary carried one byte of stale buffer content over the air (81 of 860 messages) | The last byte is written only when it holds bits |
| String-table misses add to shared tables and restoring them is unreliable | Heap corruption under fuzzing | A miss in a strict schema-informed stream is rejected as invalid input |
| Integers with a negative lower bound added without sign | `xs:byte` -128 decoded as 4294967168 | Signed sum (2026-12-07) |
| Strings read and written byte by byte | Values with non-ASCII characters could not be exchanged with other implementations | Values kept as UTF-8, written as code points with code-point lengths (2026-12-07) |
| Strict: second-level code (`xsi:type`) also in the type grammar used after `xsi:type` | The first event code of an element cast to a type with sub-types was one bit longer | The first event after `xsi:type` is coded without the second level (EXI 1.0 8.5.4.4.2, 2026-12-07) |
| A schema without grammars beyond the built-in simple types was freed on close, taken for the stream's own | With only simple-typed global elements, the second stream crashed with heap corruption (W3C test suite) | Only a schema the stream allocated is freed (`ownSchema`, 2026-12-08) |

The DateTimeTable DTR hooks also live in `PATCHES`; they add a feature rather than fix a defect.

### Corrupted-stream testing and how the defects were found
**Purpose**
* The gateway decodes EXI data received over the air inside the same Python process.
* Over the air the data may carry bit errors, truncated packets, defects or setting differences of the other implementation, or deliberate tampering.
* EXI has no integrity check, so the decoder must reject corrupted data, while exip assumes it only ever sees valid data from a correct encoder.

**Method**
* `test_corrupted_streams_do_not_break_the_codec` in `tests/test_dms_exi.py` deliberately produces corrupted input (fuzzing). It was written with the EXI codec on 2026-11-08.
* It encodes two valid messages and corrupts them 3,000 times with a fixed seed before decoding. There are three methods:
  * truncating
  * flipping 1-4 bits
  * replacing everything after the first two bytes with random bytes
* Corrupted input must end in an error, and valid messages must still decode afterwards.

**Defects found**
| Found | Defect | How it showed up | Impact |
|---|---|---|---|
| 2026-11-08 | Table indices from the stream used without range checks; heap corruption while handling string-table misses | The process crashed during fuzzing | One corrupted message killed the whole program. After patching, about 15,000 cases ran without a crash |
| 2026-12-07 | String and binary lengths allocated unchecked and not freed on failure | During a documentation check (`/doc-sync`) one full test run in four ended `71 passed, 50 errors`. The EXI tests alone passed, so a separate session investigated and measured the process commit growing from 0.23 GiB to 77.97 GiB after 3,000 fuzz cases | See below |

**Impact of the 2026-12-07 leak**
* **Test failures:** the next `ExiCodec` created in the same process (`tests/test_dms_gateway.py`) failed with `exip error 6` for lack of memory, and the 50 tests using it errored. Whether it failed depended on the free memory of the PC, so it looked intermittent.
* **The whole PC:** while the tests ran, the system commit limit was exhausted and the PC slowed down. Other programs on the same PC also ended abnormally (thread stack overflow and `MemoryError` were seen twice).
* **Scope:** the memory came back when the test process ended. Demos and operation exchange only valid data from our own encoder, so the leak did not occur there.
* **Risk avoided:** had corrupted data kept arriving over the air, the gateway process would have accumulated memory until it stopped.
* **Why it was missed:** the November test checked only that the program did not crash, not memory growth. The test now fails on `exip error 6`, and memory use is watched whenever the decoder changes.

### Troubleshooting by symptom
| Symptom | Check first |
|---|---|
| `exip error 6`, memory surge during tests, the PC slows down | Whether the DLL includes the length bound (rebuild with `uv run python tools/build_exi.py`), and whether corrupted input arrives |
| `grammar generation failed` | Regenerate the schema EXI files (`tools/build_exi.py`). If the schema changed, look for a new facet exip cannot handle |
| `EXI decoder process ended while decoding` or `timed out` in the log, crashes or timeouts rising in `IsolatedExiDecoder.stats` | exip crashed or hung inside the worker. The message was dropped and the worker restarts. Save the received data to reproduce it |
| The gateway or test process exits suddenly without a message | A possible out-of-bounds access inside the DLL. Save the received data to reproduce it and rerun the corrupted-stream test with several seeds |
| Another implementation cannot decode, or results differ | First compare with EXIficient (`uv run python tools/exi_interop.py`); then the DTR settings (both ends must agree), a peer using the old exip encoding (`rcs=False`), or, when only EXIficient 1.0.7 fails, its grammar defect ([exi_survey_en.md](exi_survey_en.md#run-with-optional-members---corpus-rich)) |
| Odd results when used from several threads | Whether all calls go through the same `ExiCodec` (lock) rather than separate handles |
| A fixed defect returns on another PC | `native/exi/build/` is not in git; check that the PC rebuilt it |

### Remaining risks and operating rules
* Expect no upstream fixes. When exip must change, add the change to `PATCHES` with a comment giving the reason.
* After changing the decoder, run the corrupted-stream test (`test_corrupted_streams_do_not_break_the_codec` in `tests/test_dms_exi.py`, 3,000 cases with a fixed seed), then run more cases with other seeds while watching memory use. The fixed-seed test covers only part of the input space.
* Since 2026-12-07 data received over the air is decoded in a separate, memory-capped process ("Isolated receive decoding"). `--in-process-decode` turns this protection off.

## Interoperability check with another EXI implementation (`tools/exi_interop.py`)
* **Current result: exip (C), EXIficient (Java) and rexi (Rust) exchange all 860 A-GRA messages in all nine directions, and the three encoders write byte-identical streams for all 860** (2026-12-07, DTRs off). The implementation survey and selection reasons are in [EXI implementation survey](exi_survey_en.md).
* **History:**
  * The first run (2026-12-07) gave 0/860 for C -> Java and Java -> C.
  * The cause was that exip 0.5.4 never implemented the EXI Restricted Character Sets (`TODO` in `streamEncode.c` and `streamDecode.c`). The standard encodes strings whose characters are limited by `xs:pattern` as indices into that set; exip wrote plain strings. The A-GRA schema has 173 `xs:pattern` facets (156 distinct patterns), including `SchemaVersion` in every message header, so every message was affected.
  * With Restricted Character Sets implemented the result became 860/860, and comparing bytes found 81 messages differing only in a final byte: exip wrote one extra byte of stale buffer content when a stream ended on a byte boundary. With that fixed all 860 streams are byte-identical.
* **Restricted Character Set implementation:**
  * `dms/exi_rcs.py` derives the set of each schema pattern with EXIficient's rules: collect every character the pattern can match; no set when it contains an open-ended expression (`.`, a negated class, `\d`, `\w`, `\p{..}`, ...), collects nothing, or collects more than 255 characters; order by code point.
  * `tests/test_exi_rcs.py` compares all 156 patterns with EXIficient's `EXIRegularExpression` (`tools/exificient/RcsDump.java`).
  * On the C side `agra_rcs_*` in `native/exi/agra_exi.c` does the work, and `PATCHES` in `tools/build_exi.py` add the calls to exip. A restriction inherits its base type's set, uses its own pattern if it has one, and unites the sets of several patterns (3 places in A-GRA).
  * `ExiCodec(rcs=False)` reproduces the old, non-conforming exip encoding. Streams made the old way do not decode with the new one.
* **Automated tests:**
  * `tests/test_exi_interop.py`: with whichever references are set up (EXIficient, rexi), all 860 messages in every direction plus byte equality; skipped when neither is.
  * `tests/test_exi_rcs.py`: without Java, bytes and content must match EXIficient-encoded fixtures (`tests/fixtures/exificient/`, 5 messages).
* **Running it again:** `uv run python tools/exi_interop.py [--impls cjr]`. Setting up the JDK, EXIficient, Rust and rexi is in [EXI implementation survey section 6](exi_survey_en.md#6-running-it-again).
  * Bridges: `tools/exificient/ExiBridge.java` (Java), `tools/rexi_bridge/` (Rust). Whole folders with the same grammar XSD (`grammar_xsd`) and settings (strict, bit-packed, options in header, no cookie)
* **Original IDL:** the A-GRA ICD gives only the name `MA_DataPayloadWrapper` and the `EncodedPayload` field, and no IDL file exists in any of the 25 Open Arsenal repositories (file-name search, 2026-12-07). There is still nothing to compare against.

## Limits
* Compatibility with other EXI implementations is verified only against EXIficient and rexi with DTRs off; the DateTimeTable DTR is specific to the ICD and absent from both. Interoperability with the original IDL is not verified because there is no original to compare against.
* All 2,580 documents with optional members are byte-identical with rexi. 119 differ from EXIficient 1.0.7 because of EXIficient's grammar defect ([exi_survey_en.md](exi_survey_en.md#run-with-optional-members---corpus-rich)).
* EXI has no integrity check, so a corrupted stream can still decode: validate the result against the XSD. Non-strict streams and QNames outside the schema are rejected.
