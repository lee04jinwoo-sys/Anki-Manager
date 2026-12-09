// A/B: compare highlight/mask output of two cloze_core.js versions over a notes dump.
// Usage: node scripts/eval_cloze_regression.js <notes.json> <old_core.js> <new_core.js> [out.json]
const fs = require("fs");
const path = require("path");
const notes = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const A = require(path.resolve(process.argv[3]));
const B = require(path.resolve(process.argv[4]));
const run = (c, n) => {
  const ss = c.clozeSplitSentences(n.ex);
  const mode = c.clozeNoteMode(ss, n.word);
  return ss.map((s) => [c.clozeHighlight(s, n.word, mode), c.clozeMask(s, n.word, mode)]);
};
const changed = [];
for (const n of notes) {
  const a = JSON.stringify(run(A, n));
  const b = JSON.stringify(run(B, n));
  if (a !== b) changed.push(n.word);
}
const res = { notes: notes.length, changed: changed.length, words: changed };
console.log(JSON.stringify(res));
if (process.argv[5]) fs.writeFileSync(process.argv[5], JSON.stringify(res, null, 1));
