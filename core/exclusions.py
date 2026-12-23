"""Exclusion de secteurs entiers.

Volontairement distinct du scoring. Un malus déclasse — une exclusion fait
disparaître. Quand on ne veut pas d'un secteur, le voir en bas de liste ne
sert à rien, il doit sortir du digest.

Deux garde-fous de conception :

- l'exclusion porte sur le **champ entreprise** et sur le **code NAF**, jamais
  sur le texte de l'offre. Une annonce de développeur qui mentionne « secteur
  bancaire » parmi ses clients n'est pas une offre de banque ;
- le motif est **stocké**, la ligne n'est jamais supprimée. Retirer un secteur
  de `config.yaml` et relancer `rescore` les fait toutes revenir.

**Une seule dérogation au premier garde-fou : le courtage scolaire.** Une
école qui recrute « pour l'une de ses entreprises partenaires » ne porte pas
son statut dans sa raison sociale — AURLOM, Scholia, Wijin et l'ESG publiaient
57, 12, 3 et 10 offres sous quatre noms qu'aucune liste ne devinait, alors que
« CFA » figurait noir sur blanc dans leur description. Ces offres exigent de
s'inscrire chez elles, ce qui est sans objet quand on est déjà à SUPINFO.

La dérogation reste étroite : il faut **deux marqueurs simultanés**, l'un
scolaire et l'autre de courtage, dans l'en-tête de l'annonce. Une mention
isolée — « nos campus », « entreprises partenaires » — ne déclenche rien.
"""

from __future__ import annotations

import re

from .models import Job, compiler_motifs, normalize, normalize_intitule

# « Secteur : Programmation informatique (6201Z). » — écrit par le collecteur
# La Bonne Alternance, seule source à fournir le code d'activité.
_NAF = re.compile(r"\((\d{4}[A-Z])\)")

# Fenêtre de lecture pour le courtage scolaire. Mesuré sur les quatre cas
# réels : AURLOM annonce ses « 1 500 entreprises partenaires » au caractère
# 120, Scholia son CFA au caractère 4, Wijin son partenariat au caractère 30.
# La présentation ouvre l'annonce ; au-delà, on lit le poste, pas l'employeur.
ENTETE = 1500

# Stage, et rien d'autre, dans l'intitulé.
#
# 29 offres de la base portaient « Stage » en titre sans la moindre mention
# d'alternance — et occupaient les QUATRE premières places du digest (103,
# 97, 78, 70). Elles passaient parce que `est_alternance` fait confiance au
# `contract_type` de la source, et qu'Indeed y recopie « stage apprentissage
# contrat d'apprentissage » : le menu de filtres coché par l'employeur, pas
# une déclaration. Exactement le piège déjà documenté pour le formulaire
# d'alerte HelloWork, qui avait fait exclure ses 363 offres d'un coup.
#
# Leurs descriptions mentionnent bien « alternance », mais toujours comme une
# PERSPECTIVE : « à l'issue », « possibilité de continuer en », « stage M2
# suivi d'une alternance ». Chercher le mot dans le texte ne tranche donc
# rien — l'intitulé, lui, dit ce que l'employeur a mis au recrutement.
#
# Le titre qui annonce les deux (« Stage / Alternance ») ne déclenche pas :
# 33 offres sont dans ce cas, ce sont de vraies doubles opportunités.
_STAGE = re.compile(r"\b(?:stage|stagiaire|internship|intern)s?\b")
_ALTERNANCE = re.compile(
    r"\b(?:alternance|alternant\w*|apprenti(?!ssage)\w*"
    r"|contrat pro\w*|professionnalisation|work.study|apprenticeship"
    # « apprentissage » seul désigne aussi le machine learning (« Stage -
    # Reconstruction par apprentissage IA ») : il doit toucher « stage ».
    r"|contrat d apprentissage"
    r"|stages? (?:(?:ou|et|en) )*apprentissage"
    r"|apprentissage (?:(?:ou|et|en) )*stages?)\b")

# Déclaration EXPLICITE d'un type de contrat. Volontairement exigeante : le
# simple mot « CDI » dans une description ne prouve rien — « possibilité de CDI
# à l'issue de l'alternance » est un argument de vente, pas un type de contrat.
# Le libellé doit être explicite : « contrat » tout court déclencherait sur
# « à l'issue du contrat, un CDI vous sera proposé » — qui décrit justement
# une alternance avec perspective d'embauche, exactement ce qu'on veut garder.
_CONTRAT_DECLARE = re.compile(
    r"(?:type de contrat|nature du contrat|contrat propose|type d emploi"
    r"|type de poste|statut du poste)\s*:?\s*(?:un |une )?"
    r"(cdi|contrat a duree indeterminee|freelance|interim|portage salarial)"
    r"(?![a-z])"
    # Un CDI suivi des AUTRES types est une liste de choix, pas une
    # déclaration : c'est le menu déroulant d'un formulaire d'alerte. Cette
    # confusion avait fait exclure les 363 offres HelloWork d'un coup.
    r"(?!\s*(?:cdd|interim|stage|alternance|independant|franchise|associe))"
)


