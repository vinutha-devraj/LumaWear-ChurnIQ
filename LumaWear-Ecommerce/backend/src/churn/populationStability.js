export function populationStabilityIndex(reference, values) {
  if (!reference || !Array.isArray(values) || values.length === 0) return null;

  const epsilon = 1e-4;
  let referenceDistribution;
  let observedDistribution;

  if (reference.type === "numeric") {
    const edges = reference.bin_edges || [];
    if (edges.length < 2 || !Array.isArray(reference.proportions)) return null;
    const binCount = edges.length - 1;
    const counts = Array(binCount + 1).fill(0);
    for (const value of values) {
      const isMissing = value === null || value === undefined
        || (typeof value === "string" && value.trim() === "");
      const numeric = Number(value);
      if (isMissing || !Number.isFinite(numeric)) {
        counts[binCount] += 1;
        continue;
      }
      let bin = edges.findIndex((edge, index) => index < binCount && numeric < edges[index + 1]);
      if (bin < 0) bin = binCount - 1;
      counts[bin] += 1;
    }
    const trainingMissing = Number(reference.missing_proportion || 0);
    referenceDistribution = [
      ...reference.proportions.map((proportion) => proportion * (1 - trainingMissing)),
      trainingMissing,
    ];
    observedDistribution = counts.map((count) => count / values.length);
  } else if (reference.type === "categorical") {
    const training = reference.proportions || {};
    const categories = new Set([
      ...Object.keys(training),
      ...values.filter((value) => value !== null && value !== undefined).map(String),
    ]);
    const trainingMissing = Number(reference.missing_proportion || 0);
    referenceDistribution = [...categories].map((category) => Number(training[category] || 0) * (1 - trainingMissing));
    referenceDistribution.push(trainingMissing);
    const observedCounts = new Map();
    let missingCount = 0;
    for (const value of values) {
      if (value === null || value === undefined) {
        missingCount += 1;
      } else {
        const category = String(value);
        observedCounts.set(category, (observedCounts.get(category) || 0) + 1);
      }
    }
    observedDistribution = [...categories].map((category) => (observedCounts.get(category) || 0) / values.length);
    observedDistribution.push(missingCount / values.length);
  } else {
    return null;
  }

  return referenceDistribution.reduce((score, expected, index) => {
    const actual = observedDistribution[index] || 0;
    const safeExpected = Math.max(expected, epsilon);
    const safeActual = Math.max(actual, epsilon);
    return score + (safeActual - safeExpected) * Math.log(safeActual / safeExpected);
  }, 0);
}

export function populationStabilityStatus(score) {
  if (score === null || !Number.isFinite(score)) return "Unavailable";
  if (score >= 0.25) return "Drift Detected";
  if (score >= 0.10) return "Warning";
  return "Stable";
}
