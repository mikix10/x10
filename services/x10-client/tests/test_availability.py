"""Ce que le trafic deja passe dit d'une source, et ce qu'il ne dit pas.

Aucun de ces tests n'ouvre de connexion, et l'un d'eux le verifie plutot que
de l'affirmer : c'est le trait principal du module.

**Les deux formes de journal sont eprouvees cote a cote** : l'ancien fichier
en ajout, et un objet par execution. La premiere n'est plus ecrite depuis le
30/11/2026, mais des dossiers d'etat en portent, et un historique qui
cesserait d'etre lu disparaitrait sans bruit du constat.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from x10_client import Availability, journal, observe

from x10_storage import FileSystemStorage, StorageAdapter


def _magasin(tmp_path) -> StorageAdapter:
    return FileSystemStorage(tmp_path)


def _write_legacy(storage: StorageAdapter, lines: list[dict[str, Any]]) -> None:
    """L'ancien journal : une ligne JSON par execution, dans un seul objet."""
    storage.put(
        journal.LEGACY_KEY,
        ("\n".join(json.dumps(x) for x in lines) + "\n").encode("utf-8"),
    )


def _write_record(storage: StorageAdapter, run_id: str, line: dict[str, Any]) -> None:
    """La forme en vigueur : un objet par execution."""
    journal.write(storage, datetime.now(UTC), run_id, json.dumps(line))


def _journal_line(
    source: str, outcome: str, duration_ns: int, size_bytes: int, offset_h: int = 0
) -> dict[str, Any]:
    timestamp = datetime.now(UTC) - timedelta(hours=offset_h)
    return {
        "source": source,
        "finished_at": timestamp.isoformat(),
        "acquisition": {
            "outcome": outcome,
            "duration_ns": duration_ns,
            "bytes_downloaded": size_bytes,
        },
    }


def test_sans_historique_on_ne_constate_rien(tmp_path):
    assert observe(_magasin(tmp_path)) == ()


def test_le_taux_est_none_et_non_zero_quand_rien_n_est_observe():
    """Zéro ferait passer une absence de mesure pour un échec complet — le
    genre de silence que X10 traque ailleurs."""
    empty = Availability(
        source="s",
        runs=0,
        successes=0,
        usable=0,
        last_run=None,
        median_duration_ms=None,
        bytes_total=0,
    )
    assert empty.success_rate is None
    assert empty.usable_rate is None


def test_le_constat_se_deduit_du_trafic_deja_passe(tmp_path):
    storage = _magasin(tmp_path)
    _write_legacy(
        storage,
        [
            _journal_line("arome", "success", 2_000_000, 1000, offset_h=2),
            _journal_line("arome", "failure", 4_000_000, 0, offset_h=1),
            _journal_line("arome", "success", 6_000_000, 2000, offset_h=0),
        ],
    )
    (availability,) = observe(storage)
    assert availability.source == "arome"
    assert availability.runs == 3
    assert availability.successes == 2
    assert availability.success_rate == pytest.approx(2 / 3)
    assert availability.median_duration_ms == pytest.approx(4.0)
    assert availability.bytes_total == 3000


def test_les_sources_sont_distinguees(tmp_path):
    storage = _magasin(tmp_path)
    _write_legacy(
        storage, [_journal_line("arome", "success", 1, 1), _journal_line("ifs", "failure", 1, 0)]
    )
    assert [c.source for c in observe(storage)] == ["arome", "ifs"]
    assert [c.source for c in observe(storage, "ifs")] == ["ifs"]


def test_une_ligne_tronquee_ne_perd_pas_l_historique(tmp_path):
    """Une écriture interrompue laisse une ligne incomplète. La rejeter avec
    tout le fichier coûterait plus que de la passer — et la forme par objet
    supprime le cas pour les exécutions suivantes."""
    storage = _magasin(tmp_path)
    truncated = '{"source": "aro'
    storage.put(
        journal.LEGACY_KEY,
        (json.dumps(_journal_line("arome", "success", 1, 10)) + "\n" + truncated + "\n").encode(
            "utf-8"
        ),
    )
    (availability,) = observe(storage)
    assert availability.runs == 1


def test_une_ligne_illisible_est_nommee_et_non_avalee(tmp_path):
    """L'écarter du constat est juste ; ne pas le dire ferait passer un trou
    pour une absence de trafic."""
    storage = _magasin(tmp_path)
    storage.put(journal.LEGACY_KEY, b'{"source": "arome", "finished_at": "x"}\n{"tronq\n')
    assert journal.read(storage).unreadable == (f"{journal.LEGACY_KEY}:2",)


def test_constater_n_emet_aucune_requete(tmp_path, monkeypatch):
    """Le trait principal du module, vérifié plutôt qu'affirmé."""
    import socket

    def forbidden(*_args, **_kwargs):
        raise AssertionError("observe() a tenté d'ouvrir une connexion")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    storage = _magasin(tmp_path)
    _write_legacy(storage, [_journal_line("arome", "success", 1, 10)])
    assert observe(storage)[0].runs == 1


def test_une_ligne_vide_est_passee_sans_bruit(tmp_path):
    """Un journal en ajout finit souvent par un saut de ligne, et un fichier
    recopié en gagne parfois un second."""
    storage = _magasin(tmp_path)
    storage.put(
        journal.LEGACY_KEY,
        (json.dumps(_journal_line("arome", "success", 1, 10)) + "\n\n   \n").encode("utf-8"),
    )
    (availability,) = observe(storage)
    assert availability.runs == 1


# --- La forme en vigueur : un objet par execution -----------------------------


def test_un_objet_par_execution_nourrit_le_constat(tmp_path):
    storage = _magasin(tmp_path)
    _write_record(storage, "r1", _journal_line("arome", "success", 1_000_000, 500))
    _write_record(storage, "r2", _journal_line("arome", "failure", 3_000_000, 0))

    (availability,) = observe(storage)
    assert availability.runs == 2
    assert availability.successes == 1


def test_l_ancien_fichier_et_les_objets_se_cumulent(tmp_path):
    """Un dossier d'état antérieur au 30/11/2026 continue de compter."""
    storage = _magasin(tmp_path)
    _write_legacy(storage, [_journal_line("arome", "success", 1, 10)])
    _write_record(storage, "r1", _journal_line("arome", "success", 1, 20))

    (availability,) = observe(storage)
    assert availability.runs == 2
    assert availability.bytes_total == 30


def test_un_objet_illisible_est_nomme_et_les_autres_restent(tmp_path):
    storage = _magasin(tmp_path)
    _write_record(storage, "r1", _journal_line("arome", "success", 1, 10))
    cle = journal.record_key(datetime.now(UTC), "r2")
    storage.put(cle, b"{ceci n'est pas du JSON")

    read = journal.read(storage)
    assert read.unreadable == (cle,)
    assert len(read.entries) == 1


def test_deux_executions_simultanees_ne_s_effacent_pas(tmp_path):
    """Ce que la forme en ajout ne pouvait pas tenir sur un magasin d'objets.

    Deux clés distinctes, donc deux écritures entières. Y faire grossir un
    objet unique aurait produit un journal où la seconde efface la première,
    sans erreur et avec une taille plausible.
    """
    storage = _magasin(tmp_path)
    instant = datetime.now(UTC)
    journal.write(storage, instant, "r1", json.dumps(_journal_line("arome", "success", 1, 10)))
    journal.write(storage, instant, "r2", json.dumps(_journal_line("arome", "success", 1, 10)))

    assert len(storage.keys(journal.PREFIX)) == 2
    assert observe(storage)[0].runs == 2
