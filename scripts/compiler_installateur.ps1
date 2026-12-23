# Compile dist\NeuralVoiceStudio-Installation-x.y.z.exe (necessite Inno Setup 6 : winget install JRSoftware.InnoSetup)
$ErrorActionPreference = 'Stop'
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 introuvable : winget install JRSoftware.InnoSetup' }
& $iscc (Join-Path (Split-Path -Parent $PSScriptRoot) 'installer\NeuralVoiceStudio.iss')
if ($LASTEXITCODE -ne 0) { throw 'Compilation echouee' }
