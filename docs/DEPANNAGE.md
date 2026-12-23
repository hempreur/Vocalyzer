# Résolution des problèmes

| Problème | Solution |
|---|---|
| « Pilote NVIDIA trop ancien » | Installez le dernier pilote depuis nvidia.com/drivers, redémarrez, relancez `Installer.bat`. |
| L'installation s'interrompt | Relancez-la : elle reprend. Le détail est dans `installation.log`. |
| « PyTorch ne voit pas le GPU » | Mettez le pilote à jour. Sur un portable, choisissez le GPU NVIDIA pour `pythonw.exe` dans Paramètres > Écran > Graphiques. |
| « Fichier altéré ou modifié à la source » | Le fichier ne correspond pas à l'empreinte attendue et n'est pas utilisé. Réessayez ; si cela persiste, signalez-le sur GitHub. |
| Micro virtuel non détecté | Redémarrez après avoir installé VB-CABLE, puis Routage audio > Actualiser la liste. |
| Personne ne m'entend | Vérifiez la sortie « CABLE Input » ici et le micro « CABLE Output » dans l'autre logiciel. Lisez le bandeau d'état. |
| « Voix en attente (sortie muette) » | L'IA charge ou a échoué : la cause s'affiche dans Conversion en direct. |
| Saccades, « Blocs perdus » augmente | Le GPU ne suit pas, souvent à cause d'un jeu. Passez à un mode plus lent ou limitez les images par seconde du jeu. Branchez le PC sur secteur. |
| « Coupures de sortie » augmente | Augmentez la réserve anti-saccades (mode CUSTOM). |
| Voix robotique | Ajustez la transposition, enregistrez des échantillons plus propres, essayez BALANCED. |
| Chuchotements coupés | Vérifiez que n'est pas cochée l'option « Mettre l'IA au repos pendant les silences » et désactivez le Noise Gate. |
| Je m'entends en double | Désactivez « M'entendre » ou « Écouter ce périphérique » dans Windows. |
| Le mode exclusif échoue | Le matériel n'accepte pas 48 kHz ou un autre logiciel l'utilise : décochez-le. |
| Mémoire vidéo insuffisante | Fermez les jeux et logiciels 3D. L'entraînement réduit déjà seul la taille des lots. |

Pour demander de l'aide : **Diagnostics > Exporter un rapport**. Relisez-le avant de le partager, il contient des chemins de fichiers.
