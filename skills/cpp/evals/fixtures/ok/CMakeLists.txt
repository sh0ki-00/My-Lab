cmake_minimum_required(VERSION 3.24)
project(sample_app LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(app src/main.cpp src/cart.cpp)
set_target_properties(app PROPERTIES COMPILE_WARNING_AS_ERROR ON)
target_compile_options(app PRIVATE
  -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion
  -Wformat=2 -Wimplicit-fallthrough -Werror=format-security
  -fstack-protector-strong)
target_compile_definitions(app PRIVATE
  _GLIBCXX_ASSERTIONS
  _LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST
  $<$<CONFIG:Release>:_FORTIFY_SOURCE=3>)
target_compile_options(app PRIVATE
  $<$<CONFIG:Debug>:-fsanitize=address,undefined>
  $<$<CONFIG:Debug>:-fno-omit-frame-pointer>)
target_link_options(app PRIVATE $<$<CONFIG:Debug>:-fsanitize=address,undefined>)
# 誤って落ちない例（決まり F2）。ファジングのビルドは、変数を開くと address と undefined が一緒にある。
set(FUZZ_SANITIZE "-fsanitize=fuzzer,address,undefined")
add_executable(fuzz_notes_decode fuzz/fuzz_notes_decode.cpp src/reader.cpp)
target_compile_options(fuzz_notes_decode PRIVATE ${FUZZ_SANITIZE})
target_link_options(fuzz_notes_decode PRIVATE ${FUZZ_SANITIZE})
