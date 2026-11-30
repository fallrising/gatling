#!/bin/bash
# From the lab directory: bash build-locked.sh DEB_CACHE NEW_OUTPUT_DIR
set -euo pipefail
cache=$(realpath "${1:?Debian input directory}"); out=$(realpath -m "${2:?new output directory}")
[[ ! -e "$out" && ! -e "$out.tar.gz" && ! -e "$out.tar.gz.sha256" ]]
git diff --quiet HEAD -- . || { echo 'uncommitted lab sources' >&2; exit 1; }
src=$PWD; tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/debs" "$tmp/root" "$tmp/notices"
while read -r hash file; do cp -- "$cache/$file" "$tmp/debs/"; done < debian13.inputs.sha256
(cd "$tmp/debs"; sha256sum -c "$src/debian13.inputs.sha256")
for deb in "$tmp"/debs/*.deb; do
  dpkg-deb -x "$deb" "$tmp/root"
done
# Debian documentation can link into a sibling package (JDK -> JRE).
for deb in "$tmp"/debs/*.deb; do
  pkg=$(dpkg-deb -f "$deb" Package)
  cp -L "$tmp/root/usr/share/doc/$pkg/copyright" "$tmp/notices/$pkg.copyright"
done
export JAVA_HOME="$tmp/root/usr/lib/jvm/java-21-openjdk-amd64"
while IFS= read -r -d '' f; do ln -sfn "$tmp/root$(readlink "$f")" "$f"; done < <(find "$JAVA_HOME" -type l -lname '/etc/java-21-openjdk/*' -print0)
export JAR_DIR="$tmp/root/usr/share/java" SQLITE_JNI="$tmp/root/usr/lib/x86_64-linux-gnu/jni/libsqlitejdbc.so"
cp debian13.inputs.sha256 "$tmp/notices/"
PILOT_NOTICES="$tmp/notices" bash build-runtime.sh "$out"
