cmake_minimum_required(VERSION 3.24)
project(configmesh_python LANGUAGES CXX)

find_package(pybind11 CONFIG REQUIRED)
add_subdirectory(.. sdk)

pybind11_add_module(_native bindings.cpp)
target_link_libraries(_native PRIVATE configmesh::configmesh)
target_compile_features(_native PRIVATE cxx_std_17)
target_compile_options(_native PRIVATE -Wall -Wextra)
install(TARGETS _native DESTINATION configmesh)
