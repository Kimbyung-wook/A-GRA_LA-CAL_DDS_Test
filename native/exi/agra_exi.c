/*
 * agra_exi - shared library bridging XML (prepared by Python, dms/exi.py) and the exip EXI library.
 *
 * The XSD grammars are built once by agra_exi_open(); encode/decode then reuse them. exip updates the
 * schema tables while a stream is open and restores them when it closes, so calls on one handle must
 * not overlap (dms/exi.py holds a lock).
 *
 * Event lines (UTF-8, fields separated by TAB; "\\", "\t", "\n", "\r" escaped with a backslash):
 *   SD | ED | EE
 *   SE <uri> <local> <prefix>
 *   NS <uri> <prefix> <local-element-ns 0|1>
 *   AT <uri> <local> <lexical value>
 *   XT <uri> <local>                xsi:type with the given QName value
 *   CH <lexical value>
 *
 * Typed values are converted here from their XML Schema lexical form according to the value type
 * exip expects for the current element/attribute (exip does not convert strings implicitly).
 * A-GRA 6.0a uses only string/enum, integer types, boolean, float/double, hexBinary, time, dateTime
 * and duration (encoded as string), so list and base64Binary values are rejected.
 */
#define __USE_MINGW_ANSI_STDIO 1
#include <ctype.h>
#include <limits.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "EXIParser.h"
#include "EXISerializer.h"
#include "grammarGenerator.h"
#include "stringManipulate.h"
#include "ioUtil.h"
#include "streamDecode.h"
#include "streamEncode.h"

#ifdef _WIN32
#define AGRA_EXPORT __declspec(dllexport)
#else
#define AGRA_EXPORT __attribute__((visibility("default")))
#endif

#define AGRA_STRICT 1
#define AGRA_PREFIXES 2
#define AGRA_OPTIONS 4 /* encode: EXI Options in the header */
#define AGRA_COOKIE 8  /* encode: "$EXI" cookie */
#define AGRA_OOB 16    /* decode: options are out-of-band */
#define AGRA_REQUIRE_STRICT 32 /* decode: reject streams that do not declare the strict option */
#define AGRA_DTR 64    /* encode/decode: DateTimeTable DTR */

#define MAX_SCHEMA_FILES 10
#define IO_BUF 65536
#define MAX_FIELDS 4
#define FLOAT_SPECIAL_EXP (-(1 << 14))

static const char XSI_NS[] = "http://www.w3.org/2001/XMLSchema-instance";

typedef struct agra_exi {
    EXIPSchema schema;
} agra_exi;

struct err_buf {
    char* s;
    size_t n;
    int set;
};

static void fail(struct err_buf* e, const char* fmt, ...)
{
    va_list ap;
    if (e->set || e->n == 0)
        return; /* keep the first error */
    va_start(ap, fmt);
    vsnprintf(e->s, e->n, fmt, ap);
    va_end(ap);
    e->set = 1;
}

/* ------------------------------------------------------------------ output buffer */

struct sink {
    char* p;
    size_t n, cap;
    int oom;
};

static void sink_put(struct sink* s, const char* d, size_t n)
{
    if (s->oom)
        return;
    if (s->n + n + 1 > s->cap) {
        size_t cap = s->cap ? s->cap : 4096;
        char* q;
        while (s->n + n + 1 > cap)
            cap *= 2;
        q = (char*)realloc(s->p, cap);
        if (!q) {
            s->oom = 1;
            return;
        }
        s->p = q;
        s->cap = cap;
    }
    if (n)
        memcpy(s->p + s->n, d, n);
    s->n += n;
}

static void sink_s(struct sink* s, const char* z) { sink_put(s, z, strlen(z)); }
static void sink_c(struct sink* s, char c) { sink_put(s, &c, 1); }

static void sink_f(struct sink* s, const char* fmt, ...)
{
    char tmp[64];
    int n;
    va_list ap;
    va_start(ap, fmt);
    n = vsnprintf(tmp, sizeof(tmp), fmt, ap);
    va_end(ap);
    if (n > 0)
        sink_put(s, tmp, (size_t)n < sizeof(tmp) ? (size_t)n : sizeof(tmp) - 1);
}

static size_t sink_write(void* buf, size_t size, void* stream)
{
    struct sink* s = (struct sink*)stream;
    sink_put(s, (const char*)buf, size);
    return s->oom ? 0 : size;
}

/* ------------------------------------------------------------------ DateTimeTable DTR (ICD Table 8-31) */

/*
 * Every xsd:dateTime goes through a per-stream table. A value is coded as:
 *   Boolean true,  n-bit index                                  repeat of a table entry
 *   Boolean false, special year, n-bit index, non-matching parts partial match (see DT_* levels)
 *   Boolean false, year, MonthDay, Time, fraction, zone          no match (EXI 7.1.8 except the year)
 * n = ceil(log2(table size)). Years are Unsigned Integers: (y-2000)*2 for y >= 2000, otherwise
 * |y-2000-6|*2+1, which leaves the magnitudes 1..5 with the low bit set as the special year values
 * -1..-5. A partial match inherits the zone of the matched entry (the ICD lists no zone among the
 * non-matching parts), so entries with another zone never match partially.
 * Every value that is not an exact repeat is added to the table.
 */
enum { DT_NONE = 0, DT_YM = 1, DT_YMD = 2, DT_YMDH = 3, DT_YMDHM = 4, DT_YMDHMS = 5, DT_FULL = 6 };

struct dt_table {
    EXIPDateTime* e;
    size_t n, cap;
};

