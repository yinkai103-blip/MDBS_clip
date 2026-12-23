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
; 外觀：程式圖示、安裝精靈左側大圖、右上小圖（5 種螢幕縮放各一張，Windows 會自動挑最清楚的）
SetupIconFile=icon.ico
WizardImageFile=wizard\big_100.bmp,wizard\big_125.bmp,wizard\big_150.bmp,wizard\big_175.bmp,wizard\big_200.bmp
WizardSmallImageFile=wizard\small_100.bmp,wizard\small_125.bmp,wizard\small_150.bmp,wizard\small_175.bmp,wizard\small_200.bmp
WizardImageStretch=no
DisableWelcomePage=no
DisableReadyPage=yes
DisableDirPage=auto
UninstallDisplayName=字幕工作室
UninstallDisplayIcon={app}\SubtitleStudio.exe
CloseApplications=yes

[Languages]
; 繁體中文語言檔來自 Inno Setup 官方原始碼（jrsoftware/issrc），放在 packaging 資料夾
Name: "zh"; MessagesFile: "ChineseTraditional.isl"

[Messages]
SetupWindowTitle=安裝 字幕工作室
WelcomeLabel1=歡迎使用 字幕工作室
WelcomeLabel2=AI 幫你聽打字幕、找錯字、標出口頭禪和 NG 重講。%n%n安裝約需 1 分鐘，不用系統管理員權限。%n已經裝過的話，直接按「下一步」就會更新，你的專有名詞、學習紀錄和輸出的檔案都不會被刪掉。
FinishedHeadingLabel=字幕工作室 安裝好了
FinishedLabelNoIcons=已經裝好。
FinishedLabel=已經裝好，桌面上有「字幕工作室」的圖示。%n%n第一次產生字幕時會先下載語音模型（1.5 GB 左右），請保持網路連線。
ClickFinish=按「完成」關閉這個視窗。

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
