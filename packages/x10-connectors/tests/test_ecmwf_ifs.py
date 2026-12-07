"""Source ECMWF IFS open data — le connecteur, sans aucun accès réseau.

Le client officiel est remplacé par un double : ces tests portent sur
notre usage du client, pas sur le client.
"""

from __future__ import annotations

import struct
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest
from fixtures_ecmwf import RESEAU, latest, message

from x10_connectors import (
    EcmwfIfsError,
    EcmwfIfsOpenDataConnector,
    EcmwfIfsRequest,
    UnsafeDestinationError,
)

# Les constantes propres a une source se prennent au module : deux sources ne
# peuvent pas partager un meme nom dans l'espace plat du paquet.
from x10_connectors.contract import CF_VERTICAL, WITHOUT_VERTICAL_REFERENCE
from x10_connectors.ecmwf_ifs import (
    DEFAULT_PARAMETERS,
    SOURCE_LICENSE,
    SOURCE_NAME,
    reference_times,
)


class _ClientSimule:
    """Remplace le client officiel : enregistre les requêtes, écrit un leurre."""

    def __init__(self, size: int = 1024, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.size = size
        self.requetes: list[dict[str, Any]] = []
        self.resolutions: list[dict[str, Any]] = []

    def retrieve(self, request: dict[str, Any], target: str) -> None:
        self.requetes.append(request)
        Path(target).write_bytes(message(size=self.size))

    def latest(self, request: dict[str, Any]) -> Any:
        self.resolutions.append(request)
        return latest(request)


def _fabrique(enregistre: list[_ClientSimule], size: int = 1024):
    def fabrique(**kwargs: Any) -> _ClientSimule:
        client = _ClientSimule(size=size, **kwargs)
        enregistre.append(client)
        return client

    return fabrique


# --- Requête -----------------------------------------------------------------


def test_la_requete_par_defaut_porte_les_quatre_parametres_de_surface():
    assert EcmwfIfsRequest().parameters == DEFAULT_PARAMETERS
    assert DEFAULT_PARAMETERS == ("2t", "2d", "10u", "10v")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"parameters": ()},
        {"origins": ("un-nuage-inconnu",)},
        {"step": -6},
        {"stream": "unflux"},
        {"type": "untype"},
        {"levtype": "unniveau"},
        # Un membre sur un flux deterministe : le service l'ignorerait en
        # silence, et la selection ne serait pas celle qu'on croit.
        {"numbers": (1,)},
        {"stream": "enfo", "type": "pf", "numbers": (0,)},
        {"stream": "enfo", "type": "pf", "numbers": (51,)},
        {"stream": "enfo", "type": "pf", "numbers": (3, 3)},
    ],
)
def test_la_requete_refuse_une_selection_invalide(kwargs):
    with pytest.raises(ValueError):
        EcmwfIfsRequest(**kwargs)


def test_le_refus_d_un_membre_hors_bornes_nomme_le_numero_fautif():
    """Un message qui dit seulement « invalide » oblige à relire la table."""
    with pytest.raises(ValueError, match="99"):
        EcmwfIfsRequest(stream="enfo", type="pf", numbers=(1, 99))


def test_les_origines_couvrent_les_miroirs_infonuagiques():
    from x10_connectors.ecmwf_ifs import ORIGINS

    assert set(ORIGINS) == {"ecmwf", "aws", "azure", "google"}


# --- Sélection transmise au client -------------------------------------------


def test_une_requete_mars_est_emise_par_parametre(tmp_path):
    clients: list[_ClientSimule] = []
    connecteur = EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique(clients))

    connecteur.fetch()

    emises = clients[0].requetes
    assert [r["param"] for r in emises] == list(DEFAULT_PARAMETERS)
    assert {r["levtype"] for r in emises} == {"sfc"}
    assert {r["type"] for r in emises} == {"fc"}


def test_une_requete_d_ensemble_transmet_flux_type_et_membres(tmp_path):
    clients: list[_ClientSimule] = []
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(
            parameters=("2t",), stream="enfo", type="pf", levtype="pl", numbers=(1, 2, 3)
        ),
        client_factory=_fabrique(clients),
    )

    connecteur.fetch()

    emise = clients[0].requetes[0]
    assert emise["stream"] == "enfo"
    assert emise["type"] == "pf"
    assert emise["levtype"] == "pl"
    assert emise["number"] == [1, 2, 3]


