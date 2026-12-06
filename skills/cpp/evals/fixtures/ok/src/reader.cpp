// 誤って落ちない例（決まり F1）。parse_note(x) と decode_all() は、コメントの中なので見ない。
// 無名の名前空間と static の関数、語の違う名前、宣言だけの行、クラスの中、理由の注釈、入口のある関数は、[入口] で鳴らない。
#include <string_view>

namespace notes {
namespace {

int parse_digit(std::string_view text) { return text.empty() ? 0 : 1; }

}  // namespace

static int decode_local(std::string_view text) { return parse_digit(text); }

int parser_init() { return decode_local("0"); }

int parse_trusted(std::string_view text);

class Reader {
 public:
  [[nodiscard]] int parse(std::string_view text) const { return text.empty() ? 0 : 1; }
};

// cpp-check-ok: 自分で書いた表だけを読み、外の入力を読まない
int parse_table_row(std::string_view text) { return text.empty() ? 0 : 1; }

int notes_decode(std::string_view text) { return text.empty() ? 0 : 1; }

}  // namespace notes
