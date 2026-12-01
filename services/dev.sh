#!/bin/bash
# Build/test on Windows without Visual Studio: Rust's own linker, short output path. Usage: ./dev.sh test
T=stable-x86_64-pc-windows-gnullvm
export PATH="$HOME/.cargo/bin:$PATH" CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/AppData/Local/Temp/ct}"
export CARGO_TARGET_X86_64_PC_WINDOWS_GNULLVM_RUSTFLAGS="-Clinker=rust-lld -Clinker-flavor=ld.lld -Clink-self-contained=yes"
exec cargo "+$T" "$@"
