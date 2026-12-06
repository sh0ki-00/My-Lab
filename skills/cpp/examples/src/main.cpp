// 完成例の入口。引数に客の種類（member か guest）を受け、ペン 100 円 3 本の支払額を出す。
#include <cstddef>
#include <cstdio>
#include <exception>
#include <span>
#include <vector>

#include "cart.hpp"

int main(int argc, char** argv) {
  const std::span<char*> args(argv, static_cast<std::size_t>(argc));
  try {
    const cart::Kind kind = args.size() > 1 ? cart::parse_kind(args[1]) : cart::Kind::member;
    const std::vector<cart::Item> items{{"pen", 100, 3}};
    std::printf("%lld\n", static_cast<long long>(cart::payable_yen(items, kind)));
    return 0;
  } catch (const std::exception& err) {
    std::fprintf(stderr, "cart: %s\n", err.what());
    return 1;
  }
}
