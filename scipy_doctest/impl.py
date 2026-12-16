import ast
import builtins
import io
import re
import tokenize
import warnings
import inspect
import doctest
import operator
from doctest import NORMALIZE_WHITESPACE, ELLIPSIS, IGNORE_EXCEPTION_DETAIL
from itertools import zip_longest
from sys import version_info

import numpy as np

from . import util

# Register the optionflag to skip whole blocks, i.e.
# sequences of Examples without an intervening text.
SKIPBLOCK = doctest.register_optionflag('SKIPBLOCK')


class DTConfig:
    """A bag class to collect various configuration bits.

    If an attribute is None, helpful defaults are subsituted. If defaults
    are not sufficient, users should create an instance of this class,
    override the desired attributes and pass the instance to `testmod`.

    Attributes
    ----------
    default_namespace : dict
        The namespace to run examples in.
    check_namespace : dict
        The namespace to do checks in.
    rndm_markers : set
        Additional directives which act like `# doctest: + SKIP`.
    atol : float
    rtol : float
        Absolute and relative tolerances to check doctest examples with.
        Specifically, the check is ``np.allclose(want, got, atol=atol, rtol=rtol)``
    strict_check : bool
       Whether to check that dtypes match or rely on the lax definition of
       equality of numpy objects. For instance, `3 == np.float64(3)`, but
       dtypes do not match.
       Default is False.
    optionflags : int
        doctest optionflags
        Default is ``NORMALIZE_WHITESPACE | ELLIPSIS | IGNORE_EXCEPTION_DETAIL``
    stopwords : set
        If an example contains any of these stopwords, do not check the output
        (but do check that the source is valid python).
    pseudocode : list
        List of strings. If an example contains any of these substrings, it
        is not doctested at all. This is similar to the ``# doctest +SKIP``
        directive. Typical candidates for this list are pseudocode blocks
        ``>>> from example import some_function`` or some such.
    skiplist : set
        A list of names of objects whose docstrings are known to fail doctesting
        and we like to keep it that way.
    user_context_mgr
        A context manager to run tests in. Is entered for each DocTest
        (for API docs, this is typically a single docstring). The operation is
        roughly

        >>> for test in tests:
        ...     with user_context(test):
        ...         runner.run(test)

        Default is a noop.
    local_resources: dict
        If a test needs some local files, list them here. The format is
        ``{test.name : list-of-files}``
        File paths are relative to path of ``test.filename``.
    parse_namedtuples : bool
        Whether to compare e.g. ``TTestResult(pvalue=0.9, statistic=42)``
        literally or extract the numbers and compare the tuple ``(0.9, 42)``.
        Default is True.
    nameerror_after_exception : bool
        If an example fails, next examples in the same test may raise spurious
        NameErrors. Set to True if you want to see these, or if your test
        is actually expected to raise NameErrors.
        Default is False.
    pytest_extra_ignore : list
        A list of names/modules to ignore when run under pytest plugin. This is
        equivalent to using ``--ignore=...`` cmdline switch.
    pytest_extra_skip : dict
        Names/modules to skip when run under pytest plugin. This is
        equivalent to decorating the doctest with `@pytest.mark.skip` or adding
        `# doctest: + SKIP` to its examples.
        Each key is a doctest name to skip, and the corresponding value is
        a string. If not empty, the string value is used as the skip reason.
    pytest_extra_xfail : dict
        Names/modules to xfail when run under pytest plugin. This is
        equivalent to decorating the doctest with `@pytest.mark.xfail` or
        adding `# may vary` to the outputs of all examples.
        Each key is a doctest name to skip, and the corresponding value is
        a string. If not empty, the string value is used as the skip reason.
    pytest_extra_requires : dict
        Paths or functions to conditionally ignore unless requirements are met.
        The format is ``{path/or/glob/pattern: requirement(s), full.func.name: requirement(s)}``,
        where the values are PEP 508 dependency specifiers. If a requirement is not met,
        the behavior is equivalent to using the ``--ignore=...`` command line switch for
        paths, and to using a `pytest_extra_skip` for function names.
    CheckerKlass : object, optional
        The class for the Checker object. Must mimic the ``DTChecker`` API:
        subclass the `doctest.OutputChecker` and make the constructor signature
        read ``__init__(self, config=None)``, where `config` is a ``DTConfig``
        instance.
        This class will be instantiated by ``DTRunner``.
        Defaults to `DTChecker`.

    """
    def __init__(self, *, # DTChecker configuration
                          CheckerKlass=None,
                          default_namespace=None,
                          check_namespace=None,
                          rndm_markers=None,
                          atol=1e-8,
                          rtol=1e-2,
                          strict_check=False,
                          # DTRunner configuration
                          optionflags=None,
                          # DTFinder/DTParser configuration
                          stopwords=None,
                          pseudocode=None,
                          skiplist=None,
                          # Additional user configuration
                          user_context_mgr=None,
                          local_resources=None,
                          # Obscure switches
                          parse_namedtuples=True,  # Checker
                          nameerror_after_exception=False,  # Runner
                          # plugin
                          pytest_extra_ignore=None,
                          pytest_extra_skip=None,
                          pytest_extra_xfail=None,
                          pytest_extra_requires=None,
    ):
        ### DTChecker configuration ###
        self.CheckerKlass = CheckerKlass or DTChecker

        # The namespace to run examples in
        self.default_namespace = default_namespace or {}

        # The namespace to do checks in
        if check_namespace is None:
            check_namespace = {
                  'np': np,
                  'assert_allclose': np.testing.assert_allclose,
                  'assert_equal': np.testing.assert_equal,
                  # recognize numpy repr's
                  'array': np.array,
                  'matrix': np.matrix,
                  'masked_array': np.ma.masked_array,
                  'int64': np.int64,
                  'uint64': np.uint64,
                  'int32': np.int32,
                  'uint32': np.uint32,
                  'int16': np.int16,
                  'uint16': np.uint16,
                  'int8': np.int8,
                  'uint8': np.uint8,
                  'float32': np.float32,
                  'float64': np.float64,
                  'dtype': np.dtype,
                  'nan': np.nan,
                  'nanj': np.complex128(1j*np.nan),
                  'infj': complex(0, np.inf),
                  'NaN': np.nan,
                  'inf': np.inf,
                  'Inf': np.inf, }
            self.check_namespace = check_namespace

        # Additional directives which act like `# doctest: + SKIP`
        if rndm_markers is None:
            rndm_markers = {'# random', '# Random',
                            '#random', '#Random',
                            "# may vary"}
        self.rndm_markers = rndm_markers
        self.atol, self.rtol = atol, rtol
        self.strict_check = strict_check

        ### DTRunner configuration ###

        # doctest optionflags
        if optionflags is None:
            optionflags = NORMALIZE_WHITESPACE | ELLIPSIS | IGNORE_EXCEPTION_DETAIL
        self.optionflags = optionflags

        ### DTFinder/DTParser configuration ###
        # ignore examples which contain any of these stopwords
        if stopwords is None:
            stopwords = {'plt.', '.hist', '.show', '.ylim', '.subplot(',
                 'set_title', 'imshow', 'plt.show', '.axis(', '.plot(',
                 '.bar(', '.title', '.ylabel', '.xlabel', 'set_ylim', 'set_xlim',
                 '# reformatted', '.set_xlabel(', '.set_ylabel(', '.set_zlabel(',
                 '.set(xlim=', '.set(ylim=', '.set(xlabel=', '.set(ylabel=', '.xlim(',
                 'ax.set(', '.text(',
            }
        self.stopwords = stopwords

        if pseudocode is None:
            pseudocode = set()
        self.pseudocode = pseudocode

        # these names are known to fail doctesting and we like to keep it that way
        # e.g. sometimes pseudocode is acceptable etc
        if skiplist is None:
            skiplist = set(['scipy.special.sinc',  # comes from numpy
                            'scipy.misc.who',  # comes from numpy
                            'scipy.optimize.show_options', ])
        self.skiplist = skiplist

        #### User configuration
        if user_context_mgr is None:
            user_context_mgr = util.noop_context_mgr
        self.user_context_mgr = user_context_mgr

        #### Local resources: None or dict {test: list-of-files-to-copy}
        self.local_resources=local_resources or dict()

        #### Obscure switches, best leave intact
        self.parse_namedtuples = parse_namedtuples
        self.nameerror_after_exception = nameerror_after_exception

        #### pytest plugin additional switches
        self.pytest_extra_ignore = pytest_extra_ignore or []
        self.pytest_extra_skip = pytest_extra_skip or {}
        self.pytest_extra_xfail = pytest_extra_xfail or {}
        self.pytest_extra_requires = pytest_extra_requires or {}


