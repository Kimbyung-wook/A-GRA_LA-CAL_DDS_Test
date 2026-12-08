# EXI implementation survey and selection

> 한국어(메인): [exi_survey.md](exi_survey.md) · [README](../README_en.md) · [DMS over-the-air](dms_gateway_en.md)

- **Codec:** exip 0.5.4 (C) with our patches (`PATCHES` in `tools/build_exi.py`)
- **Reference implementations:** EXIficient 1.0.7 (Java), rexi 0.3.1 (Rust)
- **Result (DTRs off, 2026-12-07):**
  - 860 messages with required members only: the three implementations exchange all of them in all nine directions, and their encoders write byte-identical streams
  - 2,580 documents including those with optional members: exip and rexi exchange all of them in all four directions with byte-identical streams; EXIficient fails 119 because of its own grammar defect (section 4)

## 1. Requirements

| Item | Requirement | Basis |
|---|---|---|
| EXI settings | Schema-informed, strict, bit-packed (no compression), options in header, no cookie | A-GRA ICD Table 8-31 |
| DTRs | UUID, ScaledDecimal, DateTimeTable | A-GRA ICD Table 8-31 |
| Language | C (Java avoided by policy) | User decision, 2026-11-08 |
| Use | Shared library called from the Python process | `dms/exi.py` |
| License | Permissive open-source license | Repository policy |

## 2. Implementations surveyed (2026-12-07)

| Implementation | Language | License | Last activity | Schema-informed, strict | Notes |
|---|---|---|---|---|---|
| exip (original) | C | BSD-3 | stopped 2014 | yes | In use. Restricted Character Set `TODO` and stale trailing byte defects, patched by us |
| ekrich/exip (fork) | C | Apache-2.0 | 2026-10 | yes | Maintained, but both defects remain |
| rwl/exip (fork) | C | not stated | 2026-11 | yes | Mostly build updates; both defects remain |
| EXIficient | Java | MIT | 2025-01 | yes | Most mature open implementation |
| rexi | Rust + C API | BSD-3 | 2026-11 (v0.3.1) | yes | Restricted Character Sets partly supported, no `datatypeRepresentationMap` |
| Nagasena (OpenEXI) | Java, C# | Apache-2.0 | unknown | yes | From Fujitsu Laboratories |
| Efficient XML (AgileDelta) | Java, .NET, C/C++ | commercial | unknown | yes | Origin of the EXI format; DoD certification and fielding per the vendor |
| erxi | Rust | not stated | 2026-02 | yes | DTR mapping, compression |
| exi (arcriley) | Rust | Apache-2.0/MIT | 2026-11 (v0.0.1) | yes | Aims at the full feature set including compression |
| free-exi-proc | C++ | Apache-2.0 | 2026-01 | unknown | Little evidence available |
| go-exi | Go | MIT | 2026-07 | partly | Alpha |
| cbExiGen / OpenV2G | C code generation | Apache-2.0 | 2026-10 | schema-specific | For EV charging (ISO 15118) |
| pyexi, pyexip | Python | not stated | around 2012 | - | Abandoned |

## 3. Selection and reasons

| Role | Choice | Reason |
|---|---|---|
| Operational codec | exip 0.5.4 + patches | C, BSD-3, schema-informed and strict. The forks keep the conformance defects, so the patched original is ahead |
| Reference 1 | EXIficient 1.0.7 | Most mature open implementation; other projects use it as their reference |
| Reference 2 | rexi 0.3.1 | Independent of EXIficient (Rust); explicitly supports strict schema-informed EXI; has a C API |

| Not chosen | Reason |
|---|---|
| AgileDelta Efficient XML | Commercial, needs an evaluation licence. A later test candidate because defence peers may use it |
| Nagasena | Maintenance unknown. A later test candidate |
| erxi | License not stated |
| exi (arcriley) | v0.0.1, just published |
| free-exi-proc | Little evidence of schema-informed support |
| go-exi | Alpha |
| cbExiGen / OpenV2G | Code generator for charging standards |
| pyexi, pyexip | Abandoned |

## 4. Verification (`tools/exi_interop.py`, 2026-12-07)

| Encoder ↓ / decoder → | C (exip) | Java (EXIficient) | Rust (rexi) |
|---|---|---|---|
| C (exip) | 860/860 | 860/860 | 860/860 |
| Java (EXIficient) | 860/860 | 860/860 | 860/860 |
| Rust (rexi) | 860/860 | 860/860 | 860/860 |

