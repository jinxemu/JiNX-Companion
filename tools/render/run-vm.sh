#!/bin/bash
# Screenshots of the app in a handheld's own Qt (a Linux rootfs with Qt 6 and
# Barry Launcher's shell), offscreen, with the stand-in game and the app's
# service running as on the device. Runs inside a Linux VM (or machine) that
# has the rootfs and bwrap.
#
#   run-vm.sh <rootfs> <launcher share dir> <out dir> <assets dir> <scene>...
#
# <launcher share dir>: Barry Launcher's /usr/share/barry_launcher (shell/AppHost.qml).
# <assets dir>: a data folder with game assets (theme/, icons/, tiles/;
# docs/ASSETS.md; with points.json the stand-in runs --flag-only), copied
# into the app's data folder, or "none" for the
# built-in look. $QPA=xcb renders on a virtual X server with Vulkan on Mesa's software driver (lavapipe, from the VM's own
# libraries: apt install mesa-vulkan-drivers), so layers and shader effects work; the default offscreen platform has none.
# $RHI=opengl renders as the Thor does (Qt Quick on OpenGL, which in the rootfs is Mesa's zink over the same lavapipe); $GLDRV overrides the Mesa driver. $TOWERS (activated towers) sets the stand-in's reveal. $HEARTS (quarter hearts, 31:52 = 7 3/4 of 13) sets the stand-in's
# hearts. $GAME=mk8dx runs the mk8dx/1 stand-in (fake_mk8dx.py: a race on the course of the assets dir's mk8dx-1/ courses.json, else on a made-up oval; the
# scene picks its phase and options, $MKARGS adds more; scenes race, race-overview, race-intro, race-countdown, race-split, race-finished, race-mirror),
# $GAME=totk runs the totk/1 stand-in (three layers, the module's shape) instead of the BotW one; with $REPLAY (a file in
# the assets dir, e.g. replay.jsonl) it serves that captured channel verbatim instead (fake_totk.py --replay). Files are named <label>-<scene>.png, label = $LABEL or the folder's name. Scenes: see demo() in app/main.qml, plus "offline" (no
# service: the app's own error screen), "waiting" (the emulator runs a game
# with no companion module: the yellow dot), "neutral" (a game no profile knows: the neutral state), "nogame" (no emulator: red), "plain", and "tiles-<scene>" (the
# scene over synthetic test tiles, replacing any in the assets).
set -euo pipefail
ROOTFS=$1; SHARE=$2; OUT=$3; ASSETS=$4; shift 4
LABEL=${LABEL:-$([[ $ASSETS == none ]] && echo none || basename "$ASSETS")}
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$OUT"
# The few of the VM's own libraries lavapipe needs that the rootfs lacks, linked by their sandbox path.
L=/usr/lib/aarch64-linux-gnu; M=/tmp/jinx-companion-vklib
if [[ ${QPA:-} == xcb ]]; then
  sudo rm -rf $M; sudo mkdir -p $M
  for f in libvulkan_lvp.so libLLVM.so.20.1 libedit.so.2 libicuuc.so.74 libicudata.so.74 libtinfo.so.6 libbsd.so.0 libmd.so.0 \
           libxcb-dri3.so.0 libxcb-present.so.0 libxcb-xfixes.so.0 libxcb-sync.so.1 libxcb-randr.so.0 libxcb-shm.so.0 libXau.so.6 libXdmcp.so.6; do
    sudo ln -s /vmlib/$f $M/$f
  done
  echo '{"file_format_version":"1.0.0","ICD":{"library_path":"/vkicd/libvulkan_lvp.so","api_version":"1.3.0"}}' | sudo tee $M/lvp_icd.json >/dev/null
  VK=(--ro-bind $L /vmlib --ro-bind $M /vkicd --setenv LD_LIBRARY_PATH /vkicd --setenv VK_ICD_FILENAMES /vkicd/lvp_icd.json
      --setenv VK_LOADER_LAYERS_DISABLE "*" --setenv DISABLE_LSFGVK 1 --setenv VK_LOADER_DEBUG "${VKDBG:-error}" --setenv QSG_RHI_BACKEND "${RHI:-vulkan}" --setenv QT_QUICK_BACKEND ""
      --setenv QT_XCB_GL_INTEGRATION "${GLINT:-xcb_egl}" --setenv LIBGL_KOPPER_DRI2 1 --setenv LIBGL_ALWAYS_SOFTWARE 1 --setenv MESA_LOADER_DRIVER_OVERRIDE "${GLDRV:-zink}")
else
  VK=()
fi
# The rootfs read-only underneath an overlay, for the mount points.
R=/tmp/jinx-companion-root
if ! mountpoint -q $R; then
  sudo mkdir -p /tmp/jinx-companion-up /tmp/jinx-companion-wk $R
  sudo mount -t overlay overlay -o lowerdir="$ROOTFS",upperdir=/tmp/jinx-companion-up,workdir=/tmp/jinx-companion-wk $R
  sudo mkdir -p $R/repo $R/out $R/home/t $R/data $R/usr/share/barry_launcher
