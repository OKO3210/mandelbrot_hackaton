import pytest

from backend.config import CORRESPONDANCES, REFERENTIEL
from backend.question_referentiel.ingestion.correspondances import lire_correspondances


@pytest.fixture(scope="session")
def correspondances():
    return lire_correspondances(CORRESPONDANCES)


@pytest.fixture(scope="session")
def referentiel():
    return REFERENTIEL
