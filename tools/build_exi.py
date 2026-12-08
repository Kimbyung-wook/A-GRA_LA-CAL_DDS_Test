"""Build the exip-based EXI codec (native/exi/agra_exi.c) and the schema EXI files it needs.

    uv run python tools/build_exi.py [--fetch] [--cc "<compiler>"]

Steps:
  1. third_party/exip-0.5.4 must exist (--fetch downloads exip-0.5.4.zip from SourceForge).
  2. Apply local fixes to exip (idempotent, see PATCHES).
  3. Compile exip + agra_exi.c in one compiler call -> native/exi/build/agra_exi.dll (.so elsewhere).
  4. Encode the A-GRA XSD files as schema-less EXI with Preserve.prefixes
     -> native/exi/build/schema/*.xsd.exi (exip only reads XML Schemas in that form).

The default compiler is "zig cc" from the ziglang dev dependency, which matches the 64-bit Python
without any system install. --cc takes any gcc-compatible driver for the same architecture.
"""
import argparse
import io
import os
import shlex
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXIP_VERSION = "0.5.4"
EXIP_URL = f"https://sourceforge.net/projects/exip/files/exip-{EXIP_VERSION}.zip/download"
THIRD = ROOT / "third_party"
EXIP = THIRD / f"exip-{EXIP_VERSION}"
NATIVE = ROOT / "native" / "exi"
BUILD = NATIVE / "build"
SCHEMA_DIR = ROOT / "schema"
XSDS = ["A-GRA_MessageDefinitions_v6_0_a.xsd", "A-GRA_SecurityMarkings_v6_0_a.xsd"]

# Inserted at string-table miss paths, see PATCHES.
REJECT_MISS = (
    "\t\tif(WITH_STRICT(strm->header.opts.enumOpt) && strm->schema->staticGrCount > SIMPLE_TYPE_COUNT)"
    " /* agra_lacal fix */\n\t\t\treturn EXIP_INVALID_EXI_INPUT;\n"
)

