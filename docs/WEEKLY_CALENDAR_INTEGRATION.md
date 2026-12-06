# Intégration Cuisine familiale → Cookidoo — Ma semaine

Statut : plan de réalisation, aucune écriture dans Cookidoo activée.
Base : ac6703bae9abf00637b40ef22f0ad11ea647fd04. Le dépôt family-food-mvp reste indépendant.

## Objectif et décisions

Cuisine familiale sélectionne les soupers, calcule les besoins et conserve le menu privé. Cookidoo exécute les recettes compatibles avec Thermomix. Cookidoo Bridge conserve les recettes canoniques JSON et les associations validées avec les identifiants Cookidoo. Ne pas ajouter un second optimiseur. Ne pas confondre import de recette créée et ajout au calendrier.

Le README actuel confirme que l'import URL github.io est rejeté; le userscript stable 0.6.0 ne cible que l'éditeur de recettes créées. La fiabilité de l'import multi-étapes reste à valider. Le calendrier authentifié et ses commandes ne sont pas encore inspectés. Aucune API privée supposée, aucun contournement de contrôle.

## Parcours cible

1. Choisir une semaine explicitement datée dans Cuisine familiale, confirmer les repas.
2. Exporter un fichier JSON local (contrat week-handoff 1.0 ci-dessous), sans données personnelles dans GitHub.
3. Ouvrir Cookidoo dans une session authentifiée sur ordinateur; installer le userscript de développement, distinct de l'importateur stable.
4. Importer le fichier via sélecteur local et afficher les sept dates, recettes et états d'association.
5. Lire la semaine Cookidoo affichée. Comparer les dates et identifiants exacts; ne jamais considérer un titre seul comme preuve d'identité.
6. Prévisualiser les ajouts et conflits. Les repas Ninja/mijoteuse restent hors transfert sauf association Cookidoo explicite.
7. Après accord de l'utilisateur, ajouter un seul repas à la fois. Relire le calendrier après chaque action, puis après actualisation. Arrêter si résultat ambigu, navigation imprévue, session expirée ou doublon.
8. Produire un rapport local de résultat; aucune suppression ni remplacement automatique au MVP.

## Réalisation et critères d'acceptation

| Phase | Livrable | Porte de validation |
|---|---|---|
| A | Contrat d'échange, exemple synthétique, règles de rapprochement | Validation JSON et dates lundi-dimanche; aucun secret ni donnée familiale |
| B | Export Cuisine familiale depuis menu confirmé; choix semaine courante/prochaine avec dates locales | Tests mobile; pas d'export de brouillon comme confirmé; associations nulles acceptées |
| C | Userscript de développement en lecture seule, sélecteur de fichier, diagnostic DOM minimal | Session Cookidoo réelle: date, recette et identifiant si disponibles; navigation sur deux semaines; aucune mutation |
| D | Association manuelle slug/identifiant Cookidoo, aperçu des écarts | Tests doublons, conflits, dates, non associés, repas manuels |
| E | Ajout unitaire via UI native | Validation humaine, vérification après refresh, répétition idempotente |
| F | Ajout de plusieurs jours séquentiel | Arrêt sur erreur, rapport des succès et échecs; relance sans doublons |
| G | Déplacement/suppression optionnels | Hors MVP; autorisation explicite par élément et tests de non-régression |

## Contrat et rapprochement

Le fichier contient week_start, generated_at, confirmed, meals. Une entrée par date et par souper. recipe_ref.kind distingue official, created, bridge, local, manual. cookidoo_id et cookidoo_url sont facultatifs (null autorisé); ne jamais fabriquer d'identifiant ou de lien. Une recette bridge non associée nécessite d'abord une création/importation revue manuellement. Les URL acceptées dans les associations seront limitées aux domaines Cookidoo validés par observation; ne jamais exécuter du code issu du fichier.

Le schéma valide les types; le validateur métier doit en plus vérifier que week_start est un lundi, que les dates sont dans les sept jours, qu'il n'y a qu'un souper par date, que confirmed=true avant transfert, et que les références ne sont pas contradictoires. Les dates sont locales (YYYY-MM-DD); generated_at est horodaté. Le fuseau IANA sera explicite à l'export.

États de comparaison: manual, needs_mapping, already_present, add_candidate, conflict, unreadable. Un repas identique au même jour est déjà présent; des entrées existantes différentes sont des conflits à traiter manuellement. Pas d'écrasement de repas existant. Les résultats indéterminés ne déclenchent aucune action.

## Inspection réelle nécessaire

Ouvrir « Ma semaine » dans Cookidoo Canada connecté. Relever uniquement les éléments DOM nécessaires: conteneur semaine, dates, cartes recettes, identifiant ou lien stable, bouton d'ajout, choix date, confirmation, erreur. Tester une recette officielle puis une recette créée. Ne pas enregistrer cookies, jetons, captures contenant des données personnelles ou réponses réseau privées dans le dépôt. Si le DOM ne fournit pas d'identifiant stable, demander confirmation manuelle ou bloquer l'automatisation. Tester la langue FR et EN si disponible.

## Tests et sécurité

Fixtures DOM synthétiques anonymes. Tests unitaires de validation et rapprochement; tests navigateur sur fixtures; vérification réelle manuelle dans une session autorisée. Cas: semaine chevauchant mois/année, fuseau et changement d'heure, doublon, conflit, recette non associée, recette créée, session expirée, interruption après premier ajout. Aucun test ne doit écrire sur le compte réel sans accord explicite. Le stockage de correspondance et de rapports reste local; le catalogue générique peut être versionné sans identifiants personnels.

## Go / No-Go

Go pour le contrat et la lecture seule après revue. No-Go pour les mutations Cookidoo tant que les preuves DOM et la relecture après actualisation ne sont pas obtenues. Aucune promotion du userscript stable ni fusion dans main sans validation et autorisation. Le premier incrément utilisable est l'export local de semaine et son aperçu importé; le second est l'ajout d'un seul souper vérifié.

## Déploiement

Le planificateur familial reste sur GitHub Pages, sans serveur. L'importateur de semaine sera installé séparément dans Tampermonkey sur ordinateur, avec mise à jour depuis une branche ou un canal dev. iPhone: export de semaine et consultation; l'écriture Cookidoo directe depuis iOS n'est pas confirmée. Ne pas publier les menus du foyer dans GitHub public. Le transfert entre appareils se fait par fichier local/AirDrop/iCloud Drive choisi par l'utilisateur.
