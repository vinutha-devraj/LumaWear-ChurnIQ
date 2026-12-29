# ChurnProject
An end-to-end machine learning system that predicts customer churn for an e-commerce platform and provides personalized, actionable recommendations to reduce churn.  This project goes beyond basic prediction by combining multiple ML models, explainability techniques (SHAP), and an interactive dashboard to deliver both insights and decision support.

## Train and evaluate a candidate

Run commands from this directory in PowerShell:

```powershell
.\.venv\Scripts\python.exe train_lumawear.py
.\.venv\Scripts\python.exe scratch\tune_xgboost.py
.\.venv\Scripts\python.exe test_feature_parity.py
.\.venv\Scripts\python.exe test_inference.py
```

Training writes a grouped-CV candidate under `artifacts\candidate_xgb_groupcv_<dataset-hash>` and does not change `artifacts\active_model.txt`. The randomized search writes development-only results to `artifacts\research_xgb_randomized_tuning\randomized_search_results.json`. The saved candidate includes its preprocessing pipeline, feature schema, SHAP artifacts, selected development-OOF threshold, validation curves, and training-cohort PSI reference.

The existing historical holdout has already been inspected, and the active serialized pipeline was fitted on the full dataset, including that holdout. Its recorded holdout metrics therefore do not provide an independent estimate of generalization. New training reports label those values as diagnostics only; do not promote a candidate based on them. A genuinely new, customer-disjoint labeled cohort is needed for an unbiased final evaluation.

## Run the application

Start each service in a separate terminal after configuring the backend environment variables and MongoDB:

```powershell
# ChurnProject
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# LumaWear-Ecommerce\backend
npm run dev

# LumaWear-Ecommerce\frontend
npm run dev
```
