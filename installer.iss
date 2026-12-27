; Run build.bat first, then open this file in Inno Setup and press Compile.
[Setup]
AppName=Piecewise
AppVersion=0.8
DefaultDirName={autopf}\Piecewise
PrivilegesRequired=lowest
OutputBaseFilename=PiecewiseSetup
[Files]
Source: "dist\Piecewise\*"; DestDir: "{app}"; Flags: recursesubdirs
[Icons]
Name: "{autoprograms}\Piecewise"; Filename: "{app}\Piecewise.exe"
