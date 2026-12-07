# Cookidoo Bridge V0.6.6

La V0.6.6 étend la mémoire SQLite locale et le tableau analytique. Le serveur du tableau, la CLI de mémoire et MCP n’écrivent dans aucun calendrier Cookidoo. L’ancien utilitaire `local/local_cookidoo.py` conserve son parcours distinct de synchronisation manuelle. Utiliser uniquement le tableau, la CLI décrite ici et les outils MCP en lecture seule pendant la qualification.

## Versions

| Version | Fonctionnalités |
|---|---|
| 0.6.5.3.1 | KPI bruts et filtrés, récurrence, saisonnalité, associations par date et calendrier thermique. Tests Chromium sur données synthétiques, y compris exclusion réversible et période atypique. |
| 0.6.5.3.2 | Index de références des collections personnelles, suivies et créations. Identités stables, arrêt sur page répétée, reprise au dernier curseur et classification locale. |
| 0.6.5.3.3 | Détails par lots à partir des références déjà connues, prioritaires selon les affectations historiques. Cache avec provenance, rafraîchissement après 30 jours, reprise après erreur et progression. |
| 0.6.5.3.4 | Profil familial facultatif et métadonnées de planification modifiables. Voyages, vacances, absences et réceptions datés. |
| 0.6.5.4 | Tableau adaptatif, HTTPS sur activation explicite, comptes individuels administrateur ou planificateur, sessions révocables. |
| 0.6.5.5 | Recherche du catalogue fr-CA ciblée et paginée par MCP. Trois lectures expérimentales pour recommandations, recettes similaires et favoris. |
| 0.6.6 | Calcul déterministe de trois scénarios, horizon de 7, 30 ou 90 jours dans le tableau, choix enregistré dans SQLite. API locale, CLI et MCP stdio. |

## Installation PowerShell

À partir de la racine du dépôt sur la branche `feat/bridge-v066`, avec Python 3.13 et Node.js 22. Placer la base, les sauvegardes, les fichiers de configuration privés et les clés TLS hors du dépôt.

```powershell
git fetch origin feat/bridge-v066
git switch feat/bridge-v066
py -3.13 -m venv .venv
$Py = Join-Path (Get-Location) '.venv\Scripts\python.exe'
& $Py -m pip install -r local/requirements-mcp.txt
& $Py -m pip check
& $Py -m unittest discover -s local -p 'test_*.py' -v
& $Py local/mcp_smoke.py

$env:Path = (Split-Path $Py) + ';' + $env:Path
npm install --no-save --no-package-lock playwright
npx playwright install chromium
foreach ($Suite in 'week','draft','sync','reconcile','analytics') {
    node "local/test_${Suite}_ui.cjs"
    if ($LASTEXITCODE -ne 0) { throw "Échec Playwright : $Suite" }
}
```

Pour démarrer sans compte Cookidoo avec une base vide privée :

```powershell
$Db = Join-Path $env:LOCALAPPDATA 'CookidooBridge\family-v066-test.sqlite3'
& $Py local/memory_cli.py --db $Db init
& $Py local/memory_cli.py --db $Db verify
& $Py local/analytics_dashboard.py --db $Db
```

Le tableau s’ouvre sur la boucle locale au port 8767. Il affiche des créneaux sans recette tant que la base ne contient aucun candidat. La CLI affiche les scénarios en JSON avec `scenarios YYYY-MM-DD --days 30`. En mode MCP, définir `COOKIDOO_MEMORY_DB` dans la configuration du processus stdio et exécuter `local/mcp_readonly.py` avec le Python de la venv. N'autoriser que les clients MCP locaux de confiance, car le résultat peut contenir des titres et des dates du foyer.

### Profil et planification

Dans **Profil familial**, le document JSON accepte notamment `preferred_tags`, `excluded_tags`, `excluded_categories`, `excluded_ingredients`, `equipment`, `available_ingredients`, `shopping_preferences`, `portions`, `max_minutes` et `max_kcal`. Les listes acceptent des libellés. Les nombres facultatifs acceptent `null`. Les contextes ont `start`, `end`, `kind` (`travel`, `holiday`, `absence` ou `guests`) et éventuellement `portions` et `max_minutes`. Configurer les dates atypiques de 2023 séparément dans la section analytique, avec les dates confirmées par le foyer.

La commande `recipe-traits official r123 fichier.json` enrichit les signaux locaux d’une recette déjà présente. Les valeurs facultatives sont `protein`, `cuisine`, `technique`, `category`, `tags`, `equipment`, `ingredients`, `portions`, `minutes` et `kcal_per_portion`. N’entrer une nutrition par portion qu’après en avoir confirmé la base. Les champs descriptifs de Cookidoo sont conservés en cache avec leur provenance. L’application signale les informations manquantes et le foyer vérifie les ingrédients et les contraintes alimentaires avant de retenir un repas.

Les objectifs de nouveauté sont de 2, 3 et 5 jours sur 7, sous réserve du catalogue admissible et des verrouillages. Une recette nouvelle signifie ici qu’elle n’a pas d’affectation historique admissible. Le moteur utilise les occurrences, la récence, les mois, les collections classées et les données du profil. Il applique une pénalité aux répétitions de protéines, cuisines et techniques renseignées. Une association historique de plat et d’accompagnement est une coïncidence de date. Vérifier le temps, les portions et la nutrition du repas composite.

