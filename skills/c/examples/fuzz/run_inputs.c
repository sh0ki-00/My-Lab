/* ファジングの入口を、決まった入力のファイルで 1 つずつ呼ぶ回し手。決まりは skills/c/references/fuzzing.md にある。
 * libFuzzer のライブラリが無い環境でも、種と落ちた入力を、サニタイザ付きのふつうの試験として回し直す。
 * 使い方: run_inputs <入力のファイル>...。どれかの入力で落ちれば、サニタイザが止めて終了コードが 0 でなくなる。 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);

/* 1 つの入力の上限（1 MiB）。これより大きいファイルは、種として置かない */
static const size_t INPUT_MAX_BYTES = (size_t)1 << 20;

enum { FIRST_INPUT_ARG = 1 };

/* path の中身を全部読み、入口に 1 回渡す。読めないか大きすぎるときは -1 を返す。 */
static int run_file(const char *path)
{
    FILE *stream = fopen(path, "rb");
    if (stream == NULL) {
        perror(path);
        return -1;
    }
    /* 上限より 1 バイト多く読めたら、大きすぎると分かる */
    uint8_t *data = calloc(INPUT_MAX_BYTES + 1, 1);
    size_t size = data == NULL ? 0 : fread(data, 1, INPUT_MAX_BYTES + 1, stream);
    int failed = data == NULL || ferror(stream) || size > INPUT_MAX_BYTES;
    if (fclose(stream) != 0) {
        failed = 1;
    }
    if (failed) {
        fprintf(stderr, "run_inputs: cannot read %s (limit %zu bytes)\n", path, INPUT_MAX_BYTES);
    } else {
        /* 入口の返り値は、libFuzzer に種へ足すかを伝えるだけなので、ここでは見ない */
        (void)LLVMFuzzerTestOneInput(data, size);
    }
    free(data);
    return failed ? -1 : 0;
}

int main(int argc, char **argv)
{
    int unreadable = 0;
    for (int i = FIRST_INPUT_ARG; i < argc; i++) {
        if (run_file(argv[i]) != 0) {
            unreadable++;
        }
    }
    int inputs = argc - FIRST_INPUT_ARG;
    int passed = unreadable == 0 && inputs > 0;
    printf("%s run_inputs (%d inputs, %d unreadable)\n", passed ? "PASS" : "FAIL", inputs, unreadable);
    return passed ? EXIT_SUCCESS : EXIT_FAILURE;
}
