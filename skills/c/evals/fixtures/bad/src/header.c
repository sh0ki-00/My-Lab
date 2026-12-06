/* 負例: 決まり F1 を破った C のファイル。外の入力を読む名前の関数に、呼ぶ入口が無い。c-check に読ませるだけで、ビルドしない。 */
#include <stddef.h>

int header_parse(const char *text, size_t size)
{
    return size > 0 ? text[0] : 0;
}
