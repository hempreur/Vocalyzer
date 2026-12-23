# Raccourcis bureau et menu Demarrer vers NeuralVoiceStudio.exe.
# -MajSeulement : met a jour les raccourcis existants sans en creer.
param([switch]$MajSeulement)
$ErrorActionPreference = 'Stop'
$Racine = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $Racine 'NeuralVoiceStudio.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "Introuvable : $exe" }
$shell = New-Object -ComObject WScript.Shell
foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $lien = Join-Path $d 'Neural Voice Studio AI.lnk'
    if ($MajSeulement -and -not (Test-Path -LiteralPath $lien)) { continue }
    $l = $shell.CreateShortcut($lien)
    $l.TargetPath = $exe
    $l.Arguments = ''
    $l.WorkingDirectory = $Racine
    $l.IconLocation = "$exe,0"
    $l.Description = 'Neural Voice Studio AI'
    $l.Save()
}