#if defined(_MSC_VER)
static __declspec(thread) struct dt_table* g_dt;
#else
static __thread struct dt_table* g_dt; /* set for the duration of one encode/decode call */
#endif

int agra_dt_active(void) { return g_dt != NULL; }

static int dt_add(struct dt_table* t, const EXIPDateTime* v)
{
    if (t->n == t->cap) {
        size_t cap = t->cap ? t->cap * 2 : 8;
        EXIPDateTime* q = (EXIPDateTime*)realloc(t->e, cap * sizeof(*q));
        if (!q) return -1;
        t->e = q;
        t->cap = cap;
    }
    t->e[t->n++] = *v;
    return 0;
}

static int dt_has_tz(const EXIPDateTime* a) { return IS_PRESENT(a->presenceMask, TZONE_PRESENCE) ? 1 : 0; }
static int dt_has_fr(const EXIPDateTime* a) { return IS_PRESENT(a->presenceMask, FRACT_PRESENCE) ? 1 : 0; }

static int dt_level(const EXIPDateTime* a, const EXIPDateTime* b)
{
    const struct tm* x = &a->dateTime;
    const struct tm* y = &b->dateTime;
    int lvl;
    if (dt_has_tz(a) != dt_has_tz(b) || (dt_has_tz(a) && a->TimeZone != b->TimeZone)) return DT_NONE;
    if (x->tm_year != y->tm_year || x->tm_mon != y->tm_mon) return DT_NONE;
    lvl = DT_YM;
    if (x->tm_mday != y->tm_mday) return lvl;
    lvl = DT_YMD;
    if (x->tm_hour != y->tm_hour) return lvl;
    lvl = DT_YMDH;
    if (x->tm_min != y->tm_min) return lvl;
    lvl = DT_YMDHM;
    if (x->tm_sec != y->tm_sec) return lvl;
    lvl = DT_YMDHMS;
    if (dt_has_fr(a) != dt_has_fr(b)) return lvl;
    if (dt_has_fr(a) && (a->fSecs.value != b->fSecs.value || a->fSecs.offset != b->fSecs.offset)) return lvl;
    return DT_FULL;
}

static errorCode dt_put_fraction(EXIStream* strm, const EXIPDateTime* v)
{
    errorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;
    UnsignedInteger rev = 0;
    unsigned int tmp = v->fSecs.value;
    int digits = 0;

    if (!dt_has_fr(v))
        return encodeBoolean(strm, FALSE);
    for (; tmp != 0; tmp /= 10, digits++)
        rev = rev * 10 + (tmp % 10);
    for (; digits < v->fSecs.offset + 1; digits++)
        rev *= 10;
    TRY(encodeBoolean(strm, TRUE));
    return encodeUnsignedInteger(strm, rev);
}

errorCode agra_dt_encode(EXIStream* strm, EXIPDateTime v)
{
    errorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;
    struct dt_table* t = g_dt;
    const struct tm* tm = &v.dateTime;
    unsigned char bits = t->n ? getBitsNumber((uint64_t)(t->n - 1)) : 0;
    size_t i, best = 0;
    int level = DT_NONE;

    for (i = 0; i < t->n && level != DT_FULL; i++) {
        int l = dt_level(&v, &t->e[i]);
        if (l > level) { level = l; best = i; }
    }
    if (level == DT_FULL) {
        TRY(encodeBoolean(strm, TRUE));
        return encodeNBitUnsignedInteger(strm, bits, (unsigned int)best);
    }
    TRY(encodeBoolean(strm, FALSE));
    if (level != DT_NONE) {
        /* special year -k: magnitude k, low bit set */
        int k = DT_YMDHMS + 1 - level;
        TRY(encodeUnsignedInteger(strm, (UnsignedInteger)k * 2 + 1));
        TRY(encodeNBitUnsignedInteger(strm, bits, (unsigned int)best));
        switch (level) {
        case DT_YM:
            TRY(encodeNBitUnsignedInteger(strm, 5, (unsigned int)tm->tm_mday));
            /* fall through */
        case DT_YMD:
            TRY(encodeNBitUnsignedInteger(strm, 17, (unsigned int)((tm->tm_hour * 64 + tm->tm_min) * 64 + tm->tm_sec)));
            break;
        case DT_YMDH:
            TRY(encodeNBitUnsignedInteger(strm, 12, (unsigned int)(tm->tm_min * 64 + tm->tm_sec)));
            break;
        case DT_YMDHM:
            TRY(encodeNBitUnsignedInteger(strm, 6, (unsigned int)tm->tm_sec));
            break;
        default:
            break;
        }
        TRY(dt_put_fraction(strm, &v));
    } else {
        int y = tm->tm_year + 1900;
        UnsignedInteger coded = y >= 2000 ? (UnsignedInteger)(y - 2000) * 2 : (UnsignedInteger)(2006 - y) * 2 + 1;
        TRY(encodeUnsignedInteger(strm, coded));
        TRY(encodeNBitUnsignedInteger(strm, 9, (unsigned int)((tm->tm_mon + 1) * 32 + tm->tm_mday)));
        TRY(encodeNBitUnsignedInteger(strm, 17, (unsigned int)((tm->tm_hour * 64 + tm->tm_min) * 64 + tm->tm_sec)));
        TRY(dt_put_fraction(strm, &v));
        if (dt_has_tz(&v)) {
            TRY(encodeBoolean(strm, TRUE));
            TRY(encodeNBitUnsignedInteger(strm, 11, (unsigned int)(v.TimeZone + 896)));
        } else {
            TRY(encodeBoolean(strm, FALSE));
        }
    }
    return dt_add(t, &v) == 0 ? EXIP_OK : EXIP_MEMORY_ALLOCATION_ERROR;
}

