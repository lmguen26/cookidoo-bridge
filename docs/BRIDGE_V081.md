# Cookidoo Bridge V0.8.1

La V0.8.1 reprend le commit V0.8.0 `6b858fd`. Le serveur reste `local/unified_bridge.py`. Les décisions de repas, les stocks, l’épicerie, les confirmations et les comptes restent dans la base SQLite existante.

## Audit et captures

L’audit a couvert Ma semaine, la comparaison Cookidoo, Explorer, Cooklang, l’épicerie, l’inventaire et les fonctions analytiques. Les captures utilisent une base synthétique, un catalogue simulé et un serveur sur la boucle locale. Les photos absentes sont représentées par un emplacement neutre.

| Observation V0.8.0 | Correction V0.8.1 |
|---|---|
| Neuf liens regroupés en haut des écrans, avec plusieurs entrées pour la planification | Cinq destinations stables et barre inférieure sur iPhone |
| Semaine et analytique présentes dans le même écran | Semaine à l’accueil, analytique et administration dans Plus |
| Jusqu’à quatorze propositions ouvertes, puis long défilement sur téléphone | Sept jours dans un sélecteur, deux propositions pour le jour actif, alternatives repliées après le choix |
| État de l’épicerie enfoui dans un formulaire expansible | Case d’achat directe, quantité et provenance extensibles |
| Champs du garde-manger et du congélateur affichés ensemble | Onglets distincts, champs conditionnels, file de révision |
| Import et données techniques avant la bibliothèque | Bibliothèque visuelle, import et versions en divulgation progressive |
| Contraste du titre et débordements détectés après refonte | Bandeau à contraste lisible et champs adaptatifs validés aux six largeurs |

[Avant sur ordinateur](ux-v081/avant-ordinateur.jpg) · [Avant sur iPhone](ux-v081/avant-iphone.jpg) · [Après sur ordinateur](ux-v081/apres-ordinateur.jpg) · [Après sur iPhone](ux-v081/apres-iphone.jpg)

## Système de design

- Palette crème `#f8f7f2`, ivoire `#fffefa`, vert profond `#173426`, texte `#202c24` et terre cuite `#ab4b2c` pour le focus.
- Georgia pour les grands titres et pile système pour les commandes. Échelle d’espacement du contrôle compact à la marge adaptative `--space`. Les surfaces utilisent des rayons de 9 à 24 px selon leur rôle.
- Bouton vert pour l’action principale, bouton clair pour les actions secondaires, lien souligné pour la navigation externe. Le sélecteur de jour expose le jour et son état aux lecteurs d’écran.
- Carte commune `BridgeUI.card`, fiche `BridgeUI.detail`, action `BridgeUI.plan` et contrôles partagés dans `local/ui/bridge.js`. Le style et la structure communs sont dans `local/ui/bridge.css` et `local/bridge_ui.py`.
- Les cartes utilisent les photos de la source avec chargement différé, un emplacement stable en cas d’échec et le cache de métadonnées existant. La fiche latérale devient un panneau bas sur téléphone. Elle rend le focus à sa commande d’ouverture et conserve la recherche.
- Le CSS et le JavaScript sont servis par l’application. La navigation et les composants fonctionnent hors ligne. Les photos distantes chargées pour la première fois et les lectures du catalogue Cookidoo nécessitent une connexion.

## Parcours quotidiens

| Besoin | Parcours |
|---|---|
| Choisir les soupers | **Ma semaine** → choisir A ou B → passage au prochain jour libre → **Confirmer ma semaine** |
| Ajuster un repas | Jour → **Modifier le repas** → remplacer, rechercher ou ajouter une préparation → régler ses portions → enregistrer |
| Voir les ingrédients | **Voir la recette** sur une préparation → fiche → fermeture et retour à l’activité |
| Préparer la commande | **Préparer l’épicerie** → vérifier quantités et commerce → cocher les achats. Les détails de provenance sont disponibles dans chaque ligne |
| Valider les stocks | **Inventaire** → Garde-manger, Congélateur ou À réviser → modifier et valider |
| Importer une recette | **Recettes** → **Recettes personnelles** → importer → prévisualiser et approuver → ajouter au souper |
| Utiliser l’analytique ou les comptes | **Plus** → ouvrir la fonction voulue. Les réglages JSON et les anciens brouillons restent accessibles sous les outils avancés |
| Comparer avec Cookidoo | **Comparer avec Cookidoo** → choisir la date → examiner le résultat. Toute écriture dépend du mode de synchronisation et d’une confirmation distincte |

