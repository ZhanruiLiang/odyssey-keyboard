#!/usr/bin/env bash
# get_version_local.sh [TAG]: write config/version.dtsi, the key macro that types the firmware version, for
# example 20260131-main-1A2B3C4-ODYSSEY (date, branch, commit, TAG), and Enter. Prints the macro's keys.
date=$(date -u +"%Y%m%d")
branch=$(git rev-parse --abbrev-ref HEAD | cut -c1-4)
commit=$(git rev-parse --short HEAD)
tag=${1:-"."}

# the keys that type a text, as &kp bindings; leaves out characters other than letters, digits and "."
bindings() {
    local text=$1 char i

    for ((i = 0; i < ${#text}; i++)); do
        char=${text:i:1}
        if [[ $char =~ [A-Za-z] ]]; then
            printf '<&kp %s>, ' "$(tr 'a-z' 'A-Z' <<< "$char")"
        elif [[ $char =~ [0-9] ]]; then
            printf '<&kp N%s>, ' "$char"
        elif [ "$char" = "." ]; then
            printf '<&kp DOT>, '
        fi
    done
}

minus="<&kp MINUS>, "
version="$(bindings "$date")$minus$(bindings "$branch")$minus$(bindings "$commit")$minus"
version+="$(bindings "$tag")<&kp RET>"

echo "$version"

cat > "config/version.dtsi" << EOF
#define VERSION_MACRO
mac_ver: mac_ver {
compatible = "zmk,behavior-macro";
label = "mac_ver";
#binding-cells = <0>;
bindings = $version;
};
EOF
