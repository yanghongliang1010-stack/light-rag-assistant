import assert from "node:assert/strict";
import test from "node:test";
import { observedRate } from "../src/state/metric-display.js";

test("zero observations never imply a measured success or failure rate", () => {
  for (const value of [0, 1, null, undefined]) assert.equal(observedRate(value, 0), "暂无样本");
});
test("measured zero and perfect rates remain valid", () => {
  assert.equal(observedRate(0, 20), "0.0%");
  assert.equal(observedRate(1, 20), "100.0%");
  assert.equal(observedRate(2 / 3, 3), "66.7%");
});
test("missing and malformed metrics cannot render as real rates", () => {
  for (const count of [null, undefined, NaN, -1, "10"]) assert.equal(observedRate(0, count), "—");
  for (const value of [null, undefined, NaN, Infinity, -0.1, 1.1, "0"]) assert.equal(observedRate(value, 10), "—");
});