class Exclusions:
    def __init__(self, config: dict):
        bloc = config.get("exclusions", {})
        self.secteurs = {
            nom: compiler_motifs(motifs)
            for nom, motifs in (bloc.get("secteurs") or {}).items()
        }
        # Préfixes NAF : « 64 » couvre tout 64.xx (services financiers).
        self.naf = tuple(str(c) for c in (bloc.get("naf_exclus") or []))
        # Pays écartés, testés sur le lieu seul.
        self.pays = compiler_motifs(bloc.get("pays") or [])
        # Métiers écartés, testés sur l'intitulé seul.
        self.metiers = {
            nom: compiler_motifs(regle.get("motifs", []))
            for nom, regle in (bloc.get("metiers") or {}).items()
        }
        # Types de contrat écartés.
        contrats = bloc.get("contrats") or {}
        self.contrats = compiler_motifs(contrats.get("exclus") or [])
        self.stage_seul = bool(contrats.get("stage_sans_alternance", True))
        # Courtage scolaire : deux familles de marqueurs, exigées ensemble.
        courtage = bloc.get("courtage_ecole") or {}
        self.ecole_dit = compiler_motifs(courtage.get("marqueurs_ecole") or [])
        self.courtage_dit = compiler_motifs(courtage.get("marqueurs_courtage") or [])
        # Contre-exemples, prioritaires sur toute exclusion.
        self.exceptions = compiler_motifs(bloc.get("exceptions") or [])
        # `stage_seul` n'entre PAS dans ce calcul, comme `_CONTRAT_DECLARE`
        # plus bas : ce sont des règles codées en dur, actives par défaut,
        # mais qui ne doivent pas à elles seules réveiller un filtre qu'aucune
        # configuration n'a demandé. Sans config, on n'exclut rien.
        self.actif = bool(self.secteurs or self.naf or self.metiers
                          or self.contrats or self.ecole_dit or self.pays)

    def motif(self, job: Job) -> str:
        """Motif d'exclusion, ou chaîne vide si l'offre est conservée."""
        if not self.actif:
            return ""

        entreprise = normalize(job.company)

        # Une exception l'emporte sur tout le reste. Indispensable : les listes
        # sectorielles produisent inévitablement des faux positifs — « Banques
        # Alimentaires » n'est pas une banque, « Cegedim Assurances » édite du
        # logiciel POUR les assureurs sans en être un.
        if entreprise and self.exceptions and self.exceptions.search(entreprise):
            return ""

        if entreprise:
            for nom, regex in self.secteurs.items():
                if regex and regex.search(entreprise):
                    return nom

        if self.pays and self.pays.search(normalize(job.location)):
            return "hors de France"

        # Courtage scolaire. Lu sur l'EN-TÊTE seulement : la présentation de
        # l'école ouvre toujours l'annonce, alors que le bas de page charrie
        # des mentions légales et des listes de partenaires qui feraient
        # déclencher la règle à tort.
        if self.ecole_dit and self.courtage_dit:
            entete = normalize(job.description or "")[:ENTETE]
            if self.ecole_dit.search(entete) and self.courtage_dit.search(entete):
                return "ecoles (courtage)"

        # Métier et contrat se lisent dans l'intitulé. Sauté pour les posts de
        # fil et les entreprises du marché caché, dont le « titre » n'est pas
        # un intitulé de poste : l'exclusion s'y déclencherait au hasard.
        if job.titre_est_intitule:
            titre = normalize_intitule(job.title)
            for nom, regex in self.metiers.items():
                if regex and regex.search(titre):
                    return nom
            if self.contrats and self.contrats.search(titre):
                return "contrat hors alternance"
            if (self.stage_seul and _STAGE.search(titre)
                    and not _ALTERNANCE.search(titre)):
                return "stage (sans alternance)"

        # Type de contrat déclaré explicitement dans la description.
        declare = _CONTRAT_DECLARE.search(normalize(job.description or ""))
        if declare:
            return f"contrat {declare.group(1)[:24]}"

        if self.naf:
            trouve = _NAF.search(job.description or "")
            if trouve and trouve.group(1).startswith(self.naf):
                return f"NAF {trouve.group(1)}"

        return ""

    def appliquer(self, job: Job) -> Job:
        job.exclu = self.motif(job)
        return job
