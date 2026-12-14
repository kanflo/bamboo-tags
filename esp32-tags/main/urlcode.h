#ifndef __URLCODE_H__
#define __URLCODE_H__

#include <stddef.h>
#include <stdint.h>

/**
 * @brief Percent-encode a string for a URL query, all but letters, digits and "-._~"
 *
 * @param dest Destination, 3 * len bytes at most are written. Not null terminated.
 * @param src The string to encode
 * @param len Length of src
 * @return uint32_t Bytes written to dest
 */
uint32_t url_encode(char *dest, const char *src, size_t len);

/**
 * @brief Decode a percent-encoded string. A "%" not followed by two hex digits is kept as it is.
 *
 * @param dest Destination, len bytes at most are written. Not null terminated, pass a zeroed
 *             buffer of at least len + 1 bytes.
 * @param src The string to decode
 * @param len Length of src
 */
void url_decode(char *dest, const char *src, size_t len);

#endif // __URLCODE_H__
