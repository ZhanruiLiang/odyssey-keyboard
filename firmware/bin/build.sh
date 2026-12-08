#!/usr/bin/env bash
# Builds the firmware. The Makefile runs this inside the build container, with
#   TARGETS        what to build (the names in the loop below)
#   /app/config    firmware/config
#   /app/firmware  firmware/build
#   BIN            where odyssey-<name>.uf2 goes

set -eu

TIMESTAMP="${TIMESTAMP:-$(date -u +"%Y%m%d%H%M")}"
COMMIT="${COMMIT:-xxxxxx}"
TARGETS="${TARGETS:-left right reset oled_left oled_right}"
BOARD="nice_nano//zmk"
OUT="./firmware"
BIN="${BIN:-${OUT}}"
mkdir -p "${BIN}"
# The container runs as root: give the outputs to the owner of config/, the user who runs it. (In rootless
# Podman that is root in here, so a user id from outside would be wrong.)
trap 'chown -R --reference=config "${OUT}" "${BIN}"' EXIT

# the left half talks to the computer, so it has ZMK Studio (the keymap editor)
LEFT=(-S studio-rpc-usb-uart -- -DCONFIG_ZMK_STUDIO=y)
PORTRAIT=-DCONFIG_ODYSSEY_OLED_PORTRAIT=y

# build NAME SHIELDS [extra west args] [-- extra cmake args]
build() {
    local name=$1 shields=$2
    shift 2
    west build -s zmk/app -p -d "build/${name}" -b "${BOARD}" "$@" \
        -DZMK_CONFIG="${PWD}/config" -DSHIELD="${shields}"
    grep -vE '(^#|^$)' "build/${name}/zephyr/.config" | sort > "${OUT}/${name}.config"
    cp "build/${name}/zephyr/zephyr.dts" "${OUT}/${name}.dts"
    cp "build/${name}/zephyr/zmk.uf2" "${OUT}/${TIMESTAMP}-${COMMIT}-${name}.uf2"
    cp "build/${name}/zephyr/zmk.uf2" "${BIN}/odyssey-${name}.uf2"
}

for target in ${TARGETS}; do
    case "${target}" in
        left) build left "odyssey_left" "${LEFT[@]}" ;;
        right) build right "odyssey_right" -- ;;
        reset) build settings_reset "settings_reset" -- ;;
        # with a display; flip: its picture upside down
        oled_left) build left_oled "odyssey_left odyssey_oled" "${LEFT[@]}" ;;
        oled_right) build right_oled "odyssey_right odyssey_oled" -- ;;
        oled_left_flip)
            build left_oled_flip "odyssey_left odyssey_oled odyssey_oled_flip" "${LEFT[@]}"
            ;;
        oled_left_portrait)
            build left_oled_portrait "odyssey_left odyssey_oled" "${LEFT[@]}" "${PORTRAIT}"
            ;;
        oled_right_portrait)
            build right_oled_portrait "odyssey_right odyssey_oled" -- "${PORTRAIT}"
            ;;
        oled_right_portrait_flip)
            build right_oled_portrait_flip "odyssey_right odyssey_oled odyssey_oled_flip" \
                -- "${PORTRAIT}"
            ;;
        *)
            echo "unknown target ${target}" >&2
            exit 1
            ;;
    esac
done