def test_une_requete_deterministe_ne_porte_aucune_cle_de_membre(tmp_path):
    """Le client officiel refuse `number` hors d'un flux d'ensemble.

    Poser la clé à vide plutôt que l'omettre ferait donc échouer toutes les
    acquisitions déterministes, soit l'essentiel du trafic.
    """
    clients: list[_ClientSimule] = []
    connecteur = EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique(clients))

    connecteur.fetch()

    assert all("number" not in requete for requete in clients[0].requetes)


def test_les_bornes_de_reprise_sont_abaissees(tmp_path):
    """Le client officiel tolère 500 reprises espacées de 120 s par défaut."""
    clients: list[_ClientSimule] = []
    EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique(clients)).fetch()

    assert clients[0].kwargs["maximum_retries"] == 3
    assert clients[0].kwargs["retry_after"] == 10


def test_l_origine_demandee_est_transmise(tmp_path):
    clients: list[_ClientSimule] = []
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(origins=("aws",)),
        client_factory=_fabrique(clients),
    )
    connecteur.fetch()

    assert clients[0].kwargs["source"] == "aws"


# --- Résultat et provenance ---------------------------------------------------


def test_le_resultat_porte_la_provenance_et_la_licence(tmp_path):
    resultat = EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique([])).fetch()

    assert resultat.outcome == "success"
    assert resultat.source == SOURCE_NAME
    assert resultat.retrieval is not None
    assert resultat.retrieval.license == SOURCE_LICENSE
    assert resultat.retrieval.cdm_data_type == "Grid"
    assert resultat.retrieval.origin == "ecmwf"
    assert len(resultat.retrieval.artefacts) == len(DEFAULT_PARAMETERS)


def test_les_artefacts_existent_et_sont_sous_la_racine(tmp_path):
    resultat = EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique([])).fetch()

    assert resultat.retrieval is not None
    for chemin in resultat.retrieval.artefacts:
        assert chemin.exists()
        assert chemin.is_relative_to(tmp_path.resolve())


# --- Sécurité ------------------------------------------------------------------


@pytest.mark.parametrize("parametre", ["../evade", "2t/../../evade", "a b", ""])
def test_un_parametre_hors_liste_blanche_est_refuse_avant_toute_requete(parametre):
    """Le paramètre entre au milieu du nom de granule : `../evade` ne sort
    plus alors de la racine, il s'y résout, et le garde-fou de chemin le
    laisserait passer. Le refus vient donc de la liste blanche, à la
    construction. L'erreur dérive de ValueError, donc reste non réessayable."""
    with pytest.raises(UnsafeDestinationError, match="plain identifiers"):
        EcmwfIfsRequest(parameters=(parametre,))


def test_le_plafond_de_volume_interrompt_et_supprime_l_artefact(tmp_path):
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",)),
        max_bytes=100,
        client_factory=_fabrique([], size=4096),
    )
    with pytest.raises(EcmwfIfsError, match="ceiling"):
        connecteur.fetch()

    assert list(tmp_path.iterdir()) == []


# --- Intégration, à la demande -------------------------------------------------


@pytest.mark.network
def test_telechargement_reel_de_messages_grib2(tmp_path):
    """Atteint le service réel. Lancer par `uv run pytest -m network`."""
    resultat = EcmwfIfsOpenDataConnector(tmp_path, EcmwfIfsRequest(step=0)).fetch()

    assert resultat.outcome == "success"
    assert resultat.retrieval is not None
    assert len(resultat.retrieval.artefacts) == 4
    for chemin in resultat.retrieval.artefacts:
        donnees = chemin.read_bytes()
        assert donnees[:4] == b"GRIB", f"{chemin.name} n'est pas un GRIB"
        assert donnees[7] == 2, "edition GRIB attendue : 2"
        assert struct.unpack(">Q", donnees[8:16])[0] == len(donnees)
        assert donnees[-4:] == b"7777"


