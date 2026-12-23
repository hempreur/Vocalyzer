# Documentation technique

## Choix du moteur

| Technologie | Décision | Raison |
|---|---|---|
| **RVC v2** | Retenu | MIT, 48 kHz, hauteur contrôlée explicitement, donc intonation conservée. Nombreuses voix compatibles. Demande un entraînement. |
| Seed-VC | Écarté | Sans entraînement, mais ses auteurs annoncent ~300 ms de retard algorithmique et ~100 ms de périphériques. GPL-3.0. Sans évolution depuis avril 2025. |
| DDSP-SVC | Écarté | MIT, mais redondant avec RVC. |
| MeanVC 2 | À étudier | Sans entraînement, 110 ms annoncés, Apache 2.0. Sortie 16 kHz ; modèle décrit pour l'anglais et le chinois, le français n'est pas garanti. |
| ContentVec | Retenu | Contenu phonétique attendu par RVC (dérivé de HuBERT). |
| RMVPE | Retenu | Suivi de hauteur robuste au bruit. |
| PyTorch + CUDA, FP16 | Retenu | Même moteur pour l'entraînement et le direct. |
| ONNX Runtime, TensorRT | Reporté | Second moteur à maintenir, et TensorRT compile pour chaque GPU et chaque taille de bloc. À envisager si le test de performances montre que le calcul est le facteur limitant ; or la latence vient surtout de la taille des blocs. |
| FAISS | Remplacé | Recherche exacte sur GPU en quelques lignes de PyTorch. |

## Architecture

```
Interface (PySide6)  <-- tube -->  Processus moteur (priorité haute)
  ui/                               engine/host.py     commandes, chargement des voix
  store.py (SQLite)                 engine/core.py     flux, surveillance, mesures
                                    engine/manager.py  modèles et cache, benchmark
                                    ai/                ContentVec, RMVPE, RVC, SOLA
                                    audio/             périphériques, effets, tampons
training/  processus séparé, lancé par l'interface
```

L'interface et l'audio sont deux processus : une fenêtre bloquée n'interrompt pas le son. Si le moteur plante, l'interface le relance.

Un bloc suit ce chemin : micro > `Ring` > gain, débruitage, gate > IA > transposition, égaliseur, compresseur, normalisation > soundboard et seconde source > limiteur > `Ring` > `DriftReader` > câble virtuel.

- **Fenêtre glissante** : l'IA voit 1 à 3 s de contexte mais ne synthétise que la fin.
- **Raccord** : SOLA cherche le meilleur alignement de phase sur 10 ms, puis fondu.
- **Dérive d'horloge** : micro et câble n'ont pas la même horloge. La vitesse de lecture est corrigée de ±0,4 % au plus. Un retard excessif est supprimé avec un fondu.
- **Surcharge** : les blocs en retard sont jetés et comptés ; le retard ne s'accumule pas.
- **Pannes** : une erreur IA donne du silence. Après 5 erreurs de suite, le modèle est rechargé. Un périphérique débranché est rouvert à son retour.

## Mesure de latence

`latence = heure de sortie (DAC) - heure de captation (ADC)` du même échantillon, d'après les horodatages PortAudio, en comptant les retards des effets, du fondu et des tampons. Elle s'arrête à l'entrée du câble virtuel. Le trajet dans le câble se mesure à part, avec un signal de test (Routage audio). La latence réseau de l'application de destination n'est pas incluse.

## Sécurité

- Les `.pth` sont ouverts avec `weights_only=True` : un modèle piégé est refusé au lieu d'exécuter du code.
- Les modèles téléchargés sont contrôlés par SHA-256, l'outil `uv` aussi. Les deux petits fichiers JSON le sont par leur taille.
- Raccourcis par `RegisterHotKey`, sans interception du clavier ni injection dans les jeux.
- La seule connexion sert au téléchargement, à l'installation ou à la demande de l'utilisateur.

## Commandes

```
python -m vocalyzer                                    interface
python -m vocalyzer diagnostic                         matériel, périphériques
python -m vocalyzer modeles [--verifier]
python -m vocalyzer convertir voix.pth source.wav --sortie s.wav --pitch 0
python -m vocalyzer evaluer voix.pth source.wav        intonation, volume, contenu (chiffrés)
python -m vocalyzer benchmark voix.pth
python scripts/test_endurance.py --minutes 120
python -m pytest                                       (pip install -r requirements-dev.txt)
```

Variables : `VOCALYZER_HOME` (dossier des données), `RMVPE_PATH` et `MODELES_REELS` (tests avec les vrais poids).

## Compiler l'installateur

```
winget install JRSoftware.InnoSetup
powershell -ExecutionPolicy Bypass -File scripts\compiler_installateur.ps1
```

Le résultat est dans `dist\`. Il n'est pas signé : Windows SmartScreen affichera un avertissement (un certificat est payant). PyTorch (~3 Go) est téléchargé à l'installation plutôt qu'inclus.

Images et lanceur `NeuralVoiceStudio.exe` : `python scripts/generer_icones.py logo.png` puis `python scripts/compiler_lanceur.py` (demandent `pillow` et `ziglang`). Le lanceur, dont la source est dans `installer/lanceur`, démarre seulement le Python privé du dossier.

## Arborescence

```
vocalyzer/      code (ai, audio, engine, training, ui)
scripts/        installation, désinstallation, compilation, endurance
installer/      script Inno Setup
tests/          tests automatisés
docs/           documentation
.github/        tests automatiques sous Windows
```
