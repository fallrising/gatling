#!/bin/bash
# Run from this directory. Output must be a new directory; no download or install.
set -euo pipefail
out=$(realpath -m "${1:?output directory}"); mkdir "$out"
: "${JAVA_HOME:?JDK 21 required}"
jar_dir=${JAR_DIR:-/usr/share/java}; jni=${SQLITE_JNI:-/usr/lib/x86_64-linux-gnu/jni/libsqlitejdbc.so}
[[ $(uname -sm) == 'Linux x86_64' ]]; "$JAVA_HOME/bin/javac" -version | grep -E '^javac 21([. ]|$)'
mkdir "$out/lib" "$out/classes"
if [[ -n ${PILOT_NOTICES:-} ]]; then cp -r "$PILOT_NOTICES" "$out/notices"; fi
"$JAVA_HOME/bin/javac" --release 21 -d "$out/classes" Lab.java IdentityLab.java PilotEndpoint.java NodeGate.java SmokeWorker.java
"$JAVA_HOME/bin/jlink" --add-modules java.base,java.sql,jdk.crypto.ec --strip-debug --no-header-files --no-man-pages --output "$out/runtime"
cp -L "$jar_dir/sqlite-jdbc.jar" "$jni" "$out/lib/"
for j in slf4j-api slf4j-nop; do if [[ -f "$jar_dir/$j.jar" ]]; then cp -L "$jar_dir/$j.jar" "$out/lib/"; fi; done
printf '%s\n' '#!/bin/sh' 'set -eu' 'dir=${0%/*}' 'exec "$dir/runtime/bin/java" -Djava.library.path="$dir/lib" -cp "$dir/classes:$dir/lib/*" "$@"' > "$out/launch"
chmod 755 "$out/launch"
python3 runtime_abi.py build "$out" > "$out/ABI.json"
(cd "$out"; { uname -sm; git -C "$OLDPWD" rev-parse HEAD; ./runtime/bin/java -version 2>&1; ldd lib/libsqlitejdbc.so; } > BUILD.txt
 find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS
 sha256sum -c SHA256SUMS --quiet)
# Archive hash also covers permissions and symlinks omitted by the per-file list.
tar -C "$out" -czf "$out.tar.gz" .
(cd "${out%/*}"; sha256sum "${out##*/}.tar.gz" > "${out##*/}.tar.gz.sha256")
