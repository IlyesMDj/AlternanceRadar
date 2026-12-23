"""Ciblage — les faux positifs relevés dans le haut du digest le 23/12/2026.

Chaque cas est une offre réelle de la base, pas un exemple inventé. La
configuration testée est celle qui est LIVRÉE (`config.example.yaml`) : les
défauts venaient autant des motifs que du code.
"""

from pathlib import Path

import pytest
import yaml

from core.classify import annotate
from core.exclusions import Exclusions
from core.models import Job
from core.score import Scorer

CFG = yaml.safe_load((Path(__file__).resolve().parent.parent
                      / "config.example.yaml").read_text(encoding="utf-8"))
SCORER, EXCLUSIONS = Scorer(CFG), Exclusions(CFG)


def _job(titre, description="", company="Orange", **kw) -> Job:
    return Job(source="test", external_id="1", title=titre, company=company,
               location="Paris", url="", description=description, **kw)


def _score(titre, description="", **kw) -> Job:
    return SCORER.score(annotate(_job(titre, description, **kw)))


# --- intitulé : quatre niveaux -------------------------------------------

@pytest.mark.parametrize("titre", [
    "Alternance Développeur Full Stack H/F",
    "Alternant(e) DevSecOps / Platform Engineer (H/F)",
    "Ingénieur Développement Logiciel H/F - Alternance",
    "Alternant(e) - Ingénieur développement Android/IA (h/f)",
    "Développeur Salesforce - Alternance H/F",
    "Site Reliability Engineer Apprentice (1+ years)",
    "Blazor UI Developer Apprentice",
])
def test_un_poste_de_developpement_a_le_bonus_plein(titre):
    assert "+20 poste technique" in _score(titre).score_detail


@pytest.mark.parametrize("titre", [
    "Ingénieur cybersécurité (H/F) ALTERNANCE",
    "Alternance - Ingénieur Systèmes & Réseaux F/H",
    "Alternance - Ingénieur Réseaux & Télécom (H/F)",
    "Alternance IS (Système d'information)",
    "Alternance Support informatique",
    "Alternance Testeur QA H/F",
    "Alternance - AI Agent Builder",
])
def test_un_metier_voisin_n_est_ni_porte_ni_enterre(titre):
    detail = _score(titre).score_detail
    assert "+5 métier informatique voisin" in detail
    assert "sans rapport" not in detail


@pytest.mark.parametrize("titre", [
    "Apprenti(e) CAP Boucher - Alternance F/H",
    "Alternant(e) Haies & Paysage – 12 mois renouvelable (Sept. 2026)",
    "Alternant Monteur Fraiseur H/F",
    "Caviste (F/H) en alternance",
])
def test_un_intitule_sans_rapport_est_declasse(titre):
    """Ni cible ni hors cible : il gardait tous les points de sa
    description, et un CAP boucher sortait à 20."""
    assert _score(titre, "Contrat de 2 ans, télétravail.").score < 0


@pytest.mark.parametrize("titre", [
    "ALTERNANCE - Acheteur junior H/F",
    "Alternant Category Manager informatiques & gaming (F/H)",
    "Sales Performance Analyst- Alternance (F/H/X)",
    "Apprenti(e) Purchasing Performance and Reporting Analyst",
    "Ingénieur R&D Matériaux & Développement Durable (H/F) - Alternance",
    "Alternance - Business Développement Drive - Septembre 2026",
    "Rédacteur Web SEO (H/F) - Alternance",
    "Chef.fe de projet UX Junior - Alternance (H/F)",
    "Alternance (12 mois) - Chef(fe) de projet transverse",
])
def test_les_metiers_commerciaux_sont_hors_cible(titre):
    assert "⚠ hors cible" in _score(titre).tags


def test_un_post_de_fil_n_est_pas_declasse_faute_d_intitule():
    job = _score("Bonjour à tous, on recrute en alternance",
                 titre_est_intitule=False)
    assert "sans rapport" not in job.score_detail


# --- secteur NAF ----------------------------------------------------------

def test_le_bonus_naf_exige_la_ligne_secteur():
    """« traitement de données » dans le corps donnait +25 à un poste de
    vente : 9 offres l'avaient, aucune ne portait de code NAF."""
    faux = _score("Alternance Développeur", "Outils de traitement de données.")
    vrai = _score("Alternance Développeur",
                  "Secteur : Programmation informatique (6201Z).")
    assert "NAF" not in faux.score_detail
    assert "+25 secteur informatique (NAF)" in vrai.score_detail


# --- séniorité ------------------------------------------------------------

@pytest.mark.parametrize("texte", [
    "Vous serez encadré par un développeur senior.",
    "Aux côtés du lead développeur de l'équipe.",
    "Génération de leads qualifiés.",
])
def test_etre_encadre_par_un_senior_n_est_pas_un_defaut(texte):
    assert "senior" not in _score("Alternance Développeur", texte).score_detail


