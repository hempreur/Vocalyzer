# Desinstallation propre. Les voix et enregistrements ne sont supprimes que sur demande.
param([switch]$Auto)
$Racine = Split-Path -Parent $PSScriptRoot
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($Racine, 'OrdinalIgnoreCase') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    Remove-Item (Join-Path $d 'Neural Voice Studio AI.lnk') -ErrorAction SilentlyContinue
}
foreach ($n in '.venv', 'outils') {
    $p = Join-Path $Racine $n
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}
$donnees = Join-Path $env:LOCALAPPDATA 'NeuralVoiceStudio'
if (-not $Auto -and (Test-Path -LiteralPath $donnees)) {
    if ((Read-Host "Supprimer aussi vos voix, modeles et enregistrements ($donnees) ? Tapez OUI") -ceq 'OUI') {
        Remove-Item -LiteralPath $donnees -Recurse -Force
    }
}
Write-Host 'Desinstalle. VB-CABLE se retire avec son propre programme (VBCABLE_Setup_x64.exe > Remove Driver).'
