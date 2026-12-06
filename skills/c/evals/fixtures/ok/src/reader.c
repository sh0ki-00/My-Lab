/*
 * 誤って落ちない例（決まり F1）。parse_note(x) と decode_all() は、コメントの中なので見ない。
 * static の関数、語の違う名前、宣言だけの行、理由の注釈、入口のある関数は、[入口] で鳴らない。
 */
#include <stddef.h>

static int parse_digit(const char *text)
{
    return text[0] - '0';
}

int parser_init(void)
{
    return parse_digit("0");
}

int parse_trusted(const char *text);

/* c-check-ok: 自分で書いた表だけを読み、外の入力を読まない */
int parse_table_row(const char *text)
{
    return text[0];
}

int notes_decode(const char *text, size_t size)
{
    return size > 0 ? text[0] : 0;
}
