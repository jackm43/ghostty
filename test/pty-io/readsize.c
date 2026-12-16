// Reports the size of every read(2) on a pty master while a child streams
// a file through the slave as fast as it can.
//
// This reproduces the measurement behind the macOS ~1 KiB read cap: on
// macOS every read returns at most 1024 bytes regardless of buffer size.
//
// Build: cc -O2 -o readsize readsize.c          (macOS)
//        cc -O2 -o readsize readsize.c -lutil    (Linux)
// Usage: ./readsize <file> [buffer-size]

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>

#ifdef __APPLE__
#include <util.h>
#else
#include <pty.h>
#endif

#define MAX_TRACKED 65536

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <file> [buffer-size]\n", argv[0]);
        return 2;
    }

    size_t bufsize = argc > 2 ? (size_t)atol(argv[2]) : 65536;
    if (bufsize == 0 || bufsize > MAX_TRACKED) {
        fprintf(stderr, "buffer-size must be 1..%d\n", MAX_TRACKED);
        return 2;
    }

    int master;
    pid_t pid = forkpty(&master, NULL, NULL, NULL);
    if (pid < 0) {
        perror("forkpty");
        return 1;
    }

    if (pid == 0) {
        // Child: raw mode so the tty layer doesn't rewrite bytes (no
        // ONLCR), then exec cat so the writer is a normal program.
        struct termios t;
        if (tcgetattr(STDOUT_FILENO, &t) == 0) {
            cfmakeraw(&t);
            tcsetattr(STDOUT_FILENO, TCSANOW, &t);
        }
        execlp("cat", "cat", argv[1], (char *)NULL);
        _exit(127);
    }

    char *buf = malloc(bufsize);
    static unsigned long hist[MAX_TRACKED + 1];
    unsigned long reads = 0, total = 0;
    size_t largest = 0;

    for (;;) {
        ssize_t n = read(master, buf, bufsize);
        if (n > 0) {
            hist[n]++;
            reads++;
            total += (unsigned long)n;
            if ((size_t)n > largest) largest = (size_t)n;
            continue;
        }
        if (n < 0 && errno == EINTR) continue;
        // EOF, or EIO once the child has exited and the slave is closed.
        break;
    }
    waitpid(pid, NULL, 0);

    printf("buffer size: %zu bytes\n", bufsize);
    printf("bytes read:  %lu\n", total);
    printf("reads:       %lu\n", reads);
    printf("avg read:    %.1f bytes\n", reads ? (double)total / reads : 0.0);
    printf("largest:     %zu bytes\n", largest);
    printf("most common read sizes:\n");

    // Print the five most common sizes.
    for (int k = 0; k < 5; k++) {
        size_t best = 0;
        for (size_t i = 1; i <= MAX_TRACKED; i++) {
            if (hist[i] > hist[best]) best = i;
        }
        if (best == 0 || hist[best] == 0) break;
        printf("  %6zu bytes: %lu reads (%.1f%%)\n", best, hist[best],
               100.0 * hist[best] / reads);
        hist[best] = 0;
    }

    free(buf);
    return 0;
}
