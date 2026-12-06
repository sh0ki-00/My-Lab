/* 負例: 決まり 4・5・6・9 を 1 か所ずつ破った C のファイル。c-check に読ませるだけで、ビルドも実行もしない。 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

void banned(char *dst, const char *src, const char *fmt, va_list ap)
{
    gets(dst);
    strcpy(dst, src);
    strcat(dst, src);
    sprintf(dst, "%s", src);
    vsprintf(dst, fmt, ap);
}

void discarded(int fd, char *buf, size_t size)
{
    malloc(size);
    (void)fopen("a.txt", "r");
    if (fd >= 0) read(fd, buf, size);
    write(fd, buf, size);
}

int *sized(int *items, size_t count)
{
    int *fresh = malloc(count * sizeof *fresh);
    items = realloc(items, count);
    free(fresh);
    return items;
}

void formatted(const char *message)
{
    printf(message);
    fprintf(stderr, message);
}
