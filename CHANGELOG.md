# Changelog

## 0.8.2.3 — 2026-12-08

- Correctif du formulaire de connexion local masqué à tort avant envoi du jeton.
- Une erreur de préparation Cookidough ne bloque plus la connexion Cookidoo stable.
- Test Playwright du parcours déconnecté puis connexion avec identifiants fictifs.
- Qualification sur compte réel non effectuée.

## 0.8.2.2 — 2026-12-08 — qualification du versionnement

- Une seule identité de version Python (`local/bridge_build.py`), incluant le commit Git et l'état du code.
- Version et commit affichés dans l'en-tête de l'interface unifiée et dans le terminal; historique visible dans les pages.
- Route locale `/version` : identité du processus démarré, sans donnée personnelle.
- Installateur vérifie la version et le commit distant; lanceur refuse un checkout modifié et un port déjà occupé.
- Les tests Playwright vérifient l'identité de version dans les pages desktop et mobile.
- Aucun changement du moteur de scénarios ni du connecteur dans cette révision. Qualification sur compte réel toujours nécessaire.
- Version candidate, non fusionnée dans main.

## 2026-08-23 — Tampermonkey architecture

- Added stable userscript channel at `userscripts/cookidoo-importer.user.js`.
- Added development channel at `userscripts/cookidoo-importer-dev.user.js`.
- Archived the v0.6 milestone under `userscripts/archive/`.
- Added raw GitHub update/download URLs to the installable userscripts.
- Added deterministic three-step carrot test fixture.
- Added cross-device workflow documentation.
- Added `data/index.json` recipe manifest as the future source for a Tampermonkey recipe picker.
- Reframed GitHub Pages as planner/human-readable UI rather than Cookidoo URL-import transport.

### Current importer status

- Ingredient DOM mapping confirmed.
- Preparation-step DOM mapping confirmed.
- Native `cr-tts` structure confirmed.
- Direct modification of an existing `cr-tts` persists after refresh.
- Remaining dev issue: reliable creation/commit of multiple new step rows without overwriting or losing previous rows.
