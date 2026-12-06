/* カートの品目を読み、合計の金額を、あふれを確かめて数える。決まりは skills/c/references/c-rules.md にある。 */
#ifndef CART_H
#define CART_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

enum { CART_NAME_MAX = 32 };

typedef struct {
    char name[CART_NAME_MAX];
    uint32_t price_yen;
    uint32_t qty;
} cart_item;

typedef enum {
    CART_OK = 0,
    CART_ERR_FORMAT,
    CART_ERR_OVERFLOW,
    CART_ERR_NOMEM,
    CART_ERR_IO
} cart_status;

/* 「名前,単価,個数」の 1 行を読む。読めないときは out を変えない。 */
cart_status cart_parse_line(const char *line, cart_item *out);

/* 合計の金額を数える。uint64_t に収まらないときは CART_ERR_OVERFLOW を返す。 */
cart_status cart_total_yen(const cart_item *items, size_t count, uint64_t *total_out);

/* stream の全部の行を読む。成功したら *items_out を呼ぶ側が free する。 */
cart_status cart_read(FILE *stream, cart_item **items_out, size_t *count_out);

const char *cart_status_text(cart_status status);

#endif
