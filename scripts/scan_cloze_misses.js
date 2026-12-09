// Read-only scan: which vocab notes have NO example the cloze matcher can highlight.
// Usage: node scripts/scan_cloze_misses.js <notes.json> [out.json]
// notes.json = [{id, word, ex}] dumped from AnkiConnect (notesInfo). No Anki access here.
const fs = require("fs");
const c = require("./cloze_core.js");

const notes = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const misses = [];
let withExample = 0;
for (const n of notes) {
  const sentences = c.clozeSplitSentences(n.ex);
  if (!sentences.length || !c.clozeNormalize(n.word)) continue;
  withExample++;
  const mode = c.clozeNoteMode(sentences, n.word);
  const hit = sentences.some((s) => c.clozeHighlight(s, n.word, mode));
  if (!hit) misses.push({ id: n.id, word: n.word, first: sentences[0] });
}
const summary = { notes: notes.length, withExample, misses: misses.length };
console.log(JSON.stringify(summary));
if (process.argv[3]) fs.writeFileSync(process.argv[3], JSON.stringify({ summary, misses }, null, 1));
