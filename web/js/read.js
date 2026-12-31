// The book reader. The browser's own PDF viewer downloads a whole book (often 200 MB or more) before it can jump to a page;
// this one asks the server only for the parts of the file that hold the pages on screen.
import * as pdfjs from '/vendor/pdfjs/pdf.mjs';
// pdf_viewer.mjs reads the library from globalThis.pdfjsLib, which pdf.mjs sets, so it has to load second.
const { EventBus, FindState, PDFFindController, PDFLinkService, PDFViewer, LinkTarget } = await import('/vendor/pdfjs/web/pdf_viewer.mjs');

const $ = (id) => document.getElementById(id);
const LIB = '/vendor/pdfjs/';
const id = new URLSearchParams(location.search).get('id') || '';
const say = (text) => { $('message').textContent = text; $('message').hidden = !text; };

pdfjs.GlobalWorkerOptions.workerSrc = `${LIB}pdf.worker.mjs`;

const eventBus = new EventBus();
const linkService = new PDFLinkService({ eventBus, externalLinkTarget: LinkTarget.BLANK, externalLinkRel: 'noopener noreferrer' });
const findController = new PDFFindController({ eventBus, linkService });
const viewer = new PDFViewer({ container: $('container'), viewer: $('viewer'), eventBus, linkService, findController, annotationEditorMode: pdfjs.AnnotationEditorType.DISABLE });
linkService.setViewer(viewer);

function outlineList(items) {
  const ul = document.createElement('ul');
  for (const it of items) {
    const li = document.createElement('li'), a = document.createElement('a');
    a.textContent = it.title || 'Untitled';
    if (it.url) { a.href = it.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; } else {
      a.href = '#';
      a.addEventListener('click', (e) => { e.preventDefault(); if (it.dest) linkService.goToDestination(it.dest); if (innerWidth <= 700) showOutline(false); });
    }
    li.append(a);
    if (it.items?.length) li.append(outlineList(it.items));
    ul.append(li);
  }
  return ul;
}
function showOutline(on) { $('outline').hidden = !on; $('contents').setAttribute('aria-expanded', on); }
function showFind(on) {
  $('findbar').hidden = !on; $('search').setAttribute('aria-expanded', on);
  if (on) { $('query').focus(); $('query').select(); } else eventBus.dispatch('findbarclose', { source: window });
}
function find(type, previous = false) {
  eventBus.dispatch('find', { source: window, type, query: $('query').value, caseSensitive: false, entireWord: false, highlightAll: true, findPrevious: previous, matchDiacritics: false });
}

// "#page=12" links from the plan and the library open at that page.
const wantedPage = () => Math.max(1, parseInt(new URLSearchParams(location.hash.slice(1)).get('page'), 10) || 1);
const goTo = (n) => { viewer.currentPageNumber = Math.min(Math.max(1, n), viewer.pagesCount); };

eventBus.on('pagesinit', () => { viewer.currentScaleValue = 'page-width'; goTo(wantedPage()); });
eventBus.on('pagechanging', ({ pageNumber }) => {
  $('page').value = pageNumber;
  $('prev').disabled = pageNumber <= 1; $('next').disabled = pageNumber >= viewer.pagesCount;
  history.replaceState(null, '', `#page=${pageNumber}`);  // a reload comes back to the same page
});
eventBus.on('pagerendered', ({ error }) => say(error ? 'This page could not be loaded. Check your connection, then reload.' : ''));
const count = ({ matchesCount: m }) => { $('found').textContent = m?.total ? `${m.current} of ${m.total}` : ''; };
eventBus.on('updatefindmatchescount', count);
eventBus.on('updatefindcontrolstate', (e) => {
  if (e.state === FindState.PENDING) $('found').textContent = 'Searching…';
  else if (e.state === FindState.NOT_FOUND) $('found').textContent = 'Not found';
  else count(e);
});

$('contents').addEventListener('click', () => showOutline($('outline').hidden));
$('search').addEventListener('click', () => showFind($('findbar').hidden));
$('findbar').addEventListener('submit', (e) => { e.preventDefault(); find('again'); });
$('findprev').addEventListener('click', () => find('again', true));
$('prev').addEventListener('click', () => viewer.previousPage());
$('next').addEventListener('click', () => viewer.nextPage());
$('out').addEventListener('click', () => viewer.decreaseScale());
$('in').addEventListener('click', () => viewer.increaseScale());
$('fit').addEventListener('click', () => { viewer.currentScaleValue = 'page-width'; });
$('page').addEventListener('change', () => { const n = parseInt($('page').value, 10); if (n) goTo(n); $('page').value = viewer.currentPageNumber; });
addEventListener('hashchange', () => goTo(wantedPage()));
addEventListener('resize', () => { if (viewer.currentScaleValue === 'page-width') viewer.currentScaleValue = 'page-width'; });
addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') { e.preventDefault(); showFind(true); }
  else if (e.key === 'Escape' && !$('findbar').hidden) { showFind(false); $('container').focus(); }
});

async function open() {
  if (!/^\d+$/.test(id)) { say('This book link is not complete.'); return; }
  const url = `/api/files/${id}/open?raw=1`;
  $('whole').href = url;
  fetch(`/api/resources?ids=${id}`).then((r) => r.json()).then((d) => {
    const title = d.resources?.[0]?.title;
    if (title) { $('title').textContent = title; document.title = `${title} - IB God`; }
  }).catch(() => {});
  try {
    const pdf = await pdfjs.getDocument({
      url, disableAutoFetch: true, disableStream: true, rangeChunkSize: 65536,
      cMapUrl: `${LIB}cmaps/`, standardFontDataUrl: `${LIB}standard_fonts/`, wasmUrl: `${LIB}wasm/`, iccUrl: `${LIB}iccs/`, disableWorkerRendering: true,
    }).promise;
    $('pages').textContent = `/ ${pdf.numPages}`;
    linkService.setDocument(pdf); viewer.setDocument(pdf); findController.setDocument(pdf);
    await viewer.onePageRendered;  // the contents list can wait until the page is on screen
    const outline = await pdf.getOutline();
    if (outline?.length) { $('outline').append(outlineList(outline)); $('contents').disabled = false; }
  } catch (e) {
    console.error(e);
    say(e?.status === 404 ? 'This file was not found, or you do not have access to it.' : 'The book could not be opened. Reload to try again, or use "Full file".');
  }
}
open();
