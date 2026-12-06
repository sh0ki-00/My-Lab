# 負例: 決まり 1〜3 を破ったビルドの設定。c-check の [オプション] で落ちるかを試す。ビルドには使わない。
# -Wextra と -Werror が無く、_FORTIFY_SOURCE に最適化が無く、スタックの守りを外し、サニタイザも無い。
CFLAGS := -std=c17 -Wall -O0 -D_FORTIFY_SOURCE=2 -fno-stack-protector

app: src/bad.c
	$(CC) $(CFLAGS) src/bad.c -o app

# 決まり F2 を破ったファジングのビルド。-fsanitize=fuzzer だけで、address と undefined が無い。
fuzz: fuzz/fuzz_header.c
	$(CC) $(CFLAGS) -fsanitize=fuzzer fuzz/fuzz_header.c -o fuzz_header
