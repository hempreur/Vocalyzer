# Installation de Neural Voice Studio AI (sans droits administrateur).
# Tout va dans le dossier du programme (.venv, outils) et %LOCALAPPDATA%\NeuralVoiceStudio (donnees).
param([switch]$Portable, [switch]$SansModeles, [switch]$Cpu, [switch]$SansRaccourci, [switch]$Auto)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Racine = Split-Path -Parent $PSScriptRoot
Set-Location $Racine
$Journal = Join-Path $Racine 'installation.log'
Start-Transcript -Path $Journal -Force | Out-Null

function Etape($t) { Write-Host "`n== $t" -ForegroundColor Magenta }
function Executer($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Echec ($LASTEXITCODE) : $exe $($arguments -join ' ')" }
}

try {
    Etape 'Verification du systeme'
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows 64 bits est necessaire.' }
    $libre = (Get-PSDrive -Name $Racine.Substring(0, 1)).Free / 1GB
    if ($libre -lt 12) { throw ("Espace disque insuffisant : {0:N1} Go libres, 12 Go necessaires." -f $libre) }

    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($Cpu) {
        Write-Host 'Version processeur demandee : pas de temps reel.'
    } elseif ($smi) {
        $info = (& nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader | Select-Object -First 1)
        Write-Host "GPU : $info"
        $pilote = [version]($info.Split(',')[1].Trim())
        # CUDA 12.8 demande un pilote 570 ou plus recent sous Windows
        if ($pilote -lt [version]'570.65') {
            throw "Pilote NVIDIA $pilote trop ancien. Installez la derniere version depuis https://www.nvidia.com/drivers puis relancez."
        }
    } else {
        throw 'Aucun pilote NVIDIA detecte. Installez-le depuis https://www.nvidia.com/drivers, ou relancez avec -Cpu (sans temps reel).'
    }

    Etape 'Python 3.12 (copie privee)'
    $outils = Join-Path $Racine 'outils'
    New-Item -ItemType Directory -Force $outils | Out-Null
    $uv = Join-Path $outils 'uv.exe'
    if (-not (Test-Path $uv)) {
        $base = 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip'
        $zip = Join-Path $outils 'uv.zip'
        Invoke-WebRequest $base -OutFile $zip -UseBasicParsing
        $attendu = ((Invoke-WebRequest "$base.sha256" -UseBasicParsing).Content)
        if ($attendu -is [byte[]]) { $attendu = [Text.Encoding]::ASCII.GetString($attendu) }
        $attendu = $attendu.Trim().Split(' ')[0]
        if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $attendu) { Remove-Item $zip; throw 'uv.zip : empreinte incorrecte.' }
        Expand-Archive $zip $outils -Force
        Remove-Item $zip
    }
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $outils 'python'
    $env:UV_CACHE_DIR = Join-Path $outils 'cache'
    $env:UV_HTTP_TIMEOUT = '300'
    $py = Join-Path $Racine '.venv\Scripts\python.exe'
    if (-not (Test-Path $py)) { Executer $uv @('venv', '--python', '3.12', '--python-preference', 'only-managed', '.venv') }

    Etape 'PyTorch (environ 3 Go)'
    $canal = if ($Cpu) { 'cpu' } else { 'cu128' }
    Executer $uv @('pip', 'install', '--python', $py, 'torch==2.7.1', '--index-url', "https://download.pytorch.org/whl/$canal")
    Etape 'Autres dependances'
    Executer $uv @('pip', 'install', '--python', $py, '-r', 'requirements.txt')
    if (Test-Path $env:UV_CACHE_DIR) { Remove-Item -Recurse -Force $env:UV_CACHE_DIR }

    if ($Portable) { New-Item -ItemType File -Force (Join-Path $Racine 'portable.txt') | Out-Null }

    if (-not $SansModeles) {
        Etape 'Modeles IA (environ 590 Mo, controles par SHA-256)'
        Executer $py @('-m', 'vocalyzer', 'modeles')
    }

    Etape 'Controle final'
    Executer $py @('-m', 'vocalyzer', 'diagnostic')
    if (-not $Cpu) {
        & $py -c 'import sys, torch; sys.exit(0 if torch.cuda.is_available() else 1)'
        if ($LASTEXITCODE -ne 0) { throw 'PyTorch ne voit pas le GPU. Mettez a jour le pilote NVIDIA puis relancez.' }
    }

    if (-not $SansRaccourci) {
        $shell = New-Object -ComObject WScript.Shell
        foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
            $l = $shell.CreateShortcut((Join-Path $d 'Neural Voice Studio AI.lnk'))
            $l.TargetPath = Join-Path $Racine '.venv\Scripts\pythonw.exe'
            $l.Arguments = '-m vocalyzer'
            $l.WorkingDirectory = $Racine
            $l.Save()
        }
    }

    $cable = Get-CimInstance Win32_SoundDevice | Where-Object { $_.Name -match 'VB-Audio|VoiceMeeter' }
    if ($cable) {
        Write-Host "`nMicro virtuel detecte : $($cable[0].Name)" -ForegroundColor Green
    } elseif (-not $Auto) {
        Write-Host "`nDernier element : le micro virtuel VB-CABLE (gratuit, donationware)." -ForegroundColor Yellow
        Write-Host 'Sur la page officielle : telechargez, extrayez, lancez VBCABLE_Setup_x64.exe en administrateur, redemarrez.'
        if ((Read-Host 'Ouvrir la page officielle maintenant ? (O/N)') -match '^[oOyY]') { Start-Process 'https://vb-audio.com/Cable/' }
    }
    Write-Host "`nInstallation terminee." -ForegroundColor Green
    $code = 0
} catch {
    Write-Host "`nERREUR : $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Journal : $Journal. L'installation peut etre relancee : elle reprend ou elle s'est arretee."
    $code = 1
} finally {
    Stop-Transcript | Out-Null
}
exit $code