_SKIP_TOKEN_TYPES = frozenset({
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.COMMENT,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENCODING,
    tokenize.ENDMARKER,
})


def _is_namedtuple_call(node, known_names):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id not in known_names
        and not node.args
        and bool(node.keywords)
        and all(kw.arg is not None for kw in node.keywords)
    )


def try_convert_namedtuple(got, known_names=None):
    """
    Converts a string representation of a named tuple into a plain tuple.

    Suppose that "got" is smth like MoodResult(statistic=10, pvalue=0.1).
    Then convert it to the tuple (10, 0.1), so that can later compare tuples.
    """
    if '=' not in got:
        # not a namedtuple, bail out
        return got
    if known_names is None:
        known_names = set(dir(builtins)) | set(DTConfig().check_namespace)

    cleaned = (
        got.replace('<BLANKLINE>', '')
        .replace('\r\n', '\n')
        .replace('\r', '\n')
        .strip()
    )
    try:
        tree = ast.parse(cleaned, mode='eval')
    except SyntaxError:
        return got

    lines = io.StringIO(cleaned, newline='\n').readlines()
    line_offsets = [0]
    for line in lines:
        line_offsets.append(line_offsets[-1] + len(line))

    nt_calls = {}
    for node in ast.walk(tree):
        if _is_namedtuple_call(node, known_names):
            line = lines[node.func.lineno - 1]
            char_col = len(
                line.encode('utf-8')[:node.func.col_offset].decode('utf-8')
            )
            nt_calls[(node.func.lineno, char_col)] = len(node.keywords)

    if not nt_calls:
        return got

    try:
        tokens = list(
            tokenize.generate_tokens(io.StringIO(cleaned, newline='\n').readline)
        )
    except tokenize.TokenError:
        return got

    def pos_to_idx(pos):
        row, col = pos
        return line_offsets[row - 1] + col

    edits = []
    stack = []
    next_lparen_nt = None

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type in _SKIP_TOKEN_TYPES:
            i += 1
            continue

        if tok.type == tokenize.NAME and tok.start in nt_calls:
            j = i + 1
            while j < len(tokens) and tokens[j].type in _SKIP_TOKEN_TYPES:
                j += 1
            if (
                j < len(tokens)
                and tokens[j].type == tokenize.OP
                and tokens[j].string == '('
            ):
                edits.append((pos_to_idx(tok.start), pos_to_idx(tok.end), ''))
                next_lparen_nt = nt_calls[tok.start]
            i += 1
            continue

        if tok.type == tokenize.OP and tok.string in '([{':
            if tok.string == '(' and next_lparen_nt is not None:
                stack.append({
                    'is_nt': True,
                    'num_kw': next_lparen_nt,
                    'awaiting_kw': True,
                    'last_sig': None,
                })
                next_lparen_nt = None
            else:
                if stack and stack[-1]['is_nt']:
                    stack[-1]['last_sig'] = tok.string
                stack.append({'is_nt': False})
            i += 1
            continue

        if tok.type == tokenize.OP and tok.string in ')]}':
            frame = stack.pop()
            if (
                frame['is_nt']
                and frame['num_kw'] == 1
                and frame['last_sig'] != ','
            ):
                edits.append((pos_to_idx(tok.start), pos_to_idx(tok.end), ',)'))
            if stack and stack[-1]['is_nt']:
                stack[-1]['last_sig'] = tok.string
            i += 1
            continue

        if stack and stack[-1]['is_nt']:
            frame = stack[-1]
            if frame['awaiting_kw'] and tok.type == tokenize.NAME:
                j = i + 1
                while j < len(tokens) and tokens[j].type in _SKIP_TOKEN_TYPES:
                    j += 1
                if (
                    j < len(tokens)
                    and tokens[j].type == tokenize.OP
                    and tokens[j].string == '='
                ):
                    edits.append(
                        (pos_to_idx(tok.start), pos_to_idx(tokens[j].end), '')
                    )
                    frame['awaiting_kw'] = False
                    frame['last_sig'] = None
                    i = j + 1
                    continue
            if tok.type == tokenize.OP and tok.string == ',':
                frame['awaiting_kw'] = True
                frame['last_sig'] = ','
            else:
                frame['last_sig'] = tok.string

        i += 1

    if not edits:
        return got

    out = []
    pos = 0
    for start, end, repl in sorted(edits):
        out.append(cleaned[pos:start])
        out.append(repl)
        pos = end
    out.append(cleaned[pos:])
    return ''.join(out)


