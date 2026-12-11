#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"

#include "driver/rc522_spi.h"
#include "rc522_picc.h"
#include "picc/rc522_nxp.h"

#include <esp_check.h>
#include "esp_log.h"
static const char *TAG = "tag";

#include "config.h"
#include "tag.h"
#include "delay.h"
#include "health.h"
#include "reader.h"

#define TAG_DELIMITER "/"
#define TAG_START_MARKER "FLMNT"
#define TAG_END_MARKER "END"

//#define RC522_NXP_PAGE_SIZE (4)
#define RC522_NXP_READ_SIZE (RC522_NXP_PAGE_SIZE * 4)
#define RC522_NXP_USER_PAGE_START (5)

_Static_assert(MAX_TAG_DATA_LENGTH % RC522_NXP_READ_SIZE == 0, "Tag data is read 4 pages at a time");

//#define TAG_DEBUG

// The required fields of the format with named fields
#define TAG_FIELD_TYPE "t="
#define TAG_FIELD_COLOR "c="
// The old format has the fields in fixed positions, the version is field 0
#define OLD_FIELD_TYPE      (4)
#define OLD_FIELD_COLOR     (6)
#define OLD_FIELD_COUNT     (9)

tag_t tags[CONFIG_READER_COUNT];

#define MUTEX_TIMEOUT_MS  (10000)

#ifdef TAG_DEBUG
static void buf_to_hex(const uint8_t *buffer, uint8_t buflen, char *strbuf, uint8_t strbuflen)
{
    const char *format = "%02X ";
    uint16_t len = 0;
    for(uint16_t i = 0; i < buflen; i++) {
        len += sprintf(strbuf + len, format, buffer[i]);
    }
    strbuf[len - 1] = 0x00;
}
#endif // TAG_DEBUG


/**
 * @brief Calculate CRC16 CCITT-FALSE
 *
 * @param data Pointer to data
 * @param length Length of data
 * @return uint16_t CRC16 CCITT-FALSE of data
 */
uint16_t crc16(char *data, uint16_t length)
{
   uint16_t crc;
   uint16_t i;
   crc = 0xffff;
   int32_t temp = length;
   while (--temp >= 0) {
      crc = crc ^ (int) *data++ << 8;
      i = 8;
      do {
         if (crc & 0x8000) {
            crc = crc << 1 ^ 0x1021;
         } else {
            crc = crc << 1;
         }
      } while(--i);
   }
   return crc;
}

/**
 * @brief Parse tag data, see tag.h for the format. Both the format with named fields and the old
 *        one with fields in fixed positions are valid.
 *
 * @param tag Tag data, null terminated at tag_length - 1 by this function
 * @param tag_length Length of the tag data buffer
 * @param old_format Set to true for the old format, may be NULL
 * @return int16_t Length of the tag data string if the tag is valid, else a negated tag_parse_status_t
 */
