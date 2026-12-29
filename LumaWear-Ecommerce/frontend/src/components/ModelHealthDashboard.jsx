import React, { useState, useEffect, useMemo } from "react";
import { useAuth } from "../context/AuthContext";

function EvaluationCurve({ points, title, xLabel, yLabel, color }) {
  if (!Array.isArray(points) || points.length < 2) {
    return (
      <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl">
        <h4 className="text-xs font-bold text-stone-900 mb-2">{title}</h4>
        <p className="text-xs text-stone-500">Validation curve is not present in the active model evaluation artifact.</p>
      </div>
    );
  }

  const chartPoints = points.map(([x, y]) => `${36 + x * 260},${178 - y * 150}`).join(" ");
  return (
    <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl">
      <h4 className="text-xs font-bold text-stone-900 mb-2">{title}</h4>
      <svg viewBox="0 0 310 215" role="img" aria-label={title} className="w-full max-h-56">
        <line x1="36" y1="178" x2="296" y2="178" stroke="#a8a29e" />
        <line x1="36" y1="28" x2="36" y2="178" stroke="#a8a29e" />
        <polyline points={chartPoints} fill="none" stroke={color} strokeWidth="3" />
        <text x="166" y="207" textAnchor="middle" fontSize="10" fill="#57534e">{xLabel}</text>
        <text x="10" y="103" textAnchor="middle" fontSize="10" fill="#57534e" transform="rotate(-90 10 103)">{yLabel}</text>
        <text x="28" y="181" textAnchor="end" fontSize="9" fill="#78716c">0</text>
        <text x="28" y="34" textAnchor="end" fontSize="9" fill="#78716c">1</text>
      </svg>
    </div>
  );
}

