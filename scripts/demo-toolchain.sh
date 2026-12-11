# Resolve or prepare uv for this checkout only.
eka_uv_version=0.13.13
eka_tools="$root/var/toolchain"

compatible_uv() {
    case "$("$1" --version 2>/dev/null)" in
        "uv $eka_uv_version"|"uv $eka_uv_version "*) return 0 ;;
    esac
    return 1
}

prepare_uv() (
    set -eu
    case "$(uname -s):$(uname -m)" in
        Darwin:arm64)
            target=aarch64-apple-darwin
            checksum=9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5 ;;
        Darwin:x86_64)
            target=x86_64-apple-darwin
            checksum=3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5 ;;
        Linux:aarch64|Linux:arm64)
            target=aarch64-unknown-linux-musl
            checksum=f6eab0649a3544e687ef5ecacac27130054fbbb53251f9bc97302bd10cd95fbe ;;
        Linux:x86_64)
            target=x86_64-unknown-linux-musl
            checksum=926d1122d4033fc7ff0d710d65430d98fdb2fad1fd527ee7fb78ad244910a271 ;;
        *) fail "Automatic toolchain setup supports ARM64 and x86-64 macOS or Linux." ;;
    esac

    umask 077
    mkdir -p "$eka_tools" || exit 1
    staged=$(mktemp -d "$eka_tools/.prepare.XXXXXXXX") || exit 1
    trap 'rm -rf "$staged"' EXIT
    trap 'exit 1' HUP INT TERM
    cd "$staged" || exit 1
    archive="uv-$target.tar.gz"
    printf 'Preparing uv %s in %s\n' "$eka_uv_version" "$eka_tools" >&2
    curl --disable --fail --location --silent --show-error --retry 2 --max-time 120 \
        --output "$archive" "https://github.com/astral-sh/uv/releases/download/$eka_uv_version/$archive" ||
        fail "Could not download uv $eka_uv_version."
    if command -v sha256sum >/dev/null 2>&1; then
        printf '%s  %s\n' "$checksum" "$archive" | sha256sum -c - >&2 ||
            fail "The uv archive checksum did not match."
    else
        printf '%s  %s\n' "$checksum" "$archive" | shasum -a 256 -c - >&2 ||
            fail "The uv archive checksum did not match."
    fi
    tar -xzf "$archive" "uv-$target/uv" || exit 1
    compatible_uv "./uv-$target/uv" || fail "The downloaded uv version could not be verified."
    mv -f "uv-$target/uv" "$eka_tools/uv"
)

resolve_uv() {
    eka_uv="$eka_tools/uv"
    if [ ! -x "$eka_tools/uv" ] || ! compatible_uv "$eka_tools/uv"; then
        if command -v uv >/dev/null 2>&1 && compatible_uv uv; then
            eka_uv=uv
        else
            if [ "${eka_prepare_toolchain:-}" != yes ]; then
                printf 'Quick Start needs uv %s.\n' "$eka_uv_version" >&2
                if [ ! -t 0 ]; then
                    fail "Run ./scripts/start-demo.sh --prepare-toolchain to prepare it for this checkout."
                fi
                printf 'Download and prepare an isolated copy for this checkout? [y/N] ' >&2
                read -r answer || exit 1
                case "$answer" in y|Y|yes|YES) ;; *) fail "Toolchain setup canceled." ;; esac
            fi
            prepare_uv || fail "Could not prepare the isolated uv toolchain."
        fi
    fi
    export UV_CACHE_DIR="${UV_CACHE_DIR:-$eka_tools/cache}"
    export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$eka_tools/python}"
    export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$eka_tools/venv-$(uname -s)-$(uname -m)}"
    export UV_MANAGED_PYTHON=1
}