static errorCode dt_get_fraction(EXIStream* strm, EXIPDateTime* v)
{
    errorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;
    boolean present = FALSE;
    UnsignedInteger rev = 0;
    unsigned int value = 0;
    int digits = 0;

    v->presenceMask = (uint8_t)(v->presenceMask & ~FRACT_PRESENCE);
    v->fSecs.value = 0;
    v->fSecs.offset = 0;
    TRY(decodeBoolean(strm, &present));
    if (!present)
        return EXIP_OK;
    TRY(decodeUnsignedInteger(strm, &rev));
    for (; rev != 0; rev /= 10, digits++) {
        if (digits >= 9) return EXIP_INVALID_EXI_INPUT;
        value = value * 10 + (unsigned int)(rev % 10);
    }
    if (digits == 0)
        return EXIP_OK; /* a zero fraction carries no information */
    v->fSecs.value = value;
    v->fSecs.offset = (unsigned char)(digits - 1);
    v->presenceMask |= FRACT_PRESENCE;
    return EXIP_OK;
}

errorCode agra_dt_decode(EXIStream* strm, EXIPDateTime* v)
{
    errorCode tmp_err_code = EXIP_UNEXPECTED_ERROR;
    struct dt_table* t = g_dt;
    unsigned char bits = t->n ? getBitsNumber((uint64_t)(t->n - 1)) : 0;
    boolean repeated = FALSE;
    unsigned int index = 0, bitsval = 0;
    UnsignedInteger coded = 0;

    memset(v, 0, sizeof(*v));
    TRY(decodeBoolean(strm, &repeated));
    if (repeated) {
        if (t->n == 0) return EXIP_INVALID_EXI_INPUT;
        TRY(decodeNBitUnsignedInteger(strm, bits, &index));
        if (index >= t->n) return EXIP_INVALID_EXI_INPUT;
        *v = t->e[index];
        return EXIP_OK;
    }
    TRY(decodeUnsignedInteger(strm, &coded));
    if ((coded & 1) && coded / 2 >= 1 && coded / 2 <= 5) {
        int k = (int)(coded / 2);
        if (t->n == 0) return EXIP_INVALID_EXI_INPUT;
        TRY(decodeNBitUnsignedInteger(strm, bits, &index));
        if (index >= t->n) return EXIP_INVALID_EXI_INPUT;
        *v = t->e[index];
        switch (k) {
        case 5:
            TRY(decodeNBitUnsignedInteger(strm, 5, &bitsval));
            v->dateTime.tm_mday = (int)bitsval;
            /* fall through */
        case 4:
            TRY(decodeNBitUnsignedInteger(strm, 17, &bitsval));
            v->dateTime.tm_hour = (int)(bitsval / 4096);
            v->dateTime.tm_min = (int)((bitsval / 64) % 64);
            v->dateTime.tm_sec = (int)(bitsval % 64);
            break;
        case 3:
            TRY(decodeNBitUnsignedInteger(strm, 12, &bitsval));
            v->dateTime.tm_min = (int)(bitsval / 64);
            v->dateTime.tm_sec = (int)(bitsval % 64);
            break;
        case 2:
            TRY(decodeNBitUnsignedInteger(strm, 6, &bitsval));
            v->dateTime.tm_sec = (int)bitsval;
            break;
        default:
            break;
        }
        TRY(dt_get_fraction(strm, v));
    } else {
        boolean zone = FALSE;
        UnsignedInteger mag = coded / 2;
        if (mag > 1000000) return EXIP_INVALID_EXI_INPUT;
        if (coded & 1) {
            if (mag < 7) return EXIP_INVALID_EXI_INPUT; /* -6 is unused, -1..-5 handled above */
            v->dateTime.tm_year = 2006 - (int)mag - 1900;
        } else {
            v->dateTime.tm_year = (int)mag + 2000 - 1900;
        }
        TRY(decodeNBitUnsignedInteger(strm, 9, &bitsval));
        v->dateTime.tm_mon = (int)(bitsval / 32) - 1;
        v->dateTime.tm_mday = (int)(bitsval % 32);
        TRY(decodeNBitUnsignedInteger(strm, 17, &bitsval));
        v->dateTime.tm_hour = (int)(bitsval / 4096);
        v->dateTime.tm_min = (int)((bitsval / 64) % 64);
        v->dateTime.tm_sec = (int)(bitsval % 64);
        TRY(dt_get_fraction(strm, v));
        TRY(decodeBoolean(strm, &zone));
        if (zone) {
            TRY(decodeNBitUnsignedInteger(strm, 11, &bitsval));
            if (bitsval > 1851) return EXIP_INVALID_EXI_INPUT;
            v->TimeZone = (int16_t)((int)bitsval - 896);
            v->presenceMask |= TZONE_PRESENCE;
        }
    }
    return dt_add(t, v) == 0 ? EXIP_OK : EXIP_MEMORY_ALLOCATION_ERROR;
}

/* ------------------------------------------------------------------ escaping */

static void unescape(char* s)
{
    char *r = s, *w = s;
    while (*r) {
        if (*r == '\\' && r[1]) {
            r++;
            switch (*r) {
            case 't': *w++ = '\t'; break;
            case 'n': *w++ = '\n'; break;
            case 'r': *w++ = '\r'; break;
            default: *w++ = *r; break;
            }
            r++;
        } else {
            *w++ = *r++;
        }
    }
    *w = '\0';
}

