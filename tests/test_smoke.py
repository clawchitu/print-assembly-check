import build123d

import pac


def test_package_imports_with_pinned_cad_kernel():
    assert pac.__version__
    assert build123d.__version__ == "0.14.0"
