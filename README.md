# FastBackup (Windows)

FastBackup is a simple Windows desktop app for backing up selected files and folders into a .7z or .zip archive.

## Download (Windows)

**Installer (recommended, click-to-install):**  
https://github.com/foreducation49/Backupallfiles/releases/latest/download/FastBackup-Setup.exe

**Portable ZIP (no install):**  
https://github.com/foreducation49/Backupallfiles/releases/latest/download/FastBackup-win64-portable.zip

All releases: https://github.com/foreducation49/Backupallfiles/releases

## What it includes
- Clean desktop UI (profile-based backups, clear options, progress + activity log)
- Custom FastBackup app icon (EXE/window/installer shortcuts)
- One-click profile saving (reuse the same backup setup later)
- Fast compression with **7-Zip** when installed (automatic fallback to built-in ZIP)
- Windows installer (Start Menu shortcut, optional desktop shortcut, uninstaller)

## Run from source (development)

Requirements:
- Windows
- Python 3

Run:

`powershell
cd "C:\Users\Adminstrator\Desktop\Project to backup fast"
python app\main.py
`

## Build the Windows app (EXE)

### 1) Install PyInstaller
`powershell
python -m pip install --user pyinstaller
`

### 2) Build
`powershell
cd "C:\Users\Adminstrator\Desktop\Project to backup fast"
powershell -ExecutionPolicy Bypass -File build\build_windows.ps1
`

Output:
- dist\FastBackup\FastBackup.exe

The build uses uild\FastBackup.spec and bundles the app icon/assets.

## Build a Windows installer (recommended)

This creates a normal Windows installer (Start Menu shortcut, optional desktop shortcut, uninstaller).

1. Build the EXE first (steps above)
2. Install **Inno Setup 6**
3. Compile the installer script:
   - Open uild\installer.iss in Inno Setup Compiler and click **Build**, or run:

`powershell
& "C:\Users\Adminstrator\AppData\Local\Programs\Inno Setup 6\ISCC.exe" "build\installer.iss"
`

Output:
- dist\installer\FastBackup-Setup.exe

## Recommended for speed
- Install **7-Zip** and use format **7z** with compression **fast**
- Exclude heavy folders you don't need (e.g. 
ode_modules, caches, temp files)
- Back up to an SSD/external SSD when possible

## Notes
- **ZIP**: most compatible (opens natively in Windows)
- **7z**: usually faster and smaller, but requires 7-Zip to create/extract
- RAR creation is not included (licensing/tooling). Use 7z instead.
- If Windows SmartScreen appears (unsigned app), click **More info** -> **Run anyway**.
