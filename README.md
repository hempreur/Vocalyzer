# Neural Voice Studio AI

Conversion vocale par IA en temps réel pour Windows 11, 100 % locale et gratuite. Aucun compte, aucun service en ligne, aucune télémétrie.

> **Version 0.1.0.** Le code est complet et testé sur sa partie logicielle, mais il n'a **pas encore tourné sur un PC Windows équipé d'une RTX 4070**. Voir [docs/VALIDATION.md](docs/VALIDATION.md) pour ce qui est vérifié et ce qui reste à l'être.

## Installation

Il faut Windows 11, une carte NVIDIA avec un pilote 570 ou plus récent, et 12 Go libres.

1. Téléchargez le projet (**Code > Download ZIP**) et extrayez-le dans un chemin court, par exemple `C:\NeuralVoiceStudio`.
2. Double-cliquez sur `Installer.bat`.
3. Installez [VB-CABLE](https://vb-audio.com/Cable/) depuis sa page officielle, puis redémarrez Windows.
4. Lancez **Neural Voice Studio AI** depuis le bureau.

`Installer.bat -Portable` garde aussi vos données dans le dossier du programme. `Desinstaller.bat` retire tout.

## Ce qu'il faut savoir

- **Une voix s'entraîne.** Il faut 1 minute de parole au minimum et 10 minutes de préférence. Un simple extrait de quelques secondes ne suffit pas avec ce moteur.
- **Moins de 50 ms n'est pas atteignable** avec cette qualité. Le mode le plus rapide attend déjà 150 ms de son avant de compter le calcul et les pilotes. L'application affiche la latence mesurée, jamais une valeur théorique.
- **La vraie voix ne sort jamais par accident.** Si l'IA charge ou échoue, la sortie est muette.

## Documentation

- [Guide utilisateur](docs/GUIDE_UTILISATEUR.md)
- [Résolution des problèmes](docs/DEPANNAGE.md)
- [Documentation technique](docs/TECHNIQUE.md) : architecture, choix du moteur, compilation de l'installateur
- [État des validations](docs/VALIDATION.md)
- [Licences tierces](LICENCES_TIERCES.md)

N'utilisez que votre voix, une voix synthétique ou celle d'une personne qui vous a donné son accord.
