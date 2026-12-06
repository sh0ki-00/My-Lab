// 負例: 決まり F1 を破った C++ のファイル。外の入力を読む名前の関数に、呼ぶ入口が無い。cpp-check に読ませるだけで、ビルドしない。
#include <string_view>

namespace order {

int header_parse(std::string_view text) { return text.empty() ? 0 : 1; }

}  // namespace order