static int16_t parse_tag(uint8_t *tag, uint16_t tag_length, bool *old_format)
{
    tag[tag_length-1] = 0;
    const char *data = (const char*) tag;
    size_t length = strlen(data);
    const size_t start_length = strlen(TAG_START_MARKER TAG_DELIMITER);
    if (old_format != NULL) {
        *old_format = false;
    }

    if (strncmp(data, TAG_START_MARKER TAG_DELIMITER, start_length) != 0) {
        ESP_LOGI(TAG, "Start syntax error");
        return -tag_esyntax;
    }
    const char *payload = data + start_length;

    // The version, "v<number>/"
    char *version_end = NULL;
    uint32_t tag_version = 0;
    if (payload[0] == 'v') {
        tag_version = strtoul(&payload[1], &version_end, 10);
    }
    if (version_end == NULL || version_end == &payload[1] || *version_end != TAG_DELIMITER[0]) {
        ESP_LOGI(TAG, "Version syntax error");
        return -tag_esyntax;
    }
    if (tag_version == 0 || tag_version > SUPPORTED_TAG_VERSION) {
        ESP_LOGI(TAG, "Version error");
        return -tag_eversion;
    }

    // TODO: Remove the old format, with "/END/" after the CRC, once all tags have been rewritten
    size_t end = length;
    bool old = false;
    const char *end_markers[] = {TAG_DELIMITER TAG_END_MARKER TAG_DELIMITER, TAG_DELIMITER TAG_END_MARKER};
    for (size_t i = 0; i < sizeof(end_markers) / sizeof(end_markers[0]); i++) {
        size_t marker_length = strlen(end_markers[i]);
        if (length >= marker_length && strcmp(&data[length - marker_length], end_markers[i]) == 0) {
            end = length - marker_length;
            old = true;
            break;
        }
    }

    // The CRC is the last field, 4 hex digits. A tag that was cut short ends in something else.
    const char *crc_start = &data[end];
    while (crc_start > payload && crc_start[-1] != TAG_DELIMITER[0]) {
        crc_start--;
    }
    if (crc_start <= version_end || &data[end] - crc_start != 4 || !isxdigit((int) crc_start[0]) ||
        !isxdigit((int) crc_start[1]) || !isxdigit((int) crc_start[2]) || !isxdigit((int) crc_start[3])) {
        ESP_LOGI(TAG, "Tag incomplete, no CRC");
        return -tag_eincomplete;
    }
    // The fields and the CRC are separated by a delimiter
    const char *fields_end = crc_start - 1;

    // The filament type and color code are required. The old format has them in fixed positions,
    // the version is field 0.
    bool has_type = false, has_color = false;
    uint16_t field = 0;
    const char *f = payload;
    while (f < fields_end) {
        const char *f_end = memchr(f, TAG_DELIMITER[0], fields_end - f);
        if (f_end == NULL) {
            f_end = fields_end;
        }
        size_t f_length = f_end - f;
        if (old) {
            if (field == OLD_FIELD_TYPE) {
                has_type = f_length > 0;
            } else if (field == OLD_FIELD_COLOR) {
                has_color = f_length > 0;
            }
        } else {
            if (f_length > 2 && strncmp(f, TAG_FIELD_TYPE, 2) == 0) {
                has_type = true;
            } else if (f_length > 2 && strncmp(f, TAG_FIELD_COLOR, 2) == 0) {
                has_color = true;
            }
        }
        field++;
        f = f_end + 1;
    }
    if (old && field != OLD_FIELD_COUNT) {
        ESP_LOGI(TAG, "%" PRIu16 " fields in an old format tag, not %d", field, OLD_FIELD_COUNT);
        return -tag_esyntax;
    }
    if (!has_type || !has_color) {
        ESP_LOGI(TAG, "Tag incomplete, no filament type or color");
        return -tag_eincomplete;
    }

    uint32_t tag_crc = (uint32_t) strtoul(crc_start, NULL, 16);
    uint32_t calc_crc = crc16((char*) payload, fields_end - payload);
    if (calc_crc != tag_crc) {
        ESP_LOGI(TAG, "CRC error");
        return -tag_ecrc;
    }
    ESP_LOGI(TAG, "Tag is valid, version=%" PRIu32 " crc=0x%04" PRIx32 "%s", tag_version, calc_crc, old ? ", old format" : "");
    if (old_format != NULL) {
        *old_format = old;
    }
    return (int16_t) length;
}

/**
 * @brief Bytes of user memory from RC522_NXP_USER_PAGE_START to the end of the tag's user
 *        memory. Writing past it would write the tag's lock and configuration pages, which
 *        can lock the tag for good.
 *
 * @param picc The tag
 * @return uint16_t Size in bytes, 0 if the tag type is not known
 */
static uint16_t user_memory_size(const rc522_picc_t *picc)
{
    uint8_t end = rc522_nxp_get_user_mem_end(picc->type);
    if (end < RC522_NXP_USER_PAGE_START) {
        return 0;
    }
    return (end - RC522_NXP_USER_PAGE_START + 1) * RC522_NXP_PAGE_SIZE;
}

