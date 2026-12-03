#ifndef __SHELFOTA_H__
#define __SHELFOTA_H__

#include <stdbool.h>

// Start an upgrade from url in a task of its own. Returns false if it could not be started.
bool shelfota_start(const char *url);

#endif // __SHELFOTA_H__
