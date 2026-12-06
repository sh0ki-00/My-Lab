/*
 * 誤って落ちない例。gets(buf)、strcpy(a, b)、malloc(n); と printf(msg) は、コメントの中なので見ない。
 */
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

struct device {
    long (*read)(struct device *self, char *buf, size_t size);
    long (*write)(struct device *self, const char *buf, size_t size);
};

static const char *const NOTE = "strcpy(dst, src); sprintf(buf, fmt); malloc(1); printf(msg);";

// 1 行のコメント: vsprintf(buf, fmt, ap) と write(fd, b, n); も見ない。

static int show(struct device *dev, const char *name, uint64_t count, int fd)
{
    char line[64] = {0};
    dev->read(dev, line, sizeof line);
    dev->write(dev, line, sizeof line);
    if (snprintf(line, sizeof line, "%s:%" PRIu64, name, count) < 0) {
        return -1;
    }
    printf("%s\n", line);
    fprintf(stderr, "count=%" PRIu64 "\n", count);
    if (write(fd, line, strlen(line)) < 0) {
        return -1;
    }
    return puts(NOTE);
}

static int *grow(int *items, size_t count)
{
    int *fresh = calloc(count, sizeof *fresh);
    if (fresh == NULL) {
        return NULL;
    }
    int *bigger = realloc(items, count + 1);
    if (bigger == NULL) {
        free(fresh);
        return NULL;
    }
    free(fresh);
    return bigger;
}

static void *table(size_t rows, size_t cols)
{
    if (cols != 0 && rows > SIZE_MAX / cols) {
        return NULL;
    }
    /* c-check-ok: 上の if で、rows と cols の積が SIZE_MAX を超えないと確かめた */
    return malloc(rows * cols);
}

int main(void)
{
    struct device dev = {NULL, NULL};
    int *items = grow(NULL, 4);
    void *cells = table(2, 3);
    free(cells);
    free(items);
    return dev.read == NULL ? 0 : show(&dev, "x", 1, 1);
}