**Choisir** enregistre les propositions par date et remplace le choix local précédent pour les dates concernées. L'enregistrement conserve les affectations historiques. Quand une sélection est périmée après modification d’un verrouillage ou du profil, régénérer avant de choisir. Les futurs fichiers de recettes indépendantes utiliseront Cooklang comme format canonique. Cette version conserve les références Cookidoo et ne crée aucun format concurrent de recette.

### Accès aux iPhone, après autorisation locale

Créer au besoin deux comptes distincts. Chaque commande demande un nouveau mot de passe local et sa confirmation.

```powershell
& $Py local/memory_cli.py --db $Db account-set maison-a admin
& $Py local/memory_cli.py --db $Db account-set maison-b planner
& $Py local/memory_cli.py --db $Db account-revoke maison-b
```

Le rôle `planner` peut consulter, verrouiller et choisir des scénarios. Le rôle `admin` peut aussi modifier le profil, les classifications et les périodes. La révocation, la rotation du mot de passe et la suppression (`account-revoke --delete`) prennent effet sur les prochaines requêtes.

Pour une installation autorisée, utiliser un nom DNS privé ou une adresse stable correspondant au certificat TLS et approuvés par les deux iPhone. Le certificat et sa chaîne doivent être reconnus par Safari. Tester d’abord le certificat et les comptes sur le PC. Démarrer le serveur sur l’adresse privée précise du PC, avec le nom ou l’adresse du certificat dans `$DnsPrive`.

```powershell
& $Py local/analytics_dashboard.py --db $Db --no-browser --listen $IpPrivee --port 8767 `
  --https-host $DnsPrive --cert $CertPem --key $KeyPem
```

Sur le réseau privé autorisé, saisir `https://<nom-prive>:8767/` dans Safari. Vérifier la chaîne avant de saisir un mot de passe. Les réglages de pare-feu et de résolution privée sont à valider et à appliquer par le propriétaire. Aucune redirection de port Internet n’est nécessaire. Pour une migration Raspberry Pi, arrêter le serveur Windows, produire et vérifier une nouvelle sauvegarde SQLite, restaurer la sauvegarde sous le compte de service Linux, révoquer les anciennes sessions, puis réutiliser les mêmes commandes Python avec une venv et un certificat correspondant au nouvel hôte. Le serveur est conçu pour un petit réseau privé.

## Protocole réel en lecture seule

1. Fermer les outils de synchronisation historiques. Produire une sauvegarde SQLite vérifiée de la base réelle avec `memory_cli.py --db $Db backup`, et faire les essais sur cette copie. Exécuter `verify` et `status` sur l’original et la copie avant les essais. Vérifier les volumes attendus et les bornes des dates sur la copie, sans publier les résultats privés. La migration est additive, dans des transactions SQLite avec clés étrangères. Les lecteurs V1 continuent à voir les tables existantes.
2. Lancer `collections-import personal --pages 1`, puis relancer sans `--restart` pour contrôler la reprise. Répéter avec `managed`, puis `created`. Les relations cumulées sont des références observées, y compris avec une page incomplète. Un arrêt sur page répétée n’indique pas une collecte complète. Le SDK expose une liste de créations sans contrat de pagination vérifié. Les relations anciennes sont conservées lors d’une nouvelle lecture.
3. Lancer `enrich --limit 5`, puis `enrichment-status`. Vérifier les quantités et unités préservées, l’origine des temps et des images, la séparation entre rendement et portions, et les données nutritionnelles inconnues. Comparer quelques recettes officielles et créées dans l’interface Cookidoo. La reprise sélectionne les références restantes ou réessayables. Aucun parcours exhaustif du catalogue ne s’exécute.
4. Tester `discover recommendations`, `discover similar --id r123` avec un identifiant officiel connu, puis `discover bookmarks`. La CLI imprime seulement le statut et le nombre de résultats. Comparer quelques références sur l’interface officielle dans une session MCP locale privée si nécessaire. Couvrir une recherche rare sur deux pages par `search_recipes`, avec `page` de 0 puis 1. Consigner les écarts de forme, d’authentification, de disponibilité et de classement sans envoyer de données du compte.
5. Configurer les préférences et périodes connues sur la copie, puis vérifier la récurrence, les associations, la saisonnalité et les exclusions. Choisir un scénario sur chaque iPhone de test, contrôler l’affichage du repas verrouillé sur les deux appareils, mesurer le délai complet et révoquer une session. Vérifier que l’assistant n’a lancé aucune écriture vers Cookidoo et que l’original est resté intact.
6. Pour autoriser une intégration dans `main`, revoir la PR empilée sur la PR n° 21, attendre la CI et vérifier la compatibilité de la copie réelle, la qualité des données, l’usage Safari sur deux appareils et les réponses Cookidoo fr-CA. Les réponses réelles et le délai cible de cinq à dix minutes restent à établir.

La recherche utilise `cookidoo-api` 0.19.0. Les lectures expérimentales reprennent les contrats GET publiés par Cookidough MCP au commit `d1fc3b27cd428d8c694bcb60e918423dc7134012`. Les formes testées couvrent les groupes de recommandations, la liste de recettes similaires et les favoris encapsulés. Les méthodes d’écriture de ces projets ne sont utilisées par aucun des nouveaux chemins. [Cookidough MCP](https://github.com/Poket-Jony/cookidough-mcp/blob/d1fc3b27cd428d8c694bcb60e918423dc7134012/src/cookidough_mcp/session.py) · [cookidoo-api](https://github.com/miaucl/cookidoo-api)
