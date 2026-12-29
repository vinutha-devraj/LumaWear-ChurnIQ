import test from "node:test";
import assert from "node:assert/strict";

import { populationStabilityIndex, populationStabilityStatus } from "./populationStability.js";

test("numeric PSI is zero for a matching binned distribution and counts missing values", () => {
  const reference = {
    type: "numeric",
    bin_edges: [0, 1, 2],
    proportions: [0.5, 0.5],
    missing_proportion: 0,
  };
  assert.equal(populationStabilityIndex(reference, [0.2, 0.5, 1.2, 1.9]), 0);
  assert.ok(populationStabilityIndex(reference, [null, null, 1.2, 1.9]) > 0.25);
  assert.ok(populationStabilityIndex(reference, ["", " ", 1.2, 1.9]) > 0.25);
});

test("categorical PSI includes unseen live categories and status thresholds", () => {
  const reference = {
    type: "categorical",
    proportions: { apparel: 0.5, shoes: 0.5 },
    missing_proportion: 0,
  };
  assert.equal(populationStabilityIndex(reference, ["apparel", "shoes"]), 0);
  assert.ok(populationStabilityIndex(reference, ["apparel", "accessories"]) > 0.25);
  assert.equal(populationStabilityStatus(null), "Unavailable");
  assert.equal(populationStabilityStatus(0.099), "Stable");
  assert.equal(populationStabilityStatus(0.1), "Warning");
  assert.equal(populationStabilityStatus(0.25), "Drift Detected");
});