static void put_escaped(struct sink* o, const char* s, size_t n)
{
    size_t i;
    for (i = 0; i < n; i++) {
        char c = s[i];
        switch (c) {
        case '\\': sink_s(o, "\\\\"); break;
        case '\t': sink_s(o, "\\t"); break;
        case '\n': sink_s(o, "\\n"); break;
        case '\r': sink_s(o, "\\r"); break;
        default: sink_c(o, c); break;
        }
    }
}

static void put_str(struct sink* o, const String* s)
{
    if (s != NULL && s->str != NULL)
        put_escaped(o, s->str, s->length);
}

/* ------------------------------------------------------------------ lexical -> typed */

static int parse_float(const char* s, Float* out)
{
    int64_t mant = 0;
    int exp = 0, neg = 0, digits = 0, eneg = 0, e = 0;
    const char* p = s;

    while (isspace((unsigned char)*p)) p++;
    if (strcmp(p, "INF") == 0 || strcmp(p, "+INF") == 0) { out->mantissa = 1; out->exponent = FLOAT_SPECIAL_EXP; return 0; }
    if (strcmp(p, "-INF") == 0) { out->mantissa = -1; out->exponent = FLOAT_SPECIAL_EXP; return 0; }
    if (strcmp(p, "NaN") == 0) { out->mantissa = 0; out->exponent = FLOAT_SPECIAL_EXP; return 0; }

    if (*p == '+' || *p == '-') neg = (*p++ == '-');
    for (; isdigit((unsigned char)*p); p++) {
        if (digits < 18) { mant = mant * 10 + (*p - '0'); if (mant) digits++; }
        else exp++;
    }
    if (*p == '.') {
        for (p++; isdigit((unsigned char)*p); p++) {
            if (digits < 18) { mant = mant * 10 + (*p - '0'); if (mant) digits++; exp--; }
        }
    }
    if (*p == 'e' || *p == 'E') {
        p++;
        if (*p == '+' || *p == '-') eneg = (*p++ == '-');
        if (!isdigit((unsigned char)*p)) return -1;
        for (; isdigit((unsigned char)*p); p++) if (e < 100000) e = e * 10 + (*p - '0');
        exp += eneg ? -e : e;
    }
    while (isspace((unsigned char)*p)) p++;
    if (*p) return -1;
    while (mant != 0 && mant % 10 == 0) { mant /= 10; exp++; }  /* canonical: no trailing zeros */
    if (mant == 0) exp = 0;
    if (exp >= (1 << 14) || exp <= FLOAT_SPECIAL_EXP) return -1;
    out->mantissa = neg ? -mant : mant;
    out->exponent = (int16_t)exp;
    return 0;
}

static int parse_2(const char* p) { return (p[0] - '0') * 10 + (p[1] - '0'); }

/* [-]YYYY-MM-DD[Thh:mm:ss[.f]][tz] or hh:mm:ss[.f][tz] or YYYY-MM-DD[tz] */
static int parse_datetime(const char* s, EXIPDateTime* dt)
{
    const char* p = s;
    memset(dt, 0, sizeof(*dt));
    dt->dateTime.tm_year = INT_MIN;
    dt->dateTime.tm_mon = INT_MIN;
    dt->dateTime.tm_mday = INT_MIN;
    dt->dateTime.tm_hour = INT_MIN;
    dt->dateTime.tm_min = INT_MIN;
    dt->dateTime.tm_sec = INT_MIN;

    if (strlen(p) >= 8 && p[2] == ':' && p[5] == ':') {
        /* time only */
    } else {
        int neg = 0, y = 0, nd = 0;
        if (*p == '-') { neg = 1; p++; }
        while (isdigit((unsigned char)*p)) { y = y * 10 + (*p++ - '0'); nd++; }
        if (nd < 4 || strlen(p) < 6 || *p != '-' || p[3] != '-') return -1;
        dt->dateTime.tm_year = (neg ? -y : y) - 1900;
        dt->dateTime.tm_mon = parse_2(p + 1) - 1;
        dt->dateTime.tm_mday = parse_2(p + 4);
        p += 6;
        if (*p == 'T') p++;
        else goto tz;
    }
    if (strlen(p) < 8 || p[2] != ':' || p[5] != ':') return -1;
    dt->dateTime.tm_hour = parse_2(p);
    dt->dateTime.tm_min = parse_2(p + 3);
    dt->dateTime.tm_sec = parse_2(p + 6);
    p += 8;
    if (*p == '.') {
        unsigned int v = 0;
        int n = 0;
        for (p++; isdigit((unsigned char)*p); p++)
            if (n < 9) { v = v * 10 + (unsigned)(*p - '0'); n++; }
        /* drop trailing zeros; exip stores value + (digit count - 1) */
        while (n > 0 && v % 10 == 0) { v /= 10; n--; }
        if (v != 0) {
            dt->fSecs.value = v;
            dt->fSecs.offset = (unsigned char)(n - 1);
            dt->presenceMask |= FRACT_PRESENCE;
        }
    }
tz:
    if (*p == 'Z') {
        dt->TimeZone = 0;
        dt->presenceMask |= TZONE_PRESENCE;
        p++;
    } else if ((*p == '+' || *p == '-') && strlen(p) >= 6 && p[3] == ':') {
        int tz = parse_2(p + 1) * 64 + parse_2(p + 4);
        dt->TimeZone = (int16_t)(*p == '-' ? -tz : tz);
        dt->presenceMask |= TZONE_PRESENCE;
        p += 6;
    }
    return *p ? -1 : 0;
}

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* ------------------------------------------------------------------ encoder */

