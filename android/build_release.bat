@echo off
setlocal enabledelayedexpansion

rem ============================================================
rem  MuMuVideo Android - release APK build script (English only)
rem  Usage: double-click, or run from cmd:  build_release.bat
rem ============================================================

cd /d "%~dp0"

rem ---- Pick a JDK 17+ --------------------------------------------------
rem  Prefer Android Studio's bundled jbr (system JAVA_HOME may be JDK 8).
set "JDK="
if exist "C:\Program Files\Android\Android Studio\jbr\bin\java.exe" set "JDK=C:\Program Files\Android\Android Studio\jbr"
if not defined JDK if exist "%LOCALAPPDATA%\Programs\Android Studio\jbr\bin\java.exe" set "JDK=%LOCALAPPDATA%\Programs\Android Studio\jbr"
if not defined JDK if defined JAVA_HOME if exist "%JAVA_HOME%\bin\java.exe" set "JDK=%JAVA_HOME%"

if not defined JDK (
    echo [ERROR] No JDK found. Install Android Studio or set JAVA_HOME to JDK 17+.
    exit /b 1
)

set "JAVA_HOME=%JDK%"
set "PATH=%JAVA_HOME%\bin;%PATH%"

echo Using JAVA_HOME=%JAVA_HOME%
echo.

rem ---- Build release APK -----------------------------------------------
call "%~dp0gradlew.bat" --console=plain assembleRelease
if errorlevel 1 (
    echo.
    echo [ERROR] Release build FAILED.
    exit /b 1
)

set "APK=%~dp0app\build\outputs\apk\release\app-release.apk"
echo.
if exist "%APK%" (
    echo [OK] Release APK built:
    echo      %APK%
    for %%F in ("%APK%") do echo      size = %%~zF bytes
) else (
    echo [WARN] Build finished but APK not found at:
    echo        %APK%
)

endlocal
exit /b 0
