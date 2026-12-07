"""La table de conformité : les promesses de la chaîne, et les tests qui les tiennent.

**Les promesses sont tenues à la main, la table est engendrée.** Le fichier
`docs/conformite/promesses.yaml` énonce ce que la chaîne promet, étape par
étape et source par source, et nomme les tests qui le vérifient. Ce contrôle
en engendre `docs/conformite.md`, et échoue si le fichier commité diffère :
une promesse ajoutée devient une ligne de `git diff`.

Régénérer après un ajout délibéré :

```bash
X10_CONFORMITE_UPDATE=1 uv run pytest workspace-tests/test_conformite.py
```

**Le modèle est celui de `docs/standards-et-outillage.yaml`.** Une promesse
est un `Invariant` (`earl:TestCriterion`). Son état est un `Verdict`
(`earl:Assertion`), avec un mode et un résultat EARL **séparés** :
- `automatic` : un test la tient, et la suite verte vaut résultat `passed` ;
- `manual` : une relecture la tient ;
- **pas de mode** : rien ne la tient, et son résultat est `untested`.

Le résultat est **déduit**, jamais écrit : une colonne qu'un humain doit
penser à mettre à jour ne l'est pas.

**Ce que ce contrôle vérifie, et qui le rend utile** :
- chaque test cité existe, lu dans le fichier par analyse syntaxique : un
  renommage ou une suppression fait perdre son garant à une promesse, et
  cela se voit ;
- une promesse sans test n'a pas de mode, et elle dit pourquoi (`note`) ;
- **une promesse de sécurité ne peut pas être `untested` ici** : le dépôt est
  public, et une faille connue non corrigée ne s'y décrit pas.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml

RACINE = Path(__file__).resolve().parent.parent
PROMESSES = RACINE / "docs" / "conformite" / "promesses.yaml"
TABLE = RACINE / "docs" / "conformite.md"

#: Vocabulaires fermés. Les étapes suivent la chaîne ; les familles sont les
#: trois du chapitre « ce que la chaîne promet » : rien ne se perd en silence
#: (C1), ce qui sort est exploitable, on ne devine pas à la place du
#: producteur (C3).
STAGES = (
    "catalogue",
    "acquisition",
    "decoding",
    "normalisation",
    "contract",
    "report",
    "plausibility",
    "storage",
    "exposure",
    "registry",
)
FAMILIES = {
    "no_silent_loss": "rien ne se perd en silence",
    "usable_output": "ce qui sort est exploitable",
    "no_guessing": "on ne devine pas à la place du producteur",
}
SOURCES = frozenset(
    {
        "all",
        "imagery",
        "api",
        "ecmwf-ifs-opendata",
        "meteofrance-pnt-opendata",
        "copernicus-sentinel2-l2a",
        "copernicus-dem-glo30",
        "nasa-hls-l30",
        "noaa-goes19-abi-l2",
    }
)
SCOPES = ("functional", "security")
MODES = ("automatic", "manual")


@dataclass(frozen=True)
class Promise:
    identifier: str
    stage: str
    family: str
    statement: str
    sources: tuple[str, ...]
    scope: str
    mode: str | None = None
    enforced_by: tuple[str, ...] = ()
    note: str | None = None
    #: Pour un mode `manual` : où lire la relecture — qui, quand, quel document.
    review: str | None = None
    problems: tuple[str, ...] = field(default=())

    @property
    def outcome(self) -> str:
        """Le résultat EARL, déduit du mode : jamais écrit à la main."""
        return "passed" if self.mode else "untested"


def _charger() -> tuple[str, tuple[Promise, ...]]:
    document = yaml.safe_load(PROMESSES.read_text(encoding="utf-8"))
    promesses = tuple(
        Promise(
            identifier=p["identifier"],
            stage=p["stage"],
            family=p["family"],
            statement=p["statement"],
            sources=tuple(p["sources"]),
            # **Obligatoire** : un défaut « fonctionnel » laisserait une promesse
            # de sécurité qui l'oublie échapper à la règle de publication.
            scope=p["scope"],
            mode=p.get("mode"),
            enforced_by=tuple(p.get("enforced_by", ())),
            note=p.get("note"),
            review=p.get("review"),
        )
        for p in document["promises"]
    )
    return str(document["revision"]), promesses


def _fonctions(chemin: Path) -> set[str]:
    """Les tests que pytest collecterait : `test_…` au niveau du module, et
    `Classe::test_…` dans une classe `Test…`. Une fonction imbriquée ou un
    utilitaire de même nom ne comptent pas."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    fonctions = (ast.FunctionDef, ast.AsyncFunctionDef)
    noms = {n.name for n in arbre.body if isinstance(n, fonctions) and n.name.startswith("test_")}
    for classe in arbre.body:
        if isinstance(classe, ast.ClassDef) and classe.name.startswith("Test"):
            noms |= {
                f"{classe.name}::{n.name}"
                for n in classe.body
                if isinstance(n, fonctions) and n.name.startswith("test_")
            }
    return noms


def _nom(test: str) -> str:
    return test.split("::")[-1]


