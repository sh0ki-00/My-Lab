# C++ のビルドの設定（雛形）。決まりと値の出どころは skills/cpp/references/cpp-rules.md の 3 節にある。
#   make          出す物のビルド（-O2、守りのコンパイルオプション、標準ライブラリの守り FAST）
#   make test     試験のビルド（-O1 -g、サニタイザ、標準ライブラリの守り DEBUG）を作って動かす
#   make clean    作った物を消す
# 作った物の置き場は BUILD（既定は build）。ソースは src/ の .cpp で、作る物の名前は NAME。
BUILD ?= build
NAME ?= app
SRC := $(wildcard src/*.cpp)
HDR := $(wildcard src/*.hpp)

STD := -std=c++20
WARN := -Wall -Wextra -Wpedantic -Werror -Wconversion -Wsign-conversion -Wformat=2 -Wimplicit-fallthrough -Werror=format-security
HARDEN := -fstack-protector-strong -fstrict-flex-arrays=3
FORTIFY := -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3
STDLIB := -D_GLIBCXX_ASSERTIONS -D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST
STDLIB_TEST := -D_GLIBCXX_ASSERTIONS -D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_DEBUG
SANITIZE := -fsanitize=address,undefined
SANITIZE_EXTRA := -fno-sanitize-recover=all -fno-omit-frame-pointer
LDHARDEN :=

# Linux だけに効く守り。macOS の clang と ld は受け付けないか、既定で入っている
ifeq ($(shell uname -s),Linux)
HARDEN += -fstack-clash-protection -fPIE
LDHARDEN += -pie -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack
ifeq ($(shell uname -m),x86_64)
HARDEN += -fcf-protection=full
endif
ifeq ($(shell uname -m),aarch64)
HARDEN += -mbranch-protection=standard
endif
endif

.PHONY: all test clean
all: $(BUILD)/release/$(NAME)

$(BUILD)/release/$(NAME): $(SRC) $(HDR)
	mkdir -p $(@D)
	$(CXX) $(STD) $(WARN) $(HARDEN) $(FORTIFY) $(STDLIB) -O2 $(SRC) -o $@ $(LDHARDEN)

# 試験のビルドには _FORTIFY_SOURCE を付けない。サニタイザと組めないため（OpenSSF の手引き）
$(BUILD)/test/$(NAME): $(SRC) $(HDR)
	mkdir -p $(@D)
	$(CXX) $(STD) $(WARN) $(HARDEN) $(STDLIB_TEST) $(SANITIZE) $(SANITIZE_EXTRA) -O1 -g $(SRC) -o $@

test: $(BUILD)/test/$(NAME)
	$(BUILD)/test/$(NAME)

clean:
	rm -rf -- "$(BUILD)"