@pytest.mark.network
def test_l_ensemble_porte_un_axe_de_membres_et_un_niveau_de_sol(tmp_path):
    """Confronte au service réel les deux inconnues de l'ouverture à l'ensemble.

    **Le `typeOfLevel` de `levtype=sol` n'est pas supposé.** `AGENTS.md`
    proscrit d'ajouter une entrée à `CF_VERTICAL` sur une déduction ; ce test
    la demande au producteur. `depthBelowLandLayer` y figure déjà, donc il
    passera si ECMWF emploie ce type — et désignera nommément le type à
    ajouter sinon, au lieu de laisser une variable sans référence verticale
    dont personne ne saurait dire si c'est un trou de table ou un choix.

    Le second point est l'axe des membres : `cfgrib` doit rendre `number`, et
    l'inventaire doit en tirer un compte.
    """
    cfgrib = pytest.importorskip("cfgrib")
    del cfgrib
    from x10_connectors.contract import inventory, output_contract
    from x10_connectors.grib2 import normalise, open_granule

    resultat = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(
            parameters=("2t",),
            stream="enfo",
            type="pf",
            levtype="sol",
            numbers=(1, 2),
            step=0,
        ),
    ).fetch()

    assert resultat.outcome == "success"
    assert resultat.retrieval is not None
    jeux = tuple(normalise(j) for j in open_granule(resultat.retrieval.artefacts[0]))
    contrat = output_contract(jeux)

    types_de_niveau = {f.grib.get("typeOfLevel") for f in contrat.variables.values()}
    inconnus = types_de_niveau - set(CF_VERTICAL) - set(WITHOUT_VERTICAL_REFERENCE)
    assert inconnus == set(), (
        f"Type(s) de niveau sans référence CF établie : {sorted(inconnus)}. "
        "Vérifier le nom standard CF correspondant, puis l'ajouter à "
        "CF_VERTICAL — jamais le deviner."
    )

    variables = inventory(contrat)
    assert {v.realizations for v in variables} == {2}


# --- Bascule d'origine ---------------------------------------------------------


class _ClientDefaillant:
    """Echoue sur certaines origines, reussit sur les autres."""

    tentatives: ClassVar[list[str]] = []
    en_panne: ClassVar[set[str]] = set()

    def __init__(self, source: str, **kwargs: Any) -> None:
        self.source = source
        self.kwargs = kwargs
        _ClientDefaillant.tentatives.append(source)

    def retrieve(self, request: dict[str, Any], target: str) -> None:
        if self.source in self.en_panne:
            raise ConnectionError(f"{self.source} ne repond pas")
        Path(target).write_bytes(message())

    def latest(self, request: dict[str, Any]) -> Any:
        return latest(request)


def _fabrique_defaillante(en_panne: set[str]):
    _ClientDefaillant.tentatives = []
    _ClientDefaillant.en_panne = en_panne

    def fabrique(**kwargs: Any) -> _ClientDefaillant:
        return _ClientDefaillant(**kwargs)

    return fabrique


def test_une_origine_inaccessible_entraine_un_repli(tmp_path):
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",), origins=("ecmwf", "aws", "google")),
        client_factory=_fabrique_defaillante({"ecmwf"}),
    )
    resultat = connecteur.fetch()

    assert _ClientDefaillant.tentatives == ["ecmwf", "aws"]
    assert resultat.outcome == "success"


def test_le_lignage_porte_l_origine_retenue_et_non_celle_demandee(tmp_path):
    resultat = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",), origins=("ecmwf", "aws")),
        client_factory=_fabrique_defaillante({"ecmwf"}),
    ).fetch()

    assert resultat.origin == "aws"
    assert resultat.retrieval is not None
    assert resultat.retrieval.origin == "aws"


def test_l_echec_de_toutes_les_origines_est_propage(tmp_path):
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",), origins=("ecmwf", "aws")),
        client_factory=_fabrique_defaillante({"ecmwf", "aws"}),
    )
    with pytest.raises(ConnectionError):
        connecteur.fetch()

    assert _ClientDefaillant.tentatives == ["ecmwf", "aws"]


def test_une_erreur_de_notre_fait_n_entraine_aucun_repli(tmp_path):
    """Le plafond de volume vaut pour toutes les origines : réessayer
    ailleurs téléchargerait la même donnée trop volumineuse."""
    connecteur = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",), origins=("ecmwf", "aws", "google")),
        max_bytes=100,
        client_factory=_fabrique_defaillante(set()),
    )
    with pytest.raises(EcmwfIfsError, match="ceiling"):
        connecteur.fetch()

    assert _ClientDefaillant.tentatives == ["ecmwf"], "aucun repli ne doit avoir lieu"


