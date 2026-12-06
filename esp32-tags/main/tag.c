#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>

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

typedef enum {
    field_start_marker = 0,
    field_version,
    field_owner,
    field_id,
    field_manfacturer,
    field_bambu_filament_id,
    field_human_color,
    field_color_code,
    field_temperature,
    field_bed_temperature,
    field_crc,
    field_end_marker,
} tag_field_t;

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
 * @brief Parse tag
 *
 * @param tag Tag data
 * @param tag_length Length of tag data
 * @return int16_t Length of tag data if tag is valid, else a negated tag_field_t
 */
static int16_t parse_tag(uint8_t *tag, uint16_t tag_length)
{
    tag_parse_status_t tag_status = tag_ok;
    bool valid = true;
    bool done = false;
    tag[tag_length-1] = 0;
    uint32_t i = 0;
    uint32_t tag_version = 0;
    uint16_t data_start_offset = 0;
    uint32_t tag_crc = 0, calc_crc = 0;
    char *token, *str, *tofree;
    uint16_t tag_data_len = 0;
    // Make sure tag is null terminated
    tofree = str = strdup((char*) tag);  // We own str's memory now.
    if (str == NULL) {
        ESP_LOGE(TAG, "Out of memory parsing the tag");
        return -tag_esyntax;
    }
    while (!done && (token = strsep(&str, TAG_DELIMITER))) {
        ESP_LOGI(TAG, "%02" PRIu32 " : %-15s", i, token);
        if (i < field_version) {
            data_start_offset += strlen(token) + 1;
        }
        if (i > field_start_marker && i < field_crc) {
            tag_data_len += 1 + strlen(token);
        }
        switch (i) {
            case field_start_marker:
                if (strcmp(token, TAG_START_MARKER) != 0) {
                    valid = false;
                    tag_status = tag_esyntax;
                    ESP_LOGI(TAG, "  Start syntax error");
                    done = true;
                }
                break;
            case field_version: {
                    char *version_end = NULL;
                    if (token[0] == 'v') {
                        tag_version = strtoul(&token[1], &version_end, 10);
                    }
                    if (token[0] == 'v' && version_end != &token[1] && *version_end == 0) {
                        if (tag_version == 0 || tag_version > SUPPORTED_TAG_VERSION) {
                            valid = false;
                            tag_status = tag_eversion;
                            ESP_LOGI(TAG, "  Version error");
                            done = true;
                        }
                    } else {
                        valid = false;
                        tag_status = tag_esyntax;
                        ESP_LOGI(TAG, "  Version syntax error");
                        done = true;
                    }
                    break;
            }
            case field_bambu_filament_id:
            case field_color_code:
                if (strlen(token) == 0) {
                    ESP_LOGI(TAG, "  Tag incomplete");
                    tag_status = tag_eincomplete;
                    valid = false;
                    done = true;
                }
                break;
            case field_crc:
                tag_crc = (uint32_t) strtol(token, NULL, 16);
                break;
            case field_end_marker:
                if (strcmp(token, TAG_END_MARKER) != 0) {
                    tag_status = tag_esyntax;
                    ESP_LOGI(TAG, "  End syntax error");
                    valid = false;
                }
                done = true;
                break;
            }
        i++;
    }
    free(tofree);

    if (valid && !done) {
        // The data ended before the end marker
        tag_status = tag_eincomplete;
        valid = false;
        ESP_LOGI(TAG, "  Tag incomplete");
    }

    // Only a tag that parsed has data to check, for others tag_data_len may be 0
    if (valid) {
        tag_data_len--;  // Strip the last /
        char *data_start = (char*) &tag[data_start_offset];
        calc_crc = crc16(data_start, tag_data_len);
        if (calc_crc != tag_crc) {
            tag_status = tag_ecrc;
            valid = false;
            ESP_LOGI(TAG, "  CRC error");
        }
    }

    if (valid) {
        ESP_LOGI(TAG, "Tag is valid, version=%" PRIu32 " crc=0x%04" PRIx32, tag_version, calc_crc);
    } else {
        ESP_LOGI(TAG, "Tag is invalid or unsupported (error %" PRIi16 ")", tag_status);
    }

    if (valid) {
        return tag_data_len;
    } else {
        return -tag_status;
    }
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

    int16_t status = parse_tag(tag->tag_data, tag->tag_data_length);
    if (status > 0) {
        tag->tag_data_length = status;
    } else {
        tag_clear_data(index);
        //tag->tag_data_length = 0;
        //free((void*) tag->tag_data);
        //tag->tag_data = NULL;
        tag_status = (tag_status_t) status;
    }
#if 0
    // If enabling, remember to comment out xSemaphoreTake in tag_write(...)
    const char *data = "FLMNT/v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/354a/END/";
    return tag_write(tag, (uint8_t*) data, strlen(data));
#endif

    return tag_status;
}

/**
 * @brief Write tag data.
 *
 * @param tag The tag
 * @param data The data
 * @param length Length of data
 * @return tag_status_t Outcome of write operation
 */
tag_status_t tag_write(uint32_t index, uint8_t *data, uint16_t length)
{
    assert(index < CONFIG_READER_COUNT);
    ESP_LOGI(TAG, "Writing %" PRIu16 " bytes to tag in slot %lu", length, index);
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

// Bytes written in addition to the parsed tag data: "FLMNT/", "/<crc16>/END/" and the null terminator
#define TAG_WRITE_OVERHEAD (strlen(TAG_START_MARKER "/") + strlen("/0000/" TAG_END_MARKER "/") + 1)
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
    int16_t remaining_size = tag_valid(index) ? tag->tag_data_length + TAG_WRITE_OVERHEAD : TAG_MIN_ERASE_LENGTH;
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

#ifdef __TAG_TESTING__
void main()
{
    uint8_t *valid_tag = "FLMNT/v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/354a/END";
    uint8_t *version_tag = "FLMNT/v2/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/479d/END";
    uint8_t *syntax_tag = "FLMT/v2/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/479d/END";
    //ESP_LOGI(TAG, "%04x", crc16(tag, strlen(tag)));
    (void) parse_tag(valid_tag);
    ESP_LOGI(TAG, "---");
    (void) parse_tag(version_tag);
    ESP_LOGI(TAG, "---");
    (void) parse_tag(syntax_tag);
}
#endif // __TAG_TESTING__
