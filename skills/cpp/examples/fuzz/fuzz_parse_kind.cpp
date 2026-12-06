// cart::parse_kind のファジングの入口。外から来た語を客の種類に変える関数なので、入口を 1 つ置く。
// 決まりは skills/c/references/fuzzing.md にある。種は fuzz/corpus/parse_kind/ にあり、make fuzz-regress が回す。
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <span>
#include <stdexcept>
#include <string>

#include "cart.hpp"

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
  const std::span<const std::uint8_t> bytes(data, size);
  const std::string word(bytes.begin(), bytes.end());
  try {
    const cart::Kind kind = cart::parse_kind(word);
    // 読めたと返したなら、語は member か guest のどちらかで、種類と合っている
    const bool matches = (kind == cart::Kind::member && word == "member") || (kind == cart::Kind::guest && word == "guest");
    if (!matches) {
      std::abort();
    }
  } catch (const std::invalid_argument&) {
    // 知らない語は、parse_kind が決めた失敗の形で返る。落ちたとは見ない
  }
  return 0;
}
