// カートの支払額を計算する部品。決まりは skills/cpp/references/cpp-rules.md にある。
#pragma once

#include <cstdint>
#include <memory>
#include <span>
#include <string>
#include <string_view>

namespace cart {

// 客の種類。enum class なので、整数と取り違えない（Enum.3）。
enum class Kind : std::uint8_t { guest, member };

// 品目。特別な関数を 1 つも書かない（C.20）。
struct Item {
  std::string name;
  std::int64_t price_yen = 0;
  std::int64_t qty = 0;
};

// 値引きの決め方。デストラクタを書いたので、コピーとムーブも全部書く（C.21）。
class Pricing {
 public:
  Pricing() = default;
  Pricing(const Pricing&) = delete;
  Pricing& operator=(const Pricing&) = delete;
  Pricing(Pricing&&) = delete;
  Pricing& operator=(Pricing&&) = delete;
  virtual ~Pricing() = default;
  [[nodiscard]] virtual std::int64_t apply(std::int64_t subtotal_yen) const = 0;
};

// 種類に合う値引きを作る。持ち主は呼んだ側の unique_ptr（R.1、R.23）。
[[nodiscard]] std::unique_ptr<Pricing> make_pricing(Kind kind);

// 品目の並びは span で受ける。ポインタと個数を別に渡さない（I.13）。
[[nodiscard]] std::int64_t subtotal_yen(std::span<const Item> items);
[[nodiscard]] std::int64_t payable_yen(std::span<const Item> items, Kind kind);

// 外から来た語を種類に変える。知らない語は例外にする。
[[nodiscard]] Kind parse_kind(std::string_view word);

}  // namespace cart
