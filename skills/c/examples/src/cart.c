#include "cart.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

enum { LINE_MAX_BYTES = 256, FIRST_CAPACITY = 4, GROWTH = 2, DECIMAL = 10 };

/* 10 進の数字だけを読む。strtoul は前の空白と負の符号を受け付けるので、1 文字目を先に確かめる。 */
static cart_status parse_u32(const char *text, uint32_t *out)
{
    if (text[0] < '0' || text[0] > '9') {
        return CART_ERR_FORMAT;
    }
    char *end = NULL;
    errno = 0;
    unsigned long value = strtoul(text, &end, DECIMAL);
    if (errno == ERANGE || value > UINT32_MAX) {
        return CART_ERR_OVERFLOW;
    }
    if (*end != '\0' && *end != '\n') {
        return CART_ERR_FORMAT;
    }
    *out = (uint32_t)value;
    return CART_OK;
}

cart_status cart_parse_line(const char *line, cart_item *out)
{
    const char *first = strchr(line, ',');
    const char *second = first == NULL ? NULL : strchr(first + 1, ',');
    if (second == NULL) {
        return CART_ERR_FORMAT;
    }
    cart_item item = {.qty = 0};
    size_t name_len = (size_t)(first - line);
    if (name_len == 0 || name_len >= sizeof item.name) {
        return CART_ERR_FORMAT;
    }
    memcpy(item.name, line, name_len);
    item.name[name_len] = '\0';

    char price_text[LINE_MAX_BYTES] = {0};
    size_t price_len = (size_t)(second - first - 1);
    if (price_len >= sizeof price_text) {
        return CART_ERR_FORMAT;
    }
    memcpy(price_text, first + 1, price_len);
    cart_status status = parse_u32(price_text, &item.price_yen);
    if (status == CART_OK) {
        status = parse_u32(second + 1, &item.qty);
    }
    if (status == CART_OK) {
        *out = item;
    }
    return status;
}

cart_status cart_total_yen(const cart_item *items, size_t count, uint64_t *total_out)
{
    uint64_t total = 0;
    for (size_t i = 0; i < count; i++) {
        /* 32 ビットどうしの積は、64 ビットに必ず収まる */
        uint64_t line_yen = (uint64_t)items[i].price_yen * items[i].qty;
        if (total > UINT64_MAX - line_yen) {
            return CART_ERR_OVERFLOW;
        }
        total += line_yen;
    }
    *total_out = total;
    return CART_OK;
}

static cart_status grow(cart_item **items, size_t *capacity)
{
    if (*capacity > SIZE_MAX / GROWTH / sizeof **items) {
        return CART_ERR_OVERFLOW;
    }
    size_t next_capacity = *capacity * GROWTH;
    /* c-check-ok: 上の if で、この掛け算が SIZE_MAX を超えないと確かめた */
    cart_item *grown = realloc(*items, next_capacity * sizeof **items);
    if (grown == NULL) {
        return CART_ERR_NOMEM;
    }
    *items = grown;
    *capacity = next_capacity;
    return CART_OK;
}

/* 1 行を読む。行がバッファに収まらず、途中で切れたときは CART_ERR_FORMAT を返す。 */
static cart_status read_line(FILE *stream, char *line, int size, int *has_line)
{
    *has_line = fgets(line, size, stream) != NULL;
    if (!*has_line) {
        return ferror(stream) ? CART_ERR_IO : CART_OK;
    }
    if (strchr(line, '\n') == NULL && !feof(stream)) {
        return CART_ERR_FORMAT;
    }
    return CART_OK;
}

cart_status cart_read(FILE *stream, cart_item **items_out, size_t *count_out)
{
    size_t capacity = FIRST_CAPACITY;
    size_t count = 0;
    cart_item *items = calloc(capacity, sizeof *items);
    if (items == NULL) {
        return CART_ERR_NOMEM;
    }
    char line[LINE_MAX_BYTES] = {0};
    int has_line = 0;
    cart_status status = read_line(stream, line, (int)sizeof line, &has_line);
    while (status == CART_OK && has_line) {
        if (count == capacity) {
            status = grow(&items, &capacity);
        }
        if (status == CART_OK) {
            status = cart_parse_line(line, &items[count]);
        }
        if (status == CART_OK) {
            count++;
            status = read_line(stream, line, (int)sizeof line, &has_line);
        }
    }
    if (status != CART_OK) {
        free(items);
        return status;
    }
    *items_out = items;
    *count_out = count;
    return CART_OK;
}

const char *cart_status_text(cart_status status)
{
    switch (status) {
    case CART_OK:
        return "ok";
    case CART_ERR_FORMAT:
        return "format";
    case CART_ERR_OVERFLOW:
        return "overflow";
    case CART_ERR_NOMEM:
        return "nomem";
    case CART_ERR_IO:
        return "io";
    }
    return "unknown";
}
