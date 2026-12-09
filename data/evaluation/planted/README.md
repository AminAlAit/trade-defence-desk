# Planted errors (A-07)

Lanes B and C each write **10 wrong values** into correct model answers, **by Fri 4 Dec**.
Lane A then runs the verifier once and counts how many it catches, for example "17 of 20".
The idea is in [docs/examples/03](../../../docs/examples/03_THE_MODEL_AND_THE_QUOTE_GATE.md),
"The planted-error test".

## The rules

- **Do not read lane A's checks:** `src/trade_defence_desk/verify.py` and `combine.py`.
- **Make them mean.** Write the kind of slip a model makes and a tired reader misses: a swapped
  digit, a neighbouring act number, a near-miss company name, a dropped row, a quote with
  one word changed. A verifier that catches everything is suspicious too.
- **One wrong value per file.**
- **`expect_caught`** is your honest guess: should a good checker catch this? Some plants
  should be ones you think it will miss.
- Plants go into acts that have a recorded model answer. Today: `32026R2393`,
  `32026R2311`, `32026R1063`, `32025R2409`; more once the practice set is read.

## How

1. See an answer's fields and their values:

   ```
   uv run tdd eval planted --show 32026R2393
   ```

   You get lines like `duty_rows[0].rate_text = '39,8'` or
   `origins[0].quote = 'originating in the People’s Republic of China'`.

2. Write one YAML file per plant in `lane_b/` or `lane_c/` here, named after its id:

   ```yaml
   # lane_b/B01.yaml
   id: B01
   by: lane_b
   celex: 32026R2393
   field: duty_rows[0].rate_text
   was: "39,8"       # copy the value exactly as --show prints it
   now: "38,9"       # the wrong value
   expect_caught: true
   why: "two digits swapped in the rate"
   ```

   To take a whole item out, for example a duty row the model "missed", write
   `remove: true` instead of `was` and `now`:

   ```yaml
   id: C03
   by: lane_c
   celex: 32026R1063
   field: duty_rows[3]
   remove: true
   expect_caught: true
   why: "one company row missing"
   ```

3. Check your files. This checks only their shape and that `was` matches the answer; it does
   not run the verifier:

   ```
   uv run tdd eval planted --check
   ```

4. Push them on a branch and tell Amin. Please do not run the full count yourself.

## What lane A does with them

`uv run tdd eval planted` runs the verifier on every plant and prints, per plant, caught or
missed, and whether that matches your guess. A plant counts as caught when the system sends
something to a person that it does not send on the clean answer. The first run's number is
the one reported. Fixes made after it are listed separately, as "after the plants".