# (file, original, replacement): fixes for exip 0.5.4 bugs found while testing.
PATCHES = [
    # Bounded integers (n-bit unsigned + minInclusive): int + unsigned int is unsigned in C, so a negative
    # result wrapped (xs:byte -128 decoded as 4294967168). Found by the rich interop corpus.
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\t\t\tTRY(handler->intData((Integer) (base + uintVal), app_data));",
        "\t\t\t\tTRY(handler->intData((Integer) base + (Integer) uintVal, app_data)); /* agra_lacal fix: signed sum */",
    ),
    # Strict xsi:type: EXI 1.0 8.5.4.4.2 adds AT(xsi:type) / AT(xsi:nil) to element grammars only. After
    # xsi:type selects type T, the grammar is T's plain type grammar, without a second-level code even when T
    # has named sub-types. exip shares one grammar for both uses and added the second level there too, so the
    # first event code after the cast was one bit longer than EXIficient's and rexi's. typeCast marks the
    # first event after the switch. Found by the rich interop corpus.
    (
        "include/procTypes.h",
        "\t/** TRUE if the current grammar rule must be processed as EmptyType grammar */\n\tboolean isNilType;\n",
        "\t/** TRUE if the current grammar rule must be processed as EmptyType grammar */\n\tboolean isNilType;\n\n"
        "\t/** agra_lacal fix: TRUE right after xsi:type switched to a type grammar (strict: no second level) */\n"
        "\tboolean typeCast;\n",
    ),
    (
        "src/contentIO/src/EXIParser.c",
        "\tparser->strm.context.isNilType = FALSE;\n",
        "\tparser->strm.context.isNilType = FALSE;\n\tparser->strm.context.typeCast = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXISerializer.c",
        "\tstrm->context.isNilType = FALSE;\n",
        "\tstrm->context.isNilType = FALSE;\n\tstrm->context.typeCast = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/headerEncode.c",
        "\t\toptions_strm.context.isNilType = FALSE;\n",
        "\t\toptions_strm.context.isNilType = FALSE;\n\t\toptions_strm.context.typeCast = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXISerializer.c",
        "\t\t\tpopGrammar(&(strm->gStack));\n\t\t\tTRY(pushGrammar(&(strm->gStack), currQNameID, newGrammar));\n\t\t}\n"
        "\t\telse if(strm->gStack->grammar == NULL)",
        "\t\t\tpopGrammar(&(strm->gStack));\n\t\t\tTRY(pushGrammar(&(strm->gStack), currQNameID, newGrammar));\n"
        "\t\t\tstrm->context.typeCast = TRUE; /* agra_lacal fix */\n\t\t}\n"
        "\t\telse if(strm->gStack->grammar == NULL)",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\t*nonTermID_out = GR_START_TAG_CONTENT;\n\t\tTRY(pushGrammar(&(strm->gStack), currQNameID, newGrammar));\n\t}\n\n\treturn EXIP_OK;",
        "\t\t*nonTermID_out = GR_START_TAG_CONTENT;\n\t\tTRY(pushGrammar(&(strm->gStack), currQNameID, newGrammar));\n"
        "\t\tstrm->context.typeCast = TRUE; /* agra_lacal fix */\n\t}\n\n\treturn EXIP_OK;",
    ),
    (
        "src/grammar/src/grammars.c",
        "\t\t\tif(strm->context.isNilType == FALSE && currentRuleIndx == 0)\n",
        "\t\t\tif(strm->context.isNilType == FALSE && currentRuleIndx == 0 && !strm->context.typeCast) /* agra_lacal fix */\n",
    ),
    (
        "src/grammar/src/grammars.c",
        "\treturn getBitsNumber(prodCount - 1 + secondLevelExists);\n}",
        "\tstrm->context.typeCast = FALSE; /* agra_lacal fix: only the first event after xsi:type */\n"
        "\treturn getBitsNumber(prodCount - 1 + secondLevelExists);\n}",
    ),
    # Own schema: closing a stream freed the schema tables whenever staticGrCount <= SIMPLE_TYPE_COUNT, meant
    # for the schema-less / built-in schema the stream allocates itself. A user schema with only simple-typed
    # global elements has no grammars beyond the built-in ones, so the caller's schema was freed after the
    # first stream and the next one crashed (heap corruption). ownSchema marks the stream's own schema.
    # Found by the W3C EXI test suite (interop-canonical unsignedInteger, dateTime).
    (
        "include/procTypes.h",
        "\tboolean typeCast;\n",
        "\tboolean typeCast;\n\n"
        "\t/** agra_lacal fix: TRUE if the stream allocated its schema (schema-less or built-in types only) */\n"
        "\tboolean ownSchema;\n",
    ),
    (
        "src/contentIO/src/EXIParser.c",
        "\tparser->strm.context.typeCast = FALSE; /* agra_lacal fix */\n",
        "\tparser->strm.context.typeCast = FALSE; /* agra_lacal fix */\n"
        "\tparser->strm.context.ownSchema = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXISerializer.c",
        "\tstrm->context.typeCast = FALSE; /* agra_lacal fix */\n",
        "\tstrm->context.typeCast = FALSE; /* agra_lacal fix */\n\tstrm->context.ownSchema = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/headerEncode.c",
        "\t\toptions_strm.context.typeCast = FALSE; /* agra_lacal fix */\n",
        "\t\toptions_strm.context.typeCast = FALSE; /* agra_lacal fix */\n"
        "\t\toptions_strm.context.ownSchema = FALSE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXIParser.c",
        "\t\tTRY(initSchema(parser->strm.schema, INIT_SCHEMA_BUILD_IN_TYPES));\n",
        "\t\tTRY(initSchema(parser->strm.schema, INIT_SCHEMA_BUILD_IN_TYPES));\n"
        "\t\tparser->strm.context.ownSchema = TRUE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXIParser.c",
        "\t\tTRY(initSchema(parser->strm.schema, INIT_SCHEMA_SCHEMA_LESS_MODE));\n",
        "\t\tTRY(initSchema(parser->strm.schema, INIT_SCHEMA_SCHEMA_LESS_MODE));\n"
        "\t\tparser->strm.context.ownSchema = TRUE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXISerializer.c",
        "\t\tTRY(initSchema(strm->schema, INIT_SCHEMA_BUILD_IN_TYPES));\n",
        "\t\tTRY(initSchema(strm->schema, INIT_SCHEMA_BUILD_IN_TYPES));\n\t\tstrm->context.ownSchema = TRUE; /* agra_lacal fix */\n",
    ),
    (
        "src/contentIO/src/EXISerializer.c",
        "\t\tTRY(initSchema(strm->schema, INIT_SCHEMA_SCHEMA_LESS_MODE));\n",
        "\t\tTRY(initSchema(strm->schema, INIT_SCHEMA_SCHEMA_LESS_MODE));\n\t\tstrm->context.ownSchema = TRUE; /* agra_lacal fix */\n",
    ),
    (
        "src/common/src/memManagement.c",
        "\t\tif(strm->schema->staticGrCount <= SIMPLE_TYPE_COUNT)\n",
        "\t\tif(strm->context.ownSchema) /* agra_lacal fix: a user schema may have only built-in grammars */\n",
    ),
    # Fractional seconds: zeros between non-zero digits were dropped on decode (".102" -> ".012").
    (
        "src/streamIO/src/streamDecode.c",
        "\t\t\t\tif(tmp != 0)\n\t\t\t\t{\n\t\t\t\t\tdt_val->fSecs.value = dt_val->fSecs.value*10 + tmp;",
        "\t\t\t\tif(tmp != 0 || dt_val->fSecs.value != 0) /* agra_lacal fix: keep inner zeros */\n"
        "\t\t\t\t{\n\t\t\t\t\tdt_val->fSecs.value = dt_val->fSecs.value*10 + tmp;",
    ),
    # xs:whiteSpace facets (29 in A-GRA 6.0a) made grammar generation fail. EXI grammars and datatype
    # representations do not depend on whiteSpace, so ignore it like xs:pattern. Note that exip ignoring
    # xs:pattern is itself a gap: EXI derives Restricted Character Sets from patterns (docs/dms_gateway.md).
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        "\t\t\tSET_TYPE_FACET(newSimpleType.content, TYPE_FACET_WHITE_SPACE);\n\t\t\treturn EXIP_NOT_IMPLEMENTED_YET;",
        "\t\t\tSET_TYPE_FACET(newSimpleType.content, TYPE_FACET_WHITE_SPACE);\n"
        "\t\t\t/* agra_lacal fix: whiteSpace does not affect EXI grammars; ignored like pattern */",
    ),
    # Heap overrun: the enumeration index advanced on every facet (e.g. xs:whiteSpace), not only on
    # xs:enumeration, so the last value was written past the end of the values array.
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        "\t\t\t\t}\n\t\t\t}\n\t\t\tenumEntry = enumEntry->next;\n\t\t\tenumIter++;\n\t\t}",
        "\t\t\t\t}\n\t\t\t\tenumIter++; /* agra_lacal fix: count enumeration facets only */\n\t\t\t}\n"
        "\t\t\tenumEntry = enumEntry->next;\n\t\t}",
    ),
    # exip trusts table indices read from the stream. DMS decodes data received over the air inside
    # the Python process, so out-of-range indices must be errors, not out-of-bounds reads.
    (
        "src/contentIO/src/bodyDecode.c",
        "&indx));\n\t\t\t\tvalue = ((String*) eDefFound->values)[indx];",
        "&indx));\n\t\t\t\tif(indx >= eDefFound->count) /* agra_lacal fix: bounds check */\n"
        "\t\t\t\t\treturn EXIP_INVALID_EXI_INPUT;\n\t\t\t\tvalue = ((String*) eDefFound->values)[indx];",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\tassert(vxTable);\n\t\tvxBits = getBitsNumber(vxTable->count - 1);\n"
        "\t\tTRY(decodeNBitUnsignedInteger(strm, vxBits, &vxEntryId));\n",
        "\t\tif(vxTable == NULL || vxTable->count == 0) /* agra_lacal fix: bounds check */\n"
        "\t\t\treturn EXIP_INVALID_EXI_INPUT;\n\t\tvxBits = getBitsNumber(vxTable->count - 1);\n"
        "\t\tTRY(decodeNBitUnsignedInteger(strm, vxBits, &vxEntryId));\n"
        "\t\tif(vxEntryId >= vxTable->count)\n\t\t\treturn EXIP_INVALID_EXI_INPUT;\n",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\tvalueBits = getBitsNumber(strm->valueTable.count - 1);\n"
        "\t\tTRY(decodeNBitUnsignedInteger(strm, valueBits, &valueEntryID));\n",
        "\t\tif(strm->valueTable.count == 0) /* agra_lacal fix: bounds check */\n"
        "\t\t\treturn EXIP_INVALID_EXI_INPUT;\n\t\tvalueBits = getBitsNumber(strm->valueTable.count - 1);\n"
        "\t\tTRY(decodeNBitUnsignedInteger(strm, valueBits, &valueEntryID));\n"
        "\t\tif(valueEntryID >= strm->valueTable.count)\n\t\t\treturn EXIP_INVALID_EXI_INPUT;\n",
    ),
    # String and binary lengths read from the stream went straight to malloc. Corrupted input asked for
    # tens of GB; Windows often grants that as committed memory, and decodeStringValue leaked it when the
    # following read failed, so a fuzzed process ran out of commit and later grammar generation failed with
    # EXIP_MEMORY_ALLOCATION_ERROR. Every character or byte takes at least one byte of the stream, so a
    # length above the unread part of a fully buffered stream is invalid input.
    (
        "src/streamIO/include/streamDecode.h",
        "errorCode decodeBinary(EXIStream* strm, char** binary_val, Index* nbytes);",
        "errorCode decodeBinary(EXIStream* strm, char** binary_val, Index* nbytes);\n\n"
        "/* agra_lacal fix: EXIP_INVALID_EXI_INPUT if len bytes cannot follow in a fully buffered stream */\n"
        "errorCode agra_check_len(EXIStream* strm, UnsignedInteger len);",
    ),
    (
        "src/streamIO/src/streamDecode.c",
        "errorCode decodeBoolean(EXIStream* strm, boolean* bool_val)\n",
        "errorCode agra_check_len(EXIStream* strm, UnsignedInteger len) /* agra_lacal fix */\n{\n"
        "\tif(strm->buffer.ioStrm.readWriteToStream != NULL)\n\t\treturn EXIP_OK;\n"
        "\tif(strm->context.bufferIndx > strm->buffer.bufContent ||\n"
        "\t   len > (UnsignedInteger) (strm->buffer.bufContent - strm->context.bufferIndx))\n"
        "\t\treturn EXIP_INVALID_EXI_INPUT;\n\treturn EXIP_OK;\n}\n\n"
        "errorCode decodeBoolean(EXIStream* strm, boolean* bool_val)\n",
    ),
    (
        "src/streamIO/src/streamDecode.c",
        "\tTRY(decodeUnsignedInteger(strm, &string_length));\n\tTRY(allocateStringMemoryManaged(",
        "\tTRY(decodeUnsignedInteger(strm, &string_length));\n"
        "\tTRY(agra_check_len(strm, string_length)); /* agra_lacal fix */\n\tTRY(allocateStringMemoryManaged(",
    ),
    (
        "src/streamIO/src/streamDecode.c",
        "\t*nbytes = (Index) length;\n\t(*binary_val) = (char*) EXIP_MALLOC(length);",
        "\tTRY(agra_check_len(strm, length)); /* agra_lacal fix */\n"
        "\t*nbytes = (Index) length;\n\t(*binary_val) = (char*) EXIP_MALLOC(length);",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\tTRY(allocateStringMemoryManaged(&(lnStr.str),(Index) (tmpVar - 1), &strm->memList));",
        "\t\tTRY(agra_check_len(strm, tmpVar - 1)); /* agra_lacal fix */\n"
        "\t\tTRY(allocateStringMemoryManaged(&(lnStr.str),(Index) (tmpVar - 1), &strm->memList));",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\tTRY(allocateStringMemory(&value->str, vStrLen));\n\t\tTRY(decodeStringOnly(strm, vStrLen, value));\n",
        # Bound the length (per restricted character set when the type has one, see the RCS hooks below),
        # free the buffer on error, and decode the characters through the RCS hook. Values are kept as UTF-8
        # (exip's ASCII string module holds one byte per character), so allow 4 bytes per character.
        "\t\tTRY(agra_rcs_check_len(strm, vStrLen, typeId)); /* agra_lacal fix: bound and free on error */\n"
        "\t\tTRY(allocateStringMemory(&value->str, vStrLen * 4)); /* agra_lacal: UTF-8 */\n"
        "\t\tTRY_CATCH(agra_rcs_decode(strm, vStrLen, value, typeId), EXIP_MFREE(value->str)); /* agra_lacal RCS hook */\n",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\t\t\tTRY(handler->stringData(value, app_data));\n\t\t\t}\n\n\t\t\tif(freeable)",
        "\t\t\t\t/* agra_lacal fix: free the value when the handler fails */\n"
        "\t\t\t\tTRY_CATCH(handler->stringData(value, app_data), if(freeable) EXIP_MFREE(value.str));\n"
        "\t\t\t}\n\n\t\t\tif(freeable)",
    ),
    # A string-table miss adds entries to the shared schema tables, and restoring them after the stream
    # is unreliable (heap corruption under fuzzing). Every QName in a strict schema-informed A-GRA
    # stream is already in the tables, so a miss there is invalid input.
    (
        "src/contentIO/src/bodyDecode.c",
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">URI miss\\n"));\n',
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">URI miss\\n"));\n' + REJECT_MISS,
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">local-name table miss\\n"));\n',
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">local-name table miss\\n"));\n' + REJECT_MISS,
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">Prefix miss\\n"));\n',
        '\t\tDEBUG_MSG(INFO, DEBUG_CONTENT_IO, (">Prefix miss\\n"));\n' + REJECT_MISS,
    ),
    (
        "src/contentIO/src/bodyEncode.c",
        "\telse  // uri miss\n\t{\n\t\tString copiedURI;\n",
        "\telse  // uri miss\n\t{\n\t\tString copiedURI;\n" + REJECT_MISS,
    ),
    (
        "src/contentIO/src/bodyEncode.c",
        "\telse // local-name table miss\n\t{\n\t\tString copiedLN;\n",
        "\telse // local-name table miss\n\t{\n\t\tString copiedLN;\n" + REJECT_MISS,
    ),
    # EXI Restricted Character Sets (EXI 1.0 7.1.10.1), left as TODO in exip: strings whose pattern facet
    # bounds their characters must encode each character as an index into that set, or other EXI
    # implementations cannot read the stream (tools/exi_interop.py found 0/860 against EXIficient).
    # The sets come from dms/exi_rcs.py; these hooks call native/exi/agra_exi.c (agra_rcs_*).
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        '#include "grammars.h"\n',
        '#include "grammars.h"\n\n'
        "/* agra_lacal: restricted character set hooks, native/exi/agra_exi.c */\n"
        "void agra_rcs_begin(Index baseTypeId);\nvoid agra_rcs_pattern(const String* value);\n"
        "void agra_rcs_end(Index newTypeId, uint32_t content);\n",
    ),
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        "\tnewSimpleType.length = ctx->schema->simpleTypeTable.sType[typeId].length;\n\n"
        "\ttmpEntry = resEntry->entry->child.entry;\n",
        "\tnewSimpleType.length = ctx->schema->simpleTypeTable.sType[typeId].length;\n"
        "\tagra_rcs_begin(typeId); /* agra_lacal RCS hook */\n\n"
        "\ttmpEntry = resEntry->entry->child.entry;\n",
    ),
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        "\t\t\tSET_TYPE_FACET(newSimpleType.content, TYPE_FACET_PATTERN);\n",
        "\t\t\tSET_TYPE_FACET(newSimpleType.content, TYPE_FACET_PATTERN);\n"
        "\t\t\tagra_rcs_pattern(&tmpEntry->attributePointers[ATTRIBUTE_VALUE]); /* agra_lacal RCS hook */\n",
    ),
    (
        "src/grammarGen/src/treeTableToGrammars.c",
        "\tTRY(addDynEntry(&ctx->schema->simpleTypeTable.dynArray, &newSimpleType, &simpleTypeId));\n",
        "\tTRY(addDynEntry(&ctx->schema->simpleTypeTable.dynArray, &newSimpleType, &simpleTypeId));\n"
        "\tagra_rcs_end(simpleTypeId, newSimpleType.content); /* agra_lacal RCS hook */\n",
    ),
    (
        "src/contentIO/src/bodyEncode.c",
        '#include "ioUtil.h"\n',
        '#include "ioUtil.h"\n\n'
        "errorCode agra_rcs_encode(EXIStream* strm, const String* s, Index typeId); /* agra_lacal RCS hook */\n"
        "Index agra_utf8_count(const String* s);\n",
    ),
    (
        "src/contentIO/src/bodyEncode.c",
        # The hook writes the length and the characters. Values are UTF-8, so lengths count code points, not
        # bytes (EXI 1.0 7.1.10), here and for valueMaxLength.
        "\t\t\tTRY(encodeUnsignedInteger(strm, (UnsignedInteger)(strng.length + 2)));\n"
        "\t\t\tTRY(encodeStringOnly(strm, &strng));\n\n"
        "\t\t\tif(strng.length > 0 && strng.length <= strm->header.opts.valueMaxLength",
        "\t\t\tTRY(agra_rcs_encode(strm, &strng, typeId)); /* agra_lacal RCS hook: length + 2, characters */\n\n"
        "\t\t\tif(strng.length > 0 && agra_utf8_count(&strng) <= strm->header.opts.valueMaxLength",
    ),
    (
        "src/contentIO/include/bodyDecode.h",
        "errorCode decodeStringValue(EXIStream* strm, QNameID qnameID, String* value);",
        "errorCode decodeStringValue(EXIStream* strm, QNameID qnameID, String* value, Index typeId); /* agra_lacal: typeId for RCS */",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "errorCode decodeStringValue(EXIStream* strm, QNameID qnameID, String* value)\n",
        "errorCode agra_rcs_decode(EXIStream* strm, Index len, String* s, Index typeId); /* agra_lacal RCS hooks */\n"
        "errorCode agra_rcs_check_len(EXIStream* strm, UnsignedInteger len, Index typeId);\n\n"
        "errorCode decodeStringValue(EXIStream* strm, QNameID qnameID, String* value, Index typeId)\n",
    ),
    (
        "src/contentIO/src/bodyDecode.c",
        "\t\t\t\tTRY(decodeStringValue(strm, localQNameID, &value));\n",
        "\t\t\t\tTRY(decodeStringValue(strm, localQNameID, &value, typeId)); /* agra_lacal: typeId for RCS */\n",
    ),
    # closeEXIStream always wrote bufferIndx + 1 bytes. When the stream ends on a byte boundary that last
    # byte holds no bits of this stream, only stale buffer content, which then went out over the air
    # (found as a 1-byte difference from EXIficient in 81 of 860 messages).
    (
        "src/contentIO/src/EXISerializer.c",
        "\t\tif((Index)strm->buffer.ioStrm.readWriteToStream(strm->buffer.buf, strm->context.bufferIndx + 1, "
        "strm->buffer.ioStrm.stream) < strm->context.bufferIndx + 1)\n",
        "\t\tIndex agraLen = strm->context.bufferIndx + (strm->context.bitPointer != 0 ? 1 : 0); "
        "/* agra_lacal fix: no stale trailing byte */\n"
        "\t\tif((Index)strm->buffer.ioStrm.readWriteToStream(strm->buffer.buf, agraLen, "
        "strm->buffer.ioStrm.stream) < agraLen)\n",
    ),
    # Hooks for the ICD Table 8-31 DateTimeTable DTR, implemented in native/exi/agra_exi.c.
    (
        "src/streamIO/src/streamEncode.c",
        "errorCode encodeDateTimeValue(EXIStream* strm, EXIType dtType, EXIPDateTime dt_val)\n{\n"
        "\terrorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;\n",
        "int agra_dt_active(void); /* agra_lacal DTR hook */\nerrorCode agra_dt_encode(EXIStream* strm, EXIPDateTime v);\n"
        "errorCode encodeDateTimeValue(EXIStream* strm, EXIType dtType, EXIPDateTime dt_val)\n{\n"
        "\terrorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;\n\n"
        "\tif(dtType == VALUE_TYPE_DATE_TIME && agra_dt_active())\n\t\treturn agra_dt_encode(strm, dt_val);\n",
    ),
    (
        "src/streamIO/src/streamDecode.c",
        'dt_val->presenceMask = 0;\n\n\tDEBUG_MSG(INFO, DEBUG_STREAM_IO, (">> (dateTime)"));\n',
        'dt_val->presenceMask = 0;\n\n\tDEBUG_MSG(INFO, DEBUG_STREAM_IO, (">> (dateTime)"));\n\n'
        "\tif(dtType == VALUE_TYPE_DATE_TIME && agra_dt_active()) /* agra_lacal DTR hook */\n"
        "\t\treturn agra_dt_decode(strm, dt_val);\n",
    ),
    (
        "src/streamIO/src/streamDecode.c",
        "errorCode decodeDateTimeValue(EXIStream* strm, EXIType dtType, EXIPDateTime* dt_val)\n",
        "int agra_dt_active(void); /* agra_lacal DTR hook */\nerrorCode agra_dt_decode(EXIStream* strm, EXIPDateTime* v);\n"
        "errorCode decodeDateTimeValue(EXIStream* strm, EXIType dtType, EXIPDateTime* dt_val)\n",
    ),
]


