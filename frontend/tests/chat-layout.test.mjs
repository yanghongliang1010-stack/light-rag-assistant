import assert from "node:assert/strict";
import { test } from "node:test";
import { conversationMenuPosition, questionSuggestions } from "../src/components/chat/chat-layout.js";

test("history actions flip above a bottom row and stay inside desktop viewport edges", () => {
  const size = { width: 128, height: 88 };
  const bottom = conversationMenuPosition({ right: 1018, top: 720, bottom: 752 }, { width: 1024, height: 768 }, size);
  assert.ok(bottom.top + size.height < 720);
  assert.ok(bottom.left + size.width <= 1016);
  const top = conversationMenuPosition({ right: 40, top: 20, bottom: 52 }, { width: 1440, height: 900 }, size);
  assert.equal(top.left, 8);
  assert.equal(top.top, 56);
});

test("question examples use the latest actual coverage date and complete supported scopes", () => {
  const suggestions = questionSuggestions({ data_date: "2026-01-14 至 2026-01-16" });
  assert.equal(suggestions[0].question, "查询 2026-01-16 的销售额");
  assert.equal(suggestions[1].question, "查询商品 P1001 的价格和在售状态");
  assert.equal(suggestions[2].question, "按已发布的发货规则，标准配送时限是多少？");
  assert.ok(suggestions.every(item => !/今天|实时/.test(item.question)));
});

test("unavailable or invalid coverage uses a visible dated example instead of a malformed question", () => {
  assert.equal(questionSuggestions()[0].question, "查询 2026-01-15 的销售额");
  assert.equal(questionSuggestions({ data_date: "2026-02-30" })[0].question, "查询 2026-01-15 的销售额");
});
