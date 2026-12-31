#!/usr/bin/env bash
# Builds OpenFG's frame generation layer (MIT) without cmake.
#   build-openfg.sh SOURCE_DIR OUTPUT_DIR
set -euo pipefail
src=$(readlink -f "$1"); mkdir -p "$2"; out=$(readlink -f "$2")
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
sh=$src/src/openfg/shaders; ffx=$sh/ffx; spv=()
for f in "$sh"/*.comp "$sh"/*.vert "$sh"/*.frag; do
  [ -e "$f" ] || continue
  name=$(basename "${f%.*}"); glslc -O -I"$sh" -o "$work/$name.spv" "$f"; spv+=("$work/$name.spv")
done
while IFS=: read -r name file; do
  glslang -V --target-env vulkan1.1 -S comp -DFFX_GPU=1 -DFFX_GLSL=1 -DFFX_OPTICALFLOW_OPTION_HDR_COLOR_INPUT=0 \
    "-I$ffx" -o "$work/$name.spv" "$ffx/passes/ffx_opticalflow_$file.glsl" >/dev/null
  spv+=("$work/$name.spv")
done <<'P'
ffx_prepare_luma:prepare_luma_pass
ffx_luminance_pyramid:compute_luminance_pyramid_pass
ffx_search:compute_optical_flow_advanced_pass_v5
ffx_filter:filter_optical_flow_pass_v5
ffx_scale:scale_optical_flow_advanced_pass_v5
ffx_scd_histogram:generate_scd_histogram_pass
ffx_scd_divergence:compute_scd_divergence_pass
P
python3 "$src/tools/embed_openfg_shaders.py" "$work/shaders.cpp" "${spv[@]}"
cxx=${CXX:-c++}
flags=(-std=c++20 -O3 -DNDEBUG -fPIC -fvisibility=hidden -w -isystem "$src/thirdparty" -I"$src/src" -I"$src/include" -I"$src/src/openfg")
files=("$work/shaders.cpp")
for f in config/config config/theme plugin/plugin_registry control/control layer/benchmark layer/pacing vkutil/vkutil \
         openfg/openfg openfg/openfg_backend layer/layer layer/fg layer/display layer/overlay layer/plugin_generator layer/status; do
  files+=("$src/src/$f.cpp")
done
jobs=$(( $(nproc) / 2 )); [ "$jobs" -gt 0 ] || jobs=1
export cxx work
printf '%s\0' "${files[@]}" | xargs -0 -P "$jobs" -I{} bash -c 'f=$1; shift; "$cxx" "$@" -c "$f" -o "$work/$(echo "$f" | tr / _).o"' _ {} "${flags[@]}"
"$cxx" -shared "$work"/*.o -ldl -o "$out/libopenfg-layer.so"
cat > "$out/layer.json" <<'J'
{"file_format_version": "1.1.0", "layer": {"name": "VK_LAYER_OPENSTD_openfg", "type": "GLOBAL", "library_path": "./libopenfg-layer.so",
 "api_version": "1.3.0", "implementation_version": "1", "description": "OpenFG frame generation, for Roblox in OpenStd"}}
J
printf '[openfg]\nenabled = true\nmultiplier = 4\n' > "$out/conf.toml"
cp "$src/LICENSE" "$out/LICENSE-OpenFG.txt"; cp "$ffx/LICENSE.txt" "$out/LICENSE-FidelityFX.txt"
