// ファジングの入口の雛形。決まりは skills/c/references/fuzzing.md にある。
// 外の入力を読む関数 1 つにつき 1 つ、fuzz/fuzz_<関数名>.cpp に写し、target::parse と target.hpp を試す関数に置き換える。
// 入口は、どんな入力でも exit せず、速く、同じ入力には同じ動きをする。種と落ちた入力は fuzz/corpus/<関数名>/ に置く。
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <span>
#include <stdexcept>
#include <string>

#include "target.hpp"

// libFuzzer は C の名前で入口を探すので、extern "C" を付ける。受け取った直後に span で包み、ポインタのまま使わない
extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
  const std::span<const std::uint8_t> bytes(data, size);
  const std::string text(bytes.begin(), bytes.end());
  try {
    const target::Result result = target::parse(text);
    // 読めたと返したときに必ず成り立つ性質を確かめる。破れたら abort で止め、落ちた入力として残す
    if (!target::is_valid(result)) {
      std::abort();
    }
  } catch (const std::invalid_argument&) {
    // 読めない入力は、関数が決めた失敗の形で返る。落ちたとは見ない。ほかの例外は、落ちた入力として残す
  }
  return 0;
}
