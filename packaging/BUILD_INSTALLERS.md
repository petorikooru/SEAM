# SEAM v5.2.0 installer build

The generated bundle contains only the desktop application. End users do not need Python or PySide6. The desktop bundle includes Paho MQTT for BeanDevice discovery. Node-RED provides the telemetry ingestion flows and Sparkplug decoder separately.

## Build locally or in GitHub Actions

Install the packaging dependencies and run the portable build command on
Linux, Windows, or macOS:

```bash
python -m pip install ".[packaging]"
python tools/build_desktop.py
```

The tool compiles QML and JavaScript bytecode with the current PySide6 toolchain
and bundles it alongside QML source, Python, and Qt. Use `--qml-only` to compile
the UI into `build/seam-qml-bytecode` without packaging the desktop executable.

From a browser on any OS, open **Actions → Build SEAM desktop → Run workflow**
to build for all three platforms on their matching GitHub-hosted runners.
Download the corresponding `SEAM.tar.gz` release candidate from the run’s
artifacts. The Windows and Linux archives contain the portable `SEAM` directory.
The macOS archive contains `SEAM.app` with PyInstaller’s default ad-hoc signing
and without Apple notarization. Each artifact is specific to its runner’s OS
and architecture.

## Windows x64

Requirements: Windows 10/11 x64, Python 3.12 x64, and optionally Inno Setup 6 or 7 for `Setup.exe`.

```powershell
packaging\windows\build.bat -Clean
```

Outputs in `release/`:

- `SEAM_v5.2.0_Windows_x64_Setup.exe`
- `SEAM_v5.2.0_Windows_x64_Portable.zip`

On a fresh Windows install, **Create a desktop shortcut** is selected by
default. The shortcut opens SEAM and uses the app's bundled
icon. You can clear the checkbox during setup. For the portable ZIP, extract
it to its final folder, then create a shortcut to `SEAM.exe`.

## Linux x86_64

Requirements: a recent Linux distribution, Python 3.12, `dpkg-deb` for `.deb`, and optionally `appimagetool`.

```bash
./packaging/linux/build.sh --clean
```

Outputs in `release/` are a portable `.tar.gz`, a `.deb` when `dpkg-deb` is available, and an AppImage when `appimagetool` is available.

The `.deb` installs **SEAM** with its icon in the applications
menu. If your desktop environment supports desktop launchers, you can add
that menu entry to your desktop.

## Deployment boundary

The installer does not install Node-RED, the MQTT broker, or the custom Sparkplug node. Deploy those operational components using `nodered/README.md`, then configure the desktop host, port, and the WebSocket paths for each sensor profile.

Provide an InfluxDB 2.x telemetry bucket and configure the connection in SEAM as described in [telemetry storage](../docs/telemetry-storage.md). Local settings, legacy data files, and logs remain in the user-data directory.

## In-app updates

Settings checks the latest stable GitHub Release on `petorikooru/SEAM`.
Publish a numeric release tag such as `v5.3.0`, bump the application version,
and attach the Inno Setup output `SEAM_v5.3.0_Windows_x64_Setup.exe`
as a release asset. GitHub's asset metadata must include the SHA-256 digest.
After the user chooses to install, SEAM checks the downloaded size and digest
before opening the installer. Inno Setup handles the installation. Linux and
other installations use the GitHub Releases link for their package.
