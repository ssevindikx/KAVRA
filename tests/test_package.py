import kavra


def test_package_imports_and_has_version():
    assert isinstance(kavra.__version__, str)
