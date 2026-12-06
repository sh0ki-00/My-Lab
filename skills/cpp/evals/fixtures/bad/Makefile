# 負例: 決まりを 1 か所ずつ破ったビルドの設定。版が古く、-Wextra・守り・サニタイザが無く、守りを外している。
app: src/order.cpp
	$(CXX) -std=c++17 -Wall -O2 -fno-stack-protector src/order.cpp -o app

# 決まり F2 を破ったファジングのビルド。-fsanitize=fuzzer だけで、address と undefined が無い。
fuzz: fuzz/fuzz_header.cpp
	$(CXX) -std=c++20 -fsanitize=fuzzer fuzz/fuzz_header.cpp -o fuzz_header
