/* ファジングの入口の雛形。決まりは skills/c/references/fuzzing.md にある。
 * 外の入力を読む関数 1 つにつき 1 つ、fuzz/fuzz_<関数名>.c に写し、target_parse と target.h を試す関数に置き換える。
 * 入口は、どんな入力でも exit せず、速く、同じ入力には同じ動きをする。種と落ちた入力は fuzz/corpus/<関数名>/ に置く。 */
#include "target.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    if (size == SIZE_MAX) {
        return -1;
    }
    /* 試す関数が NUL で終わる文字列を読むなら、1 バイト多く確保して写す。長さを受ける関数なら、data と size をそのまま渡す */
    char *text = calloc(size + 1, 1);
    if (text == NULL) {
        return 0;
    }
    if (size > 0) {
        memcpy(text, data, size);
    }
    target_result result = {0};
    target_status status = target_parse(text, &result);
    free(text);
    /* 読めたと返したときに必ず成り立つ性質を確かめる。破れたら abort で止め、落ちた入力として残す */
    if (status == TARGET_OK && !target_result_is_valid(&result)) {
        abort();
    }
    return 0;
}
