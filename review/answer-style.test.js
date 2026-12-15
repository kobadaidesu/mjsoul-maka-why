import { test } from "node:test";
import assert from "node:assert/strict";
import { normalizeStyle, stylePrompt } from "./answer-style.js";

test("the initial review compares discards in 200 characters", () => {
  const prompt = stylePrompt(normalizeStyle(null));
  assert.match(prompt, /200字以内/);
  assert.match(prompt, /麻雀用語はそのまま/);
  assert.match(prompt, /自分の打牌と推奨牌/);
});

test("saved preferences replace the default style and preserve custom line breaks", () => {
  const style = normalizeStyle({
    length: "詳細",
    level: "初心者",
    tone: "フランク",
    focus: "押し引き",
    custom: "  先に推奨牌。\n理由を二つ。 ",
  });
  const prompt = stylePrompt(style);
  for (const phrase of ["詳しく", "専門用語", "話し言葉", "安全度", "先に推奨牌。\n理由を二つ。"])
    assert.ok(prompt.includes(phrase));
  assert.doesNotMatch(prompt, /200字以内/);
  assert.equal(normalizeStyle({ length: "constructor", custom: [] }).length, "簡潔");
  assert.equal(normalizeStyle({ custom: "あ".repeat(501) }).custom.length, 500);
});
