-- Group "run" of docs/05_DATA_SCHEMA.md: one run of the pipeline, and one row per step.
-- Shapes in contracts/shared.py (Run, RunEvent). The replay plays these rows back (B-04).

CREATE TABLE IF NOT EXISTS run (
    run_id       text PRIMARY KEY,
    kind         text NOT NULL,
    started_at   timestamptz NOT NULL,
    finished_at  timestamptz
);

CREATE TABLE IF NOT EXISTS run_event (
    id      bigserial PRIMARY KEY,
    run_id  text NOT NULL REFERENCES run (run_id),
    ts      timestamptz NOT NULL,
    step    text NOT NULL,
    celex   text,
    status  text NOT NULL,
    detail  text NOT NULL DEFAULT '',
    ms      integer NOT NULL CHECK (ms >= 0)
);

CREATE INDEX IF NOT EXISTS run_event_by_run ON run_event (run_id, ts);
