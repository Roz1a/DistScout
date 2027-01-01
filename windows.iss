[Setup]
AppName=DistScout
AppVersion=0.2.0
DefaultDirName={localappdata}\Programs\DistScout
PrivilegesRequired=lowest
OutputDir=out
OutputBaseFilename=DistScout-0.2.0-Windows-x64
Compression=lzma2
ArchitecturesAllowed=x64compatible
UninstallDisplayIcon={app}\DistScout.exe
[Files]
Source: "dist\DistScout\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{userprograms}\DistScout"; Filename: "{app}\DistScout.exe"
