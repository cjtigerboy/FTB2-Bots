#!/bin/sh
# Builds rcdump (Recast, zlib license, see Recast/License.txt) next to this file.
cd "$(dirname "$0")" && g++ -O2 -o rcdump rcdump.cpp Recast/Source/*.cpp -IRecast/Include
