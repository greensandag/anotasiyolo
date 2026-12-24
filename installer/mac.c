/* Titik masuk AnotasiYOLO.app: jalankan Python di dalam bundel. */
#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(void) {
    char raw[PATH_MAX], path[PATH_MAX], python[PATH_MAX];
    uint32_t size = sizeof raw;
    if (_NSGetExecutablePath(raw, &size) != 0 || realpath(raw, path) == NULL) return 1;
    /* .../Contents/MacOS/AnotasiYOLO menjadi .../Contents */
    for (int level = 0; level < 2; level++) {
        char *slash = strrchr(path, '/');
        if (slash == NULL) return 1;
        *slash = '\0';
    }
    if (snprintf(python, sizeof python, "%s/Resources/python/bin/python3.13", path) >= (int)sizeof python) return 1;
    /* -I: abaikan pengaturan Python lain di komputer ini, misalnya Anaconda. -B: jangan menulis ke bundel. */
    char *arguments[] = {python, "-I", "-B", "-m", "app.peluncur", NULL};
    execv(python, arguments);
    fprintf(stderr, "%s: %s\n", python, strerror(errno));
    return 1;
}
