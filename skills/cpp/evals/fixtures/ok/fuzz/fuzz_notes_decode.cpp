// 誤って落ちない例（決まり F1 と F3）。notes_decode を呼ぶ入口で、種は fuzz/corpus/notes_decode/ にある。
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>

namespace notes {
int notes_decode(std::string_view text);
}  // namespace notes

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
  const std::span<const std::uint8_t> bytes(data, size);
  return notes::notes_decode(std::string(bytes.begin(), bytes.end()));
}
