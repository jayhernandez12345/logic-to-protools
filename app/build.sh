#!/bin/bash
# Builds "Logic to Pro Tools.app" (and a .zip of it) into dist/.
# Needs: macOS 13+, Xcode or the Command Line Tools, python3 with pyaaf2 installed.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
NAME="Logic to Pro Tools"
DIST="$ROOT/dist"
APP="$DIST/$NAME.app"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/logic2pt/__init__.py")"
PY="${PYTHON:-python3}"
AAF2_DIR="$("$PY" -c 'import aaf2, os; print(os.path.dirname(aaf2.__file__))')" || {
  echo "pyaaf2 is needed to build: $PY -m pip install pyaaf2" >&2; exit 1; }

echo "Building $NAME $VERSION"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/engine"

# 1. the window (universal: Apple silicon + Intel)
for arch in arm64 x86_64; do
  xcrun swiftc -O -swift-version 5 -parse-as-library \
    -target "$arch-apple-macos13.0" \
    -o "$WORK/app-$arch" "$HERE"/Sources/*.swift
done
lipo -create -output "$APP/Contents/MacOS/$NAME" "$WORK/app-arm64" "$WORK/app-x86_64"

# 2. the converter engine + pyaaf2 (MIT), no pip needed on the user's Mac
rsync -a --exclude '__pycache__' "$ROOT/logic2pt" "$APP/Contents/Resources/engine/"
rsync -a --exclude '__pycache__' "$AAF2_DIR" "$APP/Contents/Resources/engine/"
LIC="$(ls -d "$(dirname "$AAF2_DIR")"/pyaaf2-*.dist-info 2>/dev/null | head -1)"
if [ -n "$LIC" ] && ls "$LIC"/LICENSE* >/dev/null 2>&1; then
  cp "$LIC"/LICENSE* "$APP/Contents/Resources/engine/aaf2/LICENSE-pyaaf2.txt"
fi
cp "$ROOT/LICENSE" "$APP/Contents/Resources/LICENSE.txt"

# 3. icon
mkdir -p "$WORK/AppIcon.iconset"
xcrun swift "$HERE/make_icon.swift" "$WORK/icon.png" >/dev/null
for s in 16 32 128 256 512; do
  sips -z $s $s "$WORK/icon.png" --out "$WORK/AppIcon.iconset/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d "$WORK/icon.png" --out "$WORK/AppIcon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$WORK/AppIcon.iconset" -o "$APP/Contents/Resources/AppIcon.icns"

# 4. Info.plist (also lets you drop a .logicx on the app icon)
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundleExecutable</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>io.github.logic-to-protools</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.music</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSHumanReadableCopyright</key><string>MIT License. Not affiliated with Apple or Avid.</string>
  <key>CFBundleDocumentTypes</key>
  <array>
    <dict>
      <key>CFBundleTypeName</key><string>Logic Pro Project</string>
      <key>CFBundleTypeRole</key><string>Viewer</string>
      <key>LSHandlerRank</key><string>Alternate</string>
      <key>LSTypeIsPackage</key><true/>
      <key>CFBundleTypeExtensions</key><array><string>logicx</string></array>
      <key>LSItemContentTypes</key><array><string>com.apple.logicx.project</string></array>
    </dict>
  </array>
</dict>
</plist>
PLIST

# 5. sign for this Mac (ad-hoc) and zip for sharing
codesign --force --deep --sign - "$APP" >/dev/null
(cd "$DIST" && rm -f "$NAME.zip" && ditto -c -k --keepParent "$NAME.app" "$NAME.zip")
echo "Built: $APP"
echo "Zip:   $DIST/$NAME.zip"
