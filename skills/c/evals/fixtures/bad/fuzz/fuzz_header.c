/* 負例: 決まり F1 と F3 を破った入口。header_parse を呼ばず、fuzz/corpus/ に種も無い。ビルドしない。 */
#include <stddef.h>
#include <stdint.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    return data == NULL || size == 0 ? 0 : 0;
}