@pytest.mark.parametrize("titre, texte", [
    ("Développeur sénior Java/AWS H/F", ""),
    ("Tech Lead Java Angular (H/F)", ""),
    ("Alternance Développeur", "Vous avez 5 ans d'expérience."),
])
def test_une_vraie_exigence_de_seniorite_reste_penalisee(titre, texte):
    assert "-20 expérience senior" in _score(titre, texte).score_detail


# --- niveau et mobile -----------------------------------------------------

@pytest.mark.parametrize("texte", ["Vous préparez un Master 1.",
                                   "Niveau Bac+4 à Bac+5."])
def test_le_niveau_m1_ne_compte_qu_une_fois(texte):
    detail = _score("Alternance Développeur", texte).score_detail
    assert detail.count("M1") == 1


def test_mobile_seul_n_est_pas_du_developpement_mobile():
    """34 offres sur 56 devaient leur +12 à « antennes mobiles », « push
    mobile » ou « architectures web, mobile » du boniment."""
    assert "mobile" not in _score("Alternance Développeur",
                                  "Gestion des antennes mobiles.").tags
    for texte in ("Développement d'applications mobiles.", "Stack Flutter."):
        assert "mobile" in _score("Alternance Développeur", texte).tags


# --- alternance citée comme expérience ------------------------------------

@pytest.mark.parametrize("texte", [
    "Justifier d'une expérience de 5 ans hors alternance.",
    "8 ans d'expérience minimum, hors stage et alternance.",
    "Une première expérience (stage, alternance ou CDI) en développement.",
    "1 à 3 ans d'expérience (alternance incluse).",
])
def test_l_alternance_comme_experience_n_est_pas_un_contrat(texte):
    assert not annotate(_job("Développeur Java", texte)).is_alternance


@pytest.mark.parametrize("texte", [
    "Nous recherchons un profil en CDI ou alternance.",
    "Première expérience appréciée. Poste en alternance de 12 mois.",
    "En recherche d'une alternance d'un an.",
])
def test_une_vraie_alternance_reste_reconnue(texte):
    assert annotate(_job("Développeur Java", texte)).is_alternance


# --- exclusions -----------------------------------------------------------

@pytest.mark.parametrize("titre, company", [
    ("Opérateur de chatbots IA", "Anope IRC Services"),
    ("Vérificateur de réponses IA", "Fredunzel"),
    ("analystes de données IA", "Jens Glessing Fotografie"),
    ("(Paris) Formation Développeur Web et Web Mobile", "Dawan"),
    ("Développeur Full Stack (H/F) – Alternance Bac+3", "Coda (France)"),
])
def test_annonces_factices_et_formations_exclues(titre, company):
    assert EXCLUSIONS.motif(_job(titre, company=company))


# --- fuites relevées dans la collecte du 23/12/2026 ----------------------

@pytest.mark.parametrize("titre", [
    "Offre de stage (6 mois) : Développeur·se data et algorithmes "
    "d’apprentissage adaptatif (EdTech)",
    "STAGE - Ingénieur.e Recherche - Apprentissage de représentations pour "
    "la géométrie des réseaux vasculaires (F/H)",
    "STAGE - Reconstruction par apprentissage IA d une programmation (F/H)",
])
def test_apprentissage_au_sens_apprendre_ne_sauve_pas_un_stage(titre):
    assert EXCLUSIONS.motif(_job(titre)) == "stage (sans alternance)"


@pytest.mark.parametrize("titre", [
    "Stage / Apprentissage - Développeur Python",
    "Développeur Python en apprentissage ou stage",
    "Stage/Alternance - Développement Fullstack Angular",
])
def test_stage_ou_alternance_au_choix_reste_visible(titre):
    assert EXCLUSIONS.motif(_job(titre)) == ""


@pytest.mark.parametrize("lieu", ["England", "Cambridge, England",
                                  "Edinburgh, Scotland", "Swansea, Wales",
                                  "Canada", "Luxembourg"])
def test_une_offre_a_l_etranger_est_exclue(lieu):
    job = _job("Software Engineer Apprentice")
    job.location = lieu
    assert EXCLUSIONS.motif(job) == "hors de France"


@pytest.mark.parametrize("lieu", ["", "Paris", "98000 Monaco",
                                  "Lille - 59", "Vélizy-Villacoublay (78)"])
def test_une_offre_en_france_ou_sans_lieu_reste_visible(lieu):
    job = _job("Alternance Développeur")
    job.location = lieu
    assert EXCLUSIONS.motif(job) == ""


@pytest.mark.parametrize("company, attendu", [
    ("Academie de Renforcement des Competences et du Savoir", "ecoles"),
    ("Ef2c", "ecoles"),
    ("Rectorat de L'academie de Lille", ""),
])
def test_un_cfa_est_exclu_mais_pas_un_rectorat(company, attendu):
    assert EXCLUSIONS.motif(_job("Développeur Web H/F", company=company)) == attendu