Le banc de mesure a utilisé une semaine libre à deux semaines de distance, sept choix A et la confirmation, sur une largeur de 390 px. Il comptabilise **10 interactions avant et 10 après**, avec **14 propositions ouvertes avant et 2 après**. L’interface avance d’un jour après chaque choix afin qu’aucun clic de sélection du jour suivant ne soit nécessaire. Ce scénario automatisé mesure les commandes, et le temps familial réel reste à qualifier.

## Installation ou mise à jour Windows

Avec Git et Python 3.13 installés, copier ce bloc dans PowerShell pour démarrer sur une base de test séparée.

```powershell
$Installer = Join-Path $env:TEMP 'Install-CookidooBridge.ps1'
$Database = Join-Path $env:LOCALAPPDATA 'CookidooBridge\family-v081-test.sqlite3'
$Source = 'https://raw.githubusercontent.com/lmguen26/cookidoo-bridge/feat/bridge-v081-ux-redesign/tools/Install-CookidooBridge.ps1'
Invoke-WebRequest -UseBasicParsing -Uri $Source -OutFile $Installer
Unblock-File -LiteralPath $Installer
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$Installer" -Database "$Database"
```

L’installateur passe d’un checkout V0.8.0 propre à la branche V0.8.1 après vérification d’ascendance. Il installe les dépendances et lance le serveur unifié. Le paramètre d’exécution de script est limité au processus lancé. Pour relancer ensuite :

```powershell
$App = Join-Path $env:LOCALAPPDATA 'CookidooBridge\application'
& (Join-Path $App 'tools\Start-CookidooBridge.ps1') -Database $Database
```

Pour qualifier une copie de la base familiale, passer son chemin via `-Database` et conserver la base originale à part. Les instructions HTTPS, de certificat privé et de sauvegarde du [guide V0.8.0](BRIDGE_V080.md) restent applicables.

## Qualification sur PC et iPhone

1. Sur le PC, démarrer sur la copie. Sélectionner sept soupers, remplacer un accompagnement, verrouiller un jour, confirmer, puis quitter et revenir dans Ma semaine. Vérifier la conservation des repas.
2. Ouvrir la fiche d’un plat et celle d’un accompagnement. Tester une image absente, les détails hors connexion et l’ouverture du lien Cookidoo dans un autre onglet.
3. Sur les deux iPhone, se connecter sur le réseau privé autorisé. Tester la navigation Safari, la lisibilité, le focus dans les dialogues et la modification concurrente du même repas. Chronométrer chacun des parcours à froid.
4. Dans Épicerie, cocher un besoin et modifier une quantité. Dans Inventaire, valider un niveau de garde-manger, un lot congelé et une révision. Vérifier que le stock reste indépendant des achats cochés.
5. Importer un fichier Cooklang, vérifier les ingrédients et les étapes, l’approuver et l’ajouter au souper. Comparer un jour au calendrier Cookidoo en laissant le mode d’écriture désactivé.

Les captures peuvent être reproduites en exécutant `node tools/ux-v081/capture.cjs <répertoire> apres` avec Playwright, Python et le CookCLI déjà installés. Pour la référence `avant`, exécuter le même script avec `avant` depuis un export de `6b858fd`. Les tests Playwright vérifient les largeurs 375, 390, 430, 768, 1024 et 1440 px. L’ergonomie avec la base familiale, les performances sur le réseau local et le délai complet de cinq à dix minutes nécessitent encore un essai sur les deux iPhone.
