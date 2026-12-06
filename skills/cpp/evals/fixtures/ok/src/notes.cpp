// 誤って落ちない例: コメント・文字列・生の文字列の中の語、理由の注釈、.cpp の using namespace。
// new int(1)、delete p、(int)x、enum Plain は、コメントの中では見ない。
#include <cstdio>
#include <string>

#include "notes.hpp"

using namespace std::string_literals;
using namespace std;

namespace {

const char* const kHelp = "使い方: (int)x と new T と delete p は書かない";
const char* const kRaw = R"x(enum Old { a }; auto* p = new int(1); )" delete p;)x";

}  // namespace

int* to_c_api() {
  return new int(1);  // cpp-check-ok: C の部品に渡し、向こうの free_value で解放するため
}

int show() {
  const string label = "notes"s;
  return std::printf("%s %s %s\n", label.c_str(), kHelp, kRaw);
}
