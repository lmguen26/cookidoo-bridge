"""Single release identity, captured once when the Python process imports this module."""
import json
import subprocess
from pathlib import Path

VERSION = "0.8.3.3"
ROOT = Path(__file__).resolve().parents[1]
CHANGES = (
    "Explorateur SQLite en lecture seule : tables, recherche, filtres et tri.",
    "Publication groupée de toutes les recettes sélectionnées, plusieurs par jour.",
    "Date de la carte utilisée pour ajouter une recette à ma semaine.",
    "Console de session séparée et actualisée automatiquement.",
    "Présence Cookidoo par recette et journal de publication détaillé.",
    "Distinction entre confirmation locale et publication distante.",
    "Formulaire de connexion visible en mode local, autorisation serveur conservée.",
    "Une erreur Cookidough ne bloque plus la connexion Cookidoo.",
    "Version et commit visibles sur chaque page de l'application unifiée.",
    "Diagnostic /version et vérification du code installé au démarrage.",
    "Ajout au calendrier depuis les propositions et les fiches de recettes.",
    "Diagnostic du bassin de plats correspondant à la cuisine choisie.",
)

def git_value(*args):
    try:
        result = subprocess.run(["git", "-C", str(ROOT), *args],
                                capture_output=True, text=True, timeout=3, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None

COMMIT = git_value("rev-parse", "HEAD")
BRANCH = git_value("branch", "--show-current")
STATUS = git_value("status", "--porcelain", "--untracked-files=no")
DIRTY = None if STATUS is None else bool(STATUS)
BUILD = {"version": VERSION, "commit": COMMIT, "branch": BRANCH or None,
         "dirty": DIRTY, "changes": list(CHANGES)}
SHORT = COMMIT[:10] if COMMIT else "commit inconnu"
LABEL = f"V{VERSION} · {SHORT}" + (" · modifié" if DIRTY else "")
CACHE_KEY = f"{VERSION}-{SHORT}" if COMMIT else VERSION

if __name__ == "__main__":
    print(json.dumps(BUILD, ensure_ascii=True))