fi
sudo mkdir -p $R/vmlib $R/vkicd   # mount points for QPA=xcb
HOMEDIR=$(mktemp -d); DATA=$(mktemp -d)
trap 'sudo rm -rf "$HOMEDIR" "$DATA"' EXIT
[[ $ASSETS != none ]] && cp -r "$ASSETS"/. "$DATA"/
for scene in "$@"; do
  sudo rm -f "$DATA/settings.ini"   # the app saves its zoom and options there; each scene starts clean
  name="$LABEL-$scene"
  svc=1; [[ $scene == offline ]] && svc=0
  sudo bwrap --ro-bind $R / "${VK[@]}" --ro-bind "$REPO" /repo --ro-bind "$SHARE" /usr/share/barry_launcher \
    --bind "$OUT" /out --bind "$HOMEDIR" /home/t --bind "$DATA" /data \
    --dev /dev --proc /proc --tmpfs /tmp --tmpfs /run --unshare-pid --die-with-parent \
    --setenv HOME /home/t --setenv XDG_RUNTIME_DIR /tmp --setenv QT_QPA_PLATFORM "${QPA:-offscreen}" --setenv QPA "${QPA:-offscreen}" --setenv XDG_CACHE_HOME /tmp/cache \
    --setenv QT_FORCE_STDERR_LOGGING 1 --setenv QSG_INFO "${QSG_INFO:-}" --setenv PATH /usr/bin --setenv SVC "$svc" --setenv HEARTS "${HEARTS:-}" --setenv TOWERS "${TOWERS:-}" \
    --setenv GAME "${GAME:-botw}" --setenv MKARGS "${MKARGS:-}" --setenv REPLAY "${REPLAY:-}" --setenv SCENE "$scene" --setenv NAME "$name" \
    /bin/bash -c '
      url=""; tok=""
      # QPA=xcb: a virtual X server, so the scene graph is the real (GPU-style) one, with layers and shader effects.
      if [ "$QPA" = xcb ]; then
        Xvfb :99 -screen 0 1920x1200x24 >/tmp/xvfb.log 2>&1 &
        sleep 2; export DISPLAY=:99
      fi
      # The game'"'"'s data folder is /data/<game>/; the service moves files left in /data (an older layout) into botw-1/.
      case "$SCENE" in tiles*) rm -rf /data/tiles /data/botw-1/tiles; python3 /repo/tools/make_test_tiles.py /data 3 >/dev/null ;; esac
      if [ "$SVC" = 1 ]; then
        # With a points.json, the stand-in sends flag-only points as the real module will.
        fo=""; [ -f /data/points.json ] && fo="--flag-only --points /data/points.json"
        # With a recipes.json, the stand-in carries those ingredients (so the Recipes tab has something to show).
        [ -f /data/recipes.json ] && fo="$fo --recipes /data/recipes.json"
        [ -n "$HEARTS" ] && fo="$fo --hearts $HEARTS"
        # TOWERS (1,5,9): the towers the stand-in has activated (default 7,4,12; 7 is the Great Plateau).
        [ -n "$TOWERS" ] && fo="$fo --towers $TOWERS"
        # "waiting" is the BotW title without its module (the app picks the profile by title id); "neutral" the title
        # of the stand-in itself ("mock"), which no profile knows.
        [ "$SCENE" = waiting ] && fo="$fo --no-module --title 01007EF00011E000"
        [ "$SCENE" = neutral ] && fo="$fo --no-module"
        if [ "$GAME" = totk ]; then
          # The totk/1 stand-in sends flag-only points keyed by place name, no item names and no bounds, as the module
          # does; without the asset tool'"'"'s points.json and items.json in the game folder it writes the invented world'"'"'s.
          fake=fake_totk.py; fo=""
          [ -n "$HEARTS" ] && fo="--hearts $HEARTS"
          [ -f /data/totk-1/points.json ] || python3 /repo/tools/fake_totk.py --write-assets /data/totk-1 >/tmp/assets.log 2>&1
          # With the game folder'"'"'s points.json (the asset tool'"'"'s), the stand-in sends flags for its ids.
          fo="$fo --points /data/totk-1/points.json"
          [ -n "$REPLAY" ] && fo="--replay /data/$REPLAY"
        elif [ "$GAME" = mk8dx ]; then
          # A race held still at a moment of its own (--freeze), so a render is the same every time; the scene says which moment.
          fake=fake_mk8dx.py; fo="--phase racing --freeze"
          case "$SCENE" in
            race-intro) fo="--phase intro --freeze" ;;
            race-countdown) fo="--phase countdown --freeze" ;;
            race-split) fo="--phase racing --freeze --split" ;;
            race-finished) fo="--phase finished --freeze" ;;
            race-mirror) fo="--phase racing --freeze --mirror" ;;
          esac
          [ -n "$MKARGS" ] && fo="$fo $MKARGS"
          [ -f /data/mk8dx-1/courses.json ] || python3 /repo/tools/fake_mk8dx.py --write-assets /data/mk8dx-1 >/tmp/assets.log 2>&1
          fo="$fo --data /data/mk8dx-1"
        else fake=fake_botw.py; fi
        [ "$SCENE" = nogame ] || python3 /repo/tools/$fake --fight-every 0 $fo >/tmp/fake.log 2>&1 &
        tok=render-token; port=47990; url=http://127.0.0.1:$port/
        BARRY_SERVICE_PORT=$port BARRY_SERVICE_TOKEN=$tok BARRY_APP_DATA=/data python3 /repo/app/service.py >/tmp/svc.log 2>&1 &
        sleep 1
      fi
      /usr/lib/qt6/bin/qml /repo/tools/render/Shot.qml -- /repo/app main.qml io.github.jinxemu.companion JiNX /data windowed "$url" "$tok" "$SCENE" "/out/$NAME.png" 2>&1 \
        | grep -v "^$" | sed "s/^/[$NAME] /" | head -${QLINES:-20}
      [ "$SVC" = 1 ] && { sed "s/^/[svc] /" /tmp/svc.log | head -5; sed "s/^/[fake] /" /tmp/fake.log | head -3; }
      true'
done
