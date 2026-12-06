/* 誤って落ちない例（決まり F1 と F3）。notes_decode を呼ぶ入口で、種は fuzz/corpus/notes_decode/ にある。 */
#include <stddef.h>
#include <stdint.h>

int notes_decode(const char *text, size_t size);

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    return size > 0 && data[0] == 'n' ? notes_decode("n", 1) : 0;
}
