from ..impl import DTChecker, DTConfig, DTParser


def test_parser_default_config():
    # Test that parser adds the _ignore marker for stopwords
    parser = DTParser()

    string = "Text text \n >>> 1 + plt.xlim([1, 2])\n\n More text"
    examples = parser.get_examples(string)

    assert len(examples) == 1
    assert examples[0].source == "1 + plt.xlim([1, 2])\n"
    assert examples[0].want == "  # _ignore\n"


def test_parser_vanilla_config():
    # Test that no stopwords means no markers
    config = DTConfig()
    config.stopwords = set()
    parser = DTParser(config)

    string = "Text text \n >>> 1 + plt.xlim([1, 2])\n\n More text"
    examples = parser.get_examples(string)

    assert len(examples) == 1
    assert examples[0].source == "1 + plt.xlim([1, 2])\n"
    assert examples[0].want == ""


def test_config_nocopy():
    config = DTConfig()
    parser = DTParser(config)
    assert parser.config is config


def test_dtconfig_list_attributes():
    config = DTConfig()
    for attr in ('rndm_markers', 'stopwords', 'pseudocode', 'skiplist'):
        assert isinstance(getattr(config, attr), list)

    config.rndm_markers += ['# uninitialized']
    config.stopwords += ['my_stopword']
    config.pseudocode += ['my_pseudocode']
    config.skiplist += ['my_module.my_func']

    assert '# uninitialized' in config.rndm_markers
    assert 'my_stopword' in config.stopwords
    assert 'my_pseudocode' in config.pseudocode
    assert 'my_module.my_func' in config.skiplist

    parser = DTParser(config)
    examples = parser.get_examples(">>> x = 1  # uninitialized\n1\n")
    assert len(examples) == 1
    assert examples[0].want == "1\n  # _ignore\n"

    stop_examples = parser.get_examples(">>> my_stopword()\n1\n")
    assert stop_examples[0].want == "1\n  # _ignore\n"

    pseudo_examples = parser.get_examples(">>> my_pseudocode()\n")
    assert pseudo_examples[0].options != {}

    checker = DTChecker(config)
    assert checker.check_output("42  # uninitialized", "99", 0)
