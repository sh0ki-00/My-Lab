// ファジングの入口を、決まった入力のファイルで 1 つずつ呼ぶ回し手。決まりは skills/c/references/fuzzing.md にある。
// libFuzzer のライブラリが無い環境でも、種と落ちた入力を、サニタイザ付きのふつうの試験として回し直す。
// 使い方: run_inputs <入力のファイル>...。どれかの入力で落ちれば、サニタイザが止めて終了コードが 0 でなくなる。
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <ios>
#include <span>
#include <vector>

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size);

namespace {

// 1 つの入力の上限（1 MiB）。これより大きいファイルは、種として置かない
constexpr std::size_t kInputMaxBytes = std::size_t{1} << 20;
constexpr std::size_t kFirstInputArg = 1;

// path の中身を全部読み、入口に 1 回渡す。読めないか大きすぎるときは false を返す。
bool run_file(const char* path) {
  std::ifstream in(path, std::ios::binary);
  // 上限より 1 バイト多く読めたら、大きすぎると分かる
  std::vector<std::uint8_t> bytes(kInputMaxBytes + 1);
  in.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
  const auto size = static_cast<std::size_t>(in.gcount());
  if (!in.is_open() || in.bad() || size > kInputMaxBytes) {
    std::fprintf(stderr, "run_inputs: cannot read %s (limit %zu bytes)\n", path, kInputMaxBytes);
    return false;
  }
  // 入口の返り値は、libFuzzer に種へ足すかを伝えるだけなので、ここでは見ない
  static_cast<void>(LLVMFuzzerTestOneInput(bytes.data(), size));
  return true;
}

}  // namespace

int main(int argc, char** argv) {
  const std::span<char*> args(argv, static_cast<std::size_t>(argc));
  const std::span<char*> inputs = args.size() > kFirstInputArg ? args.subspan(kFirstInputArg) : std::span<char*>{};
  int unreadable = 0;
  for (const char* path : inputs) {
    if (!run_file(path)) {
      ++unreadable;
    }
  }
  const bool passed = unreadable == 0 && !inputs.empty();
  std::printf("%s run_inputs (%zu inputs, %d unreadable)\n", passed ? "PASS" : "FAIL", inputs.size(), unreadable);
  return passed ? 0 : 1;
}
