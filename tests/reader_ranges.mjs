// How much of a PDF does the book reader fetch to show a page? Reads local files through the reader's own pdf.js and simulates the network.
//   node tests/reader_ranges.mjs [--mbit 50] [--rtt 40] [--chunk 65536] book.pdf ...
// Prints, for page 1 and for a jump to the middle: requests, MB, simulated seconds, next to the time for the whole file.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const args = process.argv.slice(2), opt = { mbit: 50, rtt: 40, chunk: 65536 };
while (args[0]?.startsWith('--')) opt[args.shift().slice(2)] = Number(args.shift());
const lib = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'web', 'vendor', 'pdfjs');
const pdfjs = await import(path.join(lib, 'pdf.mjs'));
pdfjs.GlobalWorkerOptions.workerSrc = path.join(lib, 'pdf.worker.mjs');
const bytesPerMs = opt.mbit * 125;

async function measure(file, pick) {
  const fd = fs.openSync(file, 'r'), size = fs.fstatSync(fd).size, stats = { requests: 0, bytes: 0 };
  let lineFreeAt = 0;  // one shared line: transfers queue behind each other, round trips overlap
  class Transport extends pdfjs.PDFDataRangeTransport {
    requestDataRange(begin, end) {
      const buf = new Uint8Array(end - begin); fs.readSync(fd, buf, 0, buf.length, begin);
      stats.requests++; stats.bytes += buf.length;
      const now = performance.now(); lineFreeAt = Math.max(lineFreeAt, now + opt.rtt) + buf.length / bytesPerMs;
      setTimeout(() => this.onDataRange(begin, buf), lineFreeAt - now);
    }
  }
  const start = performance.now();
  const task = pdfjs.getDocument({ range: new Transport(size, new Uint8Array(0)), disableAutoFetch: true, disableStream: true, rangeChunkSize: opt.chunk, verbosity: 0, useSystemFonts: false,
    standardFontDataUrl: path.join(lib, 'standard_fonts') + '/', cMapUrl: path.join(lib, 'cmaps') + '/', wasmUrl: path.join(lib, 'wasm') + '/' });
  try {
    const pdf = await task.promise, opened = performance.now() - start, n = pick(pdf.numPages);
    await (await pdf.getPage(n)).getOperatorList();
    const s = ((performance.now() - start) / 1000).toFixed(1);
    return `p${n}: ${s}s (open ${(opened / 1000).toFixed(1)}s) ${stats.requests} req ${(stats.bytes / 1e6).toFixed(1)}MB`;
  } finally {
    try { await task.destroy(); } finally { fs.closeSync(fd); }
  }
}

for (const file of args) {
  const size = fs.statSync(file).size, line = [`${path.basename(file).slice(0, 50)} | ${(size / 1e6).toFixed(0)}MB whole=${(size / bytesPerMs / 1000).toFixed(0)}s`];
  for (const pick of [() => 1, (n) => Math.ceil(n / 2)]) {
    try { line.push(await measure(file, pick)); } catch (e) { line.push(`FAILED ${e.message}`); }
  }
  console.log(line.join(' | '));
}
process.exit(0);
