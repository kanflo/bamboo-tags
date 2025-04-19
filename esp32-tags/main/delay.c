#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "delay.h"

void delay_ms(uint32_t delay)
{
    vTaskDelay(delay / portTICK_PERIOD_MS);
}