/**
 * @brief Initialize a slot
 *
 * @param tag Tag handle
 * @param index Tag index (>= 0)
 * @param scanner Scanner handle
 * @param rc522_mutex Scanner mutex
 */
void tag_init_slot(uint32_t index, rc522_handle_t scanner, SemaphoreHandle_t rc522_mutex)
{
    assert(index < CONFIG_READER_COUNT);
    tag_t *tag = &tags[index];
    tag->index = index;
    tag->scanner = scanner;
    tag->picc = NULL;
    tag->rc522_mutex = rc522_mutex;
    tag->tag_data = NULL;
    tag->tag_data_length = 0;
}

/**
 * @brief Set PICC of tag, it's discovered when the tag is read
 *
 * @param tag The tag
 * @param picc The PICC
 */
void tag_set_picc(uint32_t index, rc522_picc_t *picc)
{
    assert(index < CONFIG_READER_COUNT);
    tag_t *tag = &tags[index];
    tag->picc = picc;
    rc522_picc_uid_to_str(&picc->uid, (char*) tag->uid_str, sizeof(tag->uid_str));
}

/**
 * @brief Clear PICC, used when the tag disappears
 *
 * @param index Tag index, >= 0
 */
void tag_clear_picc(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    tag_t *tag = &tags[index];
    tag->picc = NULL;
    tag->uid_str[0] = 0;
    tag_clear_data(index);
}

/**
 * @brief Clear tag data
 *
 * @param index Tag index, >= 0
 */
void tag_clear_data(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    tag_t *tag = &tags[index];
    if (tag->tag_data) {
        free((void*) tag->tag_data);
        tag->tag_data = NULL;
        tag->tag_data_length = 0;
    }
}

/**
 * @brief Read a tag while acquiring the RC522 semaphore.
 *
 * @param index Slot index
 * @return tag_status_t Outcome of reading
 */
tag_status_t tag_read(uint32_t index)
{
    tag_status_t status;
    tag_t *tag = &tags[index];
    // The mutex is NULL until the scanners have been set up
    if (tag->rc522_mutex == NULL || xSemaphoreTake(tag->rc522_mutex, pdMS_TO_TICKS(MUTEX_TIMEOUT_MS)) != pdTRUE) {
        ESP_LOGE(TAG, "Failed to take RC522 semaphore");
        health_count_mutex_timeout();
        return tag_error;
    }
    status = tag_read_internal(index);
    xSemaphoreGive(tag->rc522_mutex);
    return status;
}

/**
 * @brief Read a tag. Tag data is stored in the `tag` struct.
 *
 * @param index Slot index
 * @return tag_status_t Outcome of reading
 */
tag_status_t tag_read_internal(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    ESP_LOGI(TAG, "Reading tag in slot %lu", index);

    tag_t *tag = &tags[index];
    tag_status_t tag_status = tag_status_ok;
    uint8_t page = RC522_NXP_USER_PAGE_START;

    tag_clear_data(index);
    tag->tag_data = (uint8_t*) malloc(MAX_TAG_DATA_LENGTH);
    if (!tag->tag_data) {
        ESP_LOGE(TAG, "Failed to allocate tag data");
        return tag_error;
    }
    tag->tag_data_length = MAX_TAG_DATA_LENGTH;

    uint8_t *read_p = tag->tag_data;
    uint16_t read_count = MAX_TAG_DATA_LENGTH / RC522_NXP_READ_SIZE;
    while(read_count > 0) {
        // TODO: Do we already hold the semaphore when called from on_picc_state_changed?
        esp_err_t ret = rc522_nxp_read(tag->scanner, tag->picc, page, read_p);
        if (ret != ESP_OK) {
            ESP_LOGE(TAG, "Error in tag read on page %" PRIu16 " %" PRIi16, page, ret);
            // The tag and its UID are kept, the caller decides what to do with an unreadable tag
            tag_clear_data(index);
            return tag_error;
        }
#ifdef TAG_DEBUG
        static char str_buf[128];
        buf_to_hex(read_p, RC522_NXP_READ_SIZE, str_buf, sizeof(str_buf));
        ESP_LOGI(TAG, "Pages %02d to %02d: %s", page, page+3, str_buf);
#endif // TAG_DEBUG
        read_p += RC522_NXP_READ_SIZE;
        page += 4;
        read_count--;
    }

    int16_t status = parse_tag(tag->tag_data, tag->tag_data_length, NULL);
    if (status > 0) {
        tag->tag_data_length = status;
    } else {
        tag_clear_data(index);
        //tag->tag_data_length = 0;
        //free((void*) tag->tag_data);
        //tag->tag_data = NULL;
        tag_status = (tag_status_t) status;
    }

    return tag_status;
}

