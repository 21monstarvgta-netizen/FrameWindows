@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || goto badpath
if not exist "start_source.txt" goto wrong
if not exist "recognize.py" goto wrong
set "bundle=python-3.13.12-embed-amd64.zip"
set "runtime=runtime313"
set "pyexe=runtime313\python.exe"
if exist "%pyexe%" if exist "runtime313\pythonw.exe" goto configure
if /i "%~2"=="--portable" goto unpack
for %%P in (314 313 312 311 310) do (
 for %%D in ("%LocalAppData%\Programs\Python\Python%%P" "%ProgramFiles%\Python%%P" "C:\Python%%P") do (
  if exist "%%~D\pythonw.exe" if exist "%%~D\python.exe" (
   "%%~D\python.exe" -E -s -c "import struct,recognize;assert struct.calcsize('P')==8" >nul 2>&1
   if not errorlevel 1 (
    set "pyexe=%%~D\python.exe"
    goto configure
   )
  )
 )
)
:unpack
if not exist "%bundle%" goto wrong
echo Checking bundled Python...
"%SystemRoot%\System32\certutil.exe" -hashfile "%bundle%" SHA256 | "%SystemRoot%\System32\findstr.exe" /i /x "76F238F606250C87C6BEAC75DCCD35EE99070A13490555936ABB6CB64ECCE3D0" >nul
if errorlevel 1 goto hash
if not exist "%runtime%\" mkdir "%runtime%"
if not exist "%runtime%\" goto failed
"%SystemRoot%\System32\tar.exe" -xf "%bundle%" -C "%runtime%"
if errorlevel 1 goto failed
:configure
if /i "%pyexe%"=="runtime313\python.exe" (
 >"runtime313\python313._pth" (
 echo python313.zip
 echo .
 echo ..
 )
)
"%pyexe%" -E -s -c "import sys,pathlib,struct,recognize; p=pathlib.Path(sys.executable).resolve(); assert p.with_name('pythonw.exe').is_file() and struct.calcsize('P')==8 and (3,10)<=sys.version_info[:2]<=(3,14); data=str(p).encode('mbcs','strict'); assert data.decode('mbcs')==str(p); f=pathlib.Path('python-path.tmp'); f.write_bytes(data); f.replace('python-path.txt'); print('Python',sys.version.split()[0],p)"
if errorlevel 1 goto failed
"%pyexe%" configure.py
if errorlevel 1 goto failed
echo OK - FrameWindows is ready. Run Start.swb in SolidWorks.
set "rc=0"
goto done
:wrong
echo Extract all files and place this CMD next to start_source.txt.
goto failed
:hash
echo Python ZIP check failed. Check certutil and the original archive.
:failed
echo Setup failed. Check folder permissions and the files above.
set "rc=1"
:done
popd
if /i not "%~1"=="--test" pause
exit /b %rc%
:badpath
echo Cannot open program folder.
pause
exit /b 1