static errorCode write_value(EXIStream* strm, EXITypeClass vt, const char* v, struct err_buf* e)
{
    errorCode err;
    String str;

    switch (vt) {
    case VALUE_TYPE_INTEGER_CLASS: {
        char* end;
        long long x = strtoll(v, &end, 10);
        if (end == v || *end) { fail(e, "bad integer '%s'", v); return EXIP_INVALID_EXI_INPUT; }
        return serialize.intData(strm, (Integer)x);
    }
    case VALUE_TYPE_BOOLEAN_CLASS:
        if (strcmp(v, "true") == 0 || strcmp(v, "1") == 0) return serialize.booleanData(strm, TRUE);
        if (strcmp(v, "false") == 0 || strcmp(v, "0") == 0) return serialize.booleanData(strm, FALSE);
        fail(e, "bad boolean '%s'", v);
        return EXIP_INVALID_EXI_INPUT;
    case VALUE_TYPE_FLOAT_CLASS:
    case VALUE_TYPE_DECIMAL_CLASS: {
        Float f;
        if (parse_float(v, &f) != 0) { fail(e, "bad number '%s'", v); return EXIP_INVALID_EXI_INPUT; }
        return vt == VALUE_TYPE_FLOAT_CLASS ? serialize.floatData(strm, f) : serialize.decimalData(strm, f);
    }
    case VALUE_TYPE_DATE_TIME_CLASS: {
        EXIPDateTime dt;
        if (parse_datetime(v, &dt) != 0) { fail(e, "bad date/time '%s'", v); return EXIP_INVALID_EXI_INPUT; }
        return serialize.dateTimeData(strm, dt);
    }
    case VALUE_TYPE_BINARY_CLASS: {
        size_t n = strlen(v), i;
        char* b;
        if (n % 2) { fail(e, "odd-length hexBinary"); return EXIP_INVALID_EXI_INPUT; }
        b = (char*)malloc(n / 2 + 1);
        if (!b) return EXIP_MEMORY_ALLOCATION_ERROR;
        for (i = 0; i < n / 2; i++) {
            int hi = hexval(v[2 * i]), lo = hexval(v[2 * i + 1]);
            if (hi < 0 || lo < 0) { free(b); fail(e, "bad hexBinary"); return EXIP_INVALID_EXI_INPUT; }
            b[i] = (char)(hi * 16 + lo);
        }
        err = serialize.binaryData(strm, b, (Index)(n / 2));
        free(b);
        return err;
    }
    case VALUE_TYPE_LIST_CLASS:
        fail(e, "list values are not supported");
        return EXIP_NOT_IMPLEMENTED_YET;
    default:
        err = asciiToString(v, &str, &strm->memList, TRUE);
        if (err != EXIP_OK) return err;
        return serialize.stringData(strm, str);
    }
}

static int split(char* line, char** f)
{
    int n = 0, i;
    f[n++] = line;
    while (*line && n <= MAX_FIELDS) {
        if (*line == '\t') { *line = '\0'; f[n++] = line + 1; }
        line++;
    }
    for (i = 0; i < n; i++) unescape(f[i]);
    return n;
}

#define CHECK(call, what) do { errorCode e_ = (call); if (e_ != EXIP_OK) { \
    fail(&e, "%s failed at event line %lu (exip error %d)", what, line_no, (int)e_); goto done; } } while (0)

