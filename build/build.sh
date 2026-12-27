#!/bin/bash
# Builds the portable Windows app on Linux:
#   dist/SoundMacro-<version>.zip         the whole app
#   dist/update/SoundMacro-<version>.zip  the update that an installed app picks up from its update folder
# Needs: curl, unzip, zip, zstd, pip and mingw-w64 (gcc-mingw-w64-x86-64).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
W=$ROOT/build/work; O=$W/out/SoundMacro
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/soundmacro/__init__.py")
rm -rf "$W/env" "$W/out"; mkdir -p "$W/pk" "$W/wh" "$W/env" "$O" "$ROOT/dist/update"

# Python for Windows, from conda-forge
cd "$W/pk"
while read -r sum file; do
    [ -f "$file" ] || curl -sSfL -o "$file" "https://conda.anaconda.org/conda-forge/win-64/$file"
    echo "$sum  $file" | sha256sum -c --quiet
    rm -rf x; mkdir x; unzip -q "$file" -d x
    zstd -dc x/pkg-*.tar.zst | tar x -C "$W/env"
done < "$ROOT/build/python-packages.txt"
rm -rf x
pip download -q --no-deps --only-binary=:all: --platform win_amd64 --python-version 3.12 -d "$W/wh" -r "$ROOT/build/wheels.txt"

cp -r "$W/env" "$O/python"; cd "$O"/python
rm -rf include libs Tools Scripts etc *.pdb api-ms-win* ucrtbase.dll vcamp140.dll concrt140.dll vccorlib140.dll Lib/test Lib/idlelib Lib/ensurepip Lib/turtledemo Lib/lib2to3 Lib/pydoc_data DLLs/_test* DLLs/xx* conda-meta info
find . -name '__pycache__' -prune -exec rm -rf {} +; rm -rf Lib/tkinter/test Lib/unittest/test
mkdir -p tcl; cp -r Library/lib/tcl8.6 Library/lib/tk8.6 Library/lib/tcl8 tcl/ 2>/dev/null || true
cp Library/bin/{tcl86t,tk86t,libcrypto-3-x64,libssl-3-x64,sqlite3,liblzma,libexpat,libbz2}.dll . 2>/dev/null || true
cp Library/bin/ffi*.dll .; cp Library/bin/zlib*.dll . 2>/dev/null || true
rm -rf Library
mkdir -p Lib/site-packages; for w in "$W"/wh/*.whl; do unzip -qo "$w" -d Lib/site-packages; done
rm -rf Lib/site-packages/numpy/{tests,_core/tests,f2py/tests,random/tests,lib/tests,linalg/tests,ma/tests,testing/tests,typing/tests,polynomial/tests,fft/tests,matrixlib/tests}
cd "$O"; cp -r "$ROOT"/{soundmacro,SoundMacro.pyw,updater.py,LICENSE-SoundClicker.txt} .; sed "s/$/\r/" "$ROOT"/README.txt > README.txt
rm -rf soundmacro/__pycache__
(cd "$ROOT"/launcher; x86_64-w64-mingw32-windres -I ../soundmacro launcher.rc -O coff -o "$W/l.o"; x86_64-w64-mingw32-gcc -municode -mwindows -O2 -s -Wall -Wextra launcher.c "$W/l.o" -o "$O/SoundMacro.exe" -lshell32)
mkdir update; printf 'New versions of SoundMacro go here. The app installs them by itself.\r\n' > update/about.txt

# parts the app never uses
cd "$O"/python; rm -rf libcrypto* libssl* sqlite3.dll vcomp140.dll msvcp140_atomic_wait.dll msvcp140_codecvt_ids.dll DLLs/{_ssl,_hashlib,_sqlite3,_msi}.pyd Lib/sqlite3 Lib/site-packages/numpy/f2py tcl/tk8.6/demos tcl/tcl8.6/tzdata tcl/tcl8.6/msgs
find Lib/site-packages \( -name '*.pyi' -o -name '*.lib' -o -name '*.a' \) -delete

cd "$W/out"; rm -f "$ROOT/dist/SoundMacro-$VERSION.zip" "$ROOT/dist/update/SoundMacro-$VERSION.zip"
zip -qr9 "$ROOT/dist/SoundMacro-$VERSION.zip" SoundMacro
cd SoundMacro; zip -qr9 "$ROOT/dist/update/SoundMacro-$VERSION.zip" soundmacro README.txt
echo "Built version $VERSION in $ROOT/dist"
