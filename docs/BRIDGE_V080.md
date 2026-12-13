# Cookidoo Bridge V0.8.0

Le parcours principal utilise `local/unified_bridge.py`. La même adresse dessert l’accueil et la semaine courante, Explorer, Mes recettes, Planification, Scénarios, Inventaire, Épicerie, Analytique et Paramètres. Les choix, stocks, listes, comptes et journaux sont partagés dans SQLite. Le navigateur conserve l’ancien brouillon dans Explorer pour la récupération explicite. L’ancien serveur et les anciennes commandes restent disponibles pour compatibilité.

## Installation Windows et lancement

Installer Git et Python 3.13, puis télécharger le script PowerShell depuis la branche de livraison. Les chemins par défaut placent l’application et la base sous `%LOCALAPPDATA%\CookidooBridge`.

```powershell
$Installer = Join-Path $env:TEMP 'Install-CookidooBridge.ps1'
Invoke-WebRequest -UseBasicParsing `
  'https://raw.githubusercontent.com/lmguen26/cookidoo-bridge/feat/bridge-v080/tools/Install-CookidooBridge.ps1' `
  -OutFile $Installer
& $Installer -NoLaunch
$App = Join-Path $env:LOCALAPPDATA 'CookidooBridge\application'
& (Join-Path $App 'tools\Start-CookidooBridge.ps1')
```

L’installation clone la branche ou met à jour un checkout propre en avance rapide. Elle installe la venv et CookCLI 0.42.0 avec vérification SHA-256. Elle crée ou vérifie la base, sauvegarde une base existante avant migration, applique les migrations dans une transaction, puis vérifie l’intégrité et les clés étrangères. Le premier lancement avec une ancienne base produit le fichier `<nom-base>.before-v080.sqlite3` dans son dossier. Pour qualifier sur une copie, passer le même `-Database C:\chemin\copie.sqlite3` à l’installation et au lanceur. Le tableau s’ouvre sur `http://127.0.0.1:8766/`.

Pour restaurer, arrêter le serveur, conserver une copie de l’état actuel, puis copier la sauvegarde vérifiée vers un nouveau chemin et exécuter `local/memory_cli.py --db <copie> verify`. Démarrer le lanceur sur cette copie. Les migrations 1 à 12 sont additives et conservent le schéma de mémoire V1. Les sauvegardes SQLite comprennent les documents Cooklang, l’index et les choix enregistrés.

## Accès HTTPS privé et comptes

Créer deux comptes depuis PowerShell avant le test sur les iPhone. La commande demande les mots de passe localement.

```powershell
$Db = Join-Path $env:LOCALAPPDATA 'CookidooBridge\family.sqlite3'
$Python = Join-Path $App '.venv\Scripts\python.exe'
$Memory = Join-Path $App 'local\memory_cli.py'
& $Python $Memory --db $Db account-set foyer-a admin
& $Python $Memory --db $Db account-set foyer-b planner
& (Join-Path $App 'tools\Start-CookidooBridge.ps1') -Database $Db `
  -Listen $IpPrivee -HttpsHost $DnsPrive -Certificate $CertPem -PrivateKey $KeyPem