- **Byte-identical:** C–Java, C–Rust and Java–Rust all 860/860
- **History:**
  - First run against EXIficient: 0/860 (exip lacked Restricted Character Sets)
  - With Restricted Character Sets: 860/860, 81 messages differing only in a final byte
  - With the stale trailing byte fixed: 860/860 byte-identical
- **Limits:** DTRs on is not verified (DateTimeTable is specific to the ICD and absent from the references)

### Run with optional members (`--corpus rich`)
- **Documents:** two per message (seeds 1, 2) with optional members, choices, two array items and varied strings matching the patterns → 1,720 documents; 150/150 restricted-character-set patterns used
- **Result (2,580 documents including the 860 required-only ones, after the fixes):**

| Encoder ↓ / decoder → | C (exip) | Java (EXIficient) | Rust (rexi) |
|---|---|---|---|
| C (exip) | 2580/2580 | 2461/2580 | 2580/2580 |
| Java (EXIficient) | 2461/2580 | 2580/2580 | 2461/2580 |
| Rust (rexi) | 2580/2580 | 2461/2580 | 2580/2580 |

- **Byte-identical:** C–Rust 2580/2580, C–Java and Java–Rust 2461/2580
- **Remaining 119 failures:** all in directions involving EXIficient; EXIficient defect (4 below)
- **Defects found and actions:**

| # | Defect | Owner | Action |
|---|---|---|---|
| 1 | Negative `xs:byte` decoded as a large positive number (-128 → 4294967168); `int + unsigned int` is unsigned | exip | Patched (signed sum) |
| 2 | Non-ASCII characters (e.g. pattern `[ -~\xa0-\xff]`) handled byte by byte, lengths counted in bytes | exip | Patched: values kept as UTF-8, written as code points with code-point lengths (EXI 1.0 7.1.10) |
| 3 | Strict: after `xsi:type` selects a type that has sub-types, the first event code was one bit longer; the standard adds `AT(xsi:type)` to element grammars only (EXI 1.0 8.5.4.4.2) | exip | Patched (`typeCast` marker) |
| 4 | A repeating element with bounded `maxOccurs` after an optional sibling, used up to its bound, desynchronizes the stream because the bound is lost in the grammar (e.g. `EA` twice in `CapabilityTaxonomyType`); shows up in rexi as "month 0 out of range" and similar | EXIficient 1.0.7 | Not fixed; exip and rexi follow the standard with identical bytes |
| 5 | Content differed even within one implementation | Test document generator | Fixed: it put double spaces into values of `collapse` types |

- **Automated test:** `tests/test_exi_interop.py`
  - 860 required-only documents: every available implementation
  - all 2,580 documents: exip and rexi (EXIficient left out because of defect 4)

