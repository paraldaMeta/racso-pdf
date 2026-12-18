set -e
swiftc -parse-as-library ai.swift -o assist
.venv/bin/pyinstaller --distpath release-rail --noconfirm --windowed --icon RacsoPDF.icns --name 'Racso PDF' --osx-bundle-identifier studio.racso.pdf --add-binary 'assist:.' --exclude-module onnxruntime --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtOpenGL --exclude-module PySide6.QtOpenGLWidgets main.py >build.log 2>&1
app='release-rail/Racso PDF.app'
plutil -replace CFBundleDocumentTypes -json '[{"CFBundleTypeName":"PDF","LSItemContentTypes":["com.adobe.pdf"],"CFBundleTypeRole":"Editor","LSHandlerRank":"Default"}]' "$app/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string 1.0.1 "$app/Contents/Info.plist"
plutil -replace CFBundleVersion -string 101 "$app/Contents/Info.plist"
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"
