import { test } from "node:test";
import assert from "node:assert/strict";
import { replayLink } from "./replay-link.js";

const id = "260101-01234567-0000-1111-2222-333333333333";
const base = "https://game.mahjongsoul.com/?paipu=" + id;
test("extract only the game ID from Japanese clipboard text or a replay URL", () => {
  for (const prefix of ["", "雀魂牌譜:", "雀魂牌譜： "]) {
    const url = base + "_a123";
    assert.deepEqual(replayLink(" " + prefix + url + "\n"), { id, url });
  }
  assert.equal(replayLink(base).id, id);
  assert.equal(replayLink(base.replace("/?", "/index.html?")).id, id);
});
test("reject unrelated origins, extra parameters and malformed game IDs", () => {
  for (const text of [
    base.replace(".com/", ".com.example/"),
    base.replace("https", "http"),
    base + "&url=x",
    base + "_",
    base.slice(0, -1),
    "hi " + base,
  ])
    assert.equal(replayLink(text), null);
});
