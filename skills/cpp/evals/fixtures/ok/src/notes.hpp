// 例: new int(1) と delete p と (int)x と enum Color は、コメントの中では見ない。
/* 複数行のコメント
   (char*)p と using namespace std; と enum Plain { a }; */
#include <algorithm>
#include <cstdint>
#include <functional>
#include <memory>
#include <new>
#include <vector>

namespace app {

enum class Color : std::uint8_t { red, green };
enum struct Size { small, large };

const char* const kNote = "new int(1) delete p (int)x enum Plain using namespace std;";
const char* const kRaw = R"cpp(
  int* p = new int(1);
  delete p;
  auto y = (int)3.5; "inner quote"
)cpp";
const char kQuote = '"';
const long kBig = 1'000'000;

struct Shape {
  Shape() = default;
  Shape(const Shape&) = delete;
  Shape& operator=(const Shape&) = delete;
  Shape(Shape&&) = delete;
  Shape& operator=(Shape&&) = delete;
  virtual ~Shape() = default;
  bool operator==(const Shape&) const = default;
  virtual int area() const = 0;
  static void* operator new(std::size_t size);
  static void operator delete(void* ptr) noexcept;
};

struct Square final : Shape {
  int side = 1;
  int area() const override { return side * side; }
};

inline std::unique_ptr<Shape> make_square() { return std::make_unique<Square>(); }

inline int sum(const std::vector<int>& values, int (*pick)(int)) {
  int total = 0;
  for (int value : values) {
    if (value) total += pick(value);
  }
  std::function<int(int)> twice = [](int v) { return v * 2; };
  const auto big = (std::max)(total, 0);
  const int scaled = static_cast<int>(big * 3) + sizeof(int);
  void* raw = ::operator new(sizeof(int));
  int* placed = new (raw) int(scaled);
  ::operator delete(raw);
  return twice(*placed) + (total) * 2 + kBig - (scaled);
}

inline void inside_function() {
  using namespace std::chrono;
  using enum Color;
}

}  // namespace app

using namespace std::literals;
