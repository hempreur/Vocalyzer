# État des validations – 0.1.5

## Exécuté (Linux, processeur, sans carte son ni GPU, 23/12/2026)

| Sujet | Résultat |
|---|---|
| Latence affichée comparée à une mesure indépendante | 120,6 ms affichés, 122,0 ms mesurés (périphériques simulés en temps réel, IA remplacée par un retard connu) |
| RMVPE, poids publics de `yxlllc/RMVPE` sans leur filtre de timbre | Écart médian inférieur à 15 centièmes de demi-ton sur un glissando synthétique |
| Dérive d'horloge ±300 ppm, 10 min simulées | Pas de saut, au plus une coupure |
| Micro débranché, erreur IA, calcul trop lent, voix absente | Reprise automatique, aucune fuite de la voix réelle |
| Effets | Gains, plafond, ratio et transposition vérifiés par la mesure |
| WAV, MP3, FLAC, OGG, M4A | Lus correctement |
| Entraînement | Cycle complet avec reprise et export ; la perte diminue. Mini-réseau de contenu et poids initiaux aléatoires |
| Réseau RVC en flux | Vraie architecture, **poids aléatoires** : valide la mécanique, pas la voix |
| Interface | Les 10 pages s'ouvrent ; chaque réglage du Studio atteint le moteur (hors écran) |
| Scripts PowerShell | Syntaxe seulement |

## Relevé sur le PC cible (i7-12650H, RTX 4070 Laptop, 23/12/2026)

| Sujet | Résultat |
|---|---|
| Installation, entraînement, WASAPI, VB-CABLE | Fonctionnent |
| Calcul IA par bloc | 76 à 95 ms en médiane, 95 à 135 ms au 95e centile, selon la session |
| Latence en ULTRA QUALITY (version 0.1.2) | 415 à 490 ms |
| Raccords entre blocs (vrais modèles, hors direct) | Mal recollés : 56-58 % avant la phase continue, 5-8 % ensuite avec des réglages proches |
| Rendu 0.1.5 | Préféré à l'écoute parmi trois variantes (un auditeur) |

Défaut connu : le synthétiseur produit de fines raies fixes dans les aigus, déjà présentes dans le modèle de base.

## Prévu dans l'intégration continue (`.github/workflows/tests.yml`), pas encore exécuté

Installation sur un Windows propre, conversion avec les **poids officiels** ContentVec, RMVPE et RVC, compilation de l'EXE, désinstallation.

## À faire sur le PC cible (i7-12650H, RTX 4070 Laptop)

- [x] `Installer.bat`, premier lancement, WASAPI et VB-CABLE
- [ ] Raccourcis globaux, préécoute
- [ ] **Performances > Lancer le test** : temps de calcul réels
- [ ] Latence mesurée dans chaque mode, et trajet du câble
- [x] Entraînement FP16 d'une voix
- [ ] Pic de VRAM pendant l'entraînement
- [ ] `python -m vocalyzer evaluer` : conservation de l'intonation et du volume
- [ ] Écoute : naturel, rires, chuchotements, respiration, accents
- [ ] `scripts/test_endurance.py --minutes 120`
- [ ] Discord, OBS, Bigo Live, TikTok Live Studio, FiveM, Zoom…

## Demandé mais non réalisé

- **Conversion sans entraînement** : le moteur retenu ne le permet pas.
- **Latence totale sous 50 ms** : impossible avec ce moteur.
- **Annulation de l'écho des haut-parleurs** : seule la réverbération de la pièce est réduite.
- **TensorRT / ONNX** : reporté, voir la documentation technique.
