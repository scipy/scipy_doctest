import doctest
import io
from collections import namedtuple

import numpy.ma as ma
import pytest

from .. import DebugDTRunner, DTChecker, DTConfig, DTFinder, DTRunner
from ..impl import try_convert_namedtuple
from . import failure_cases as module
from . import finder_cases as finder_module
from . import module_cases

### Smoke test DTRunner methods. Mainly to check that they are runnable.

def test_single_failure():
    finder = DTFinder()
    tests = finder.find(module.func9)
    runner = DTRunner(verbose=False)
    stream = io.StringIO()
    for test in tests:
        runner.run(test, out=stream.write)

    stream.seek(0)
    output = stream.read()
    assert output.startswith('\n func9\n -----\n')


def test_exception():
    finder = DTFinder()
    tests = finder.find(module.func10)
    runner = DTRunner(verbose=False)
    stream = io.StringIO()
    for test in tests:
        runner.run(test, out=stream.write)

    stream.seek(0)
    output = stream.read()
    assert output.startswith('\n func10\n ------\n')


def test_get_history():
    finder = DTFinder()
    tests = finder.find(finder_module)
    runner = DTRunner(verbose=False)
    for test in tests:
        runner.run(test)

    dct = runner.get_history()
    assert len(dct) == 7


class TestDebugDTRunner:
    def test_debug_runner_failure(self):
        finder = DTFinder()
        tests = finder.find(module.func9)
        runner = DebugDTRunner(verbose=False)

        with pytest.raises(doctest.DocTestFailure) as exc:
            for t in tests:
                runner.run(t)

        # pytest wraps the original exception, unwrap it
        orig_exception = exc.value

        # DocTestFailure carries the doctest and the run result
        assert orig_exception.test is tests[0]
        assert orig_exception.test.name == 'func9'
        assert orig_exception.got == 'array([1, 2, 3])\n'
        assert orig_exception.example.want == 'array([2, 3, 4])\n'

    def test_debug_runner_exception(self):
        finder = DTFinder()
        tests = finder.find(module.func10)
        runner = DebugDTRunner(verbose=False)

        with pytest.raises(doctest.UnexpectedException) as exc:
            for t in tests:
                runner.run(t)
        orig_exception = exc.value

        # exception carries the original test
        assert orig_exception.test is tests[0]


class VanillaOutputChecker(doctest.OutputChecker):
    """doctest.OutputChecker to drop in for DTChecker.

    LSP break: OutputChecker does not have __init__,
    here we add it to agree with DTChecker.
    """
    def __init__(self, config):
        pass

class TestCheckerDropIn:
    """Test DTChecker and vanilla doctest OutputChecker being drop-in replacements.
    """
    def test_vanilla_checker(self):
        config = DTConfig(CheckerKlass=VanillaOutputChecker)
        runner = DebugDTRunner(config=config)
        tests = DTFinder().find(module_cases.func)

        with pytest.raises(doctest.DocTestFailure):
            for t in tests:
                runner.run(t)


def test_try_convert_namedtuple():
    assert try_convert_namedtuple("MoodResult(statistic=10, pvalue=0.1)") == "(10, 0.1)"
    assert try_convert_namedtuple("Single(val=42)") == "(42,)"
    assert try_convert_namedtuple("Single(val=42,)") == "(42,)"
    assert (
        try_convert_namedtuple("DescribeResult(nobs=10, minmax=(0, 9), mean=4.5)")
        == "(10, (0, 9), 4.5)"
    )
    assert try_convert_namedtuple("Res(a=(1,), b=((2, 3), (4,)))") == (
        "((1,), ((2, 3), (4,)))"
    )
    assert try_convert_namedtuple("dict(a=1, b=2)") == "dict(a=1, b=2)"
    assert try_convert_namedtuple("x = 1") == "x = 1"
    assert try_convert_namedtuple(
        "Outer(a=1.0, b=Inner(x=0.5, y=masked_array(data=[1.0, nan], "
        "mask=[False, True], fill_value=1e+20)))"
    ) == (
        "(1.0, (0.5, masked_array(data=[1.0, nan], "
        "mask=[False, True], fill_value=1e+20)))"
    )


def test_masked_array_in_namedtuple_checker():
    checker = DTChecker()
    Data = namedtuple('Data', ['student', 'scores'])
    x = ma.array([1.0 / 3, 2.0 / 3, -10.0, 52.0], mask=[0, 0, 1, 0])
    got = repr(Data(student='Rose', scores=x))

    want_ok = (
        "Data(student='Rose',\n"
        "     scores=masked_array(data=[0.333, 0.667, --, 52.],\n"
        "                         mask=[False, False, True, False],\n"
        "                   fill_value=1e+20))"
    )
    assert checker.check_output(want_ok, got, 0)

    want_bad = (
        "Data(student='Rose',\n"
        "     scores=masked_array(data=[0.999, 0.667, --, 52.],\n"
        "                         mask=[False, False, True, False],\n"
        "                   fill_value=1e+20))"
    )
    assert not checker.check_output(want_bad, got, 0)
