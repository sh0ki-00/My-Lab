# C のプログラムを、警告・守りのオプション・試験のサニタイザ付きでビルドする雛形。
# 決まりは skills/c/references/c-rules.md の 3 節にある。置き場は src/（入口は src/main.c）と tests/。
#   make        守りのオプション付きで $(BUILD)/$(PROG) を作る
#   make test   サニタイザ付きで $(BUILD)/test_runner を作って回す
#   make clean  $(BUILD) を消す
#   make fuzz-check / fuzz-regress / fuzz  ファジング（下の節。決まりは skills/c/references/fuzzing.md）
# ソースを配って他人がビルドする版では、make WERROR= で -Werror を外せる（OpenSSF の手引きの勧め）。
PROG   ?= app
BUILD  ?= build
WERROR ?= -Werror

UNAME_S := $(shell uname -s)
UNAME_M := $(shell uname -m)

SRCS      := $(wildcard src/*.c)
HEADERS   := $(wildcard src/*.h)
LIB_SRCS  := $(filter-out src/main.c,$(SRCS))
TEST_SRCS := $(wildcard tests/*.c)

STD_FLAGS  := -std=c17 -Isrc
WARN_FLAGS := -Wall -Wextra $(WERROR) -Wformat -Wformat=2 -Wconversion -Wimplicit-fallthrough \
              -Werror=format-security -Werror=implicit -Werror=incompatible-pointer-types -Werror=int-conversion

# 本番の形。_FORTIFY_SOURCE は最適化が無いと効かないので、-O2 と組にする
HARDEN_FLAGS := -O2 -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fstrict-flex-arrays=3 \
                -fno-delete-null-pointer-checks -fno-strict-overflow -fno-strict-aliasing \
                -ftrivial-auto-var-init=zero
HARDEN_LDFLAGS :=

# 次の 2 組は Linux だけで付ける。macOS の ld は -z を読めず、PIE は既定で付き、-fstack-clash-protection は使われない
ifeq ($(UNAME_S),Linux)
HARDEN_FLAGS   += -fstack-clash-protection -fPIE
HARDEN_LDFLAGS += -pie -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack
endif
ifeq ($(UNAME_S)-$(UNAME_M),Linux-x86_64)
HARDEN_FLAGS += -fcf-protection=full
endif
ifeq ($(UNAME_S)-$(UNAME_M),Linux-aarch64)
HARDEN_FLAGS += -mbranch-protection=standard
endif

# 試験の形。ASan は _FORTIFY_SOURCE と組むと見逃しが出るので、ここでは外す
SAN_FLAGS := -O1 -g -fno-omit-frame-pointer -U_FORTIFY_SOURCE -fsanitize=address,undefined -fno-sanitize-recover=all

# ファジング。入口は fuzz/fuzz_<関数名>.c、種と落ちた入力は fuzz/corpus/<関数名>/ に置く。
# 入口のビルドには、試験の形のサニタイザ（address と undefined）を必ず一緒に付ける
FUZZ_TARGETS := $(wildcard fuzz/fuzz_*.c)
FUZZ_NAMES   := $(patsubst fuzz/fuzz_%.c,%,$(FUZZ_TARGETS))
FUZZ_RUNNER  := fuzz/run_inputs.c
FUZZ_SECONDS ?= 60
FUZZ_FLAGS   := $(STD_FLAGS) $(WARN_FLAGS) $(SAN_FLAGS)

.PHONY: all test clean fuzz-check fuzz-regress fuzz

all: $(BUILD)/$(PROG)

$(BUILD):
	mkdir -p $@

$(BUILD)/$(PROG): $(SRCS) $(HEADERS) | $(BUILD)
	$(CC) $(STD_FLAGS) $(WARN_FLAGS) $(HARDEN_FLAGS) $(SRCS) $(HARDEN_LDFLAGS) -o $@

$(BUILD)/test_runner: $(LIB_SRCS) $(TEST_SRCS) $(HEADERS) | $(BUILD)
	$(CC) $(STD_FLAGS) $(WARN_FLAGS) $(SAN_FLAGS) $(LIB_SRCS) $(TEST_SRCS) -o $@

test: $(BUILD)/test_runner
	$(BUILD)/test_runner

# 入口と部品を、ファジングの計装付きでコンパイルだけする。libFuzzer のライブラリが無い環境でも回る
fuzz-check: | $(BUILD)
	@for src in $(FUZZ_TARGETS) $(LIB_SRCS); do \
	  $(CC) $(FUZZ_FLAGS) -fsanitize=fuzzer-no-link -c "$$src" -o "$(BUILD)/$$(basename "$$src" .c).fuzz.o" || exit 1; \
	done

# 入口を回し手とつなぎ、種と落ちた入力を順に流す。落ちた入力をふつうの試験として回し直す形
$(BUILD)/regress_%: fuzz/fuzz_%.c $(FUZZ_RUNNER) $(LIB_SRCS) $(HEADERS) | $(BUILD)
	$(CC) $(FUZZ_FLAGS) $< $(FUZZ_RUNNER) $(LIB_SRCS) -o $@

fuzz-regress: $(addprefix $(BUILD)/regress_,$(FUZZ_NAMES))
	@for name in $(FUZZ_NAMES); do $(BUILD)/regress_$$name fuzz/corpus/$$name/* || exit 1; done

# libFuzzer で FUZZ_SECONDS 秒ずつ回す。新しい入力は $(BUILD) の下に、落ちた入力は fuzz/corpus/<関数名>/ に残る。
# libFuzzer のライブラリ（libclang_rt.fuzzer）が無い環境では、リンクで止まる
$(BUILD)/fuzzer_%: fuzz/fuzz_%.c $(LIB_SRCS) $(HEADERS) | $(BUILD)
	$(CC) $(FUZZ_FLAGS) -fsanitize=fuzzer $< $(LIB_SRCS) -o $@

fuzz: $(addprefix $(BUILD)/fuzzer_,$(FUZZ_NAMES))
	@for name in $(FUZZ_NAMES); do \
	  mkdir -p $(BUILD)/corpus_$$name && \
	  $(BUILD)/fuzzer_$$name -max_total_time=$(FUZZ_SECONDS) -artifact_prefix=fuzz/corpus/$$name/ \
	    $(BUILD)/corpus_$$name fuzz/corpus/$$name || exit 1; \
	done

clean:
	rm -rf $(BUILD)