def try_convert_printed_array(got):
    """Printed arrays: reinsert commas.
    """
    # a minimal version is `s_got = ", ".join(got[1:-1].split())`
    # but it fails if there's a space after the opening bracket: "[ 0 1 2 ]"
    # For 2D arrays, split into rows, drop spurious entries, then reassemble.
    if not got.startswith('['):
        return got

    g1 = got[1:-1]  # strip outer "[...]"-s
    rows = [x for x in g1.split("[") if x]
    rows2 = [", ".join(row.split()) for row in rows]

    if got.startswith("[["):
        # was a 2D array, restore the opening brackets in rows; XXX clean up
        rows3 = ["[" + row for row in rows2]
    else:
        rows3 = rows2

    # add back the outer brackets
    s_got = "[" + ", ".join(rows3) + "]"
    return s_got


def has_masked(got):
    """Check if a given string represents a NumPy masked array.
    """
    return 'masked_array' in got and '--' in got


def try_split_shape_from_abbrv(s_got):
    """NumPy 2.2 added shape=(123,) to abbreviated array repr.

    If present, split it off, and return a tuple. `(array, shape)`
    """
    if "shape=" in s_got:
        # handle
        # array(..., shape=(1000,))
        # array(..., shape=(100, 100))
        # array(..., shape=(100, 100), dtype=uint16)
        match = re.match(r'(.+),\s+shape=\(([\d\s,]+)\)(.+)', s_got, flags=re.DOTALL)
        if match:
            grp = match.groups()

            s_got = grp[0] + grp[-1]
            s_got = s_got.replace(',,', ',')
            shape_str = f'({grp[1]})'

            return ''.join(s_got.split('...,')), shape_str

    return ''.join(s_got.split('...,')), ''


