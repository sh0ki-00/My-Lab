// 負例: 裸の new と delete、C の形のキャスト、ただの enum を 1 か所ずつ書いた。
#include "order.hpp"

enum Status { open, closed };

int total_yen(double price) {
  int* count = new int(3);
  const int total = (int)price * *count;
  delete count;
  return total;
}
