# 誤って落ちない例: CMake で決まり 1〜3 を満たす設定。# の後ろの -Wno-error はコメントなので読まない。
cmake_minimum_required(VERSION 3.20)
project(notes C)
set(CMAKE_C_STANDARD 17)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()
add_compile_options(-Wall -Wextra -Werror -Wformat -Wformat=2 -Wconversion -Wimplicit-fallthrough
  -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fstack-clash-protection
  -fstrict-flex-arrays=3)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
add_link_options(LINKER:-z,relro LINKER:-z,now LINKER:-z,noexecstack)
add_executable(notes src/notes.c)
add_executable(notes_asan src/notes.c)
target_compile_options(notes_asan PRIVATE "-O1;-fsanitize=address,undefined;-fno-sanitize-recover=all")
target_link_options(notes_asan PRIVATE "-fsanitize=address,undefined")
# 誤って落ちない例（決まり F2）。ファジングのビルドは、変数を開くと address と undefined が一緒にある。
set(FUZZ_SANITIZE "-fsanitize=fuzzer,address,undefined")
add_executable(fuzz_notes_decode fuzz/fuzz_notes_decode.c src/reader.c)
target_compile_options(fuzz_notes_decode PRIVATE ${FUZZ_SANITIZE})
target_link_options(fuzz_notes_decode PRIVATE ${FUZZ_SANITIZE})
