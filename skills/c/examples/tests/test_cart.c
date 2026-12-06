/* cart.c の試験。make test がサニタイザ付きで組み立てて回す。 */
#include "cart.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { MANY_ITEMS = 10 };

typedef struct {
    int checks;
    int failures;
} tally;

static void expect(tally *t, int passed, const char *label)
{
    t->checks++;
    if (!passed) {
        t->failures++;
        printf("FAIL %s\n", label);
    }
}

static void test_parse(tally *t)
{
    cart_item item = {.qty = 0};
    expect(t, cart_parse_line("pen,100,3\n", &item) == CART_OK, "parse ok");
    expect(t, strcmp(item.name, "pen") == 0 && item.price_yen == 100 && item.qty == 3, "parse fields");
    expect(t, cart_parse_line("pen,100", &item) == CART_ERR_FORMAT, "missing comma");
    expect(t, cart_parse_line(",100,3", &item) == CART_ERR_FORMAT, "empty name");
    expect(t, cart_parse_line("pen,-1,3", &item) == CART_ERR_FORMAT, "negative price");
    expect(t, cart_parse_line("pen, 1,3", &item) == CART_ERR_FORMAT, "leading space");
    expect(t, cart_parse_line("pen,4294967296,1", &item) == CART_ERR_OVERFLOW, "price over uint32");
    expect(t, cart_parse_line("a-very-long-name-that-does-not-fit-in-the-buffer,1,1", &item) == CART_ERR_FORMAT,
           "name too long");
}

static void test_total(tally *t)
{
    cart_item items[] = {{"pen", 100, 3}, {"note", 250, 2}};
    uint64_t total = 0;
    expect(t, cart_total_yen(items, 2, &total) == CART_OK && total == 800, "total");
    cart_item huge[] = {{"a", UINT32_MAX, UINT32_MAX}, {"b", UINT32_MAX, UINT32_MAX}};
    expect(t, cart_total_yen(huge, 2, &total) == CART_ERR_OVERFLOW, "total overflow");
}

static void test_read(tally *t)
{
    FILE *stream = tmpfile();
    if (stream == NULL) {
        expect(t, 0, "tmpfile");
        return;
    }
    int written = 1;
    for (int i = 0; i < MANY_ITEMS; i++) {
        written = written && fputs("pen,100,1\n", stream) != EOF;
    }
    expect(t, written && fseek(stream, 0, SEEK_SET) == 0, "write tmpfile");
    cart_item *items = NULL;
    size_t count = 0;
    expect(t, cart_read(stream, &items, &count) == CART_OK && count == MANY_ITEMS, "read grows the array");
    free(items);
    expect(t, fclose(stream) == 0, "close tmpfile");
}

int main(void)
{
    tally t = {0, 0};
    test_parse(&t);
    test_total(&t);
    test_read(&t);
    printf("%s test_cart (%d checks, %d failures)\n", t.failures == 0 ? "PASS" : "FAIL", t.checks, t.failures);
    return t.failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
