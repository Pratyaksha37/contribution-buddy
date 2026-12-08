import yaml


def test_reads_yaml():
    assert yaml.safe_load("a: 1") == {"a": 1}