static int encode_events(EXIPSchema* schema, int flags, char* events, struct sink* out, struct err_buf* ep)
{
    struct err_buf e = *ep;
    EXIStream strm;
    BinaryBuffer buffer;
    char* iobuf = (char*)malloc(IO_BUF);
    char* f[MAX_FIELDS + 1];
    EXITypeClass vt = VALUE_TYPE_NONE_CLASS;
    unsigned long line_no = 0;
    String xsi_uri, xsi_type;
    int opened = 0;
    char* line = events;

    if (!iobuf) { fail(&e, "out of memory"); goto done; }
    buffer.buf = iobuf;
    buffer.bufLen = IO_BUF;
    buffer.bufContent = 0;
    buffer.ioStrm.readWriteToStream = sink_write;
    buffer.ioStrm.stream = out;

    serialize.initHeader(&strm);
    strm.header.has_cookie = (flags & AGRA_COOKIE) ? TRUE : FALSE;
    strm.header.has_options = (flags & AGRA_OPTIONS) ? TRUE : FALSE;
    if (flags & AGRA_STRICT) SET_STRICT(strm.header.opts.enumOpt);
    if (flags & AGRA_PREFIXES) SET_PRESERVED(strm.header.opts.preserve, PRESERVE_PREFIXES);

    CHECK(serialize.initStream(&strm, buffer, schema), "initStream");
    opened = 1;
    CHECK(serialize.exiHeader(&strm), "exiHeader");
    CHECK(asciiToString(XSI_NS, &xsi_uri, &strm.memList, TRUE), "string");
    CHECK(asciiToString("type", &xsi_type, &strm.memList, TRUE), "string");

    while (line && *line) {
        char* nl = strchr(line, '\n');
        int n;
        if (nl) *nl = '\0';
        line_no++;
        if (*line == '\0') { line = nl ? nl + 1 : NULL; continue; }
        n = split(line, f);
        if (strcmp(f[0], "SD") == 0) {
            CHECK(serialize.startDocument(&strm), "startDocument");
        } else if (strcmp(f[0], "ED") == 0) {
            CHECK(serialize.endDocument(&strm), "endDocument");
        } else if (strcmp(f[0], "EE") == 0) {
            CHECK(serialize.endElement(&strm), "endElement");
            vt = VALUE_TYPE_NONE_CLASS;
        } else if (strcmp(f[0], "SE") == 0 && n >= 3) {
            String uri, ln, pfx;
            QName q;
            CHECK(asciiToString(f[1], &uri, &strm.memList, TRUE), "string");
            CHECK(asciiToString(f[2], &ln, &strm.memList, TRUE), "string");
            q.uri = &uri; q.localName = &ln; q.prefix = NULL;
            if (n >= 4 && *f[3]) {
                CHECK(asciiToString(f[3], &pfx, &strm.memList, TRUE), "string");
                q.prefix = &pfx;
            }
            CHECK(serialize.startElement(&strm, q, &vt), "startElement");
        } else if (strcmp(f[0], "NS") == 0 && n >= 4) {
            String uri, pfx;
            CHECK(asciiToString(f[1], &uri, &strm.memList, TRUE), "string");
            CHECK(asciiToString(f[2], &pfx, &strm.memList, TRUE), "string");
            CHECK(serialize.namespaceDeclaration(&strm, uri, pfx, f[3][0] == '1' ? TRUE : FALSE), "namespaceDeclaration");
        } else if (strcmp(f[0], "AT") == 0 && n >= 4) {
            String uri, ln;
            QName q;
            EXITypeClass avt;
            CHECK(asciiToString(f[1], &uri, &strm.memList, TRUE), "string");
            CHECK(asciiToString(f[2], &ln, &strm.memList, TRUE), "string");
            q.uri = &uri; q.localName = &ln; q.prefix = NULL;
            CHECK(serialize.attribute(&strm, q, TRUE, &avt), "attribute");
            CHECK(write_value(&strm, avt, f[3], &e), "attribute value");
        } else if (strcmp(f[0], "XT") == 0 && n >= 3) {
            String uri, ln;
            QName q, v;
            EXITypeClass avt;
            q.uri = &xsi_uri; q.localName = &xsi_type; q.prefix = NULL;
            CHECK(serialize.attribute(&strm, q, TRUE, &avt), "xsi:type");
            CHECK(asciiToString(f[1], &uri, &strm.memList, TRUE), "string");
            CHECK(asciiToString(f[2], &ln, &strm.memList, TRUE), "string");
            v.uri = &uri; v.localName = &ln; v.prefix = NULL;
            CHECK(serialize.qnameData(&strm, v), "xsi:type value");
        } else if (strcmp(f[0], "CH") == 0) {
            const char* v = n >= 2 ? f[1] : "";
            /* empty text inside complex content is not an event */
            if (!(*v == '\0' && vt == VALUE_TYPE_NONE_CLASS))
                CHECK(write_value(&strm, vt, v, &e), "character data");
        } else {
            fail(&e, "bad event at line %lu: %s", line_no, f[0]);
            goto done;
        }
        line = nl ? nl + 1 : NULL;
    }
    opened = 0;
    CHECK(serialize.closeEXIStream(&strm), "closeEXIStream");

done:
    if (opened)
        serialize.closeEXIStream(&strm); /* releases the stream and restores the schema tables */
    free(iobuf);
    if (out->oom) fail(&e, "out of memory");
    *ep = e;
    return e.set ? 1 : 0;
}

/* ------------------------------------------------------------------ decoder */

struct dec_state {
    struct sink* o;
    struct err_buf* e;
    int pending_attr; /* 1 = attribute name written, value expected; 2 = xsi:type */
};

static void begin_value(struct dec_state* s)
{
    if (s->pending_attr) { sink_c(s->o, '\t'); s->pending_attr = 0; }
    else sink_s(s->o, "CH\t");
}

static errorCode d_sd(void* a) { sink_s(((struct dec_state*)a)->o, "SD\n"); return EXIP_OK; }
static errorCode d_ed(void* a) { sink_s(((struct dec_state*)a)->o, "ED\n"); return EXIP_OK; }
static errorCode d_ee(void* a) { sink_s(((struct dec_state*)a)->o, "EE\n"); return EXIP_OK; }

static errorCode d_se(QName q, void* a)
{
    struct sink* o = ((struct dec_state*)a)->o;
    sink_s(o, "SE\t"); put_str(o, q.uri);
    sink_c(o, '\t'); put_str(o, q.localName);
    sink_c(o, '\t'); if (q.prefix) put_str(o, q.prefix);
    sink_c(o, '\n');
    return EXIP_OK;
}

static errorCode d_at(QName q, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    if (q.uri && q.uri->length == sizeof(XSI_NS) - 1 && memcmp(q.uri->str, XSI_NS, q.uri->length) == 0
        && q.localName && q.localName->length == 4 && memcmp(q.localName->str, "type", 4) == 0) {
        s->pending_attr = 2;
        return EXIP_OK;
    }
    sink_s(s->o, "AT\t"); put_str(s->o, q.uri);
    sink_c(s->o, '\t'); put_str(s->o, q.localName);
    s->pending_attr = 1;
    return EXIP_OK;
}

static errorCode d_ns(const String ns, const String pfx, boolean local, void* a)
{
    struct sink* o = ((struct dec_state*)a)->o;
    sink_s(o, "NS\t"); put_str(o, &ns);
    sink_c(o, '\t'); put_str(o, &pfx);
    sink_f(o, "\t%d\n", local ? 1 : 0);
    return EXIP_OK;
}

static errorCode d_str(const String v, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    begin_value(s);
    put_str(s->o, &v);
    sink_c(s->o, '\n');
    return EXIP_OK;
}

static errorCode d_int(Integer v, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    begin_value(s);
    sink_f(s->o, "%lld\n", (long long)v);
    return EXIP_OK;
}

