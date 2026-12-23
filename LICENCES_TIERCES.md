# Licences des composants tiers

| Composant | Rôle | Licence |
|---|---|---|
| RVC (code dans `vocalyzer/ai/rvc`, commit `81eed5e8`) | Réseaux de synthèse, RMVPE | MIT, voir `vocalyzer/ai/rvc/LICENSE` |
| Poids RVC v2, RMVPE (`lj1995/VoiceConversionWebUI`) | Modèles | MIT selon le dépôt d'origine |
| ContentVec | Contenu phonétique | MIT |
| PyTorch | Calcul GPU | BSD-3-Clause |
| NVIDIA CUDA, cuDNN (inclus dans PyTorch) | Calcul GPU | Licence propriétaire NVIDIA, gratuite |
| Transformers, safetensors | Chargement des modèles | Apache 2.0 |
| NumPy, SciPy | Traitement du signal | BSD-3-Clause |
| PySide6 / Qt | Interface | LGPL v3 |
| PyAV / FFmpeg | Lecture MP3, M4A… | BSD-3-Clause / LGPL v3 |
| soundfile / libsndfile | Écriture WAV, FLAC | BSD-3-Clause / LGPL v2.1 |
| sounddevice / PortAudio | Audio Windows | MIT |
| psutil, nvidia-ml-py | Mesures système | BSD-3-Clause |
| uv (Astral) | Installation | MIT ou Apache 2.0 |
| VB-CABLE (non fourni, installé par l'utilisateur) | Micro virtuel | Donationware propriétaire de VB-Audio |

Le logo NVS AI (et sa déclinaison dorée) appartient à l'auteur du projet.

Les bibliothèques LGPL sont installées séparément par pip, non modifiées et remplaçables.