class DTChecker(doctest.OutputChecker):
    """
    A drop-in replacement for `doctest.OutputChecker`.

    Allows robust output comparison for numerical values and special
    cases involving NumPy arrays, masked arrays, namedtuples, and object
    memory addresses. It is configurable via a `DTConfig` object.

    Parameters:
    -----------
    config : DTConfig, optional
        Configuration object that controls various aspects of output checking.
        If not provided, a default `DTConfig` instance is used.

    """
    obj_pattern = re.compile(r'at 0x[0-9a-fA-F]+>')
    vanilla = doctest.OutputChecker()

    def __init__(self, config=None):
        if config is None:
            config = DTConfig()
        self.config = config

        self.atol, self.rtol = self.config.atol, self.config.rtol
        self.rndm_markers = set(self.config.rndm_markers)
        self.rndm_markers.add('# _ignore')  # technical, private. See DTParser

    def check_output(self, want, got, optionflags):

        # cut it short if they are equal
        if want == got:
            return True

        # skip random stuff
        if any(word in want for word in self.rndm_markers):
            return True

        # skip function/object addresses
        if self.obj_pattern.search(got):
            return True

        # ignore comments (e.g. signal.freqresp)
        if want.lstrip().startswith("#"):
            return True

        # try the standard doctest
        try:
            if self.vanilla.check_output(want, got, optionflags):
                return True
        except Exception:
            pass

        # OK then, convert strings to objects
        ns = dict(self.config.check_namespace)
        try:
            a_want = eval(want.replace("<BLANKLINE>", ""), dict(ns))
            a_got = eval(got, dict(ns))
        except Exception:
            # Maybe we're printing a numpy array? This produces invalid python
            # code: `print(np.arange(3))` produces "[0 1 2]" w/o commas between
            # values. So, reinsert commas and retry.
            s_want = want.strip()
            s_got = got.strip()
            cond = (s_want.startswith("[") and s_want.endswith("]") and
                    s_got.startswith("[") and s_got.endswith("]"))
            if cond:
                s_want = try_convert_printed_array(s_want)
                s_got = try_convert_printed_array(s_got)

                return self.check_output(s_want, s_got, optionflags)

            #handle array abbreviation for n-dimensional arrays, n >= 1
            ndim_array = (s_want.startswith("array([") and "..." in s_want and
                          s_got.startswith("array([") and "..." in s_got)
            if ndim_array:
                s_want, want_shape = try_split_shape_from_abbrv(s_want)
                s_got, got_shape = try_split_shape_from_abbrv(s_got)

                if got_shape:
                    # NumPy 2.2 output, `with shape=`, check the shapes, too
                    s_want = f"{s_want}, {want_shape}"
                    s_got = f"{s_got}, {got_shape}"

                return self.check_output(s_want, s_got, optionflags)

            # maybe we are dealing with masked arrays?
            # their repr uses '--' for masked values and this is invalid syntax
            # If so, replace '--' by nans (they are masked anyway) and retry
            if has_masked(want) or has_masked(got):
                s_want = want.replace('--', 'nan')
                s_got = got.replace('--', 'nan')
                return self.check_output(s_want, s_got, optionflags)

            if "=" not in want and "=" not in got:
                # if we're here, want and got cannot be eval-ed (hence cannot
                # be converted to numpy objects), they are not namedtuples
                # (those must have at least one '=' sign).
                # Thus they should have compared equal with vanilla doctest.
                # Since they did not, it's an error.
                return False

            if not self.config.parse_namedtuples:
                return False
            # suppose that "want"  is a tuple, and "got" is smth like
            # MoodResult(statistic=10, pvalue=0.1).
            # Then convert the latter to the tuple (10, 0.1),
            # and then compare the tuples.
            known_names = set(ns) | set(dir(builtins))
            try:
                got_again = try_convert_namedtuple(got, known_names=known_names)
                want_again = try_convert_namedtuple(want, known_names=known_names)
            except Exception:
                return False
            else:
                if want_again == want and got_again == got:
                    return False
                return self.check_output(want_again, got_again, optionflags)

        # Validate data type if list or tuple
        is_list_or_tuple = (isinstance(a_want, (list, tuple)) and
                            isinstance(a_got, (list, tuple)))
        if is_list_or_tuple and type(a_want) is not type(a_got):
            return False

        # dicts and other mappings need special treatment
        want_is_dict = hasattr(a_want, 'items')
        got_is_dict = hasattr(a_got, 'items')
        if operator.xor(want_is_dict, got_is_dict):
            # either both are dicts or both are not
            return False

        if want_is_dict:
            # split each dict into a pair of lists of keys and values, and retry
            want_keys, want_values = f"{list(a_want.keys())}", f"{list(a_want.values())}"
            got_keys, got_values = f"{list(a_got.keys())}", f"{list(a_got.values())}"

            keys_match = self.check_output(want_keys, got_keys, optionflags)
            values_match = self.check_output(want_values, got_values, optionflags)
            return keys_match and values_match

        # ... and defer to numpy
        strict = self.config.strict_check
        try:
            return self._do_check(a_want, a_got, strict)
        except Exception:
            # heterog tuple, eg (1, np.array([1., 2.]))
            try:
                return all(
                    self._do_check(w, g, strict) for w, g in zip_longest(a_want, a_got)
                )
            except (TypeError, ValueError):
                return False

    def _do_check(self, want, got, strict_check):
        # This should be done exactly as written to correctly handle all of
        # numpy-comparable objects, strings, and heterogeneous tuples

        # NB: 3 == np.float64(3.0) but dtypes differ
        if strict_check:
            want_dtype = np.asarray(want).dtype
            got_dtype = np.asarray(got).dtype
            if want_dtype != got_dtype:
                return False

        try:
            if want == got:
                return True
        except Exception:
            pass

        # This line is the crux of the whole thing. The rest is mostly scaffolding.
        result = np.allclose(want, got, atol=self.atol, rtol=self.rtol, equal_nan=True)
        return result


