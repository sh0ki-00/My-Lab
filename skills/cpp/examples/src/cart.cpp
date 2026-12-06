#include "cart.hpp"

#include <numeric>
#include <stdexcept>

namespace cart {
namespace {

constexpr std::int64_t kMemberRatePercent = 90;
constexpr std::int64_t kPercent = 100;

// 上書きする関数には override を付ける（C.128）。
class GuestPricing final : public Pricing {
 public:
  [[nodiscard]] std::int64_t apply(std::int64_t subtotal) const override { return subtotal; }
};

class MemberPricing final : public Pricing {
 public:
  [[nodiscard]] std::int64_t apply(std::int64_t subtotal) const override {
    return subtotal * kMemberRatePercent / kPercent;
  }
};

}  // namespace

std::unique_ptr<Pricing> make_pricing(Kind kind) {
  // case を書き忘れると、-Wswitch が -Werror で止める
  switch (kind) {
    case Kind::guest:
      return std::make_unique<GuestPricing>();
    case Kind::member:
      return std::make_unique<MemberPricing>();
  }
  throw std::invalid_argument("unknown kind");
}

std::int64_t subtotal_yen(std::span<const Item> items) {
  return std::accumulate(items.begin(), items.end(), std::int64_t{0},
                         [](std::int64_t sum, const Item& item) { return sum + item.price_yen * item.qty; });
}

std::int64_t payable_yen(std::span<const Item> items, Kind kind) {
  return make_pricing(kind)->apply(subtotal_yen(items));
}

Kind parse_kind(std::string_view word) {
  if (word == "member") {
    return Kind::member;
  }
  if (word == "guest") {
    return Kind::guest;
  }
  throw std::invalid_argument("kind must be member or guest");
}

}  // namespace cart
