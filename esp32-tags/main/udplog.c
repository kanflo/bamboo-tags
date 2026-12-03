/*
 * Sends the log over UDP to the shelf log listener (shelfbackend/app_shelflog.py).
 *
 * udplog_init() hooks the log first thing at boot. Until the listener address is known the
 * log is kept in a ring buffer, the oldest data is dropped when it is full. udplog_set_target()
 * sends the buffered log, the log from then on is sent as it is written. The log is always
 * written to the UART too.
 *
 * Logging must never stall a task, so a log write that cannot get the buffer lock at once,
 * that is made from an interrupt or by udplog itself (eg. lwIP logging during a send) is only
 * written to the UART. Data is sent as written, the listener splits it into lines.
 *
 * Only lines at UDPLOG_DEFAULT_LEVEL (info) or more severe are sent, udplog_set_level() changes
 * that, eg. to ESP_LOG_DEBUG for verbose logging. The level of a line is read from its ESP-IDF
 * prefix ("W (1234) tag: ..."), lines without one count as info.
 *
 * Not captured: the ROM and bootloader log, and ESP_EARLY_LOGx output written before app_main.
 */
#include <stdio.h>
#include <stdarg.h>
#include <stdbool.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "lwip/sockets.h"
#include "lwip/netdb.h"

#include "udplog.h"

static const char *TAG = "udplog";

// Log kept until the listener address is known
#define UDPLOG_BUFFER_SIZE (8*1024)
// Longest log write sent, longer writes are truncated
#define UDPLOG_LINE_MAX    (256)
// Largest datagram when sending the buffered log
#define UDPLOG_CHUNK_SIZE  (1024)

static vprintf_like_t s_uart_vprintf;
static SemaphoreHandle_t s_mutex;
static StaticSemaphore_t s_mutex_buffer;

static char s_buffer[UDPLOG_BUFFER_SIZE];
// The log write being sent, guarded by s_mutex
static char s_line[UDPLOG_LINE_MAX];
static size_t s_start;      // Index of the oldest byte in s_buffer
static size_t s_length;     // Number of bytes in s_buffer
static size_t s_dropped;    // Bytes dropped because s_buffer was full

// Lines less severe than this are not sent (or buffered)
static volatile esp_log_level_t s_level = UDPLOG_DEFAULT_LEVEL;

static int s_socket = -1;
static struct sockaddr_in s_target;

static void buffer_append(const char *data, size_t length)
{
    for (size_t i = 0; i < length; i++) {
        if (s_length == UDPLOG_BUFFER_SIZE) {
            // Full, drop the oldest byte
            s_start = (s_start + 1) % UDPLOG_BUFFER_SIZE;
            s_length--;
            s_dropped++;
        }
        s_buffer[(s_start + s_length) % UDPLOG_BUFFER_SIZE] = data[i];
        s_length++;
    }
}

static void send_data(const char *data, size_t length)
{
    // Never wait for the network, a lost log line is better than a stuck task
    (void) sendto(s_socket, data, length, MSG_DONTWAIT, (struct sockaddr*) &s_target, sizeof(s_target));
}

/**
 * @brief The level of a formatted log line, from its ESP-IDF prefix "W (1234) ...", which may
 *        come after a color code ("\033[0;33mW (1234) ...")
 */
static esp_log_level_t line_level(const char *line)
{
    if (line[0] == '\033') {
        const char *end = strchr(line, 'm');
        if (end == NULL) {
            return ESP_LOG_INFO;
        }
        line = end + 1;
    }
    if (line[0] == 0 || line[1] != ' ' || line[2] != '(') {
        return ESP_LOG_INFO;
    }
    switch (line[0]) {
        case 'E': return ESP_LOG_ERROR;
        case 'W': return ESP_LOG_WARN;
        case 'I': return ESP_LOG_INFO;
        case 'D': return ESP_LOG_DEBUG;
        case 'V': return ESP_LOG_VERBOSE;
        default:  return ESP_LOG_INFO;
    }
}