class DTRunner(doctest.DocTestRunner):
    """
    A drop-in replacement for `doctest.DocTestRunner`.

    Improves how test names are reported and allows better control over exception handling.
    It integrates with `DTConfig` to apply customized settings for doctest execution.

    Parameters:
    -----------
    checker : doctest.OutputChecker, optional
        A custom output checker, defaults to `DTConfig.CheckerKlass(config)`.
    verbose : bool, optional
        If `True`, enables verbose output.
    optionflags : int, optional
        Bitwise OR of `doctest` option flags; defaults to `DTConfig.optionflags`.
    config : DTConfig, optional
        A configuration object controlling doctest behavior; a default instance is used if not provided.

    """

    DIVIDER = "\n"

    def __init__(self, checker=None, verbose=None, optionflags=None, config=None):
        if config is None:
            config = DTConfig()
        if checker is None:
            checker = config.CheckerKlass(config)
        self.nameerror_after_exception = config.nameerror_after_exception
        if optionflags is None:
            optionflags = config.optionflags
        super().__init__(checker=checker, verbose=verbose, optionflags=optionflags)

    def _report_item_name(self, out, item_name, new_line=False):
        if item_name is not None:
            out("\n " + item_name + "\n " + "-"*len(item_name))
            if new_line:
                out("\n")

    def report_start(self, out, test, example):
        return super().report_start(out, test, example)

    def report_success(self, out, test, example, got):
        if self._verbose:
            self._report_item_name(out, test.name, new_line=True)
        return super().report_success(out, test, example, got)

    def report_unexpected_exception(self, out, test, example, exc_info):
        if not self.nameerror_after_exception:
            # Ignore name errors after failing due to an unexpected exception
            # NB: this came in in https://github.com/scipy/scipy/pull/13116
            # However, here we attach the flag to the test itself, not the runner
            if not hasattr(test, 'had_unexpected_error'):
                test.had_unexpected_error = True
            else:
                exception_type = exc_info[0]
                if exception_type is NameError:
                    return
        self._report_item_name(out, test.name)
        return super().report_unexpected_exception(out, test, example, exc_info)

    def report_failure(self, out, test, example, got):
        self._report_item_name(out, test.name)
        return super().report_failure(out, test, example, got)

    def get_history(self):
        """Return a dict with names of items which were run.

        Actually the dict is `{name : (failures, tries, skips)}` (before Python
        3.13, just `{name : (failures, tries, skips)}`) where `name` is the
        name of an object, and the value is a tuple of the numbers of examples
        which failed, were tried, and were skipped, respectively.
        """
        if version_info >= (3, 13):
            return self._stats
        else:
            return self._name2ft


