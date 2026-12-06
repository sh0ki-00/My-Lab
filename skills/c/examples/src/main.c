#include "cart.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

enum { EXPECTED_ARGS = 2 };

int main(int argc, char **argv)
{
    if (argc != EXPECTED_ARGS) {
        fprintf(stderr, "usage: %s <cart file>\n", argv[0]);
        return EXIT_FAILURE;
    }
    FILE *stream = fopen(argv[1], "r");
    if (stream == NULL) {
        perror(argv[1]);
        return EXIT_FAILURE;
    }
    cart_item *items = NULL;
    size_t count = 0;
    cart_status status = cart_read(stream, &items, &count);
    if (fclose(stream) != 0 && status == CART_OK) {
        status = CART_ERR_IO;
    }
    uint64_t total = 0;
    if (status == CART_OK) {
        status = cart_total_yen(items, count, &total);
    }
    free(items);
    if (status != CART_OK) {
        fprintf(stderr, "error: %s\n", cart_status_text(status));
        return EXIT_FAILURE;
    }
    printf("items=%zu total_yen=%" PRIu64 "\n", count, total);
    return EXIT_SUCCESS;
}
