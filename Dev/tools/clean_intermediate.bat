@echo off
setlocal enabledelayedexpansion

rem ============================================================
rem  MuMuVideo - clean regenerable intermediate files (English only)
rem  Deletes: debug logs/screenshots, regenerable test media,
rem           Gradle build outputs/caches, old *-debug.apk.
rem  Keeps:   h700, miyoo, android, Dev/deps, Dev/tools, Dev/notes,
rem           Dev/release/*.apk|*.zip, Dev/_scratch/refs|probe|backup_clean
rem  Usage: double-click, or run from cmd:  clean_intermediate.bat
rem ============================================================

pushd "%~dp0..\.." || (echo [ERROR] cannot enter repo root & exit /b 1)
set "ROOT=%CD%"

echo Cleaning intermediates under: %ROOT%
echo.

rem ---- Stop the Gradle daemon so build dirs are not locked -----------
set "JDK="
if exist "C:\Program Files\Android\Android Studio\jbr\bin\java.exe" set "JDK=C:\Program Files\Android\Android Studio\jbr"
if not defined JDK if exist "%LOCALAPPDATA%\Programs\Android Studio\jbr\bin\java.exe" set "JDK=%LOCALAPPDATA%\Programs\Android Studio\jbr"
if not defined JDK if defined JAVA_HOME if exist "%JAVA_HOME%\bin\java.exe" set "JDK=%JAVA_HOME%"
if defined JDK (
    set "JAVA_HOME=%JDK%"
    set "PATH=%JDK%\bin;%PATH%"
    if exist "%ROOT%\android\gradlew.bat" call "%ROOT%\android\gradlew.bat" --stop >nul 2>&1
)

rem ---- Debug logs / screenshots / regenerable test media ------------
call :delDir  "Dev\_scratch\logs"
call :delDir  "Dev\_scratch\testmedia"
call :delFile "Dev\_scratch\build\build_video.tar.gz"

rem ---- App log dumps under Dev\log -----------------------------------
if exist "Dev\log" for /f "delims=" %%F in ('dir /b /a-d "Dev\log" 2^>nul') do del /f /q "Dev\log\%%F" >nul 2>&1

rem ---- Android Gradle build outputs / caches -------------------------
call :delDir  "android\app\build"
call :delDir  "android\build"
call :delDir  "android\.gradle"
call :delDir  "android\.kotlin"

rem ---- Old debug APKs (release only) --------------------------------
if exist "Dev\release" for %%F in ("Dev\release\*-debug.apk") do del /f /q "%%F" >nul 2>&1

echo.
echo [OK] Cleanup done.
popd
endlocal
exit /b 0

:delDir
if exist "%~1" (
    echo removing dir  %~1
    rmdir /s /q "%~1" >nul 2>&1
    if exist "%~1" echo   [WARN] could not fully remove %~1
)
exit /b 0

:delFile
if exist "%~1" (
    echo removing file %~1
    del /f /q "%~1" >nul 2>&1
)
exit /b 0