static errorCode d_bool(boolean v, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    begin_value(s);
    sink_s(s->o, v ? "true\n" : "false\n");
    return EXIP_OK;
}

static void put_float(struct sink* o, Float f, int decimal)
{
    if (f.exponent == FLOAT_SPECIAL_EXP) {
        sink_s(o, f.mantissa == 1 ? "INF\n" : f.mantissa == -1 ? "-INF\n" : "NaN\n");
        return;
    }
    if (!decimal) {
        sink_f(o, "%lldE%d\n", (long long)f.mantissa, (int)f.exponent);
        return;
    }
    if (f.exponent >= 0) {
        int i;
        sink_f(o, "%lld", (long long)f.mantissa);
        for (i = 0; i < f.exponent; i++) sink_c(o, '0');
        sink_c(o, '\n');
        return;
    }
    {   /* decimal with negative exponent: insert the decimal point */
        char digits[32];
        long long m = f.mantissa < 0 ? -f.mantissa : f.mantissa;
        int len = snprintf(digits, sizeof(digits), "%lld", m), point = len + f.exponent;
        if (f.mantissa < 0) sink_c(o, '-');
        if (point <= 0) {
            sink_s(o, "0.");
            while (point++ < 0) sink_c(o, '0');
            sink_s(o, digits);
        } else {
            sink_put(o, digits, (size_t)point);
            sink_c(o, '.');
            sink_s(o, digits + point);
        }
        sink_c(o, '\n');
    }
}

static errorCode d_float(Float f, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    begin_value(s);
    put_float(s->o, f, 0);
    return EXIP_OK;
}

static errorCode d_dec(Decimal f, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    begin_value(s);
    put_float(s->o, f, 1);
    return EXIP_OK;
}

static errorCode d_dt(EXIPDateTime dt, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    struct sink* o = s->o;
    int date = dt.dateTime.tm_year != INT_MIN && dt.dateTime.tm_mday != INT_MIN;
    int time = dt.dateTime.tm_hour != INT_MIN;
    begin_value(s);
    if (date)
        sink_f(o, "%04d-%02d-%02d", dt.dateTime.tm_year + 1900, dt.dateTime.tm_mon + 1, dt.dateTime.tm_mday);
    if (time) {
        sink_f(o, "%s%02d:%02d:%02d", date ? "T" : "", dt.dateTime.tm_hour, dt.dateTime.tm_min, dt.dateTime.tm_sec);
        if (IS_PRESENT(dt.presenceMask, FRACT_PRESENCE)) {
            char d[16];
            int n = snprintf(d, sizeof(d), "%u", dt.fSecs.value), z;
            sink_c(o, '.');
            for (z = 0; z < dt.fSecs.offset + 1 - n; z++) sink_c(o, '0');
            sink_s(o, d);
        }
    }
    if (IS_PRESENT(dt.presenceMask, TZONE_PRESENCE)) {
        int tz = dt.TimeZone;
        if (tz == 0) sink_c(o, 'Z');
        else {
            char sign = tz < 0 ? '-' : '+';
            if (tz < 0) tz = -tz;
            sink_f(o, "%c%02d:%02d", sign, tz / 64, tz % 64);
        }
    }
    sink_c(o, '\n');
    return EXIP_OK;
}

static errorCode d_bin(const char* b, Index n, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    Index i;
    begin_value(s);
    for (i = 0; i < n; i++) sink_f(s->o, "%02X", (unsigned)(unsigned char)b[i]);
    sink_c(s->o, '\n');
    return EXIP_OK;
}

static errorCode d_qname(const QName q, void* a)
{
    struct dec_state* s = (struct dec_state*)a;
    s->pending_attr = 0;
    sink_s(s->o, "XT\t"); put_str(s->o, q.uri);
    sink_c(s->o, '\t'); put_str(s->o, q.localName);
    sink_c(s->o, '\n');
    return EXIP_OK;
}

static errorCode d_list(EXITypeClass t, unsigned int n, void* a)
{
    (void)t; (void)n;
    fail(((struct dec_state*)a)->e, "list values are not supported");
    return EXIP_NOT_IMPLEMENTED_YET;
}

static errorCode d_fatal(const errorCode code, const char* msg, void* a)
{
    fail(((struct dec_state*)a)->e, "decode error %d: %s", (int)code, msg ? msg : "");
    return EXIP_HANDLER_STOP;
}

