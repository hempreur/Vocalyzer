# Guide utilisateur

## Créer une voix

1. **Création de voix > Nouvelle voix** : donnez un nom et confirmez votre droit d'usage.
2. Ajoutez des fichiers (WAV, MP3, FLAC, OGG, M4A) ou enregistrez-vous. Visez 10 minutes de parole variée, sans musique, avec une seule personne. Chaque fichier reçoit une note et un conseil.
3. **Lancer l'entraînement**. 200 époques conviennent pour commencer. La durée restante s'affiche après la première époque. **Arrêter et sauvegarder** permet de reprendre plus tard.

Vous avez déjà une voix RVC ? **Bibliothèque > Importer une voix RVC (.pth)**.

## Parler avec cette voix

1. **Routage audio** : choisissez votre micro et la sortie **CABLE Input**.
2. **Conversion en direct** : choisissez la voix, puis **Démarrer**.
3. Dans Discord, OBS, Bigo Live, FiveM, Zoom, etc., choisissez le micro **CABLE Output (VB-Audio Virtual Cable)**.

Depuis l'**Accueil**, le grand bouton rond et l'interrupteur démarrent ou arrêtent l'audio.

Le bandeau du haut indique toujours ce que les autres entendent : conversion active, voix réelle, micro coupé ou sortie muette.

Réglez la **transposition** selon l'écart entre les deux voix : environ +12 d'une voix grave vers une voix aiguë, -12 dans l'autre sens. Elle est mémorisée par voix dans la Bibliothèque.

## Choisir un mode

| Mode | Son attendu avant calcul | Pour |
|---|---|---|
| ULTRA LOW LATENCY | 150 ms | Jeux, discussion rapide |
| BALANCED | 250 ms | Usage quotidien |
| ULTRA QUALITY | 340 ms | Streaming, enregistrement |
| CUSTOM | selon vos réglages | Ajustement fin |

Ajoutez le calcul IA et les tampons des pilotes pour obtenir la latence totale, affichée en direct. **Performances > Lancer le test** chronomètre votre carte et propose un réglage.

## Raccourcis par défaut

| Action | Touches |
|---|---|
| Couper / rétablir la conversion | Ctrl+Alt+B |
| Couper / rétablir le micro | Ctrl+Alt+M |
| Démarrer / arrêter | Ctrl+Alt+S |
| Voix suivante | Ctrl+Alt+N |
| Arrêter les sons | Ctrl+Alt+X |

**Couper la conversion laisse passer votre vraie voix.** Pour ne rien transmettre, coupez le micro.

## Conseils

- Portez un casque : le logiciel n'annule pas le son de vos haut-parleurs.
- Coupez la réduction de bruit de l'application de destination si la voix se dégrade.
- N'activez que les effets utiles : la suppression de bruit ajoute 10 ms, le Pitch Shifter environ 20 ms.
