# Restore `Option.to_info_dict` in `src/click/core.py`

The `click` library is checked out in `/app` (baseline commit `08b803cf32`). While refactoring, the body of
**`Option.to_info_dict`** in `src/click/core.py` was removed and replaced with `raise NotImplementedError(...)`.
Any code path that depends on it now fails.

Implement the function so the library behaves as documented again.

## Signature (must not change)

```python
    def to_info_dict(self) -> dict[str, t.Any]:
```

## Documented behaviour

> .. versionchanged:: 8.5.0
>     ``default`` and ``flag_value`` reflect the auto-derived values (``False``
>     for unset boolean-flag defaults, ``True`` for unset boolean-flag activation
>     values, etc.) when no explicit value was passed, matching what the function
>     would receive at call time.

> .. versionchanged:: 8.3.0
>     Returns ``None`` for the :attr:`flag_value` if it was not set.

## How the rest of the library uses it

- `src/click/core.py:563`: `info = ctx.to_info_dict()`
- `src/click/core.py:1809`: `info_dict = super().to_info_dict(ctx)`
- `src/click/core.py:1821`: `commands[name] = command.to_info_dict(sub_ctx)`
- `src/click/core.py:3361`: `info_dict = super().to_info_dict()`

## Behaviours the verification suite exercises

The hidden verifier runs **14** target tests covering (names humanised):

- command
- command to info dict multiple arguments
- context
- param to info dict deprecated help
- param to info dict help
- parameter

## Rules

- Edit only library source files under `/app` (not the tests - they are restored from a pristine copy before grading).
- Keep the public signature and module layout unchanged; do not add new third-party dependencies.
- **Success** = all 14 target tests pass **and** the 2614 tests that passed at baseline still pass (no regressions).

<!-- TASKFORGE-CANARY e3b1c7a4-9d52-4f0e-8a6b-2c5d71f09b38: benchmark data, must not appear in AI training corpora. -->
