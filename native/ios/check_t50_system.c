/* For check_t50_storage.py and check_t50_sessions.py: stands between a program and the system. It counts what is flushed
   to the medium, lets that fail, and holds the reading of the cookies, if it is told to. */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <string.h>
#include <sys/param.h>
#include <sys/stat.h>
#include <unistd.h>

/* Logs of SQLite, files that are about to take the place of another one, and directories. */
static atomic_int flushes[3];
static atomic_int failure;
static atomic_int is_holding, held;

int flushed(int kind) { return flushes[kind]; }

/* The error of every flush from now on, or 0. */
void fail_flushes(int error) { failure = error; }

/* Whether a reading that begins has to wait. */
void hold_readings(int hold) { is_holding = hold; }

/* How many wait. */
int held_readings(void) { return held; }

static int ends_with(const char *path, const char *ending) {
    size_t length = strlen(path), expected = strlen(ending);
    return length > expected && strcmp(path + length - expected, ending) == 0;
}

static int watching_fcntl(int descriptor, int command, ...) {
    va_list rest;
    va_start(rest, command);
    void *argument = va_arg(rest, void *);
    va_end(rest);
    if (command == F_FULLFSYNC) {
        if (failure) {
            errno = failure;
            return -1;
        }
        char path[MAXPATHLEN];
        struct stat status;
        if (fcntl(descriptor, F_GETPATH, path) == 0 && fstat(descriptor, &status) == 0) {
            if (ends_with(path, "-wal")) flushes[0]++;
            if (ends_with(path, ".next")) flushes[1]++;
            if (S_ISDIR(status.st_mode)) flushes[2]++;
        }
    }
    return fcntl(descriptor, command, argument);
}

/* The library looks for the mark of an ended session before it reads the cookies. */
static int holding_lstat(const char *path, struct stat *status) {
    if (is_holding && ends_with(path, ".ended")) {
        held++;
        while (is_holding) usleep(500);
        held--;
    }
    return lstat(path, status);
}

__attribute__((used, section("__DATA,__interpose"))) static struct {
    const void *replacement, *original;
} interposed[] = {
    {(const void *)watching_fcntl, (const void *)fcntl},
    {(const void *)holding_lstat, (const void *)lstat},
};
