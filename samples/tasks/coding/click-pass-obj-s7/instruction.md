# Restore `pass_obj` in `src/click/decorators.py`

The `click` library is checked out in `/app` (baseline commit `08b803cf32`). While refactoring, the body of
**`pass_obj`** in `src/click/decorators.py` was removed and replaced with `raise NotImplementedError(...)`.
Any code path that depends on it now fails.

Implement the function so the library behaves as documented again.

## Signature (must not change)

```python
def pass_obj(f: t.Callable[t.Concatenate[T, P], R]) -> t.Callable[P, R]:
```

## Documented behaviour

> Similar to :func:`pass_context`, but only pass the object on the
> context onwards (:attr:`Context.obj`).  This is useful if that object
> represents the state of a nested system.

## Behaviours the verification suite exercises

The hidden verifier runs **2** target tests covering (names humanised):

- subcommand help
- pass obj

## Rules

- Edit only library source files under `/app` (not the tests - they are restored from a pristine copy before grading).
- Keep the public signature and module layout unchanged; do not add new third-party dependencies.
- **Success** = all 2 target tests pass **and** the 2626 tests that passed at baseline still pass (no regressions).

<!-- TASKFORGE-CANARY e3b1c7a4-9d52-4f0e-8a6b-2c5d71f09b38: benchmark data, must not appear in AI training corpora. -->