def fetch() -> None:
    THIRD.mkdir(exist_ok=True)
    print(f"downloading {EXIP_URL}")
    with urllib.request.urlopen(EXIP_URL) as r:
        data = r.read()
    zipfile.ZipFile(io.BytesIO(data)).extractall(THIRD)


def apply_patches() -> None:
    for rel, old, new in PATCHES:
        p = EXIP / rel
        text = p.read_text(encoding="latin-1")
        if new in text:
            continue
        if old not in text:
            raise SystemExit(f"patch target not found in {rel}; exip version mismatch?")
        p.write_text(text.replace(old, new, 1), encoding="latin-1", newline="")
        print(f"patched {rel}")


def compile_codec(cc: list[str]) -> Path:
    src = EXIP / "src"
    sources = []
    for mod in ["common", "contentIO", "grammar", "grammarGen", "streamIO", "stringTables"]:
        sources += sorted((src / mod / "src").glob("*.c"))
    sources += sorted((src / "grammarGen" / "xmlSchema").glob("*.c"))
    sources.append(NATIVE / "agra_exi.c")
    includes = [src / m / "include" for m in ["common", "contentIO", "grammar", "grammarGen", "streamIO", "stringTables"]]
    BUILD.mkdir(parents=True, exist_ok=True)
    # In-process build: exip's debug mode prints errors and keeps assert() on, which would abort Python.
    config = BUILD / "config"
    config.mkdir(exist_ok=True)
    text = (EXIP / "build" / "gcc" / "pc" / "exipConfig.h").read_text(encoding="latin-1")
    debug_on = "#define EXIP_DEBUG  \t   ON"
    if debug_on not in text:
        raise SystemExit("EXIP_DEBUG setting not found in exipConfig.h")
    # exip only gets <stdio.h> through its debug header, yet treeTableBuild.c always calls sprintf.
    text = "#include <stdio.h>\n" + text.replace(debug_on, "#define EXIP_DEBUG  \t   OFF")
    (config / "exipConfig.h").write_text(text, encoding="latin-1")
    includes += [EXIP / "include", config]
    lib = BUILD / ("agra_exi.dll" if os.name == "nt" else "libagra_exi.so")
    cmd = [*cc, "-shared", "-O2", "-fno-sanitize=undefined", "-DGRAMMAR_GEN_SCHEMA", "-w",
           *[f"-I{i}" for i in includes], *map(str, sources), "-o", str(lib)]
    print(f"compiling {len(sources)} files with {' '.join(cc)}")
    subprocess.run(cmd, check=True)
    return lib


def encode_schemas() -> None:
    from dms.exi import encode_schemaless, grammar_xsd, xsd_to_events

    out = BUILD / "schema"
    out.mkdir(parents=True, exist_ok=True)
    for name in XSDS:
        events = xsd_to_events(grammar_xsd((SCHEMA_DIR / name).read_bytes()))
        data = encode_schemaless(events)
        (out / f"{name}.exi").write_bytes(data)
        print(f"{name}: {len(events):,} B events -> {len(data):,} B EXI")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true", help="download exip if third_party/ has no copy")
    ap.add_argument("--cc", default=os.environ.get("CC"), help="C compiler command (default: zig cc from ziglang)")
    a = ap.parse_args()
    if not EXIP.exists():
        if not a.fetch:
            raise SystemExit(f"{EXIP} not found; run with --fetch or unpack exip-{EXIP_VERSION}.zip into third_party/")
        fetch()
    apply_patches()
    cc = shlex.split(a.cc) if a.cc else [sys.executable, "-m", "ziglang", "cc"]
    lib = compile_codec(cc)
    encode_schemas()
    print(f"done: {lib.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