static int decode_stream(EXIPSchema* schema, int flags, char* data, size_t n, struct sink* out, struct err_buf* e)
{
    Parser parser;
    BinaryBuffer buffer;
    struct dec_state st;
    errorCode err;

    st.o = out;
    st.e = e;
    st.pending_attr = 0;

    buffer.buf = data;
    buffer.bufLen = (Index)n;
    buffer.bufContent = (Index)n;
    buffer.ioStrm.readWriteToStream = NULL;
    buffer.ioStrm.stream = NULL;

    err = parse.initParser(&parser, buffer, &st);
    if (err != EXIP_OK) { fail(e, "initParser failed (exip error %d)", (int)err); return 1; }
    if (flags & AGRA_OOB) {
        makeDefaultOpts(&parser.strm.header.opts);
        if (flags & AGRA_STRICT) SET_STRICT(parser.strm.header.opts.enumOpt);
        if (flags & AGRA_PREFIXES) SET_PRESERVED(parser.strm.header.opts.preserve, PRESERVE_PREFIXES);
    }
    parser.handler.fatalError = d_fatal;
    parser.handler.error = d_fatal;
    parser.handler.startDocument = d_sd;
    parser.handler.endDocument = d_ed;
    parser.handler.startElement = d_se;
    parser.handler.endElement = d_ee;
    parser.handler.attribute = d_at;
    parser.handler.namespaceDeclaration = d_ns;
    parser.handler.stringData = d_str;
    parser.handler.intData = d_int;
    parser.handler.booleanData = d_bool;
    parser.handler.floatData = d_float;
    parser.handler.decimalData = d_dec;
    parser.handler.dateTimeData = d_dt;
    parser.handler.binaryData = d_bin;
    parser.handler.qnameData = d_qname;
    parser.handler.listData = d_list;

    err = parse.parseHeader(&parser, (flags & AGRA_OOB) ? TRUE : FALSE);
    if (err != EXIP_OK) {
        fail(e, "parseHeader failed (exip error %d)", (int)err);
        parse.destroyParser(&parser);
        return 1;
    }
    if ((flags & AGRA_REQUIRE_STRICT) && !WITH_STRICT(parser.strm.header.opts.enumOpt)) {
        fail(e, "stream is not EXI strict");
        parse.destroyParser(&parser);
        return 1;
    }
    err = parse.setSchema(&parser, schema);
    if (err != EXIP_OK) {
        fail(e, "setSchema failed (exip error %d)", (int)err);
        parse.destroyParser(&parser);
        return 1;
    }
    while ((err = parse.parseNext(&parser)) == EXIP_OK)
        ;
    parse.destroyParser(&parser);
    if (err != EXIP_PARSING_COMPLETE) { fail(e, "decode failed (exip error %d)", (int)err); return 1; }
    if (out->oom) { fail(e, "out of memory"); return 1; }
    return 0;
}

/* ------------------------------------------------------------------ exported API */

/* Build grammars from XSD documents encoded as schema-less EXI with Preserve.prefixes.
 * Returns a handle, or NULL with the reason in err. */
AGRA_EXPORT agra_exi* agra_exi_open(const char* const* docs, const size_t* lens, int count, char* err, size_t err_len)
{
    struct err_buf e;
    BinaryBuffer buf[MAX_SCHEMA_FILES];
    agra_exi* h = NULL;
    int i, made = 0;
    errorCode rc;

    e.s = err; e.n = err_len; e.set = 0;
    if (count < 1 || count > MAX_SCHEMA_FILES) { fail(&e, "bad schema document count %d", count); return NULL; }
    for (i = 0; i < count; i++) {
        buf[i].buf = (char*)malloc(lens[i] + 1);
        if (!buf[i].buf) { fail(&e, "out of memory"); goto done; }
        made = i + 1;
        memcpy(buf[i].buf, docs[i], lens[i]);
        buf[i].bufLen = (Index)lens[i] + 1;
        buf[i].bufContent = (Index)lens[i];
        buf[i].ioStrm.readWriteToStream = NULL;
        buf[i].ioStrm.stream = NULL;
    }
    h = (agra_exi*)malloc(sizeof(*h));
    if (!h) { fail(&e, "out of memory"); goto done; }
    rc = generateSchemaInformedGrammars(buf, (unsigned int)count, SCHEMA_FORMAT_XSD_EXI, NULL, &h->schema, NULL);
    if (rc != EXIP_OK) {
        fail(&e, "grammar generation failed (exip error %d)", (int)rc);
        free(h);
        h = NULL;
    }
done:
    for (i = 0; i < made; i++)
        free(buf[i].buf);
    return h;
}

AGRA_EXPORT void agra_exi_close(agra_exi* h)
{
    if (h) {
        destroySchema(&h->schema);
        free(h);
    }
}

/* h may be NULL for schema-less mode. On success *out must be released with agra_exi_free(). */
AGRA_EXPORT int agra_exi_encode(agra_exi* h, int flags, const char* events, size_t n,
                                char** out, size_t* out_len, char* err, size_t err_len)
{
    struct err_buf e;
    struct sink s = {NULL, 0, 0, 0};
    struct dt_table dt = {NULL, 0, 0};
    char* copy = (char*)malloc(n + 1);
    int rc;

    e.s = err; e.n = err_len; e.set = 0;
    *out = NULL; *out_len = 0;
    if (!copy) { fail(&e, "out of memory"); return 1; }
    memcpy(copy, events, n);
    copy[n] = '\0';
    sink_put(&s, "", 0); /* never hand back NULL for an empty result */
    if (flags & AGRA_DTR) g_dt = &dt;
    rc = encode_events(h ? &h->schema : NULL, flags, copy, &s, &e);
    g_dt = NULL;
    free(dt.e);
    free(copy);
    if (rc) { free(s.p); return rc; }
    *out = s.p; *out_len = s.n;
    return 0;
}

AGRA_EXPORT int agra_exi_decode(agra_exi* h, int flags, const char* data, size_t n,
                                char** out, size_t* out_len, char* err, size_t err_len)
{
    struct err_buf e;
    struct sink s = {NULL, 0, 0, 0};
    struct dt_table dt = {NULL, 0, 0};
    char* copy = (char*)malloc(n + 1);
    int rc;

    e.s = err; e.n = err_len; e.set = 0;
    *out = NULL; *out_len = 0;
    if (!copy) { fail(&e, "out of memory"); return 1; }
    memcpy(copy, data, n);
    sink_put(&s, "", 0);
    if (flags & AGRA_DTR) g_dt = &dt;
    rc = decode_stream(h ? &h->schema : NULL, flags, copy, n, &s, &e);
    g_dt = NULL;
    free(dt.e);
    free(copy);
    if (rc) { free(s.p); return rc; }
    *out = s.p; *out_len = s.n;
    return 0;
}

AGRA_EXPORT void agra_exi_free(char* p) { free(p); }