static int udplog_vprintf(const char *fmt, va_list args)
{
    va_list copy;
    va_copy(copy, args);
    int ret = s_uart_vprintf(fmt, args);

    if (xPortInIsrContext()) {
        va_end(copy);
        return ret;
    }
    if (xSemaphoreGetMutexHolder(s_mutex) == xTaskGetCurrentTaskHandle()) {
        // Logged by udplog itself while holding the lock, eg. by lwIP
        va_end(copy);
        return ret;
    }
    if (xSemaphoreTake(s_mutex, 0) != pdTRUE) {
        va_end(copy);
        return ret;
    }
    // Formatted into s_line under the lock, a line buffer on the stack would be taken from every
    // task that logs, some of which have small stacks (eg. the system event task)
    int length = vsnprintf(s_line, sizeof(s_line), fmt, copy);
    va_end(copy);
    if (length > 0) {
        if ((size_t) length >= sizeof(s_line)) {
            length = sizeof(s_line) - 1;
        }
        if (line_level(s_line) <= s_level) {
            if (s_socket >= 0) {
                send_data(s_line, length);
            } else {
                buffer_append(s_line, length);
            }
        }
    }
    xSemaphoreGive(s_mutex);
    return ret;
}

/**
 * @brief Hook the log, call first thing in app_main
 */
void udplog_init(void)
{
    s_mutex = xSemaphoreCreateMutexStatic(&s_mutex_buffer);
    s_uart_vprintf = esp_log_set_vprintf(udplog_vprintf);
}

/**
 * @brief Set the least severe level sent over UDP. The ESP-IDF log level of all tags is raised to
 *        it if needed (but never lowered below CONFIG_LOG_DEFAULT_LEVEL), so that eg. debug lines
 *        are written at all. The UART gets them too.
 *
 * @param level ESP_LOG_ERROR to ESP_LOG_DEBUG (ESP_LOG_VERBOSE is capped by CONFIG_LOG_MAXIMUM_LEVEL)
 */
void udplog_set_level(esp_log_level_t level)
{
    s_level = level;
    esp_log_level_set("*", level > CONFIG_LOG_DEFAULT_LEVEL ? level : (esp_log_level_t) CONFIG_LOG_DEFAULT_LEVEL);
    ESP_LOGI(TAG, "Network log level %d", (int) level);
}

esp_log_level_t udplog_get_level(void)
{
    return s_level;
}

/**
 * @brief Set where to send the log and send the log buffered until now. Call when the network
 *        is up. Resolving the host may block.
 *
 * @param host Host name or IP address of the shelf log listener
 * @param port UDP port of the shelf log listener
 */
void udplog_set_target(const char *host, uint16_t port)
{
    struct addrinfo hints = { .ai_family = AF_INET, .ai_socktype = SOCK_DGRAM };
    struct addrinfo *result = NULL;
    if (getaddrinfo(host, NULL, &hints, &result) != 0 || result == NULL) {
        ESP_LOGE(TAG, "Failed to resolve log host %s", host);
        return;
    }
    struct sockaddr_in target = *(struct sockaddr_in*) result->ai_addr;
    freeaddrinfo(result);
    target.sin_port = htons(port);

    xSemaphoreTake(s_mutex, portMAX_DELAY);
    if (s_socket < 0) {
        s_socket = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
    }
    s_target = target;
    if (s_socket >= 0) {
        if (s_dropped > 0) {
            char note[64];
            int length = snprintf(note, sizeof(note), "\n[udplog] %u bytes of the boot log were lost\n", (unsigned) s_dropped);
            send_data(note, length);
        }
        // Send the buffered log in chunks, pausing now and then to not run out of network buffers
        char chunk[UDPLOG_CHUNK_SIZE];
        uint32_t chunks = 0;
        while (s_length > 0) {
            size_t length = 0;
            while (length < sizeof(chunk) && s_length > 0) {
                chunk[length++] = s_buffer[s_start];
                s_start = (s_start + 1) % UDPLOG_BUFFER_SIZE;
                s_length--;
            }
            send_data(chunk, length);
            if (++chunks % 4 == 0) {
                vTaskDelay(pdMS_TO_TICKS(10));
            }
        }
        s_start = 0;
        s_dropped = 0;
    }
    xSemaphoreGive(s_mutex);
    if (s_socket < 0) {
        ESP_LOGE(TAG, "Failed to create log socket");
    } else {
        ESP_LOGI(TAG, "Sending log to %s:%u", host, port);
    }
}
