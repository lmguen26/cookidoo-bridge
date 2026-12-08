# Qualification Cookidough — prototype isolé
Base stable: 8e556857e8448e8c4f22bd2e71b0002c59e3ab36 (V0.6.4.3).
Source MIT: https://github.com/Poket-Jony/cookidough-mcp/tree/d1fc3b27cd428d8c694bcb60e918423dc7134012
Le dépôt amont est archivé; ses derniers workflows observés échouent. Son SDK déclaré est >=0.18,<0.19; Bridge utilise 0.19.0. Ne pas installer les deux projets dans le même environnement par résolution forcée en production.

| Composant | Décision |
|---|---|
| connect, pages, query (recherche/collections) | Adapter après qualification |
| recipe_details, created_details | Adapter en préservant unités, provenance et identifiants |
| calendar_read, calendar_week | Tester DTO amont puis adapter |
| calendar_preview, calendar_confirm, réconciliation | Conserver; pas de retry automatique des mutations |
| Tampermonkey | Conserver jusqu'à qualification de création directe |
| UI V0.6.4.3 | Conserver sans changement, semaine dimanche-samedi |
| Scénarios A/B/C, inventaire SQLite, optimisation, PWA | Priorité métier; ne pas développer un second optimiseur |

## Portée et critères
Gel de la couche connecteur sauf corrections nécessaires. Prototype isolé, non branché au serveur stable. Aucun appel réel, aucune écriture distante. Vérifier SDK 0.19, lecture des DTO, dates, conflits, distinction recettes officielles/créées et validation de brouillons. La réponse amont peut omettre les annotations de recettes personnalisées: interdiction de considérer la lecture/réécriture comme sans perte. Les écritures calendrier restent sous contrôle Bridge (confirmation, relecture, incertitude et idempotence). La compatibilité réelle Canada FR doit être vérifiée séparément.

## Qualification
python -m pip install -r local/requirements.txt
python -m unittest discover -s local -p 'test_*.py' -v
python local/cookidough_probe.py

Pour tester les vrais modèles amont, télécharger le commit exact indiqué ci-dessus dans un environnement de qualification distinct; installer ses dépendances sauf la contrainte SDK incompatible, conserver SDK 0.19.0, ajouter son répertoire src au PYTHONPATH. Ce contournement explicite de la contrainte de dépendance est uniquement une expérience de compatibilité, pas une installation supportée. Ne pas lancer le serveur MCP ni fournir de secrets. Exécuter les tests amont pertinents avant toute décision de remplacement.

No-Go main tant que CI, tests de compatibilité amont et qualification Canada ne sont pas concluants.
