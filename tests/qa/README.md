# QA tests

These tests sit on top of the normal unit tests. They try to catch the kind of mistake a
unit test with one hand picked example can miss.

## What each layer guards

- **Properties** (`test_qa_properties_*.py`): hypothesis builds many inputs for the small
  pure functions (quote cleaning, numbers, country names, table rates, triage) and checks
  the rules the code promises for all of them, not only for one example.
- **Mocks and DI** (`test_qa_mock_*.py`): the model and the EUR-Lex calls are replaced with
  fakes, so we can check what is sent, what comes back and what happens on bad answers,
  without any network.
- **Contracts** (`test_qa_contracts.py`): the shared data shapes between the lanes accept
  good rows, refuse bad ones and keep their JSON form.
- **Architecture** (`test_qa_architecture.py`): reads the source with `ast` and checks the
  import rules (contracts stay alone, only the known modules import the sealed exam module,
  src never imports tests), where `print()` is allowed, that the other modules import
  cleanly offline, and that no server address or token is in the repo.
- **Stricter lint** (`ruff.toml` in this folder): the root ruff rules plus PT, SIM, RET,
  ARG, PERF and C4, for this folder only.
- **Coverage job**: a CI job next to the checks runs the tests with coverage and only
  prints the report, with no minimum (the exam test and the Streamlit test are left out),
  so we can see which code no test reaches.

## How to run

```
uv run pytest tests/qa
```

By default hypothesis uses the "ci" profile: 50 examples, chosen the same way every run.
Hypothesis also draws values from the code it has loaded, so run this folder on its own,
as CI does, to see the same examples as CI. For a wider search on your own machine:

```
HYPOTHESIS_PROFILE=dev uv run pytest tests/qa
```

## The one rule

QA tests never touch the sealed exam. They do not import it or any module that imports it,
they do not read anything under `data/`, and they build every input by hand in the test or
in `tmp_path`. `conftest.py` blocks the network, the secrets and the import, and skips
every QA test if another test in the same run has loaded the exam module already: then
hypothesis could draw values from it. That is why CI runs `tests/qa` as its own step, and
the main step leaves it out. The architecture test checks the rest. For the same reason,
the file walks skip every path with "exam" in it, which also skips `docs/examples/`.

## What is left out

- Mutation testing (we did a few by hand, not a full tool run).
- Load and speed testing.
- The Streamlit UI.
- The exam itself.

## Findings

- `normalise.number_of("²")` raises `ValueError`, but its docstring promises `None` for
  anything that is not a number. `str.isdigit()` is true for superscript digits and
  `int()` refuses them. Kept as a strict xfail in `test_qa_properties_text.py`: when someone
  fixes it, the test turns red as a reminder to remove the mark.
- No server address, token or wrong import was found on main.
