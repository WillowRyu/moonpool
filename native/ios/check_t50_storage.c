/* For check_t50_storage.py: counts how often a program asks the system to flush a log of SQLite to the medium. */
#include <fcntl.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <string.h>
#include <sys/param.h>

static atomic_int logs;

int flushed_logs(void) { return logs; }

static int counting_fcntl(int descriptor, int command, ...) {
    va_list rest;
    va_start(rest, command);
    void *argument = va_arg(rest, void *);
    va_end(rest);
    char path[MAXPATHLEN];
    if (command == F_FULLFSYNC && fcntl(descriptor, F_GETPATH, path) == 0) {
        size_t length = strlen(path);
        if (length > 4 && strcmp(path + length - 4, "-wal") == 0) logs++;
    }
    return fcntl(descriptor, command, argument);
}

__attribute__((used, section("__DATA,__interpose"))) static struct {
    const void *replacement, *original;
} interposed = {(const void *)counting_fcntl, (const void *)fcntl};
