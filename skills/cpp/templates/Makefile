# C++ のビルドの設定（雛形）。決まりと値の出どころは skills/cpp/references/cpp-rules.md の 3 節にある。
#   make          出す物のビルド（-O2、守りのコンパイルオプション、標準ライブラリの守り FAST）
#   make test     試験のビルド（-O1 -g、サニタイザ、標準ライブラリの守り DEBUG）を作って動かす
#   make clean    作った物を消す
#   make fuzz-check / fuzz-regress / fuzz  ファジング（下の節。決まりは skills/c/references/fuzzing.md）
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

# ファジング。入口は fuzz/fuzz_<関数名>.cpp、種と落ちた入力は fuzz/corpus/<関数名>/ に置く。
# 入口のビルドには、試験のビルドと同じサニタイザ（address と undefined）を必ず一緒に付ける
FUZZ_TARGETS := $(wildcard fuzz/fuzz_*.cpp)
FUZZ_NAMES := $(patsubst fuzz/fuzz_%.cpp,%,$(FUZZ_TARGETS))
FUZZ_RUNNER := fuzz/run_inputs.cpp
FUZZ_SECONDS ?= 60
LIB_SRC := $(filter-out src/main.cpp,$(SRC))
FUZZ_FLAGS := $(STD) $(WARN) $(HARDEN) $(STDLIB_TEST) $(SANITIZE) $(SANITIZE_EXTRA) -O1 -g -Isrc

.PHONY: all test clean fuzz-check fuzz-regress fuzz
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

# 入口と部品を、ファジングの計装付きでコンパイルだけする。libFuzzer のライブラリが無い環境でも回る
fuzz-check:
	mkdir -p $(BUILD)/fuzz
	for src in $(FUZZ_TARGETS) $(LIB_SRC); do \
	  $(CXX) $(FUZZ_FLAGS) -fsanitize=fuzzer-no-link -c "$$src" -o "$(BUILD)/fuzz/$$(basename "$$src" .cpp).o" || exit 1; \
	done

# 入口を回し手とつなぎ、種と落ちた入力を順に流す。落ちた入力をふつうの試験として回し直す形
$(BUILD)/fuzz/regress_%: fuzz/fuzz_%.cpp $(FUZZ_RUNNER) $(LIB_SRC) $(HDR)
	mkdir -p $(@D)
	$(CXX) $(FUZZ_FLAGS) $< $(FUZZ_RUNNER) $(LIB_SRC) -o $@

fuzz-regress: $(addprefix $(BUILD)/fuzz/regress_,$(FUZZ_NAMES))
	for name in $(FUZZ_NAMES); do $(BUILD)/fuzz/regress_$$name fuzz/corpus/$$name/* || exit 1; done

# libFuzzer で FUZZ_SECONDS 秒ずつ回す。新しい入力は $(BUILD) の下に、落ちた入力は fuzz/corpus/<関数名>/ に残る。
# libFuzzer のライブラリ（libclang_rt.fuzzer）が無い環境では、リンクで止まる
$(BUILD)/fuzz/fuzzer_%: fuzz/fuzz_%.cpp $(LIB_SRC) $(HDR)
	mkdir -p $(@D)
	$(CXX) $(FUZZ_FLAGS) -fsanitize=fuzzer $< $(LIB_SRC) -o $@

fuzz: $(addprefix $(BUILD)/fuzz/fuzzer_,$(FUZZ_NAMES))
	for name in $(FUZZ_NAMES); do \
	  mkdir -p $(BUILD)/fuzz/corpus_$$name && \
	  $(BUILD)/fuzz/fuzzer_$$name -max_total_time=$(FUZZ_SECONDS) -artifact_prefix=fuzz/corpus/$$name/ \
	    $(BUILD)/fuzz/corpus_$$name fuzz/corpus/$$name || exit 1; \
	done

clean:
	rm -rf -- "$(BUILD)"
