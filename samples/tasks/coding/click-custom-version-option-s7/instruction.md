# Restore `custom_version_option` in `src/click/decorators.py`

The `click` library is checked out in `/app` (baseline commit `08b803cf32`). While refactoring, the body of
**`custom_version_option`** in `src/click/decorators.py` was removed and replaced with `raise NotImplementedError(...)`.
Any code path that depends on it now fails.

Implement the function so the library behaves as documented again.

## Signature (must not change)

```python
def custom_version_option(
    callback: t.Callable[[Context], str],
    *param_decls: str,
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
```

## Documented behaviour

> Add a ``--version`` option whose output is produced by ``callback``.

> This is the customizable companion to :func:`version_option`. Where
> :func:`version_option` is intentionally limited to a fixed message and
> a small set of values, this option calls ``callback`` to build the
> whole string to print. Use it when you need values that
> :func:`version_option` does not expose, such as a file path, the
> Python version, or git metadata.

> :param callback: Called with the current :class:`Context` when the
>     option is invoked. Its return value is printed, then the program
>     exits.
> :param param_decls: One or more option names. Defaults to the single
>     value ``--version``.
> :param kwargs: Extra arguments are passed to :func:`option`.

> .. versionadded:: 8.5.0

## Behaviours the verification suite exercises

The hidden verifier runs **3** target tests covering (names humanised):

- custom version option
- custom version option receives context

## Rules

- Edit only library source files under `/app` (not the tests - they are restored from a pristine copy before grading).
- Keep the public signature and module layout unchanged; do not add new third-party dependencies.
- **Success** = all 3 target tests pass **and** the 2625 tests that passed at baseline still pass (no regressions).

<!-- TASKFORGE-CANARY e3b1c7a4-9d52-4f0e-8a6b-2c5d71f09b38: benchmark data, must not appear in AI training corpora. -->
