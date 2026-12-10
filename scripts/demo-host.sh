# Shared Mac-side Quick Start functions.
sandbox=eka-dev
port=8000
url="http://127.0.0.1:$port"
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
host_state="$HOME/Library/Application Support/EKA/$sandbox"
mapping="$host_state/published-$port"

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

guest() {
    sbx exec "$sandbox" bash -l -c '
        if [ -f "$1/scripts/demo_sandbox.py" ]; then cd "$1" || exit 1; fi
        if [ ! -f scripts/demo_sandbox.py ]; then
            echo "Use an EKA checkout in eka-dev that includes the Quick Start scripts." >&2
            exit 1
        fi
        if [ -x .venv/bin/python ]; then
            python=.venv/bin/python
        else
            python="$HOME/.local/share/eka/toolchain/venv-linux-$(uname -m)/bin/python"
        fi
        if [ ! -x "$python" ]; then
            echo "The existing EKA Python environment is missing in eka-dev." >&2
            exit 1
        fi
        exec "$python" scripts/demo_sandbox.py "$2"
    ' eka-quick-start "$root" "$1"
}

sandbox_row() {
    sbx ls | awk -v sandbox="$sandbox" '$1 == sandbox { print; found=1 } END { exit !found }'
}

loopback_mapping() {
    case "$(printf '%s' "$1" | tr -d '[:space:]')" in
        *"127.0.0.1:$port->$port/tcp4"*) return 0 ;;
    esac
    return 1
}

command -v sbx >/dev/null 2>&1 || fail "Run this on the Mac with the Docker Sandboxes CLI (sbx) installed."