/**
 * @brief Write tag data.
 *
 * @param tag The tag
 * @param data The data, framed and null terminated, see tag.h
 * @param length Length of data, including the null terminator
 * @return tag_status_t Outcome of write operation, tag_error_invalid if the data would not read
 *         back as a valid tag
 */
tag_status_t tag_write(uint32_t index, uint8_t *data, uint16_t length)
{
    assert(index < CONFIG_READER_COUNT);
    ESP_LOGI(TAG, "Writing %" PRIu16 " bytes to tag in slot %lu", length, index);
    if (length == 0 || data[length - 1] != 0 || parse_tag(data, length, NULL) < 0) {
        // It would not read back as a valid tag
        ESP_LOGE(TAG, "Not writing invalid tag data to slot %lu", index);
        return tag_error_invalid;
    }
    if (reader_get_state(index) == reader_state_disabled) {
        ESP_LOGE(TAG, "The reader of slot %lu is disabled, not writing", index);
        return tag_error;
    }
    tag_t *tag = &tags[index];
    tag_status_t tag_status = tag_status_ok;
    uint16_t offset = 0;
    uint8_t address = RC522_NXP_USER_PAGE_START;
    // The mutex is NULL until the scanners have been set up
    if (tag->rc522_mutex == NULL || xSemaphoreTake(tag->rc522_mutex, pdMS_TO_TICKS(MUTEX_TIMEOUT_MS)) != pdTRUE) {
        ESP_LOGE(TAG, "Failed to take RC522 semaphore");
        health_count_mutex_timeout();
        return tag_error;
    }
    do {
        if (tag->picc == NULL) {
            ESP_LOGE(TAG, "No tag to write in slot %lu", index);
            tag_status = tag_error;
            break;
        }
        uint16_t max_length = user_memory_size(tag->picc);
        if (max_length > MAX_TAG_DATA_LENGTH) {
            // Longer data could be written but not read back
            max_length = MAX_TAG_DATA_LENGTH;
        }
        if (length > max_length) {
            ESP_LOGE(TAG, "%" PRIu16 " bytes do not fit on the tag (%s), at most %" PRIu16,
                     length, rc522_picc_type_name(tag->picc->type), max_length);
            tag_status = tag_error_too_long;
            break;
        }
        while (offset < length) {
            // The last page is padded with zeros, never read past the end of data
            uint8_t page[RC522_NXP_PAGE_SIZE] = {0};
            uint16_t page_length = length - offset < RC522_NXP_PAGE_SIZE ? length - offset : RC522_NXP_PAGE_SIZE;
            memcpy(page, data + offset, page_length);
            ESP_LOGI(TAG, "Writing to page %d", address);
            esp_err_t err = rc522_nxp_write(tag->scanner, tag->picc, address, page);
            if (err != ESP_OK) {
                ESP_LOGE(TAG, "Write result: %d on page %d", err, address);
                tag_status = tag_error;
                break;
            }
            offset += page_length;
            address++;
        }
        if (tag_status != tag_status_ok) {
            break;
        }
        // Read the tag back, still holding the mutex. This checks the write and updates the
        // cached data, /status would otherwise report what was on the tag before until the tag
        // is lifted off the reader.
        tag_status_t read_status = tag_read_internal(index);
        if (read_status != tag_status_ok) {
            ESP_LOGE(TAG, "The tag in slot %lu does not read back as valid after writing (status %d)", index, read_status);
            tag_status = tag_error;
        }
    } while (0);
    xSemaphoreGive(tag->rc522_mutex);
    return tag_status;
}

