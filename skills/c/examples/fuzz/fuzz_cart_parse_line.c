/* cart_parse_line のファジングの入口。外から来るカートの 1 行を読む関数なので、入口を 1 つ置く。
 * 決まりは skills/c/references/fuzzing.md にある。種は fuzz/corpus/cart_parse_line/ にあり、make fuzz-regress が回す。 */
#include "cart.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    if (size == SIZE_MAX) {
        return -1;
    }
    /* cart_parse_line は NUL で終わる文字列を読むので、1 バイト多く確保して写す */
    char *line = calloc(size + 1, 1);
    if (line == NULL) {
        return 0;
    }
    if (size > 0) {
        memcpy(line, data, size);
    }
    cart_item item = {.qty = 0};
    cart_status status = cart_parse_line(line, &item);
    free(line);
    /* 読めたと返したなら、名前は空でなく、枠の中で NUL で終わっている。破れたら abort で止める */
    if (status == CART_OK && (item.name[0] == '\0' || memchr(item.name, '\0', sizeof item.name) == NULL)) {
        abort();
    }
    return 0;
}
