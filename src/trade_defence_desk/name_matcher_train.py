"""Train the name matcher (B-10): baseline, logistic regression, random forest.

    uv run python -m trade_defence_desk.name_matcher_train --max-pairs 30000 --trials 20

Steps:
1. Read OpenSanctions company pairs as a stream, and add made negatives
   (name_matcher.stream_pairs). Split into train and validation by entity.
2. Baseline: the rapidfuzz score. Its cut-offs are set on the validation split.
3. Logistic regression and random forest, each tuned with Optuna on the train split
   (cross-validated average precision). Each trial is one MLflow run.
4. Each tuned model is fitted on the train split and scored on the validation split.
   The one with the higher average precision on validation is kept, with its cut-offs.
5. Everything is logged in MLflow, in the local file mlflow.db (not committed).

The validation split sets the cut-offs and picks the model. The test pairs of X-15 are
not touched: they are for B-11.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import mlflow
import numpy as np
import optuna
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from trade_defence_desk.name_matcher import (
    FEATURES,
    MODEL_DIR,
    SEED,
    SOURCE,
    Cutoffs,
    Matcher,
    baseline_score,
    choose_cutoffs,
    signals,
    split_of,
    stream_pairs,
)

EXPERIMENT = "name-matcher-b10"
# A local SQLite file, not committed. Look at the runs with: uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
TRACKING = "sqlite:///mlflow.db"


def load(source: str, max_pairs: int) -> dict[str, dict[str, list]]:
    """Read the stream once and keep only what training needs: signals, scores, labels."""
    data = {s: {"X": [], "y": [], "base": [], "src": []} for s in ("train", "validation")}
    for pair in stream_pairs(source, max_pairs=max_pairs):
        part = data[split_of(pair.group)]
        part["X"].append(signals(pair.a, pair.b))
        part["y"].append(pair.label)
        part["base"].append(baseline_score(pair.a, pair.b))
        part["src"].append(pair.source)
    return data


def report(scores: np.ndarray, labels: np.ndarray, cutoffs: Cutoffs) -> dict[str, float]:
    """The numbers B-11 will report, here on the validation split."""
    alone = scores >= cutoffs.safe
    asked = (scores >= cutoffs.low) & ~alone
    positives = labels.sum()
    return {
        "average_precision": float(average_precision_score(labels, scores)),
        "safe_cutoff": cutoffs.safe,
        "low_cutoff": cutoffs.low,
        "right_when_alone": float(labels[alone].mean()) if alone.any() else float("nan"),
        "share_alone": float(alone.mean()),
        "share_to_a_person": float(asked.mean()),
        "true_matches_found_alone": float(labels[alone].sum() / positives) if positives else 0.0,
        "true_matches_lost": float(labels[scores < cutoffs.low].sum() / positives)
        if positives
        else 0.0,
    }


def make_model(kind: str, params: dict):
    if kind == "logistic_regression":
        return make_pipeline(
            StandardScaler(),
            LogisticRegression(C=params["C"], class_weight=params["class_weight"], max_iter=2000),
        )
    return RandomForestClassifier(
        n_estimators=params["n_estimators"],
        max_depth=params["max_depth"],
        min_samples_leaf=params["min_samples_leaf"],
        class_weight=params["class_weight"],
        random_state=SEED,
        n_jobs=-1,
    )


def suggest(kind: str, trial: optuna.Trial) -> dict:
    weight = trial.suggest_categorical("class_weight", [None, "balanced"])
    if kind == "logistic_regression":
        return {"C": trial.suggest_float("C", 1e-3, 1e2, log=True), "class_weight": weight}
    return {
        "n_estimators": trial.suggest_int("n_estimators", 50, 300, step=50),
        "max_depth": trial.suggest_int("max_depth", 3, 16),
        "min_samples_leaf": trial.suggest_int("min_samples_leaf", 1, 20),
        "class_weight": weight,
    }


def tune(kind: str, X: np.ndarray, y: np.ndarray, trials: int) -> dict:
    """Optuna search on the train split. Each trial is a nested MLflow run."""

    def objective(trial: optuna.Trial) -> float:
        params = suggest(kind, trial)
        with mlflow.start_run(run_name=f"{kind}-trial-{trial.number}", nested=True):
            mlflow.log_params({"model": kind, **params})
            score = cross_val_score(
                make_model(kind, params), X, y, cv=3, scoring="average_precision"
            ).mean()
            mlflow.log_metric("cv_average_precision", float(score))
        return float(score)

    sampler = optuna.samplers.TPESampler(seed=SEED)
    study = optuna.create_study(direction="maximize", sampler=sampler)
    study.optimize(objective, n_trials=trials)
    return study.best_params


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m trade_defence_desk.name_matcher_train")
    parser.add_argument("--source", default=SOURCE, help="URL or local .json.gz")
    parser.add_argument("--max-pairs", type=int, default=30_000)
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--out", type=Path, default=MODEL_DIR)
    args = parser.parse_args(argv)

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    mlflow.set_tracking_uri(TRACKING)
    mlflow.set_experiment(EXPERIMENT)

    print(f"Reading up to {args.max_pairs} company pairs as a stream ...")
    data = load(args.source, args.max_pairs)
    tr, va = data["train"], data["validation"]
    X_tr, y_tr = np.array(tr["X"]), np.array(tr["y"])
    X_va, y_va = np.array(va["X"]), np.array(va["y"])
    print(f"train {len(y_tr)} pairs, validation {len(y_va)} pairs")

    with mlflow.start_run(run_name="b10-training"):
        mlflow.log_params(
            {
                "source": args.source,
                "max_pairs": args.max_pairs,
                "trials": args.trials,
                "seed": SEED,
                "features": ",".join(FEATURES),
            }
        )
        for name, part in (("train", tr), ("validation", va)):
            counts = Counter(zip(part["src"], part["y"], strict=True))
            for (src, label), n in counts.items():
                mlflow.log_metric(f"{name}_{src}_label{label}", n)

        # Baseline
        base = np.array(va["base"])
        base_cut = choose_cutoffs(base, y_va)
        base_report = report(base, y_va, base_cut)
        mlflow.log_metrics({f"baseline_{k}": v for k, v in base_report.items()})
        print("baseline:", _short(base_report))

        # Trained models
        best = None
        for kind in ("logistic_regression", "random_forest"):
            params = tune(kind, X_tr, y_tr, args.trials)
            model = make_model(kind, params).fit(X_tr, y_tr)
            scores = model.predict_proba(X_va)[:, 1]
            cut = choose_cutoffs(scores, y_va)
            result = report(scores, y_va, cut)
            mlflow.log_params({f"{kind}_{k}": v for k, v in params.items()})
            mlflow.log_metrics({f"{kind}_{k}": v for k, v in result.items()})
            print(f"{kind}:", _short(result))
            if best is None or result["average_precision"] > best[2]["average_precision"]:
                best = (kind, model, result, cut)

        kind, model, result, cut = best
        matcher = Matcher(version=f"{kind}-v1", cutoffs=cut, model=model)
        matcher.save(args.out)
        Matcher(version="baseline-rapidfuzz-v1", cutoffs=base_cut).save(args.out / "baseline")
        mlflow.log_param("kept_model", kind)
        mlflow.log_artifacts(str(args.out), artifact_path="name_matcher")
        print(f"kept: {kind}, saved to {args.out}")


def _short(r: dict[str, float]) -> str:
    return (
        f"AP {r['average_precision']:.3f}, safe {r['safe_cutoff']:.3f}, low {r['low_cutoff']:.3f}, "
        f"right alone {r['right_when_alone']:.3f}, alone {r['share_alone']:.2f}, "
        f"to a person {r['share_to_a_person']:.2f}, lost {r['true_matches_lost']:.3f}"
    )


if __name__ == "__main__":
    main()