def test_un_fichier_partiel_ne_survit_pas_a_une_bascule(tmp_path):
    """Sans nettoyage, un artefact de l'origine en panne subsisterait."""
    EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t", "10u"), origins=("ecmwf", "aws")),
        client_factory=_fabrique_defaillante({"ecmwf"}),
    ).fetch()

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "ifs__0p25__2026-12-07T06-00-00Z__oper__fc__sfc__10u__0h.grib2",
        "ifs__0p25__2026-12-07T06-00-00Z__oper__fc__sfc__2t__0h.grib2",
    ]


# --- Réseau résolu une fois, nommé et vérifié --------------------------------


def test_sans_date_la_requete_n_envoie_pas_de_date_au_resolveur(tmp_path):
    """Sans `date`, le client officiel résout le dernier réseau ; avec
    `date=-1`, il prenait la veille à 00 UTC. Et sans `time`, il n'est pas
    restreint à une heure."""
    clients: list[_ClientSimule] = []
    EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique(clients)).fetch()

    [resolution] = clients[0].resolutions
    assert "date" not in resolution
    assert "time" not in resolution
    assert resolution["param"] == list(DEFAULT_PARAMETERS)


def test_une_heure_demandee_restreint_le_resolveur_a_cette_heure(tmp_path):
    clients: list[_ClientSimule] = []
    EcmwfIfsOpenDataConnector(
        tmp_path, EcmwfIfsRequest(time=12), client_factory=_fabrique(clients)
    ).fetch()

    assert clients[0].resolutions[0]["time"] == 12


def test_tous_les_parametres_viennent_du_meme_reseau(tmp_path):
    """Le réseau est résolu **une fois** : un réseau publié entre deux
    paramètres ne mélange pas deux exécutions dans une acquisition."""
    clients: list[_ClientSimule] = []
    EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique(clients)).fetch()

    assert len(clients[0].resolutions) == 1
    assert {(r["date"], r["time"]) for r in clients[0].requetes} == {(20261207, 6)}


def test_une_date_explicite_n_interroge_pas_le_resolveur(tmp_path):
    clients: list[_ClientSimule] = []
    EcmwfIfsOpenDataConnector(
        tmp_path, EcmwfIfsRequest(date=20261207, time=6), client_factory=_fabrique(clients)
    ).fetch()

    assert clients[0].resolutions == []
    assert {(r["date"], r["time"]) for r in clients[0].requetes} == {(20261207, 6)}


@pytest.mark.parametrize(
    ("kwargs", "motif"),
    [
        ({"date": -1, "time": 0}, "YYYYMMDD"),
        ({"date": 20261207}, "give time too"),
        ({"time": 3}, "run hour"),
        ({"date": 20261332, "time": 0}, "does not match|out of range|unconverted"),
    ],
)
def test_une_date_relative_ou_sans_heure_est_refusee(kwargs, motif):
    """`-1` désignait la veille à 00 UTC, pas le dernier réseau ; une date sans
    heure retombait en silence sur 00 UTC."""
    with pytest.raises(ValueError, match=motif):
        EcmwfIfsRequest(**kwargs)


def test_le_lignage_nomme_le_reseau_resolu_et_toute_la_requete(tmp_path):
    resultat = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(stream="enfo", type="pf", levtype="pl", numbers=(1, 2)),
        client_factory=_fabrique([]),
    ).fetch()

    assert resultat.retrieval is not None
    selection = resultat.retrieval.selection
    assert selection["run"] == "2026-12-07T06:00:00Z"
    assert selection["requested_date"] is None
    assert selection["requested_time"] is None
    assert selection["sent"] == {
        "date": 20261207,
        "time": 6,
        "step": 0,
        "stream": "enfo",
        "type": "pf",
        "levtype": "pl",
        "number": [1, 2],
        "param": list(DEFAULT_PARAMETERS),
        "model": "ifs",
        "resol": "0p25",
    }
    assert selection["origins"] == ["ecmwf"]


class _ClientAutreReseau(_ClientSimule):
    """Résout un réseau et en sert un autre — un miroir incohérent."""

    def retrieve(self, request: dict[str, Any], target: str) -> None:
        Path(target).write_bytes(message(datetime(2026, 12, 7, 0, tzinfo=UTC)))


def test_un_message_d_un_autre_reseau_est_refuse(tmp_path):
    """Le réseau se lit dans le fichier, section 1 ; il ne se croit pas sur
    la requête. Rien ne reste sous un nom qui annoncerait le mauvais."""
    with pytest.raises(EcmwfIfsError, match="2026-12-07T00-00-00Z"):
        EcmwfIfsOpenDataConnector(
            tmp_path,
            EcmwfIfsRequest(parameters=("2t",)),
            client_factory=lambda **kw: _ClientAutreReseau(**kw),
        ).fetch()
    assert list(tmp_path.iterdir()) == []


