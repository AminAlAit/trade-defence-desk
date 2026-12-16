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
- **Coverage job**: a CI job runs the tests with coverage (the exam test and the Streamlit
  test are left out), so we can see which code no test reaches.

## How to run

```
uv run pytest tests/qa
```

By default hypothesis uses the "ci" profile: the same 50 examples every run, so a red build
can be repeated. For a wider search on your own machine:

```
HYPOTHESIS_PROFILE=dev uv run pytest tests/qa
```

## The one rule

QA tests never touch the sealed exam. They do not import it or any module that imports it,
they do not read anything under `data/`, and they build every input by hand in the test or
in `tmp_path`. `conftest.py` blocks the import, the network and the secrets, and the
architecture test checks the rest.

## What is left out

- Mutation testing (we did a few by hand, not a full tool run).
- Load and speed testing.
- The Streamlit UI.
- The exam itself.

## Findings

(filled in after the review)