```

Fournir une adresse privée et un certificat de confiance correspondant exactement au nom utilisé par Safari. Le mode HTTPS réutilise les sessions chiffrées et révocables, les contrôles d’origine et les rôles. L’administrateur gère notamment la connexion Cookidoo partagée, les comptes via CLI, le référentiel et les approbations Cooklang. Les deux rôles utilisent le calendrier et l’épicerie. Le réseau, le pare-feu et le certificat relèvent de l’installation privée autorisée. Pour Linux ou Raspberry Pi, transférer une sauvegarde vérifiée, installer Python 3.13 et le binaire CookCLI 0.42.0 de l’architecture correspondante, définir `COOKCLI`, puis lancer le même serveur Python. Garder la base et les clés hors du checkout.

## Parcours de qualification PC et iPhone

1. Démarrer sur une copie de la base. Comparer le nombre de recettes, les affectations, les dates et les résultats analytiques avec la version précédente. Vérifier que la mouture du café reste visible dans les données historiques et absente des recommandations.
2. Vérifier la semaine du dimanche au samedi, la navigation et les horizons 7/30/90. Ajouter quatre préparations, régler les portions et verrouiller le repas. Sélectionner un scénario et vérifier que les repas existants sont toujours présents. Ouvrir le même repas sur deux appareils, enregistrer le premier changement puis vérifier que le second est refusé jusqu’à actualisation. Tester la révocation.
3. Dans Explorer, reconnecter le compte en lecture. Comparer la recherche, les collections personnelles et suivies, les créations, les photos et les détails avec Cookidoo. Tester **Copier les brouillons vers SQLite** sur une semaine contenant aussi des jours déjà planifiés. Les jours présents doivent rester intacts.
4. Dans la planification, comparer un jour libre, un jour occupé et un jour avec une recette déjà présente. La confirmation des ajouts est désactivée par défaut. Pendant la qualification en lecture seule, laisser cette option inactive. Toute qualification réelle d’écriture est une opération ultérieure séparée avec accord explicite et l’option `-EnableCookidooSync`. Le serveur interdit les suppressions, les remplacements et les ajouts de plusieurs recettes Cookidoo sur le même jour tant que ce comportement demeure non qualifié.
5. Valider des ingrédients, des alias, un stock de garde-manger et deux lots congelés. Tester un produit demandé dans plusieurs recettes et un produit exprimé en unités incompatibles. Vérifier les besoins sur 3/5/7/14 jours, les quantités inconnues, les ajustements d’épicerie, les exports et le suivi des achats. La validation de la liste ne décrémente pas le stock.
6. Importer des fichiers Cooklang provenant de sources variées, vérifier l’aperçu et les incertitudes, approuver une version, puis l’ajouter au calendrier. Vérifier les besoins résultants et l’export octet pour octet du document UTF-8. Chronométrer sur les deux iPhone la génération, les changements et la sélection d’une semaine complète.

## Synchronisation et inventaire

La synchronisation compare la révision du plan SQLite, crée un aperçu borné puis exige une confirmation administrateur liée à la session et valable deux minutes. Le journal inscrit l’incertitude avant l’envoi. Une interruption nécessite une relecture positive avant de réconcilier. Un résultat absent demeure incertain. Une nouvelle session administrateur peut demander cette relecture. Le journal historique est conservé. Les préparations Cooklang restent locales, même avec une association facultative à une recette créée.

L’épicerie déduit les lots confirmés une seule fois par horizon. Les niveaux qualitatifs apparaissent comme indications à vérifier lorsqu’aucune quantité fiable n’est disponible. Les stocks validés depuis 30 jours ou plus sont proposés à la révision. Les unités métriques, le nombre et les conversions de masse explicites sont gérés. Les unités culinaires ambiguës restent dans des groupes distincts. Chaque ligne conserve les recettes, dates, quantités sources et unités. Les quantités confirmées par le foyer peuvent coexister avec des ingrédients encore incertains. Aucun objectif nutritionnel ni quantité de stock familiale n’est prérempli. Les commerces préférés, dont Costco et Maxi, sont configurables par ingrédient.

## Contrat de conversion Cooklang

À partir d’une photo ou d’un texte autorisé, fournir un fichier `.cook` UTF-8, avec un nom stable, un front matter YAML au besoin et des étapes Cooklang complètes. Relever les incertitudes dans la note de provenance ou le document, sans inventer quantités, rendement ou équipement. Importer via **Mes recettes** ou la requête JSON décrite dans [le contrat de la boîte de réception](../schema/cooklang-inbox.schema.json). Le parseur est CookCLI officiel. Les octets du fichier, son nom, le SHA-256 et la provenance sont conservés, et l’index peut être recalculé depuis ces documents avec `local/unified_bridge.py --db <base> --rebuild-cooklang-index`. Aucune API d’IA n’est requise. L’approbation humaine valide les avertissements et les correspondances.

Pour consolider une sous-recette, un document approuvé peut référencer une autre recette approuvée au nom de fichier unique, par exemple `@./Sauce{2%lots}`. Les cycles, références ambiguës, chemins non résolus et unités sans interprétation de lot claire sont signalés pour révision. Les sections, minuteries, équipements, notes, références et quantités libres restent dans l’index du parseur. L’OCR et la conversion automatique d’un site ou d’une photo soulèvent un travail séparé de transcription.

MCP est facultatif en stdio. Définir `COOKIDOO_MEMORY_DB` pour le processus de confiance, puis lancer `local/mcp_readonly.py` avec la venv. Les outils locaux consultent les versions de recettes, le calendrier, les besoins, l’inventaire, les scénarios et les statistiques. Le [contrat de modification du calendrier](../schema/bridge-calendar-edit.schema.json) décrit la forme du plan partagé.

## Tests et limites

```powershell
$env:COOKCLI = Join-Path $App '.bridge-tools\cook.exe'
Set-Location $App
& $Python -m unittest discover -s local -p 'test_*.py' -v
& $Python local/mcp_smoke.py
& $Python -m pip check
$env:Path = (Split-Path $Python) + ';' + $env:Path
npm install --no-save --no-package-lock playwright
npx playwright install chromium
foreach ($name in 'week','draft','sync','reconcile','analytics','unified') {
  node "local/test_${name}_ui.cjs"
  if ($LASTEXITCODE -ne 0) { throw "Échec Playwright : $name" }
}
```

Les essais automatisés utilisent exclusivement des données synthétiques. La forme réelle des données Cookidoo, la fiabilité des ajouts composites, le certificat sur Safari et la durée familiale de cinq à dix minutes restent à qualifier. Le rendu statique des recettes GitHub Pages est distinct du serveur unifié.

## Planifier les soupers

L’accueil présente la semaine du dimanche au samedi. Choisir Continuité, Équilibre ou Découverte, puis choisir A ou B indépendamment chaque jour. Les deux options utilisent des plats principaux différents lorsque le catalogue admissible le permet. Une recette peut constituer le souper à elle seule. Dans les traits de la recette, la commande existante `recipe-traits` accepte `complete_meal: true` ou `false`, `active_minutes` et les champs nutritionnels déjà pris en charge. Un plat marqué incomplet peut recevoir un accompagnement ou une sauce dont l’association a été observée plusieurs fois. Les compléments approuvés peuvent aussi être renseignés dans `complements` sous forme de références `{"kind":"unknown","id":"cook-…"}` pour Cooklang ou `{"kind":"official","id":"r123"}` pour Cookidoo. Le profil accepte `equipment_capacity`, par exemple `{"thermomix":2}`, pour distinguer un appareil partagé de plusieurs appareils disponibles. L’association historique et l’équilibre nutritionnel restent à vérifier. Les temps cumulés ne présument pas que tous les équipements peuvent fonctionner en parallèle.

L’éditeur de souper permet de remplacer une préparation, d’en ajouter, d’en retirer et de rechercher des recettes locales ou Cookidoo. Un souper déverrouillé peut être déplacé vers une date libre. La confirmation enregistre la révision de la semaine et devient périmée après modification du plan. La régénération et le changement de stratégie préservent les choix. Seuls les choix enregistrés alimentent les besoins, l’épicerie et la synchronisation, même avant la confirmation de la semaine.

Les fiches s’ouvrent dans le tableau sans navigation. Chaque préparation utilise ses propres identité, photo et lien. Pour les créations Cookidoo, le lien et le chargement des détails utilisent le parcours des recettes créées. Les recettes Cooklang exposent les informations de la version approuvée. Les cartes visibles consultent d’abord le cache SQLite, puis enrichissent les détails manquants ou périmés lorsque la session Cookidoo est ouverte. Les données mises en cache restent consultables hors ligne. Les photos distantes nécessitent une connexion si le navigateur ne possède pas déjà l’image. Les valeurs inconnues sont omises et les calories par portion requièrent une base confirmée.

La migration 12 ajoute le suivi des confirmations. Sur une base V0.8.0 déjà migrée, la première ouverture crée une sauvegarde vérifiée `<nom-base>.before-suppers.sqlite3` avant son application.
