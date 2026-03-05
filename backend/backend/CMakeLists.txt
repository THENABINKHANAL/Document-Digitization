cmake_minimum_required(VERSION 3.10)
project(run_ccomp)

set(CMAKE_CXX_STANDARD 17)

find_package(OpenCV REQUIRED)

add_executable(run_ccomp run_ccomp.cpp)
target_link_libraries(run_ccomp PRIVATE ${OpenCV_LIBS})