"""Collecte parallèle : une source lente ou en panne n'arrête pas les autres."""

import argparse
import threading

from core.models import Job
from core.store import Store
import main


def _enregistre(source):
    def fn(args, cfg, store):
        store.upsert(Job(source=source, external_id="1",
                         title=f"Alternance Dev {source}", company="Orange",
                         location="Paris", url="", is_alternance=True))
    return fn


def test_les_sources_tournent_en_meme_temps(tmp_path):
    """Chacune attend l'autre : en séquentiel, la barrière expirerait."""
    barriere = threading.Barrier(2, timeout=5)

    def source(args, cfg, store):
        barriere.wait()

    echecs = main.collecter_en_parallele(
        {"a": source, "b": source}, argparse.Namespace(), {}, tmp_path / "t.db")
    assert echecs == []


def test_une_panne_n_emporte_pas_les_autres(tmp_path):
    def casse(args, cfg, store):
        raise RuntimeError("site en panne")

    chemin = tmp_path / "t.db"
    echecs = main.collecter_en_parallele(
        {"a": _enregistre("a"), "casse": casse, "b": _enregistre("b")},
        argparse.Namespace(), {}, chemin)
    assert echecs == ["casse"]
    store = Store(chemin)
    assert store.stats()["total"] == 2
    store.close()


def test_les_ecritures_concurrentes_ne_se_perdent_pas(tmp_path):
    def cinquante(source):
        def fn(args, cfg, store):
            for i in range(50):
                store.upsert(Job(source=source, external_id=str(i),
                                 title=f"Alternance Dev {source} {i}",
                                 company="Orange", location="Paris", url=""))
        return fn

    chemin = tmp_path / "t.db"
    noms = [f"s{i}" for i in range(10)]
    assert main.collecter_en_parallele(
        {n: cinquante(n) for n in noms}, argparse.Namespace(), {}, chemin) == []
    store = Store(chemin)
    assert store.stats()["total"] == 500
    store.close()


def test_linkedin_n_ouvre_pas_les_fiches_hors_alternance(tmp_path, monkeypatch):
    """Des fiches demandées 3 s chacune, pour être écartées juste après."""
    ouvertes = []

    class Faux:
        requetes = 0

        def __init__(self, **kw): pass

        def rechercher(self, *a, **kw):
            return [Job(source="linkedin", external_id=str(i), title=t,
                        company="Orange", location="Paris", url="")
                    for i, t in enumerate(("Alternance Développeur",
                                           "Ingénieur DevOps Confirmé"))]

        def detail(self, job):
            ouvertes.append(job.title)
            job.description = "Python " * 50
            return job, None

        def close(self): pass

    monkeypatch.setattr(main, "LinkedInGuest", Faux)
    store = Store(tmp_path / "t.db")
    cfg = {"recherche": {"mots_cles": ["x"], "lieux": ["France"]}}
    main.cmd_collect(argparse.Namespace(limite_requetes=0, max_details=0),
                     cfg, store)
    assert ouvertes == ["Alternance Développeur"]
    assert store.stats()["total"] == 1
    store.close()
