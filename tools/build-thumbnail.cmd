@echo off
rem Run in the x64 Native Tools Command Prompt, then stage alongside ffmpeg.exe.
cl /nologo /std:c++17 /EHsc /O2 /MT /LD "%~dp0thumbnail_provider.cpp" /link /OUT:MediaThumbnail.dll ole32.lib shell32.lib uuid.lib gdi32.lib /EXPORT:DllGetClassObject /EXPORT:DllCanUnloadNow
