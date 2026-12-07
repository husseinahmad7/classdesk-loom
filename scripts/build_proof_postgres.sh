#!/usr/bin/env bash
# Build the pinned PostgreSQL distribution for this synthetic proof.
set -euo pipefail
[[ $# == 1 && "$1" == /* && ! -e "$1" && ! -L "$1" ]] || {
    echo "Usage: $0 NEW_ABSOLUTE_WORK_DIRECTORY" >&2; exit 2;
}
[[ "$(id -u)" != 0 ]] || { echo "Build and run the proof as a regular user." >&2; exit 2; }
mkdir -- "$1"
work="$(cd "$1" && pwd -P)"
version=17.12
archive="postgresql-$version.tar.bz2"
cd "$work"
curl --fail --silent --show-error --location --retry 2 --max-time 120 \
    "https://ftp.postgresql.org/pub/source/v$version/$archive" --output "$archive"
printf '%s  %s\n' 9cf136a703d8ee2f83465c43be4e9e8e7930c82b0bfba13be7e2537be769ac55 "$archive" |
    sha256sum --check
tar -xjf "$archive"
cd "postgresql-$version"
./configure --prefix="$work/install" --without-readline --without-zlib --without-icu >"$work/configure.log" 2>&1 ||
    { tail -60 "$work/configure.log" >&2; exit 1; }
make -j2 >"$work/make.log" 2>&1 ||
    { tail -60 "$work/make.log" >&2; exit 1; }
make install >"$work/install.log" 2>&1 ||
    { tail -60 "$work/install.log" >&2; exit 1; }
"$work/install/bin/postgres" --version
