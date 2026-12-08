# Trained name matcher (B-10)

- `model.joblib`: the random forest, saved with joblib `compress=3`. `meta.json`: its version
  and the two cut-offs. `baseline/meta.json`: the rapidfuzz baseline, which needs no model file.
- Load it with `Matcher.load()`, or call `match_supplier(producer_name, act_names)`.
- Trained on OpenSanctions entity pairs (https://www.opensanctions.org/docs/opensource/pairs/),
  CC BY-NC 4.0, non-commercial use only. The training data itself is never committed; the model
  holds only the tree splits over the 14 similarity signals, no names.
- Made by `name_matcher_train.py`. Every run is logged in MLflow.
