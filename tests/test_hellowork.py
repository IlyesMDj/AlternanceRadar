"""HelloWork : une annonce anonyme ne prend pas son titre pour employeur."""

import pytest

from collectors.hellowork import _parse_cartes

CARTE = """<div><div data-cy="serpCard">
<a data-cy="offerTitle" href="/fr-fr/emplois/123.html" title="{title}">
<p>Développeur Salesforce - Alternance H/F</p></a></div></div>"""


@pytest.mark.parametrize("title, attendu", [
    ("Développeur Salesforce - Alternance H/F -", ""),
    ("Développeur Salesforce - Alternance H/F - Talan", "Talan"),
])
def test_entreprise_lue_dans_l_attribut_title(title, attendu):
    assert _parse_cartes(CARTE.format(title=title), 14)[0].company == attendu