class DebugDTRunner(DTRunner):
    """
    Doctest runner which raises an exception on the first error.

    Almost verbatim copy of `doctest.DebugRunner`.
    """
    def run(self, test, compileflags=None, out=None, clear_globs=True):
        r = super().run(
            test, compileflags=compileflags, out=out, clear_globs=clear_globs
        )
        if clear_globs:
            test.globs.clear()
        return r

    def report_unexpected_exception(self, out, test, example, exc_info):
        super().report_unexpected_exception(out, test, example, exc_info)
        out('\n')
        raise doctest.UnexpectedException(test, example, exc_info)

    def report_failure(self, out, test, example, got):
        super().report_failure(out, test, example, got)
        out('\n')
        raise doctest.DocTestFailure(test, example, got)


class DTFinder(doctest.DocTestFinder):
    """
    A drop-in replacement for `doctest.DocTestFinder` with helpful defaults.

    Parameters:
    -----------
    verbose : bool, optional
        If `True`, enables verbose output during doctest discovery.
    parser : doctest.DocTestParser, optional
        A custom parser for extracting doctests; defaults to `DTParser(config)`.
    recurse : bool, default=True
        Whether to recursively search for doctests in nested objects.
    exclude_empty : bool, default=True
        Whether to exclude objects that have no doctests.
    config : DTConfig, optional
        A configuration object controlling doctest behavior; a default instance is used if not provided.

    """

    def __init__(self, verbose=None, parser=None, recurse=True,
                 exclude_empty=True, config=None):
        if config is None:
            config = DTConfig()
        self.config = config
        if parser is None:
            parser = DTParser(config)
        verbose, dtverbose = util._map_verbosity(verbose)
        super().__init__(dtverbose, parser, recurse, exclude_empty)

    def _from_module(self, module, object):
        # https://github.com/pandas-dev/pandas/blob/91514c363604506f447e53380d3aa00520f1037b/pandas/conftest.py#L122-L131
        # We only get here when the class that the method is on is from the
        # appropriate module. So ignore checking the __module__ of the method
        # itself and run the doctest.
        # cf https://mail.python.org/archives/list/numpy-discussion@python.org/thread/PWZUBTNEQ2O2UEGJLU257C5VCT4YTQ5Y/
        # for the discussion 
        if inspect.isfunction(object) and "." in object.__qualname__:
            return True
        return super()._from_module(module, object)

    def find(self, obj, name=None, module=None, globs=None, extraglobs=None):
        if globs is None:
            globs = dict(self.config.default_namespace)
        # XXX: does this make similar checks in testmod/testfile duplicate?
        if module not in self.config.skiplist:
            tests = super().find(obj, name, module, globs, extraglobs)

            if inspect.isclass(obj):
                for name_, method in inspect.getmembers(obj):
                    if inspect.isdatadescriptor(method):
                        tests += super().find(
                            method, f'{name}.{name_}', module, globs, extraglobs
                        )
            return tests


