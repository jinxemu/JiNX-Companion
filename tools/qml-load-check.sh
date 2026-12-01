#!/bin/bash
# Compiles every app QML file with a device's own Qt (qml6, offscreen) and prints OK or the error
# per file. qmllint misses load errors such as a handler set twice ("Property value set multiple
# times"), which stop the app from starting; this catches them before an install.
#
#   tools/qml-load-check.sh <ssh host>        e.g. user@handheld
set -euo pipefail
HOST=${1:?usage: tools/qml-load-check.sh <ssh host> (e.g. user@handheld)}
APP="$(cd "$(dirname "$0")/../app" && pwd)"
T=/var/tmp/wf-load-check
files=$(cd "$APP" && ls *.qml games/*/*.qml | sed 's/.*/"&"/' | paste -sd, -)
COPYFILE_DISABLE=1 tar cf - --no-xattrs -C "$APP" . 2>/dev/null | ssh "$HOST" "rm -rf $T && mkdir -p $T && tar xf - -C $T 2>/dev/null
cat > $T/zzload.qml <<'EOF'
import QtQuick
Item {
    Component.onCompleted: {
        let bad = 0
        for (const f of [$files]) {
            const c = Qt.createComponent(f, Component.PreferSynchronous)
            if (c.status !== Component.Ready) { bad++; console.log('LOAD ERROR', f, c.errorString()) }
        }
        console.log(bad ? 'LOAD FAILED' : 'LOAD ALL OK')
        Qt.quit()
    }
}
EOF
cd $T && timeout 30 env QT_FORCE_STDERR_LOGGING=1 QT_QPA_PLATFORM=offscreen /usr/bin/qml6 zzload.qml 2>&1 | grep -a 'LOAD'; rm -rf $T" | tee /dev/stderr | grep -q 'LOAD ALL OK'
