# Doctest Layer

The `scipy_doctest.frontend` module provides the high-level doctest functions.
Their APIs closely follow the standard library `doctest` module (`testmod`,
`testfile`, `run_docstring_examples`), differing mainly by accepting a `config`
(`DTConfig`) instance and, for `testmod` and `find_doctests`, a `strategy`
argument for doctest discovery.

```{eval-rst}
.. currentmodule:: scipy_doctest.frontend
.. autosummary::
    :nosignatures:
    :toctree: generated

    testmod
    testfile
    find_doctests
    run_docstring_examples
```