def rendre(revision: str, promesses: tuple[Promise, ...]) -> str:
    """La table publiée, par étape, les promesses non tenues en tête."""
    non_tenues = [p for p in promesses if p.outcome == "untested"]
    lignes = [
        "# Table de conformité de la chaîne",
        "",
        "<!-- Engendrée depuis docs/conformite/promesses.yaml par",
        "     workspace-tests/test_conformite.py. Ne pas éditer à la main. -->",
        "",
        f"Révision des promesses : **{revision}**. "
        f"**{len(promesses)} promesses**, dont **{len(non_tenues)} non tenues** "
        "(`untested`) : énoncées, et qu'aucun test ne vérifie encore. Les montrer "
        "est l'objet de cette table.",
        "",
        "Une promesse est un `Invariant` (`earl:TestCriterion`) de "
        "[standards-et-outillage.yaml](standards-et-outillage.yaml). Le mode dit "
        "comment elle est vérifiée, le résultat ce que la vérification rend : "
        "`passed` quand un test la tient et que la suite est verte, `untested` "
        "quand rien ne la tient.",
        "",
        "**`passed` suppose la suite verte avec ses extras de développement**, "
        "que l'intégration continue installe. Un test ignoré faute d'extra — "
        "`cf-units`, la pile GRIB ou raster — ne tient rien.",
        "",
        "## Promesses non tenues",
        "",
        "| Id | Étape | Promesse | Sources | Pourquoi |",
        "|---|---|---|---|---|",
    ]
    lignes += [
        f"| {p.identifier} | {p.stage} | {p.statement} | {', '.join(p.sources)} | {p.note or ''} |"
        for p in non_tenues
    ]
    for stage in STAGES:
        dans = [p for p in promesses if p.stage == stage]
        if not dans:
            continue
        lignes += [
            "",
            f"## {stage}",
            "",
            "| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |",
            "|---|---|---|---|---|---|---|",
        ]
        lignes += [
            f"| {p.identifier} | {p.statement} | {FAMILIES[p.family]} | "
            f"{', '.join(p.sources)} | {p.mode or '—'} | `{p.outcome}` | "
            + (", ".join(f"`{_nom(t)}`" for t in p.enforced_by) or "—")
            + " |"
            for p in dans
        ]
    return "\n".join(lignes) + "\n"


@pytest.fixture(scope="module")
def table() -> tuple[str, tuple[Promise, ...]]:
    return _charger()


def test_chaque_promesse_parle_les_vocabulaires_fermes(table) -> None:
    _, promesses = table
    for p in promesses:
        assert p.stage in STAGES, p.identifier
        assert p.family in FAMILIES, p.identifier
        assert p.scope in SCOPES, p.identifier
        assert set(p.sources) <= SOURCES, p.identifier
        assert p.mode is None or p.mode in MODES, p.identifier


def test_les_identifiants_sont_uniques(table) -> None:
    _, promesses = table
    identifiants = [p.identifier for p in promesses]
    assert len(identifiants) == len(set(identifiants))


def test_un_mode_automatique_a_un_garant_et_une_promesse_sans_garant_dit_pourquoi(table) -> None:
    _, promesses = table
    for p in promesses:
        if p.mode == "automatic":
            assert p.enforced_by, p.identifier
        if p.mode == "manual":
            # Sans trace de la relecture, `passed` serait une affirmation qui
            # ne se signale pas : exactement ce que C1 classe en premier.
            assert p.review, f"{p.identifier}: a manual promise names its review."
        if p.mode is None:
            assert not p.enforced_by and p.note, p.identifier


def test_chaque_test_cite_existe(table) -> None:
    """Un test renommé ou supprimé ne laisse pas une promesse sans garant."""
    _, promesses = table
    absents = []
    for p in promesses:
        for test in p.enforced_by:
            chemin, _, nom = test.partition("::")
            nom = nom.split("[")[0]
            fichier = RACINE / chemin
            if not fichier.is_file() or nom not in _fonctions(fichier):
                absents.append(f"{p.identifier}: {test}")
    assert not absents, "\n".join(absents)


def test_une_promesse_de_securite_non_tenue_ne_se_publie_pas(table) -> None:
    """Le dépôt est public : une faille connue et non corrigée ne s'y décrit pas.

    Une promesse de sécurité sans test vit dans le registre privé du
    mainteneur, jamais ici. **Une relecture manuelle ne suffit pas non plus**
    à la publier : seule une vérification automatique se rejoue.
    """
    _, promesses = table
    fautives = [p.identifier for p in promesses if p.scope == "security" and p.mode != "automatic"]
    assert not fautives, fautives


def test_la_table_publiee_est_celle_des_promesses(table) -> None:
    attendue = rendre(*table)
    if os.environ.get("X10_CONFORMITE_UPDATE"):
        TABLE.write_text(attendue, encoding="utf-8", newline="\n")
    assert TABLE.is_file(), "Régénérer avec X10_CONFORMITE_UPDATE=1."
    assert TABLE.read_text(encoding="utf-8") == attendue, (
        "La table diffère des promesses. Régénérer avec X10_CONFORMITE_UPDATE=1, et relire le diff."
    )
