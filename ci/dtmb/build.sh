#!/bin/bash
# Build in a clean output directory. OnAir source is supplied by the caller.
set -euo pipefail
src=$(realpath "$1")
here=$(dirname "$(realpath "$0")")
obj=$(mktemp -d)
trap 'rm -rf "$obj"' EXIT
flags=(-std=c++20 -O3 -ffunction-sections -fdata-sections -pthread -I"$src/core/include" -I"$src/core/src/dtmb")
sources=("$src"/core/src/dtmb/dtmb_{chain,defs,fft,front,ldpc,ldpc_tables,map,sync}.cpp "$src"/core/src/dtmb/dtmb_{demod,rx}.cpp
         "$src/core/src/dsp/dsp_compat.cpp")
libs=()
if [[ ${DTMB_VULKAN:-0} == 1 ]]; then
    sources+=("$src"/core/src/{dsp/gpu_ldpc_vulkan,dsp/ldpc,t2/t2fec,t2/t2fec_tables,fec/fec_proto_rs}.cpp)
    cargo build --offline --locked --release --manifest-path "$src/rust/Cargo.toml" -p onair
    libs+=("$src/rust/target/release/libonair_rs.a" -ldl)
else
    sources+=("$src/core/src/dsp/gpu_ldpc_stub.cpp")