### W3C EXI test suite (`tools/exi_w3c.py`, 2026-12-08)
- **Nature:** the W3C EXI WG interoperability framework ([w3c/exi-testsuite](https://github.com/w3c/exi-testsuite)). Not a conformance certification; evidence from matching exip against streams made by other implementations
- **Scope:** the 550 streams in our configuration (schema-informed, strict, bit-packed, no Preserve options, no DTR)
- **Method:**
  - decode: exip decodes the reference stream and re-encodes it; the bytes must match (lexical forms do not matter)
  - encode: exip encodes the source XML; the bytes must match the reference stream
  - the 2010 streams (EfficientXML, Canon) carry a draft (preview) version header; their first byte is set to the final version 1 before comparing
  - disagreements were rechecked with rexi and EXIficient: in nearly all of them both agree with the reference and only exip differs

| Reference streams | Streams | Decode match | Encode match |
|---|---|---|---|
| AgileDelta EfficientXML 5.0 (2010) | 215 | 91 | 77 |
| same, options in header | 18 | 0 | 0 |
| Canon (2010) | 189 | 91 | 77 |
| same, options in header | 18 | 0 | 0 |
| canonical EXI (by EXIficient) | 55 | 50 | 47 |
| canonical EXI (by OpenEXI) | 55 | 50 | 47 |
| **Total** | **550** | **282** | **248** |

- **Both directions match:** 244 streams. The other 306:

| Class | Streams | Cause | Effect on A-GRA |
|---|---|---|---|
| exip cannot build the grammar | 174 | composite schema `acceptance.xsd` 128, n-bit integers 20, non-string enumerations 10, `xs:list` 10, `xs:union` 4, substitution groups 2 | None (the A-GRA grammars build) |
| `sequence` / `choice` with occurrence bounds | 34 | exip grammar defect | None (none in A-GRA) |
| Date and time | 28 | g types (`gYear`, `gMonthDay`, ...) unsupported in the glue 24, `24:00:00` encoded differently 4 | No g types; `24:00:00` not analysed |
| Integers beyond 64 bits | 10 | exip integer representation | None (A-GRA goes up to `xs:long`) |
| Leading/trailing blanks, `whiteSpace` facet | 10 | the glue does not apply `collapse` / `replace` | Low (XML built from OMS JSON has no added blanks) |
| `xs:base64Binary` | 10 | the glue handles hexBinary only | None (not in A-GRA) |
| Content handling (`contentHandling`) | 6 | decode errors, not analysed | Not analysed |
| Restricted character sets, patterns | 6 | a character outside the BMP (U+10FFF) 2, pattern collection schemas 4, not analysed | Low (A-GRA patterns stay within Latin-1; 150/150 byte-identical with rexi) |
| Strict `xsi:nil` | 2 | not analysed | None (no `nillable`) |
| Old streams without source XML | 26 | the suite's old `restrictedCharacterSets` folder | Not judged |

- **Defect found and fixed:** with a schema of only simple-typed global elements, exip crashed with heap corruption on the second stream (it freed the caller's schema, taking it for its own). See [dms_gateway_en.md](dms_gateway_en.md#known-defects-and-applied-patches-patches-in-toolsbuild_exipy)
- **Automated test:** `tests/test_exi_w3c.py` (only when the suite is present; no crash, match counts must not drop)

## 5. When to reconsider
- rexi supports `datatypeRepresentationMap` and all Restricted Character Sets: candidate to replace the C codec
- exip shows a defect that a patch cannot contain
- A peer system is confirmed to use another implementation such as AgileDelta Efficient XML

## 6. Running it again
All reference implementations live in the git-ignored `third_party/`.

| Part | Location | Setup |
|---|---|---|
| JDK | `third_party/jdk/` | Unpack the Eclipse Temurin 25.0.5.1 zip (official SHA-256 checked) |
| EXIficient | `third_party/exificient-1.0.7/` | Eight jars from Maven Central (official SHA-1 checked): `exificient`, `-core`, `-grammars` 1.0.7, `xercesImpl` 2.12.2, `xml-apis` 1.4.01, `slf4j-api` and `slf4j-nop` 2.0.6, `xmlpull` 1.1.3.1 |
| Rust | `third_party/rust/` | Installed with the official `rustup-init.exe` (SHA-256 checked), PATH untouched (`--no-modify-path`) |
| rexi | `third_party/rexi/` | `git clone https://github.com/nhenehan/rexi.git`, v0.3.1 (`50063e9`) |
| rexi bridge | `tools/rexi_bridge/` → `third_party/rexi_bridge_target/` | Build with the commands below |
| W3C EXI test suite | `third_party/exi-testsuite-dl/exi-testsuite-master/` | Unpack the GitHub `w3c/exi-testsuite` master zip (data only; no script or jar is run) |

```
$env:RUSTUP_HOME="third_party\rust\rustup"; $env:CARGO_HOME="third_party\rust\cargo"; $env:CARGO_TARGET_DIR="third_party\rexi_bridge_target"
third_party\rust\cargo\bin\cargo.exe build --release --manifest-path tools\rexi_bridge\Cargo.toml
uv run python tools/exi_interop.py [--corpus minimal|rich|all] [--impls cjr] [--limit N] [--keep]
uv run python tools/exi_w3c.py [--impl EfficientXML5.0,Canon,canonical] [--json results.json]
```

- Automated tests: `tests/test_exi_interop.py` (runs with whichever implementations are set up, skipped otherwise; scope in section 4), `tests/test_exi_rcs.py` (fixtures, no Java needed), `tests/test_exi_w3c.py` (when the suite is present)

## Sources
- [W3C EXI implementations](https://www.w3.org/XML/EXI/), [EXI 1.0 Second Edition](https://www.w3.org/TR/exi/)
- [exip](https://exip.sourceforge.net/), [ekrich/exip](https://github.com/ekrich/exip), [rwl/exip](https://github.com/rwl/exip)
- [EXIficient](https://github.com/EXIficient/exificient), [rexi](https://github.com/nhenehan/rexi), [OpenEXI/Nagasena](https://openexi.sourceforge.net/)
- [AgileDelta Efficient XML SDK](https://www.agiledelta.com/product_efxsdk.html), [DoD AgileDelta story](https://media.defense.gov/2023/Jan/27/2003150923/-1/-1/0/AGILEDELTA_STORY.PDF)
- [erxi](https://github.com/schachmadinejad/erxi), [exi (arcriley)](https://github.com/arcriley/exi), [free-exi-proc](https://github.com/cepsdev/free-exi-proc), [go-exi](https://github.com/sderkacs/go-exi), [cbExiGen](https://github.com/EVerest/cbexigen)