class _ClientSansReseau(_ClientDefaillant):
    """Sert tout fichier demandé, mais ne sait pas dire quel réseau est le dernier."""

    def retrieve(self, request: dict[str, Any], target: str) -> None:
        Path(target).write_bytes(message())

    def latest(self, request: dict[str, Any]) -> Any:
        if self.source in self.en_panne:
            raise ValueError("Cannot establish latest date")
        return latest(request)


def test_un_miroir_sans_reseau_resolu_passe_la_main(tmp_path):
    """Un miroir en retard ne porte pas encore le réseau : le client officiel
    lève `ValueError`, que la table des erreurs non réessayables arrêtait."""
    _fabrique_defaillante({"ecmwf"})
    resultat = EcmwfIfsOpenDataConnector(
        tmp_path,
        EcmwfIfsRequest(parameters=("2t",), origins=("ecmwf", "aws")),
        client_factory=lambda **kw: _ClientSansReseau(**kw),
    ).fetch()

    assert _ClientDefaillant.tentatives == ["ecmwf", "aws"]
    assert resultat.origin == "aws"


def test_deux_reseaux_ne_partagent_aucun_nom_de_granule(tmp_path):
    connecteur = EcmwfIfsOpenDataConnector(tmp_path, client_factory=_fabrique([]))
    autre = datetime(2026, 12, 7, 12, tzinfo=UTC)

    assert connecteur.granule_name("2t", RESEAU) != connecteur.granule_name("2t", autre)


def test_deux_ensembles_de_membres_distincts_ne_partagent_aucun_nom(tmp_path):
    """`1-7` se lirait aussi bien (1, 7) que 1 à 7 : proscrit."""

    def nom(membres: tuple[int, ...]) -> str:
        requete = EcmwfIfsRequest(stream="enfo", type="pf", numbers=membres)
        return EcmwfIfsOpenDataConnector(tmp_path, requete).granule_name("2t", RESEAU)

    assert nom((1, 7)) != nom(tuple(range(1, 8)))
    assert nom((1, 7)).endswith("__m1_7.grib2")
    assert nom(tuple(range(1, 8))).endswith("__m1to7.grib2")
    assert nom((3, 1, 2, 9)).endswith("__m1to3_9.grib2")


class _ClientQuiLache(_ClientSimule):
    """Sert le premier paramètre, lâche sur le second."""

    def retrieve(self, request: dict[str, Any], target: str) -> None:
        if request["param"] != "2t":
            raise ConnectionError("coupure")
        super().retrieve(request, target)


def test_l_echec_d_une_tentative_n_efface_pas_les_granules_d_une_autre_execution(tmp_path):
    """Le nettoyage visait `*-<échéance>h.grib2` : tous les paramètres de la
    même échéance, d'où qu'ils viennent. Il ne retire plus que ce que la
    tentative a créé."""
    autre = tmp_path / "ifs__0p25__2026-12-06T18-00-00Z__oper__fc__sfc__2t__0h.grib2"
    autre.write_bytes(message(datetime(2026, 12, 6, 18, tzinfo=UTC)))
    ancien = tmp_path / "2t-0h.grib2"
    ancien.write_bytes(b"granule d'une execution precedente")

    with pytest.raises(ConnectionError):
        EcmwfIfsOpenDataConnector(
            tmp_path,
            EcmwfIfsRequest(parameters=("2t", "10u"), origins=("ecmwf",)),
            client_factory=lambda **kw: _ClientQuiLache(**kw),
        ).fetch()

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([autre.name, ancien.name])


def test_reference_times_lit_chaque_message_d_un_fichier():
    autre = datetime(2026, 12, 7, 12, tzinfo=UTC)
    assert reference_times(message() + message(autre, size=64)) == (RESEAU, autre)


@pytest.mark.parametrize(
    "contenu",
    [b"GRIB" + bytes(1016) + b"7777", b"pas un grib", message()[:-10]],
)
def test_un_fichier_qui_n_est_pas_du_grib2_entier_est_refuse(contenu):
    with pytest.raises(EcmwfIfsError):
        reference_times(contenu)
