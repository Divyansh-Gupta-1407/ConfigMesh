cmake_minimum_required(VERSION 3.24)
project(configmesh VERSION 0.1.0 LANGUAGES CXX)

option(CONFIGMESH_BUILD_TESTS "Build the SDK tests" ${PROJECT_IS_TOP_LEVEL})
option(CONFIGMESH_BUILD_BENCHMARKS "Build the SDK benchmark" OFF)

if(PROJECT_IS_TOP_LEVEL AND NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

find_package(CURL REQUIRED)
find_package(Threads REQUIRED)

include(FetchContent)
FetchContent_Declare(nlohmann_json
  URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
  URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa)
FetchContent_MakeAvailable(nlohmann_json)

add_library(configmesh STATIC
  src/client.cpp
  src/curl_support.cpp
  src/evaluator.cpp
  src/event_stream.cpp
  src/hashing.cpp
  src/http.cpp
  src/snapshot.cpp
  src/snapshot_file.cpp)
add_library(configmesh::configmesh ALIAS configmesh)
target_include_directories(configmesh PUBLIC include PRIVATE src)
target_link_libraries(configmesh PUBLIC nlohmann_json::nlohmann_json PRIVATE CURL::libcurl Threads::Threads)
target_compile_features(configmesh PUBLIC cxx_std_17)
target_compile_options(configmesh PRIVATE -Wall -Wextra -Wpedantic -Wshadow)
# Position-independent code lets the Python module link this library.
set_target_properties(configmesh PROPERTIES CXX_EXTENSIONS OFF POSITION_INDEPENDENT_CODE ON)

if(CONFIGMESH_BUILD_TESTS)
  enable_testing()
  add_subdirectory(tests)
endif()

if(CONFIGMESH_BUILD_BENCHMARKS)
  add_executable(configmesh_benchmark benchmarks/evaluate.cpp)
  target_link_libraries(configmesh_benchmark PRIVATE configmesh Threads::Threads)
  target_compile_options(configmesh_benchmark PRIVATE -Wall -Wextra)
  set_target_properties(configmesh_benchmark PROPERTIES CXX_EXTENSIONS OFF)
endif()
