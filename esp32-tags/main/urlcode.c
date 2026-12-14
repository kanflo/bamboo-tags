/*
 * Percent-encoding of URL query values, see urlcode.h
 */
#include <ctype.h>
#include "urlcode.h"

static const char HEX[] = "0123456789ABCDEF";

uint32_t url_encode(char *dest, const char *src, size_t len)
{
    char *d = dest;
    for (size_t i = 0; i < len; i++) {
        unsigned char c = (unsigned char) src[i];
        if (isalnum(c) || c == '-' || c == '.' || c == '_' || c == '~') {
            *d++ = (char) c;
        } else {
            *d++ = '%';
            *d++ = HEX[c >> 4];
            *d++ = HEX[c & 0x0f];
        }
    }
    return (uint32_t) (d - dest);
}

static int hex_value(char c)
{
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

void url_decode(char *dest, const char *src, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        int high, low;
        if (src[i] == '%' && i + 2 < len &&
            (high = hex_value(src[i + 1])) >= 0 && (low = hex_value(src[i + 2])) >= 0) {
            *dest++ = (char) (high << 4 | low);
            i += 2;
        } else {
            *dest++ = src[i];
        }
    }
}
