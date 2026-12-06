// 負例: 決まり F1 と F3 を破った入口。header_parse を呼ばず、fuzz/corpus/ に種も無い。ビルドしない。
#include <cstddef>
#include <cstdint>

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
  return data == nullptr || size == 0 ? 0 : 0;
}
