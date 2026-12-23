"""How conftest shares the tests out among the machines of the CI."""
from pathlib import Path

import pytest
from conftest import LONG


@pytest.mark.parametrize("name", LONG)
def test_the_long_tests_are_still_called_that(name):
    """One that is renamed would go back among the others, and the CI would only be slower again."""
    file, _, test = name.partition("::")
    text = (Path(__file__).parent / file).read_text(encoding="utf-8")
    assert f"def {test.partition('[')[0].rstrip('*')}" in text
    assert "[" not in test or f'"{test.rstrip("]").rpartition("*")[2]}"' in text