fi
(cd "$obj" && g++ "${flags[@]}" -c "${sources[@]}")
link() {
    g++ "${flags[@]}" -Wl,--gc-sections "$@" "$obj"/*.o "${libs[@]}"
}
if [[ ${2:-} == test ]]; then
    link "$here/receiver.cpp" -o reference
fi
patch --batch --fuzz=0 -o "$obj/dtmb_rx.cpp" "$src/core/src/dtmb/dtmb_rx.cpp" < "$here/si.patch"
patch --batch --fuzz=0 "$obj/dtmb_rx.cpp" < "$here/centre.patch"
(cd "$obj" && g++ "${flags[@]}" -c dtmb_rx.cpp)
if [[ ${2:-} == lab ]]; then
    patch --batch --fuzz=0 "$obj/dtmb_rx.cpp" < "$here/lab_rx.patch"
    patch --batch --fuzz=0 -o "$obj/dtmb_chain.cpp" "$src/core/src/dtmb/dtmb_chain.cpp" < "$here/lab_chain.patch"
    (cd "$obj" && g++ "${flags[@]}" -c dtmb_rx.cpp dtmb_chain.cpp)
    link "$here/receiver.cpp" -o dtmb-lab
    exit 0
fi
link "$here/receiver.cpp" -o openwebrx-dtmb
if [[ ${2:-} == test ]]; then
    link "-DDECT2_SOURCE_DIR=\"$src\"" "$src/tests/real/test_real_dtmb.cpp" -o real
    ./real
    (cd "$obj" && g++ "${flags[@]}" -c "$src"/core/src/dtmb/dtmb_{gen,tx}.cpp)
    link "$src/tests/dtmb/test_dtmb_rx.cpp" -o synthetic
    ./synthetic
    link "$here/llr_test.cpp" -o llr_test
    ./llr_test
    link "$here/replay.cpp" -o replay
    link "$here/matrix.cpp" -o matrix
    for test in c1 c1echo faults impair real gpu longrun bw6; do
        link "$src/tests/dtmb/test_dtmb_$test.cpp" -o "test_$test"
    done
    # Reconstruct the previous centre and estimator variants for comparison.
    patch --batch --fuzz=0 -o "$obj/dtmb_rx.cpp" "$src/core/src/dtmb/dtmb_rx.cpp" < "$here/centre.patch"
    python3 "$here/experimental_demod.py" "$src/core/src/dtmb/dtmb_demod.cpp" "$obj/dtmb_demod.cpp"
    (cd "$obj" && g++ "${flags[@]}" -c dtmb_demod.cpp dtmb_rx.cpp)
    link "$here/receiver.cpp" -o candidate
    if [[ ${DTMB_BUILD_ONLY:-0} == 1 ]]; then exit 0; fi
    for test in c1 c1echo faults impair real gpu longrun bw6; do
        "./test_$test"
    done
    ffmpeg -v error -f lavfi -i testsrc2=size=320x240:rate=25 -f lavfi -i sine=frequency=1000 \
        -t 4 -c:v mpeg2video -c:a mp2 -metadata service_name=Demo -f mpegts fixture.ts
    ./replay < fixture.ts | ./openwebrx-dtmb 10000000 8 4 > recovered.ts 2> telemetry.log
    grep '^Lock 2' telemetry.log
    # Station profiles, both interleavers; clean and impaired channels.
    for profile in "538 2 1 1" "546 2 2 2" "650 1 1 2" "658 0 1 0"; do
        read -r freq pn map rate <<< "$profile"
        for il in 0 1; do
            for snr in 160 30; do
                tag="$freq-$il-$snr"
                ./replay 8 "$snr" explicit "$pn" "$map" "$rate" "$il" 445 -0.7 -15 86 < fixture.ts |
                    ./openwebrx-dtmb 10000000 8 4 > "$tag.ts" 2> "$tag.log"
                python3 "$here/check_ts.py" fixture.ts "$tag.ts"
            done
        done
    done
    # Diagnostic sweep: record actual FEC counts and elapsed time, including failed locks.
    echo 'algorithm,profile,il,cn,requested_backend,actual_backend,elapsed_ms,good,bad,dropped,skipped,packets,frame_loss_pct,codeword_error_rate,ts_bytes' > performance.csv
    for profile in "538 2 1 1" "546 2 2 2" "650 1 1 2" "658 0 1 0"; do
        read -r freq pn map rate <<< "$profile"
        levels=(6 9 12 15 18 21 24 27)
        if [[ $freq == 546 ]]; then levels+=(11.8 12.2 12.4 12.6 12.8 13 13.2 13.4 13.6 13.8 14); fi
        for snr in "${levels[@]}"; do
            tag="sweep-$freq-$snr"
            ./replay 8 "$snr" explicit "$pn" "$map" "$rate" 1 445 -0.7 -15 86 < fixture.ts > sweep.iq
            echo "A/B sweep: $freq MHz C/N $snr dB"
            modes=(0)
            if [[ ${DTMB_VULKAN:-0} == 1 ]]; then modes+=(2); fi
            for mode in "${modes[@]}"; do
                for algorithm in native receiver baseline experimental; do
                out="$tag-$mode-$algorithm"
                start=$(date +%s%N)
                if [[ $algorithm == experimental ]]; then
                    env -u DTMB_BASELINE ./candidate 10000000 8 4 0 "$mode" < sweep.iq > "$out.ts" 2> "$out.log"
                elif [[ $algorithm == baseline ]]; then
                    DTMB_BASELINE=1 ./candidate 10000000 8 4 0 "$mode" < sweep.iq > "$out.ts" 2> "$out.log"
                elif [[ $algorithm == native ]]; then
                    ./reference 10000000 8 4 0 "$mode" < sweep.iq > "$out.ts" 2> "$out.log"
                else
                    ./openwebrx-dtmb 10000000 8 4 0 "$mode" < sweep.iq > "$out.ts" 2> "$out.log"
                fi
                elapsed=$(( ($(date +%s%N)-start)/1000000 ))
                printf "%s," "$algorithm" >> performance.csv
                python3 "$here/performance.py" "$freq" "$snr" "$elapsed" "$out" "$mode" >> performance.csv
                done
            done
        done
    done
    rm -f sweep.iq
    python3 "$here/threshold.py"
    ffprobe -v error -show_entries program=program_id -of csv recovered.ts | grep '^program,1'
    ffmpeg -v error -i recovered.ts -map 0:p:1:v:0 -map 0:p:1:a:0 -t 1 \
        -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags frag_keyframe+empty_moov+default_base_moof recovered.mp4
    ffprobe -v error -show_entries stream=codec_name -of csv recovered.mp4 > codecs
    grep -Fx stream,h264 codecs
    grep -Fx stream,aac codecs
fi
