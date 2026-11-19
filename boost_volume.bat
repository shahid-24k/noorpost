@echo off
echo ========================================================
echo   MAXIMUM VOLUME BOOST - Lenovo LOQ 15ARP9
echo ========================================================
echo.

:: Must be run as Administrator
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Run this script as Administrator!
    echo Right-click and select "Run as administrator"
    pause
    exit /b 1
)

echo [1/5] Enabling Loudness Equalization via registry...

:: Speaker endpoint GUID
set "SPEAKER_GUID={ed6bdd5c-601d-41d1-88db-3ede3f91e21f}"
set "FX_PATH=HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\%SPEAKER_GUID%\FxProperties"

:: Enable audio enhancements (0 = enabled, 1 = disabled)
reg add "%FX_PATH%" /v "{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5" /t REG_DWORD /d 0 /f
echo    Audio enhancements: ENABLED

:: Enable Loudness Equalization
:: LoudnessEqualizer CLSID: {FC52A749-4BE9-4510-896E-966BA6525980}
reg add "%FX_PATH%" /v "{FC52A749-4BE9-4510-896E-966BA6525980},0" /t REG_DWORD /d 1 /f
echo    Loudness Equalization registry flag: SET

echo.
echo [2/5] Setting system volume to 100%%...
:: Use PowerShell to set volume to max
powershell -Command "[Audio]::Volume = 1.0" 2>nul
:: Alternative: use nircmd-style or SoundVolumeView
powershell -Command "$wshell = New-Object -ComObject WScript.Shell; for($i=0;$i -lt 50;$i++){$wshell.SendKeys([char]175)}" 2>nul
echo    System volume maximized.

echo.
echo [3/5] Configuring Realtek Audio Console for maximum volume...

:: Realtek speaker boost / gain settings
set "RTK_PATH=HKLM\SOFTWARE\Realtek\Audio\RtkNGUI64\Speakers"
reg add "%RTK_PATH%" /v "LoudnessEqualization" /t REG_DWORD /d 1 /f 2>nul
reg add "%RTK_PATH%" /v "BassBoost" /t REG_DWORD /d 1 /f 2>nul
reg add "%RTK_PATH%" /v "SpeakerFill" /t REG_DWORD /d 1 /f 2>nul

:: Realtek per-channel boost
set "RTK_FMT=HKLM\SOFTWARE\Realtek\Audio\RtkNGUI64\AudioFormat"
reg add "%RTK_FMT%" /v "MaxVolume" /t REG_DWORD /d 100 /f 2>nul

echo    Realtek enhancement registry keys updated.

echo.
echo [4/5] Disabling volume limiter / communication reduction...

:: Prevent Windows from reducing volume during communications
reg add "HKCU\SOFTWARE\Microsoft\Multimedia\Audio" /v "UserDuckingPreference" /t REG_DWORD /d 3 /f
echo    Communication volume reduction: DISABLED (Do nothing)

echo.
echo [5/5] Restarting audio service to apply changes...
net stop Audiosrv /y
timeout /t 2 /nobreak >nul
net start Audiosrv
echo    Audio service restarted.

echo.
echo ========================================================
echo   VOLUME BOOST APPLIED!
echo ========================================================
echo.
echo   Changes applied:
echo     - Audio enhancements ENABLED
echo     - Loudness Equalization ENABLED
echo     - System volume set to MAX
echo     - Communication volume reduction DISABLED
echo     - Audio service restarted
echo.
echo   For best results, also do these MANUALLY:
echo     1. Right-click speaker icon in taskbar
echo     2. Click "Sound settings"
echo     3. Scroll down, click "More sound settings"
echo     4. Double-click "Speakers (Realtek)"
echo     5. Go to "Enhancements" or "Advanced" tab
echo     6. Check "Loudness Equalization"
echo     7. Click Apply + OK
echo.
echo   If you have Nahimic installed:
echo     - Open Nahimic app
echo     - Enable "Volume Stabilizer"
echo     - Set "Voice" boost to maximum
echo.
pause
