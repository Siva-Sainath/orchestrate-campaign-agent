from pathlib import Path

import pytest
from perturb import VARIANTS, Variant, build, score


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.name)
def test_every_sample_gets_the_expected_verdict(variant: Variant, tmp_path: Path) -> None:
    right, total = score(variant, build(variant, tmp_path))
    assert right == total