export default function ModelHealthDashboard() {
  const { api } = useAuth();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [isRefreshing, setIsRefreshing] = useState(false);

  // Tab controls for sub-views
  const [activeSection, setActiveSection] = useState("overview"); // "overview" | "drift" | "quality" | "infra"
  const [driftCategoryFilter, setDriftCategoryFilter] = useState("ALL");
  const [qualitySearchQuery, setQualitySearchQuery] = useState("");

  const fetchModelHealth = async (manual = false) => {
    if (manual) setIsRefreshing(true);
    else setLoading(true);
    setError("");

    try {
      const res = await api("/churn/model-health");
      if (res?.success) {
        setData(res);
      } else {
        throw new Error(res?.message || "Failed to load ML model health diagnostics.");
      }
    } catch (err) {
      setError(err.message || "Model health monitoring service is temporarily offline.");
    } finally {
      setLoading(false);
      setIsRefreshing(false);
    }
  };

  useEffect(() => {
    fetchModelHealth();
  }, []);

  const model = data?.model || {};
  const validationEvaluation = model.candidateEvaluation?.evaluation || model.evaluation;
  const validationThreshold = model.candidateEvaluation?.classificationThreshold ?? model.classificationThreshold;

  const infra = data?.infrastructure || {
    express: { status: "OFFLINE", latencyMs: null },
    fastapi: { status: "OFFLINE", latencyMs: null },
    mongodb: { status: "OFFLINE", latencyMs: null },
  };

  const latency = data?.latency || {
    featureExtractionLatencyMs: null,
    batchInferenceLatencyMs: null,
    totalAnalyticsLatencyMs: null,
    latencyAssessment: "Unavailable",
  };

  const pred = data?.predictionHealth || {
    totalPredictions: 0,
    successfulPredictions: 0,
    failedPredictions: 0,
    successRate: null,
    averageProbability: null,
    medianProbability: null,
    riskTiers: { low: 0, medium: 0, high: 0, veryHigh: 0 },
    distributionHistogram: [],
  };

  const quality = data?.dataQuality || {
    customersScanned: 0,
    customersScored: 0,
    sparseCustomerCount: 0,
    zeroOrderCustomerCount: 0,
    zeroActivityCustomerCount: 0,
    featureQuality: [],
  };

  const drift = data?.drift || {
    summary: { stableFeatureCount: 0, warningFeatureCount: 0, driftedFeatureCount: 0, unavailableFeatureCount: 21, totalFeaturesEvaluated: 21 },
    features: [],
    disclaimer: "",
  };

  const alerts = data?.alerts || [];

  // Filtered Drift Features
  const filteredDriftFeatures = useMemo(() => {
    if (!drift.features) return [];
    if (driftCategoryFilter === "ALL") return drift.features;
    return drift.features.filter((f) => f.category?.toUpperCase() === driftCategoryFilter);
  }, [drift.features, driftCategoryFilter]);

  // Filtered Data Quality Features
  const filteredQualityFeatures = useMemo(() => {
    if (!quality.featureQuality) return [];
    if (!qualitySearchQuery.trim()) return quality.featureQuality;
    const q = qualitySearchQuery.toLowerCase().trim();
    return quality.featureQuality.filter(
      (f) => f.feature?.toLowerCase().includes(q) || f.label?.toLowerCase().includes(q)
    );
  }, [quality.featureQuality, qualitySearchQuery]);

  const getStatusBadge = (status) => {
    switch (status) {
      case "HEALTHY":
      case "Stable":
      case "Optimal":
        return "bg-emerald-100 text-emerald-800 border-emerald-200";
      case "Warning":
      case "DEGRADED":
      case "Acceptable":
        return "bg-amber-100 text-amber-800 border-amber-200";
      case "OFFLINE":
      case "Drift Detected":
      case "Elevated Missing":
      default:
        return "bg-rose-100 text-rose-800 border-rose-200";
    }
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-stone-200 shadow-sm">
        <div>
          <div className="flex items-center gap-3">
            <span className="text-2xl">🩺</span>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="font-serif font-bold text-xl text-stone-900">ML Model Health & Monitoring</h2>
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
                  Active Model: {model.activeModelId || "Unavailable"}
                </span>
                <span className="px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold bg-stone-100 text-stone-700 border border-stone-200">
                  {model.modelVersion || "version unavailable"}
                </span>
              </div>
              <p className="text-xs text-stone-600 mt-0.5">
                Real-time MLOps diagnostics: held-out generalization, population stability (PSI), feature quality, and infrastructure latency probes.
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => fetchModelHealth(true)}
            disabled={loading || isRefreshing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-stone-700 bg-[#FAF8F5] border border-stone-300 rounded-xl hover:bg-stone-100 transition-colors shadow-sm disabled:opacity-50"
          >
            <span className={isRefreshing ? "animate-spin" : ""}>🔄</span>
            <span>{isRefreshing ? "Probing..." : "Refresh Telemetry"}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-2xl text-rose-800 text-xs flex items-center justify-between shadow-sm">
          <div className="flex items-center gap-2">
            <span>⚠️</span>
            <span>{error}</span>
          </div>
          <button onClick={() => fetchModelHealth()} className="underline font-semibold hover:text-rose-900">
            Retry Diagnostics
          </button>
        </div>
      )}

      {/* Live Alerts Banner */}
      {alerts.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {alerts.map((alert, idx) => (
            <div
              key={idx}
              className={`p-3.5 rounded-2xl border flex items-start gap-2.5 text-xs shadow-sm ${
                alert.type === "error"
                  ? "bg-rose-50 border-rose-200 text-rose-900"
                  : alert.type === "warning"
                  ? "bg-amber-50 border-amber-200 text-amber-900"
                  : alert.type === "info"
                  ? "bg-blue-50 border-blue-200 text-blue-900"
                  : "bg-emerald-50 border-emerald-200 text-emerald-900"
              }`}
            >
              <span className="text-base shrink-0">
                {alert.type === "error" ? "🚨" : alert.type === "warning" ? "⚠️" : alert.type === "info" ? "ℹ️" : "✅"}
              </span>
              <div>
                <span className="font-bold block">{alert.title}</span>
                <span className="text-[11px] opacity-90 leading-tight block mt-0.5">{alert.message}</span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Sub-Navigation Tabs */}
      <div className="flex items-center gap-2 border-b border-stone-200 pb-3 overflow-x-auto">
        {[
          { id: "overview", label: "Model Status & Evaluation", icon: "📊" },
          { id: "drift", label: "Data Drift & PSI Monitor", icon: "📈", count: drift.summary?.driftedFeatureCount },
          { id: "quality", label: "21-Feature Data Quality", icon: "🔬", count: quality.featureQuality?.length },
          { id: "infra", label: "Infrastructure & Latency", icon: "⚡" },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveSection(tab.id)}
            className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all shrink-0 ${
              activeSection === tab.id
                ? "bg-stone-900 text-white shadow-sm"
                : "bg-white text-stone-700 border border-stone-300 hover:bg-stone-100"
            }`}
          >
            <span>{tab.icon}</span>
            <span>{tab.label}</span>
            {typeof tab.count === "number" && tab.count > 0 && (
              <span className="bg-rose-500 text-white text-[10px] px-1.5 py-0.2 rounded-full font-bold">
                {tab.count}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ─── SECTION 1: OVERVIEW & MODEL STATUS ─────────────────────────── */}
      {activeSection === "overview" && (
        <div className="space-y-6 animate-fade-in">
          {/* Executive Model Metadata Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
            <div className="bg-white p-4 rounded-2xl border border-stone-200 shadow-sm">
              <span className="text-[11px] font-semibold text-stone-500 uppercase tracking-wider block mb-1">
                Active Architecture
              </span>
              <span className="text-xl font-serif font-bold text-stone-900 block">{model.algorithm || "Unavailable"}</span>
              <span className="text-[11px] text-stone-500 mt-1 block">
                {model.modelVersion || "version unavailable"} • Artifact: {model.activeModelId || "unavailable"}
              </span>
            </div>

            <div className="bg-white p-4 rounded-2xl border border-stone-200 shadow-sm">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-stone-500 uppercase tracking-wider block">
                  Held-Out Test ROC-AUC
                </span>
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200">
                  {model.evaluation?.holdout_status === "historically_inspected_not_independent" ? "Historical holdout" : "Evaluation cohort"}
                </span>
              </div>
              <div className="flex items-baseline gap-1.5">
                <span className="text-2xl font-serif font-bold text-emerald-950">
                  {typeof model.testRocAuc === "number" ? model.testRocAuc : "Not evaluated"}
                </span>
                {typeof model.testPrAuc === "number" && (
                  <span className="text-xs text-stone-500 font-mono">PR: {model.testPrAuc}</span>
                )}
              </div>
              <span className="text-[11px] text-stone-500 mt-1 block">
                5-Fold CV: {model.cvRocAuc ? `${model.cvRocAuc} ± ${model.cvRocAucStd || 0}` : "Not evaluated"}
              </span>
            </div>

            <div className="bg-white p-4 rounded-2xl border border-stone-200 shadow-sm">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-stone-500 uppercase tracking-wider block">
                  Test Accuracy ({typeof model.classificationThreshold === "number" ? model.classificationThreshold.toFixed(2) : "n/a"} cutoff)
                </span>
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-50 text-blue-800 border border-blue-200">
                  Classification
                </span>
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-serif font-bold text-stone-900">
                  {typeof model.testAccuracy === "number" ? `${(model.testAccuracy * 100).toFixed(1)}%` : "Not evaluated"}
                </span>
                {typeof model.testF1 === "number" && (
                  <span className="text-xs text-stone-500 font-mono">F1: {model.testF1}</span>
                )}
              </div>
              <span className="text-[11px] text-stone-500 mt-1 block">
                {typeof model.testPrecision === "number"
                  ? `P: ${(model.testPrecision * 100).toFixed(1)}% | R: ${(model.testRecall * 100).toFixed(1)}%`
                  : "Threshold-based binary metric"}
              </span>
            </div>

            <div className="bg-white p-4 rounded-2xl border border-stone-200 shadow-sm">
              <span className="text-[11px] font-semibold text-stone-500 uppercase tracking-wider block mb-1">
                Cohort & Class Balance
              </span>
              <span className="text-2xl font-serif font-bold text-stone-900">
                {typeof model.trainingRows === "number" ? model.trainingRows.toLocaleString() : "Unavailable"}
              </span>
              <span className="text-[11px] text-stone-500 mt-1 block">
                Baseline Churn: {typeof model.churnRate === "number" ? `${model.churnRate}%` : "Unavailable"} ({model.evaluation?.test_customers ?? "n/a"} evaluation customers)
              </span>
            </div>
          </div>

          {/* Model Generalization, Cross-Validation & Overfitting Audit Card */}
          <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-stone-200">
              <div>
                <h3 className="font-serif font-bold text-base text-stone-900">
                  Model Generalization, Cross-Validation & Overfitting Audit
                </h3>
                <p className="text-xs text-stone-600 mt-0.5">
                  Customer-disjoint cross-validation and holdout diagnostics. Historical holdout results are not treated as independent after prior exploration.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Generalization gap: {typeof model.overfitGap === "number" ? model.overfitGap : "Not evaluated"}
                </span>
              </div>
            </div>

            {/* 4-Column Generalization Audit Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3.5">
              <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl space-y-1">
                <span className="text-[11px] font-semibold text-stone-500 uppercase block">1. In-Sample Train ROC-AUC</span>
                <span className="text-2xl font-serif font-bold text-stone-900 block">{model.trainRocAuc ?? "Not evaluated"}</span>
                <p className="text-[10px] text-stone-500 leading-tight">
                  Training-set score; compare with customer-grouped validation to assess fit.
                </p>
              </div>

              <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl space-y-1">
                <span className="text-[11px] font-semibold text-stone-500 uppercase block">2. 5-Fold CV ROC-AUC</span>
                <span className="text-2xl font-serif font-bold text-stone-900 block">
                  {model.cvRocAuc ? `${model.cvRocAuc}` : "Not evaluated"}
                  <span className="text-xs font-mono font-normal text-stone-500 ml-1">±{model.cvRocAucStd || 0}</span>
                </span>
                <p className="text-[10px] text-stone-500 leading-tight">
                  Grouped CV: {model.cvGroupRocAuc ?? model.cvRocAuc ?? "Not evaluated"} (customers held apart by fold).
                </p>
              </div>

              <div className="p-4 bg-emerald-50/50 border border-emerald-200 rounded-xl space-y-1">
                <span className="text-[11px] font-semibold text-emerald-900 uppercase block">3. Held-Out Test ROC-AUC</span>
                <span className="text-2xl font-serif font-bold text-emerald-950 block">
                  {model.testRocAuc ?? "Not evaluated"}
                </span>
                <p className="text-[10px] text-emerald-800 leading-tight">
                  {model.evaluation?.test_rows ?? "n/a"} rows, {model.evaluation?.test_customers ?? "n/a"} customers. PR-AUC: {model.testPrAuc ?? "Not evaluated"}.
                </p>
              </div>

              <div className="p-4 bg-blue-50/50 border border-blue-200 rounded-xl space-y-1">
                <span className="text-[11px] font-semibold text-blue-900 uppercase block">4. Generalization Gap</span>
                <span className="text-2xl font-serif font-bold text-blue-950 block">
                  {typeof model.overfitGap === "number" ? model.overfitGap : "Not evaluated"}
                </span>
                <p className="text-[10px] text-blue-800 leading-tight">
                  Training ROC-AUC minus grouped-CV ROC-AUC.
                </p>
              </div>
            </div>

            {/* Critical ML Notice: ROC-AUC vs Accuracy */}
            <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-2.5 text-xs text-amber-900">
              <span className="text-base shrink-0 mt-0.5">ℹ️</span>
              <div className="space-y-0.5">
                <span className="font-bold uppercase tracking-wider text-[11px] block">
                  Evaluation Note: ROC-AUC vs Classification Accuracy
                </span>
                <p className="text-[11px] leading-relaxed text-amber-950">
                  <strong>ROC-AUC ({model.testRocAuc ?? "not evaluated"}) is not classification accuracy.</strong> ROC-AUC measures ranking discrimination across thresholds. Classification accuracy ({typeof model.testAccuracy === "number" ? `${(model.testAccuracy * 100).toFixed(1)}%` : "not evaluated"}) is computed at the selected probability threshold ({typeof model.classificationThreshold === "number" ? model.classificationThreshold.toFixed(2) : "not available"}).
                </p>
              </div>
            </div>

            {/* Held-Out Confusion Matrix & Diagnostics */}
            {model.testConfusionMatrix && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1">
                <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl">
                  <span className="text-xs font-bold text-stone-900 block mb-2">
                    Evaluation Confusion Matrix (Threshold = {typeof model.classificationThreshold === "number" ? model.classificationThreshold.toFixed(2) : "n/a"})
                  </span>
                  <div className="grid grid-cols-2 gap-2 text-center text-xs">
                    <div className="p-2.5 bg-white rounded-lg border border-stone-200">
                      <span className="text-[10px] font-semibold text-stone-500 uppercase block">True Retained (TN)</span>
                      <span className="text-base font-serif font-bold text-stone-900">{model.testConfusionMatrix.tn.toLocaleString()}</span>
                      <span className="text-[10px] text-emerald-700 block">Correctly retained</span>
                    </div>
                    <div className="p-2.5 bg-white rounded-lg border border-stone-200">
                      <span className="text-[10px] font-semibold text-stone-500 uppercase block">False Churn (FP)</span>
                      <span className="text-base font-serif font-bold text-amber-700">{model.testConfusionMatrix.fp.toLocaleString()}</span>
                      <span className="text-[10px] text-stone-500 block">False alarms</span>
                    </div>
                    <div className="p-2.5 bg-white rounded-lg border border-stone-200">
                      <span className="text-[10px] font-semibold text-stone-500 uppercase block">Missed Churn (FN)</span>
                      <span className="text-base font-serif font-bold text-rose-700">{model.testConfusionMatrix.fn.toLocaleString()}</span>
                      <span className="text-[10px] text-stone-500 block">Unflagged churners</span>
                    </div>
                    <div className="p-2.5 bg-white rounded-lg border border-stone-200">
                      <span className="text-[10px] font-semibold text-stone-500 uppercase block">Caught Churn (TP)</span>
                      <span className="text-base font-serif font-bold text-emerald-900">{model.testConfusionMatrix.tp.toLocaleString()}</span>
                      <span className="text-[10px] text-emerald-700 block">Successfully flagged</span>
                    </div>
                  </div>
                </div>

                <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl space-y-2 text-xs">
                  <span className="font-bold text-stone-900 block">Holdout Performance Summary</span>
                  <div className="space-y-1.5 font-mono text-[11px] text-stone-700">
                    <div className="flex justify-between border-b border-stone-200 pb-1">
                      <span className="font-sans text-stone-600">Held-Out Test Size:</span>
                      <span className="font-bold text-stone-900">{model.evaluation?.test_rows ?? "n/a"} rows ({model.evaluation?.test_customers ?? "n/a"} customers)</span>
                    </div>
                    <div className="flex justify-between border-b border-stone-200 pb-1">
                      <span className="font-sans text-stone-600">Test Churn Sensitivity (Recall):</span>
                      <span className="font-bold text-emerald-800">{typeof model.testRecall === "number" ? `${(model.testRecall * 100).toFixed(1)}%` : "Not evaluated"}</span>
                    </div>
                    <div className="flex justify-between border-b border-stone-200 pb-1">
                      <span className="font-sans text-stone-600">Test Churn Precision:</span>
                      <span className="font-bold text-stone-900">{typeof model.testPrecision === "number" ? `${(model.testPrecision * 100).toFixed(1)}%` : "Not evaluated"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="font-sans text-stone-600">Held-Out Test F1 Score:</span>
                      <span className="font-bold text-stone-900">{model.testF1 ?? "Not evaluated"}</span>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h3 className="font-serif font-bold text-base text-stone-900">Validation Curves & Decision Threshold</h3>
                <p className="text-xs text-stone-600 mt-0.5">
                  {model.candidateEvaluation
                    ? `Inactive candidate ${model.candidateEvaluation.modelId}: grouped CV ROC-AUC ${typeof model.candidateEvaluation.groupCvRocAuc === "number" ? `${model.candidateEvaluation.groupCvRocAuc.toFixed(3)} ± ${(model.candidateEvaluation.groupCvRocAucStd || 0).toFixed(3)}` : "unavailable"}; OOF curves and threshold use development customers only. This is not the active serving model.`
                    : "Customer-grouped out-of-fold validation scores; the historical test cohort is not used for threshold selection."}
                </p>
              </div>
              <span className="px-3 py-1.5 rounded-full text-xs font-semibold bg-blue-50 text-blue-900 border border-blue-200">
                {model.candidateEvaluation ? "Candidate threshold: " : "Selected threshold: "}
                {typeof validationThreshold === "number" ? validationThreshold.toFixed(2) : "not available"}
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <EvaluationCurve
                points={validationEvaluation?.validation_roc_curve}
                title={`${model.candidateEvaluation ? "Candidate " : ""}Grouped-OOF ROC curve${typeof validationEvaluation?.validation_roc_auc_oof === "number" ? ` (AUC ${validationEvaluation.validation_roc_auc_oof.toFixed(3)})` : typeof model.cvGroupRocAuc === "number" ? ` (mean fold AUC ${model.cvGroupRocAuc.toFixed(3)})` : ""}`}
                xLabel="False positive rate"
                yLabel="True positive rate"
                color="#0f766e"
              />
              <EvaluationCurve
                points={validationEvaluation?.validation_precision_recall_curve}
                title={`${model.candidateEvaluation ? "Candidate " : ""}Grouped-OOF precision-recall${typeof validationEvaluation?.validation_pr_auc_oof === "number" ? ` (AP ${validationEvaluation.validation_pr_auc_oof.toFixed(3)})` : ""}`}
                xLabel="Recall"
                yLabel="Precision"
                color="#b45309"
              />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {[
                ["OOF validation accuracy", validationEvaluation?.validation_accuracy],
                ["OOF validation precision", validationEvaluation?.validation_precision],
                ["OOF validation recall", validationEvaluation?.validation_recall],
                ["OOF validation F1", validationEvaluation?.validation_f1],
              ].map(([label, value]) => (
                <div key={label} className="p-3 bg-[#FAF8F5] border border-stone-200 rounded-xl">
                  <span className="text-[10px] font-semibold uppercase text-stone-500 block">{label}</span>
                  <span className="text-lg font-serif font-bold text-stone-900">
                    {typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "Unavailable"}
                  </span>
                </div>
              ))}
            </div>
            <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl">
              <h4 className="text-xs font-bold text-stone-900 mb-2">
                Grouped-OOF Validation Confusion Matrix (threshold {typeof validationThreshold === "number" ? validationThreshold.toFixed(2) : "n/a"})
              </h4>
              {validationEvaluation?.validation_confusion_matrix ? (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                  {[
                    ["TN", validationEvaluation.validation_confusion_matrix.tn],
                    ["FP", validationEvaluation.validation_confusion_matrix.fp],
                    ["FN", validationEvaluation.validation_confusion_matrix.fn],
                    ["TP", validationEvaluation.validation_confusion_matrix.tp],
                  ].map(([label, count]) => (
                    <div key={label} className="p-2 bg-white rounded-lg border border-stone-200">
                      <span className="text-[10px] font-semibold text-stone-500 block">{label}</span>
                      <span className="font-mono text-sm text-stone-900">{typeof count === "number" ? count.toLocaleString() : "Unavailable"}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-stone-500">Grouped-OOF confusion matrix is unavailable in this model's metadata.</p>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-4">
              <div>
                <h3 className="font-serif font-bold text-base text-stone-900">Global Feature Importance (SHAP)</h3>
                <p className="text-xs text-stone-600 mt-0.5">Mean absolute SHAP values from the active model; attribution is not causal evidence.</p>
              </div>
              {Object.entries(model.featureImportance || {}).length > 0 ? (
                <div className="space-y-2.5">
                  {Object.entries(model.featureImportance).slice(0, 10).map(([feature, importance]) => {
                    const maxImportance = Math.max(...Object.values(model.featureImportance).map(Number), 1e-12);
                    return (
                      <div key={feature} className="grid grid-cols-[minmax(120px,1fr)_2fr_auto] items-center gap-3 text-xs">
                        <span className="truncate text-stone-700" title={feature}>{feature}</span>
                        <div className="h-2 rounded-full bg-stone-100">
                          <div className="h-full rounded-full bg-emerald-700" style={{ width: `${(Number(importance) / maxImportance) * 100}%` }} />
                        </div>
                        <span className="font-mono text-stone-600">{Number(importance).toPrecision(3)}</span>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-stone-500">Active model SHAP importance artifact is unavailable.</p>
              )}
            </div>

            <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-4">
              <div>
                <h3 className="font-serif font-bold text-base text-stone-900">Model Comparison</h3>
                <p className="text-xs text-stone-600 mt-0.5">Recorded development-cohort, customer-grouped cross-validation results.</p>
              </div>
              {model.modelComparison?.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-stone-200 text-[10px] uppercase text-stone-500">
                        <th className="py-2 pr-3">Model</th>
                        <th className="py-2 px-2">ROC-AUC</th>
                        <th className="py-2 px-2">PR-AUC</th>
                        <th className="py-2 px-2">F1</th>
                        <th className="py-2 pl-2">Accuracy</th>
                      </tr>
                    </thead>
                    <tbody>
                      {model.modelComparison.map((candidate) => (
                        <tr key={candidate.name} className="border-b border-stone-100">
                          <td className="py-2 pr-3 text-stone-800">{candidate.name}</td>
                          <td className="py-2 px-2 font-mono">{typeof candidate.rocAuc === "number" ? candidate.rocAuc.toFixed(3) : "—"}</td>
                          <td className="py-2 px-2 font-mono">{typeof candidate.prAuc === "number" ? candidate.prAuc.toFixed(3) : "—"}</td>
                          <td className="py-2 px-2 font-mono">{typeof candidate.f1 === "number" ? candidate.f1.toFixed(3) : "—"}</td>
                          <td className="py-2 pl-2 font-mono">{typeof candidate.accuracy === "number" ? `${(candidate.accuracy * 100).toFixed(1)}%` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-xs text-stone-500">No model-comparison evaluation artifact is available.</p>
              )}
            </div>
          </div>

          {/* Infrastructure Health Quick-Grid */}
          <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-4">
            <h3 className="font-serif font-bold text-base text-stone-900">Microservice Latency & Availability Probes</h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <span className="text-2xl">🌐</span>
                  <div>
                    <span className="font-semibold text-xs text-stone-900 block">Express Gateway (:4000)</span>
                    <span className="text-[11px] text-stone-500">JWT Auth & REST Proxy</span>
                  </div>
                </div>
                <div className="text-right">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${getStatusBadge(infra.express.status)}`}>
                    {infra.express.status}
                  </span>
                  <span className="text-[11px] font-mono text-stone-600 block mt-1">{infra.express.latencyMs}ms</span>
                </div>
              </div>

              <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <span className="text-2xl">⚡</span>
                  <div>
                    <span className="font-semibold text-xs text-stone-900 block">FastAPI Inference (:8000)</span>
                    <span className="text-[11px] text-stone-500">{model.algorithm || "Model inference engine"}</span>
                  </div>
                </div>
                <div className="text-right">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${getStatusBadge(infra.fastapi.status)}`}>
                    {infra.fastapi.status}
                  </span>
                  <span className="text-[11px] font-mono text-stone-600 block mt-1">{typeof infra.fastapi.latencyMs === "number" ? `${infra.fastapi.latencyMs}ms` : "Unavailable"}</span>
                </div>
              </div>

              <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-xl flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <span className="text-2xl">🍃</span>
                  <div>
                    <span className="font-semibold text-xs text-stone-900 block">MongoDB Store (:27017)</span>
                    <span className="text-[11px] text-stone-500">Read-Only Telemetry Store</span>
                  </div>
                </div>
                <div className="text-right">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${getStatusBadge(infra.mongodb.status)}`}>
                    {infra.mongodb.status}
                  </span>
                  <span className="text-[11px] font-mono text-stone-600 block mt-1">{typeof infra.mongodb.latencyMs === "number" ? `${infra.mongodb.latencyMs}ms` : "Unavailable"}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Prediction Health & Probability Distribution */}
          <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h3 className="font-serif font-bold text-base text-stone-900">Live Prediction Health & Calibration</h3>
                <p className="text-xs text-stone-600 mt-0.5">
                  Portfolio-wide probability distribution across {pred.successfulPredictions} scored customer records.
                </p>
              </div>
              <div className="flex items-center gap-2 text-xs font-mono text-stone-600">
                <span>Mean: {typeof pred.averageProbability === "number" ? `${(pred.averageProbability * 100).toFixed(1)}%` : "Unavailable"}</span>
                <span>•</span>
                <span>Median: {typeof pred.medianProbability === "number" ? `${(pred.medianProbability * 100).toFixed(1)}%` : "Unavailable"}</span>
                <span>•</span>
                <span className="font-bold text-emerald-800">Success Rate: {typeof pred.successRate === "number" ? `${pred.successRate}%` : "Unavailable"}</span>
              </div>
            </div>

            {/* 10-Bucket Probability Histogram */}
            <div className="space-y-2">
              <div className="flex items-center justify-between text-[11px] font-semibold text-stone-500 uppercase tracking-wider">
                <span>Probability Histogram (0.0 to 1.0)</span>
                <span>Live Portfolio Concentration</span>
              </div>
              <div className="grid grid-cols-10 gap-1.5 h-20 items-end bg-[#FAF8F5] p-3 rounded-xl border border-stone-200">
                {pred.distributionHistogram.map((bucket, idx) => {
                  const maxCount = Math.max(...pred.distributionHistogram.map((b) => b.count), 1);
                  const heightPct = Math.max(8, (bucket.count / maxCount) * 100);
                  return (
                    <div key={idx} className="flex flex-col items-center h-full justify-end group relative">
                      <div
                        style={{ height: `${heightPct}%` }}
                        className={`w-full rounded-t transition-all ${
                          idx < 3
                            ? "bg-emerald-500 group-hover:bg-emerald-600"
                            : idx < 5
                            ? "bg-amber-500 group-hover:bg-amber-600"
                            : idx < 7
                            ? "bg-orange-500 group-hover:bg-orange-600"
                            : "bg-rose-500 group-hover:bg-rose-600"
                        }`}
                      />
                      <span className="text-[9px] font-mono text-stone-500 mt-1">{bucket.range.split("–")[0]}</span>

                      {/* Tooltip */}
                      <div className="absolute -top-8 hidden group-hover:flex px-2 py-1 bg-stone-900 text-white text-[10px] rounded shadow-lg whitespace-nowrap z-10 font-mono">
                        {bucket.range}: {bucket.count} ({bucket.percentage}%)
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ─── SECTION 2: DATA DRIFT & PSI MONITOR ─────────────────────────── */}
      {activeSection === "drift" && (
        <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-5 animate-fade-in">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-stone-200">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-serif font-bold text-lg text-stone-900">Population Stability Index (PSI) Drift Monitor</h3>
                <span className="text-xs bg-stone-100 text-stone-700 px-2 py-0.5 rounded-full font-bold">
                  21 Features Monitored
                </span>
              </div>
              <p className="text-xs text-stone-600 mt-0.5">
                {drift.summary?.unavailableFeatureCount > 0
                  ? `PSI is unavailable for ${drift.summary.unavailableFeatureCount} feature(s): an active-training reference may be missing, or fewer than ${drift.psiThresholds?.minimumSampleSize ?? 30} live customers were scored.`
                  : "Comparing live MongoDB feature distributions against the active model's saved training reference."}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <select
                value={driftCategoryFilter}
                onChange={(e) => setDriftCategoryFilter(e.target.value)}
                className="px-3 py-1.5 text-xs bg-[#FAF8F5] border border-stone-300 rounded-xl text-stone-900 focus:outline-none focus:ring-2 focus:ring-stone-400"
              >
                <option value="ALL">All Feature Categories</option>
                <option value="ENGAGEMENT">Engagement Signals</option>
                <option value="PURCHASING">Purchasing Telemetry</option>
                <option value="PROFILE">Customer Profile</option>
              </select>
            </div>
          </div>

          {/* Drift Disclaimer Box */}
          <div className="p-4 bg-amber-50/80 border border-amber-200 rounded-2xl flex items-start gap-3 text-xs text-amber-900">
            <span className="text-base shrink-0 mt-0.5">ℹ️</span>
            <div>
              <span className="font-bold uppercase tracking-wider block text-[11px]">Monitoring Signal Interpretation</span>
              <p className="mt-0.5 leading-relaxed">
                {drift.disclaimer ||
                  "Drift indicates that the distribution of incoming customer data has changed relative to the reference distribution. It does not by itself prove that model performance has degraded."}
              </p>
            </div>
          </div>

          {/* Drift Summary Cards */}
          <div className="grid grid-cols-3 gap-3.5">
            <div className="p-4 bg-emerald-50/60 border border-emerald-200 rounded-2xl flex items-center justify-between">
              <div>
                <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wider block">Stable Features</span>
                <span className="text-2xl font-serif font-bold text-emerald-950">{drift.summary.stableFeatureCount}</span>
                <span className="text-[10px] text-emerald-700 block mt-0.5">PSI &lt; 0.10</span>
              </div>
              <span className="text-3xl">🛡️</span>
            </div>

            <div className="p-4 bg-amber-50/60 border border-amber-200 rounded-2xl flex items-center justify-between">
              <div>
                <span className="text-[11px] font-bold text-amber-800 uppercase tracking-wider block">Warning Shift</span>
                <span className="text-2xl font-serif font-bold text-amber-950">{drift.summary.warningFeatureCount}</span>
                <span className="text-[10px] text-amber-700 block mt-0.5">0.10 &le; PSI &lt; 0.25</span>
              </div>
              <span className="text-3xl">⚠️</span>
            </div>

            <div className="p-4 bg-rose-50/60 border border-rose-200 rounded-2xl flex items-center justify-between">
              <div>
                <span className="text-[11px] font-bold text-rose-800 uppercase tracking-wider block">Drift Detected</span>
                <span className="text-2xl font-serif font-bold text-rose-950">{drift.summary.driftedFeatureCount}</span>
                <span className="text-[10px] text-rose-700 block mt-0.5">PSI &ge; 0.25</span>
              </div>
              <span className="text-3xl">🚨</span>
            </div>
          </div>

          {/* Drift Features Table */}
          <div className="overflow-x-auto border border-stone-200 rounded-xl">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[#FAF8F5] border-b border-stone-200 text-stone-600 uppercase tracking-wider font-semibold text-[11px]">
                  <th className="py-3 px-4">Feature</th>
                  <th className="py-3 px-4">Category</th>
                  <th className="py-3 px-4">Training Baseline</th>
                  <th className="py-3 px-4">Live Mean</th>
                  <th className="py-3 px-4">Drift Score (PSI)</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Interpretation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {filteredDriftFeatures.map((f) => (
                  <tr key={f.feature} className="hover:bg-stone-50 transition-colors">
                    <td className="py-3 px-4">
                      <span className="font-semibold text-stone-900 block">{f.label}</span>
                      <span className="font-mono text-[10px] text-stone-400 block">{f.feature}</span>
                    </td>
                    <td className="py-3 px-4">
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-stone-100 text-stone-700 capitalize">
                        {f.category}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-stone-700">
                      {f.referenceMean !== null
                        ? `${f.referenceMean} ± ${f.referenceStd}`
                        : f.status === "Unavailable" ? "Unavailable" : "Categorical proportions"}
                    </td>
                    <td className="py-3 px-4 font-mono font-bold text-stone-900">
                      {typeof f.currentMean === "number" ? f.currentMean : f.isCategorical ? "Categorical" : "Unavailable"}
                    </td>
                    <td className="py-3 px-4">
                      <span className="font-mono font-bold text-stone-900 bg-stone-100 px-2 py-0.5 rounded">
                        {typeof f.driftScore === "number" ? f.driftScore.toFixed(4) : "Unavailable"}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${getStatusBadge(f.status)}`}>
                        {f.status}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-stone-600 text-[11px]">{f.interpretation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ─── SECTION 3: 21-FEATURE DATA QUALITY & COMPLETENESS ─────────── */}
      {activeSection === "quality" && (
        <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-5 animate-fade-in">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-stone-200">
            <div>
              <h3 className="font-serif font-bold text-lg text-stone-900">21-Feature Telemetry Completeness</h3>
              <p className="text-xs text-stone-600 mt-0.5">
                Evaluates missingness, outliers, and numerical ranges across {quality.customersScanned} active accounts.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <input
                type="text"
                placeholder="Search features..."
                value={qualitySearchQuery}
                onChange={(e) => setQualitySearchQuery(e.target.value)}
                className="px-3 py-1.5 text-xs bg-[#FAF8F5] border border-stone-300 rounded-xl text-stone-900 focus:outline-none focus:ring-2 focus:ring-stone-400"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3.5">
            <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-2xl">
              <span className="text-[11px] font-bold text-stone-500 uppercase block mb-1">Sparse Customer Profiles</span>
              <span className="text-2xl font-serif font-bold text-stone-900">{quality.sparseCustomerCount}</span>
              <span className="text-[10px] text-stone-500 block mt-0.5">0 orders & &le; 1 event</span>
            </div>
            <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-2xl">
              <span className="text-[11px] font-bold text-stone-500 uppercase block mb-1">Zero-Order Accounts</span>
              <span className="text-2xl font-serif font-bold text-stone-900">{quality.zeroOrderCustomerCount}</span>
              <span className="text-[10px] text-stone-500 block mt-0.5">Prospect accounts</span>
            </div>
            <div className="p-4 bg-[#FAF8F5] border border-stone-200 rounded-2xl">
              <span className="text-[11px] font-bold text-stone-500 uppercase block mb-1">Zero-Activity Accounts</span>
              <span className="text-2xl font-serif font-bold text-stone-900">{quality.zeroActivityCustomerCount}</span>
              <span className="text-[10px] text-stone-500 block mt-0.5">Dormant registrations</span>
            </div>
          </div>

          <div className="overflow-x-auto border border-stone-200 rounded-xl">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[#FAF8F5] border-b border-stone-200 text-stone-600 uppercase tracking-wider font-semibold text-[11px]">
                  <th className="py-3 px-4">Feature</th>
                  <th className="py-3 px-4">Missing %</th>
                  <th className="py-3 px-4">Min</th>
                  <th className="py-3 px-4">Median</th>
                  <th className="py-3 px-4">Mean</th>
                  <th className="py-3 px-4">Max</th>
                  <th className="py-3 px-4">Quality Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {filteredQualityFeatures.map((f) => (
                  <tr key={f.feature} className="hover:bg-stone-50">
                    <td className="py-3 px-4">
                      <span className="font-semibold text-stone-900 block">{f.label}</span>
                      <span className="font-mono text-[10px] text-stone-400 block">{f.feature}</span>
                    </td>
                    <td className="py-3 px-4 font-mono font-bold text-stone-900">{f.missingPercentage}%</td>
                    <td className="py-3 px-4 font-mono text-stone-700">{f.min !== null ? f.min : "—"}</td>
                    <td className="py-3 px-4 font-mono text-stone-700">{f.median !== null ? f.median : "—"}</td>
                    <td className="py-3 px-4 font-mono text-stone-700">{f.mean !== null ? f.mean : "—"}</td>
                    <td className="py-3 px-4 font-mono text-stone-700">{f.max !== null ? f.max : "—"}</td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${getStatusBadge(f.status)}`}>
                        {f.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ─── SECTION 4: INFRASTRUCTURE & LATENCY ─────────────────────────── */}
      {activeSection === "infra" && (
        <div className="bg-white p-6 rounded-2xl border border-stone-200 shadow-sm space-y-6 animate-fade-in">
          <div>
            <h3 className="font-serif font-bold text-lg text-stone-900">Infrastructure Latency & Health Probes</h3>
            <p className="text-xs text-stone-600 mt-0.5">
              Probe diagnostics for dual-service architecture (Express :4000 gateway and FastAPI :8000 inference).
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-5 bg-[#FAF8F5] border border-stone-200 rounded-2xl space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-serif font-bold text-sm text-stone-900">Feature Extraction Latency</span>
                <span className="text-xl">🍃</span>
              </div>
              <div className="text-3xl font-serif font-bold text-stone-900">{typeof latency.featureExtractionLatencyMs === "number" ? `${latency.featureExtractionLatencyMs}ms` : "Unavailable"}</div>
              <p className="text-[11px] text-stone-600">
                Bulk MongoDB aggregation for {quality.customersScanned} users using $in: userIds indexing.
              </p>
            </div>

            <div className="p-5 bg-[#FAF8F5] border border-stone-200 rounded-2xl space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-serif font-bold text-sm text-stone-900">Batch Inference Latency</span>
                <span className="text-xl">⚡</span>
              </div>
              <div className="text-3xl font-serif font-bold text-stone-900">{typeof latency.batchInferenceLatencyMs === "number" ? `${latency.batchInferenceLatencyMs}ms` : "Unavailable"}</div>
              <p className="text-[11px] text-stone-600">
                Vectorized C-level matrix scoring via FastAPI POST /predict/batch.
              </p>
            </div>

            <div className="p-5 bg-[#FAF8F5] border border-stone-200 rounded-2xl space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-serif font-bold text-sm text-stone-900">Total Analytics Roundtrip</span>
                <span className="text-xl">⏱️</span>
              </div>
              <div className="text-3xl font-serif font-bold text-emerald-900">{typeof latency.totalAnalyticsLatencyMs === "number" ? `${latency.totalAnalyticsLatencyMs}ms` : "Unavailable"}</div>
              <p className="text-[11px] text-emerald-800 font-semibold">
                Status: {latency.latencyAssessment}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
