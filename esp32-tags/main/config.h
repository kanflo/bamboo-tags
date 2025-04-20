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

#define GPIO_GREEN_LED1     (1)
#define GPIO_GREEN_LED2     (2)
#define GPIO_GREEN_LED3     (3)
#define GPIO_GREEN_LED4     (4)
#define GPIO_nRESET         (5)
#define GPIO_nCS1           (6)
#define GPIO_nCS2           (7)
#define GPIO_nCS3           (8)
#define GPIO_nCS4           (9)

#define RC522_SPI_BUS_GPIO_SCLK (10)
#define RC522_SPI_BUS_GPIO_MOSI (11)
#define RC522_SPI_BUS_GPIO_MISO (12)

#endif // __CONFIG_H__
