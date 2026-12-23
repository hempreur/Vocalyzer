"""Compile NeuralVoiceStudio.exe (pip install ziglang ; fonctionne sous Windows et Linux)."""
import subprocess
import sys
from pathlib import Path

racine = Path(__file__).resolve().parent.parent
src = racine / "installer" / "lanceur"
subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-Os", "-s", "-municode",
                "-Wl,--subsystem,windows", "lanceur.c", "lanceur.rc", "-o", str(racine / "NeuralVoiceStudio.exe"),
                "-luser32", "-lkernel32"], cwd=src, check=True)
(racine / "NeuralVoiceStudio.pdb").unlink(missing_ok=True)
