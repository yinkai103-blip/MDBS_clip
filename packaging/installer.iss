; Windows 安裝檔（Inno Setup 6）：iscc /DAppVer=版本 packaging\installer.iss
#ifndef AppVer
  #define AppVer "0"
#endif

[Setup]
AppId={{6C1E2A47-3B8D-4F0E-9E57-2D6A4C1B9F31}
AppName=字幕工作室
AppVersion={#AppVer}
AppVerName=字幕工作室 {#AppVer}
AppPublisher=財商名人堂
DefaultDirName={localappdata}\Programs\SubtitleStudio
DefaultGroupName=字幕工作室
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SubtitleStudio-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=字幕工作室
UninstallDisplayIcon={app}\SubtitleStudio.exe
CloseApplications=yes

[Languages]
#ifexist "compiler:Languages\ChineseTraditional.isl"
Name: "zh"; MessagesFile: "compiler:Languages\ChineseTraditional.isl"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
#endif

[Dirs]
Name: "{userdocs}\字幕工作室\專有名詞"; Flags: uninsneveruninstall
Name: "{userdocs}\字幕工作室\輸出"; Flags: uninsneveruninstall

[Files]
Source: "..\dist\SubtitleStudio\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; 專有名詞只在第一次安裝時放進去，之後更新不會蓋掉你改過的詞
Source: "..\data\*.csv"; DestDir: "{userdocs}\字幕工作室\專有名詞"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{autoprograms}\字幕工作室"; Filename: "{app}\SubtitleStudio.exe"
Name: "{autoprograms}\字幕工作室 專有名詞"; Filename: "{userdocs}\字幕工作室\專有名詞"
Name: "{autoprograms}\字幕工作室 輸出"; Filename: "{userdocs}\字幕工作室\輸出"
Name: "{autodesktop}\字幕工作室"; Filename: "{app}\SubtitleStudio.exe"
Name: "{autodesktop}\字幕工作室資料夾"; Filename: "{userdocs}\字幕工作室"

[Run]
Filename: "{app}\SubtitleStudio.exe"; Description: "開啟字幕工作室"; Flags: nowait postinstall skipifsilent
