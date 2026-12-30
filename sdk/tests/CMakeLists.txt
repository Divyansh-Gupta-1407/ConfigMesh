FetchContent_Declare(googletest
  URL https://github.com/google/googletest/releases/download/v1.18.0/googletest-1.18.0.tar.gz
  URL_HASH SHA256=6e3191c1455468b3fc35a417fb565c1c5071aee1b7e7f85e30cf48a98d37d8b5)
set(BUILD_GMOCK OFF)
set(INSTALL_GTEST OFF)
FetchContent_MakeAvailable(googletest)

add_executable(configmesh_tests
  client_test.cpp
  evaluation_test.cpp
  event_stream_test.cpp
  recovery_test.cpp
  snapshot_test.cpp
  updates_test.cpp)
target_include_directories(configmesh_tests PRIVATE ../src)
target_link_libraries(configmesh_tests PRIVATE configmesh CURL::libcurl GTest::gtest_main Threads::Threads)
target_compile_options(configmesh_tests PRIVATE -Wall -Wextra)
set_target_properties(configmesh_tests PROPERTIES CXX_EXTENSIONS OFF)
# The evaluation test data shared with the Python backend.
target_compile_definitions(configmesh_tests PRIVATE SPEC_DIR="${PROJECT_SOURCE_DIR}/../spec")

include(GoogleTest)
gtest_discover_tests(configmesh_tests)