class DTParser(doctest.DocTestParser):
    """
    A drop-in replacement for `doctest.DocTestParser` with a stopword list.

    It filters out stopwords, pseudocode, and random markers from doctests.

    Parameters:
    -----------
    config : DTConfig, optional
        A configuration object containing:
        - `stopwords`: A list of words that signal a doctest should be ignored.
        - `pseudocode`: A list of markers indicating non-executable code.
        - `rndm_markers`: A list of markers indicating results may vary.

    """

    def __init__(self, config=None):
        if config is None:
            config = DTConfig()
        self.config = config
        # DocTestParser has no __init__, do not try calling it

    def get_examples(self, string, name='<string>'):
        """Get examples from intervening strings and examples.

        How this works
        --------------
        This function is used (read the source!) in
        `doctest.DocTestParser().get_doctests(...)`. Over there, `self.parse`
        splits the input string into into a list of `Examples` and intervening
        text strings. `get_examples` method selects `Example`s from this list.
        Here we inject our logic for filtering out stopwords and pseudocode.

        TODO: document the differences between stopwords, pseudocode and +SKIP.
        """
        stopwords = self.config.stopwords
        pseudocode = self.config.pseudocode
        rndm_markers = self.config.rndm_markers

        SKIP = doctest.OPTIONFLAGS_BY_NAME['SKIP']
        keep_skipping_this_block = False

        examples = []
        for example in self.parse(string, name):
            # .parse returns a list of examples and intervening text
            if not isinstance(example, doctest.Example):
                if example:
                    keep_skipping_this_block = False
                continue

            if SKIPBLOCK in example.options or keep_skipping_this_block:
                # skip this one and continue skipping until there is
                # a non-empty line of text (which signals the end of the block)
                example.options[SKIP] = True
                keep_skipping_this_block = True

            if any(word in example.source for word in pseudocode):
                # Found pseudocode. Add a `#doctest: +SKIP` directive.
                # NB: Could have just skipped it via `continue`.
                example.options[SKIP] = True

            if any(word in example.source for word in rndm_markers):
                # Found a `# may vary`. Do not check the output (but do check
                # that the source is valid python).
                example.want += "  # _ignore\n"

            if any(word in example.source for word in stopwords):
                # Found a stopword. Do not check the output (but do check
                # that the source is valid python).
                example.want += "  # _ignore\n"
            examples.append(example)
        return examples