// Bytes to erase when the length of the written data is unknown, covers the start marker
#define TAG_MIN_ERASE_LENGTH (2 * RC522_NXP_PAGE_SIZE)

/**
 * @brief Erase the tag data by overwriting it with zeros, the tag will read as unformatted.
 *        For a valid tag all written data is erased. Otherwise the length of the data is
 *        unknown and only the start marker is erased, writing past the end of the tag's
 *        memory would make the tag stop responding.
 *
 * @param index Slot index
 * @return tag_status_t Outcome of erase operation
 */
tag_status_t tag_erase(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    if (reader_get_state(index) == reader_state_disabled) {
        ESP_LOGE(TAG, "The reader of slot %lu is disabled, not erasing", index);
        return tag_error;
    }
    tag_t *tag = &tags[index];
    uint8_t zeros[RC522_NXP_PAGE_SIZE] = {0};
    uint8_t address = RC522_NXP_USER_PAGE_START;
    tag_status_t tag_status = tag_status_ok;
    // The mutex is NULL until the scanners have been set up
    if (tag->rc522_mutex == NULL || xSemaphoreTake(tag->rc522_mutex, pdMS_TO_TICKS(MUTEX_TIMEOUT_MS)) != pdTRUE) {
        ESP_LOGE(TAG, "Failed to take RC522 semaphore");
        health_count_mutex_timeout();
        return tag_error;
    }
    if (!tag_present(index)) {
        ESP_LOGE(TAG, "No tag to erase in slot %lu", index);
        xSemaphoreGive(tag->rc522_mutex);
        return tag_error;
    }
    int16_t remaining_size = tag_valid(index) ? tag->tag_data_length + 1 : TAG_MIN_ERASE_LENGTH;
    uint16_t max_length = user_memory_size(tag->picc);
    if (max_length == 0) {
        ESP_LOGE(TAG, "Unknown tag type %s in slot %lu, not erasing", rc522_picc_type_name(tag->picc->type), index);
        xSemaphoreGive(tag->rc522_mutex);
        return tag_error;
    }
    if (remaining_size > max_length) {
        remaining_size = max_length;
    }
    ESP_LOGI(TAG, "Erasing %d bytes of tag in slot %lu", remaining_size, index);
    while (remaining_size > 0) {
        esp_err_t err = rc522_nxp_write(tag->scanner, tag->picc, address, zeros);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "Erase result: %d on page %d", err, address);
            tag_status = tag_error;
            break;
        }
        remaining_size -= RC522_NXP_PAGE_SIZE;
        address++;
    }
    if (tag_status == tag_status_ok) {
        // The cached data is gone from the tag too
        tag_clear_data(index);
    }
    xSemaphoreGive(tag->rc522_mutex);
    return tag_status;
}

/**
 * @brief Return if a tag is present (it might be invalid though)
 *
 * @param index Tag index (0..3)
 * @return true Tag is present
 * @return false Tag is non present
 */
bool tag_present(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    return tags[index].picc != NULL;
}

/**
 * @brief Return if a tag is valid
 *
 * @param index Tag index (0..3)
 * @return true Tag is valid
 * @return false Tag is invalid
 */
bool tag_valid(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    return tags[index].picc != NULL && tags[index].tag_data != NULL;
}

void tag_set_uid(uint32_t index, rc522_picc_uid_t *uid)
{
    assert(index < CONFIG_READER_COUNT);
    rc522_picc_uid_to_str(uid, (char*) tags[index].uid_str, sizeof(tags[index].uid_str));
}

uint8_t *tag_get_uid(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    return (uint8_t*) &tags[index].uid_str;
}

tag_t *tag_get(uint32_t index)
{
    assert(index < CONFIG_READER_COUNT);
    return &tags[index];
}
