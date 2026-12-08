/* Error messages and memory allocation helpers. */
#include <stdarg.h>
#include <stdlib.h>
#include "vmsim.h"

char vm_error[512];

int fail(const char *format, ...)
{
    va_list args;
    va_start(args, format);
    vsnprintf(vm_error, sizeof vm_error, format, args);
    va_end(args);
    return -1;
}

void *xmalloc(size_t size)
{
    void *p = malloc(size ? size : 1);
    if (p == NULL) {
        fprintf(stderr, "vmsim: out of memory\n");
        exit(1);
    }
    return p;
}

void *xcalloc(size_t count, size_t size)
{
    void *p = calloc(count ? count : 1, size ? size : 1);
    if (p == NULL) {
        fprintf(stderr, "vmsim: out of memory\n");
        exit(1);
    }
    return p;
}
