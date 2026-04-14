#ifndef __CONFIG_H__
#define __CONFIG_H__

/*
 * Misc configs
 *
 */

#define CONFIG_READER_COUNT  (4)

// Note to self, it's scanner 1 that sets up the SPI bus ;)
#define ENABLE_SCANNER_1
#define ENABLE_SCANNER_2
#define ENABLE_SCANNER_3
#define ENABLE_SCANNER_4

#define GPIO_GREEN_LED1          (9)
#define GPIO_GREEN_LED2         (17)
#define GPIO_GREEN_LED3         (35)
#define GPIO_GREEN_LED4         (47)

#define GPIO_RED_LED1            (8)
#define GPIO_RED_LED2            (7)
#define GPIO_RED_LED3           (45)
#define GPIO_RED_LED4           (21)

#define GPIO_RC522_nRESET       (38)
#define GPIO_RC522_nCS1         (10)
#define GPIO_RC522_nCS2         (18)
#define GPIO_RC522_nCS3         (36)
#define GPIO_RC522_nCS4         (48)

#define RC522_SPI_BUS_GPIO_SCLK (12)
#define RC522_SPI_BUS_GPIO_MOSI (11)
#define RC522_SPI_BUS_GPIO_MISO (13)

#define MAX_BACKEND_ADDRESS  (64)

#endif // __CONFIG_H__
