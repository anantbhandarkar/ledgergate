import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ICONS = {
  alert: '<path d="M10.3 3.9 2.8 17a2 2 0 0 0 1.7 3h15a2 2 0 0 0 1.7-3l-7.5-13a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 4h.01"/>',
  arrow: '<path d="M5 12h14m-6-6 6 6-6 6"/>',
  book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21V5.5Z"/><path d="M4 17a2.5 2.5 0 0 1 2.5-2.5H20M8 7h8"/>',
  bolt: '<path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  cloud: '<path d="M7 18h10a4 4 0 0 0 .4-8A6 6 0 0 0 6 9a4.5 4.5 0 0 0 1 9Z"/>',
  code: '<path d="m8 8-4 4 4 4m8-8 4 4-4 4m-3-11-2 14"/>',
  cross: '<path d="m6 6 12 12M18 6 6 18"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  document: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h5M9 13h6m-6 4h6"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 20h16"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h5"/>',
  filter: '<path d="M4 5h16l-6.5 7.5V19l-3 1v-7.5L4 5Z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.6.9L16 20h-3l-.3-1.8a8 8 0 0 1-1.7-.7l-1.6.9-2-2.1.9-1.6a8 8 0 0 1-.6-1.7L6 12.5v-3l1.8-.3a8 8 0 0 1 .7-1.6l-.9-1.7 2.1-2 1.6.9a8 8 0 0 1 1.7-.6L13.5 2h3l.3 1.8a8 8 0 0 1 1.6.7l1.7-.9 2 2.1-.9 1.6a8 8 0 0 1 .6 1.7l1.8.3v3l-1.8.3a8 8 0 0 1-.4 1.4Z" transform="translate(-2 -1) scale(.92)"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/>',
  hand: '<path d="M8 12V6a1.5 1.5 0 0 1 3 0v5-6a1.5 1.5 0 0 1 3 0v6-4a1.5 1.5 0 0 1 3 0v6-2a1.5 1.5 0 0 1 3 0v5a7 7 0 0 1-7 7h-1a7 7 0 0 1-5.5-2.7L4 16a1.7 1.7 0 0 1 2.5-2.3L8 15"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  lock: '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
  network: '<circle cx="5" cy="12" r="2.5"/><circle cx="19" cy="5" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="m7.4 10.8 9.2-4.6m-9.2 7 9.2 4.6"/>',
  package: '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 5v9l9 5 9-5V8m-9 5v9m-4-16 9 5"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 9A7 7 0 0 1 18 6l2 1m-16 10 2 1a7 7 0 0 0 12.5-3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01m4-9h6m-6 9h6"/>',
  shield: '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
  spark: '<path d="m12 3 1.8 6.2L20 11l-6.2 1.8L12 19l-1.8-6.2L4 11l6.2-1.8L12 3Zm7 12 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  upload: '<path d="M12 16V4m-5 5 5-5 5 5M4 20h16"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2m6-10a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm6-7.8a4 4 0 0 1 0 7.6m2 4.2a4 4 0 0 1 3 3.9V21"/>',
  wait: '<circle cx="12" cy="12" r="9"/><path d="M8 8h8M8 16h8m-7-8c0 2.4 2 2.8 3 4s3 1.6 3 4"/>',
};
export const ICON_NAMES = Object.freeze(Object.keys(ICONS));

const BUILTIN_TERMS = new Set(['PDF', 'HTML', 'CSS', 'JSON', 'API', 'AI', 'CPU', 'GPU', 'RAM', 'GB', 'MB', 'USD', 'OK', 'URL', 'CLI']);
const STATES = {
  neutral: null,
  pass: { icon: 'check', label: 'Pass' },
  warn: { icon: 'alert', label: 'Warning' },
  fail: { icon: 'cross', label: 'Failure' },
  highlight: { icon: 'spark', label: 'Highlighted' },
};

const STYLES = `
.viz {
  --viz-bg: #ffffff;
  --viz-card: #ffffff;
  --viz-border: #c8d1dc;
  --viz-text: #17212b;
  --viz-muted: #536273;
  --viz-pass: #137a4b;
  --viz-warn: #8a5a00;
  --viz-fail: #b3261e;
  --viz-accent: #2459a6;
  box-sizing: border-box;
  container-type: inline-size;
  color: var(--viz-text);
  font: inherit;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  inline-size: 100%;
  max-inline-size: 100%;
  margin: 1rem 0;
  overflow-wrap: break-word;
}
.viz *, .viz *::before, .viz *::after { box-sizing: border-box; min-inline-size: 0; }
/* The figure carries viz-<type> too; keep it a block so wrapper rules such as .viz-diff do not turn the figure into a grid. */
figure.viz { display: block; }
.viz article, .viz section, .viz ol, .viz ul, .viz p, .viz h2, .viz h3, .viz figure { margin: 0; }
.viz h2, .viz h3 { color: var(--viz-text); font: inherit; font-weight: 700; line-height: 1.25; }
.viz h2.viz-heading { margin-block-end: .5rem; font-size: 1.2em; }
.viz p, .viz small, .viz span { overflow-wrap: break-word; }
.viz-card {
  display: grid;
  align-content: start;
  gap: .4rem;
  padding: .85rem;
  border: 1px solid var(--viz-border);
  border-radius: .8rem;
  background: var(--viz-card);
  color: var(--viz-text);
}
.viz-card-title { display: flex; align-items: center; gap: .45rem; font-weight: 700; }
.viz-card-line { color: var(--viz-muted); line-height: 1.4; }
.viz-example { color: var(--viz-muted); font-size: .9em; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.viz-icon { display: inline-flex; flex: 0 0 auto; inline-size: 1.35rem; block-size: 1.35rem; align-items: center; justify-content: center; color: currentColor; }
.viz-icon svg, .viz-arrow { display: block; inline-size: 1.35rem; block-size: 1.35rem; fill: none; stroke: currentColor; stroke-linecap: round; stroke-linejoin: round; stroke-width: 1.8; }
.viz-emoji { font-size: 1.2rem; }
.viz-state { display: inline-flex; flex: 0 0 auto; align-items: center; justify-content: center; inline-size: 1.4rem; block-size: 1.4rem; border: 1px solid currentColor; border-radius: 50%; }
.viz-state svg { inline-size: .9rem; block-size: .9rem; fill: none; stroke: currentColor; stroke-linecap: round; stroke-linejoin: round; stroke-width: 2; }
.viz-state-pass { color: var(--viz-pass); border-style: solid; }
.viz-state-warn { color: var(--viz-warn); border-style: dashed; }
.viz-state-fail { color: var(--viz-fail); border-style: double; border-width: 3px; }
.viz-state-highlight { color: var(--viz-accent); border-radius: .25rem; }
.viz-sr { position: absolute; inline-size: 1px; block-size: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap; border: 0; }
.viz-caption { margin-block-start: .6rem; color: var(--viz-muted); font-weight: 600; }
.viz-flow-steps, .viz-line-stations, .viz-timeline-list { display: flex; align-items: stretch; gap: .65rem; padding: 0; list-style: none; }
.viz-flow-step, .viz-line-station { display: flex; flex: 1 1 0; align-items: center; gap: .55rem; }
.viz-flow-step .viz-card, .viz-line-station .viz-card, .viz-timeline-event .viz-card { flex: 1 1 auto; }
.viz-arrow { flex: 0 0 auto; color: var(--viz-accent); }
.viz-line { display: grid; gap: .75rem; }
.viz-line-ends { display: grid; grid-template-columns: minmax(0,1fr) auto minmax(0,1fr); align-items: center; gap: .65rem; }
.viz-line-ends > :last-child { text-align: end; }
.viz-transform-strip { display: flex; justify-content: space-between; gap: .35rem; color: var(--viz-muted); font-size: .82rem; }
.viz-transform-strip span { padding: .15rem .35rem; border: 1px solid var(--viz-border); border-radius: .3rem; }
.viz-fork, .viz-diff, .viz-fanout, .viz-cascade, .viz-boundary-grid { display: grid; gap: .8rem; }
.viz-fork-question { max-inline-size: 34rem; margin-inline: auto !important; }
.viz-fork-connector { justify-self: center; transform: rotate(90deg); }
.viz-fork-branches { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: .7rem; }
.viz-branch, .viz-cascade-option { display: grid; align-content: start; gap: .4rem; padding: .55rem; border: 1px solid var(--viz-border); border-radius: .75rem; }
.viz-condition { color: var(--viz-accent); font-weight: 700; }
.viz-compare { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: .75rem; }
.viz-compare-option { display: grid; align-content: start; gap: .55rem; padding: .75rem; border: 1px solid var(--viz-border); border-radius: .8rem; background: var(--viz-card); }
.viz-compare-head { display: flex; align-items: center; gap: .45rem; font-weight: 700; }
.viz-compare-value { display: grid; grid-template-columns: minmax(4.5rem, .75fr) minmax(0, 1fr); gap: .45rem; padding-block-start: .45rem; border-block-start: 1px solid var(--viz-border); }
.viz-compare-label { color: var(--viz-muted); }
.viz-gauges, .viz-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: .75rem; }
.viz-gauge { display: grid; gap: .6rem; padding: .85rem; border: 1px solid var(--viz-border); border-radius: .8rem; background: var(--viz-card); }
.viz-meter { position: relative; min-block-size: 1rem; border: 1px solid var(--viz-border); border-radius: 999px; background: var(--viz-bg); }
.viz-meter-fill { display: block; inline-size: var(--viz-meter, 0%); block-size: .9rem; border-radius: inherit; background: var(--viz-accent); }
.viz-meter-threshold { position: absolute; inset-block: -.25rem; inset-inline-start: var(--viz-threshold, 100%); border-inline-start: 2px dashed var(--viz-warn); }
.viz-ring { display: grid; place-items: center; inline-size: 5rem; aspect-ratio: 1; border-radius: 50%; background: conic-gradient(var(--viz-accent) 0 var(--viz-meter, 0%), var(--viz-border) var(--viz-meter, 0%) 100%); }
.viz-ring::before { content: ""; grid-area: 1 / 1; inline-size: 3.5rem; aspect-ratio: 1; border-radius: 50%; background: var(--viz-card); }
.viz-ring-value { grid-area: 1 / 1; z-index: 1; font-weight: 700; }
.viz-ladder { display: flex; align-items: center; gap: .55rem; }
.viz-ladder-track { position: relative; display: flex; flex-direction: column-reverse; gap: .18rem; inline-size: 3.5rem; }
.viz-ladder-rung { display: block; min-block-size: .5rem; border: 1px solid var(--viz-border); border-radius: .2rem; background: var(--viz-bg); }
.viz-ladder-rung-active { background: var(--viz-accent); }
.viz-ladder-threshold { position: absolute; inset-inline: -.2rem; inset-block-end: var(--viz-threshold, 100%); border-block-start: 2px dashed var(--viz-warn); }
.viz-layer-stack { display: grid; gap: .35rem; }
.viz-layer-nest { padding: .5rem; border: 1px solid var(--viz-border); border-radius: .9rem; background: color-mix(in srgb, var(--viz-card) 80%, var(--viz-accent)); }
.viz-loop { display: grid; grid-template-columns: minmax(0,1fr) minmax(8rem,auto) minmax(0,1fr); align-items: center; gap: .75rem; }
.viz-loop-path { display: grid; justify-items: center; gap: .4rem; color: var(--viz-accent); text-align: center; }
.viz-loop-path svg { inline-size: 3rem; block-size: 2rem; fill: none; stroke: currentColor; stroke-width: 2; }
.viz-actor-heads { display: grid; grid-template-columns: repeat(var(--viz-actor-count), minmax(0, 1fr)); gap: .65rem; }
.viz-actor { display: flex; align-items: center; gap: .5rem; padding: .6rem; border-block-end: 2px solid var(--viz-border); font-weight: 700; }
.viz-swimlane-hops { display: grid; grid-template-columns: repeat(var(--viz-actor-count), minmax(0, 1fr)); gap: .65rem; padding: 0; list-style: none; }
.viz-lane-card { position: relative; display: grid; grid-column: var(--viz-actor-column); grid-row: var(--viz-hop-row); align-content: start; gap: .45rem; }
.viz-actor-pill { justify-self: start; padding: .2rem .5rem; border: 1px solid var(--viz-accent); border-radius: 999px; color: var(--viz-accent); font-size: .82rem; }
.viz-lane-handoff { position: absolute; z-index: 1; inset-block-start: 50%; inset-inline-start: calc(100% + .1rem); transform: translateY(-50%); }
.viz-lane-handoff-backward { inset-inline-start: auto; inset-inline-end: calc(100% + .1rem); transform: translateY(-50%) rotate(180deg); }
.viz-diff { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: stretch; }
.viz-diff-side { display: grid; align-content: start; gap: .5rem; }
.viz-diff-change { grid-column: 1 / -1; justify-self: center; padding: .3rem .65rem; border: 1px solid var(--viz-accent); border-radius: 999px; color: var(--viz-accent); font-weight: 700; }
.viz-anatomy { display: grid; gap: .8rem; }
.viz-code { max-inline-size: 100%; overflow-wrap: anywhere; white-space: pre-wrap; padding: .8rem; border: 1px solid var(--viz-border); border-radius: .6rem; background: var(--viz-card); color: var(--viz-text); font: .95em/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.viz-code-mark { text-decoration: underline; text-decoration-color: var(--viz-accent); text-decoration-thickness: .18em; text-underline-offset: .2em; }
.viz-parts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr)); gap: .55rem; }
.viz-boundary { padding: .8rem; border: 2px dashed var(--viz-warn); border-radius: 1rem; }
.viz-boundary h3 { margin-block-end: .6rem; }
.viz-boundary-grid { grid-template-columns: repeat(2, minmax(0,1fr)); }
.viz-zone { display: grid; align-content: start; gap: .5rem; }
.viz-zone-label { color: var(--viz-muted); font-weight: 700; }
.viz-funnel { display: grid; justify-items: center; gap: .5rem; }
.viz-funnel-stage { inline-size: var(--viz-width, 100%); padding: .7rem .9rem; border: 1px solid var(--viz-border); background: var(--viz-card); clip-path: polygon(0 0,100% 0,88% 100%,12% 100%); text-align: center; }
.viz-funnel-stage h3 { font-weight: 700; }
.viz-timeline-list { align-items: start; }
.viz-timeline-event { position: relative; display: grid; flex: 1 1 0; gap: .45rem; }
.viz-time { color: var(--viz-accent); font-weight: 700; }
.viz-fanout-source, .viz-fanout-result { max-inline-size: 30rem; justify-self: center; }
.viz-fanout-tasks { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr)); gap: .65rem; }
.viz-fanout-label { color: var(--viz-muted); text-align: center; }
.viz-cascade { grid-template-columns: minmax(0, 1fr); max-inline-size: 44rem; margin-inline: auto !important; }
.viz-cascade-option { grid-template-columns: minmax(0,1fr) auto; align-items: center; }
.viz-cascade-option .viz-card { grid-column: 1 / -1; }
.viz-term { display: inline-flex; align-items: baseline; flex-wrap: wrap; gap: .35rem; padding: .12rem .45rem; border: 1px solid var(--viz-border); border-radius: .45rem; background: var(--viz-card); }
.viz-term abbr { color: var(--viz-accent); font-weight: 700; text-decoration: underline dotted; text-underline-offset: .16em; }
.viz-term-plain { color: var(--viz-muted); }
/* 5+ steps need more room: stack below 880px so titles never break inside a word. */
@container (max-width: 880px) {
  .viz-flow-steps:has(> li:nth-child(5)), .viz-line-stations:has(> li:nth-child(5)) { flex-direction: column; gap: 0; }
  .viz-flow-steps:has(> li:nth-child(5)) > .viz-flow-step, .viz-line-stations:has(> li:nth-child(5)) > .viz-line-station { flex-direction: column; align-items: stretch; gap: 0; }
  .viz-flow-steps:has(> li:nth-child(5)) .viz-arrow, .viz-line-stations:has(> li:nth-child(5)) .viz-arrow { align-self: center; margin-block: .35rem; transform: rotate(90deg); }
}
/* 4+ steps need more room: stack below 700px so titles never break inside a word. */
@container (max-width: 700px) {
  .viz-flow-steps:has(> li:nth-child(4)), .viz-line-stations:has(> li:nth-child(4)) { flex-direction: column; gap: 0; }
  .viz-flow-steps:has(> li:nth-child(4)) > .viz-flow-step, .viz-line-stations:has(> li:nth-child(4)) > .viz-line-station { flex-direction: column; align-items: stretch; gap: 0; }
  .viz-flow-steps:has(> li:nth-child(4)) .viz-arrow, .viz-line-stations:has(> li:nth-child(4)) .viz-arrow { align-self: center; margin-block: .35rem; transform: rotate(90deg); }
}
@container (max-width: 520px) {
  .viz-flow-steps, .viz-line-stations, .viz-timeline-list { flex-direction: column; }
  .viz-flow-steps, .viz-flow-step { gap: 0; }
  .viz-flow-step, .viz-line-station { flex-direction: column; align-items: stretch; }
  .viz-flow-step > .viz-arrow { align-self: center; margin-block: .35rem; }
  .viz-arrow { transform: rotate(90deg); }
  .viz-line-ends { grid-template-columns: minmax(0, 1fr); }
  .viz-line-ends > :last-child { text-align: start; }
  .viz-compare, .viz-fork-branches, .viz-fanout-tasks, .viz-boundary-grid, .viz-diff { grid-template-columns: minmax(0,1fr); }
  .viz-diff-change { grid-column: auto; }
  .viz-loop { grid-template-columns: minmax(0,1fr); }
  .viz-loop-path svg { transform: rotate(90deg); }
  .viz-actor-heads { display: none; }
  .viz-swimlane-hops { grid-template-columns: minmax(0,1fr); }
  .viz-lane-card { grid-column: auto; grid-row: auto; }
  .viz-lane-handoff { display: none; }
  .viz-cascade-option { grid-template-columns: minmax(0,1fr); }
}
html[data-theme="dark"] body { background: #0d1117; color: #f0f4f8; }
:root[data-theme="dark"] .viz {
  --viz-bg: #141a21;
  --viz-card: #1d2630;
  --viz-border: #526171;
  --viz-text: #f0f4f8;
  --viz-muted: #bec9d5;
  --viz-pass: #65d59b;
  --viz-warn: #ffd166;
  --viz-fail: #ff8c82;
  --viz-accent: #91b9ff;
}
#viz-theme-toggle { position: fixed; top: 8px; right: 8px; z-index: 1000; inline-size: 44px; block-size: 44px; padding: 0; border: 1px solid #526171; border-radius: 50%; background: #ffffff; color: #17212b; font: 22px/1 system-ui, sans-serif; cursor: pointer; }
#viz-theme-toggle:focus-visible { outline: 3px solid #3456a1; outline-offset: 2px; }
:root[data-theme="dark"] #viz-theme-toggle { background: #1d2630; color: #f0f4f8; border-color: #91b9ff; }
:root[data-theme="dark"] #viz-theme-toggle:focus-visible { outline-color: #91b9ff; }
@media (prefers-reduced-motion: reduce) {
  .viz *, .viz *::before, .viz *::after { scroll-behavior: auto !important; animation-duration: .01ms !important; animation-iteration-count: 1 !important; transition-duration: .01ms !important; }
}
`;

const escapeHTML = (value) => String(value).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
const isRecord = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const words = (value) => String(value).trim().split(/\s+/u).filter(Boolean);
const wordCount = (value) => words(value).length;
const nameOf = (item) => item?.title ?? item?.label;
const allowedTerms = (values) => new Set(Array.isArray(values) ? values.map(String) : []);

function isEmoji(value) {
  if (typeof value !== 'string' || !value) return false;
  const segments = [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(value)];
  return segments.length === 1 && /[\p{Extended_Pictographic}\p{Emoji_Presentation}]/u.test(value);
}

function iconMarkup(icon, component, field) {
  if (typeof icon !== 'string' || !icon) throw new Error(`${component} field ${field}: icon must be a built-in icon name or one emoji`);
  if (Object.hasOwn(ICONS, icon)) return `<span class="viz-icon" aria-hidden="true"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[icon]}</svg></span>`;
  if (isEmoji(icon)) return `<span class="viz-icon viz-emoji" aria-hidden="true">${escapeHTML(icon)}</span>`;
  throw new Error(`${component} field ${field}: unknown icon "${escapeHTML(icon)}"`);
}

function findShorthand(value, allow = new Set()) {
  const checks = [
    ['code id', /\b[A-Z]\d+\b/gu],
    ['tag-like token', /\b[\p{L}\d]+(?:[-_][\p{L}\d]+)+\b/gu],
    ['named pack or stage', /\b(?:Pack|Package|Stage|Level)\s+[A-Z\d]\b/giu],
    ['abbreviation', /\b[A-Z]{2,}\b/gu],
  ];
  for (const [rule, regex] of checks) {
    const matches = [...String(value).matchAll(regex)];
    for (const match of matches) {
      const token = match[0];
      if (rule === 'tag-like token') {
        const hyphens = (token.match(/-/gu) ?? []).length;
        if (!/\d/u.test(token) && hyphens < 2) continue;
      }
      if (rule === 'abbreviation' && BUILTIN_TERMS.has(token)) continue;
      if (allow.has(token) || allow.has(token.toLowerCase())) continue;
      return { rule, token };
    }
  }
  return null;
}

function validateText(value, component, field, allow, limits = {}) {
  if (value === undefined || value === null) return;
  if (typeof value !== 'string') throw new Error(`${component} field ${field}: expected text`);
  if (limits.required && !value.trim()) throw new Error(`${component} field ${field}: text is required`);
  if (limits.title && (wordCount(value) > 3 || value.length > 24)) throw new Error(`${component} field ${field}: title must be at most 3 words and 24 characters`);
  if (limits.short && value.length > limits.short) throw new Error(`${component} field ${field}: text must be at most ${limits.short} characters`);
  if (/\.md\b|\.py\b|\.json\b|\.sh\b|\bSources\s*:/iu.test(value) || /\bsee\s+(?:the\s+)?[\w./-]+\.(?:md|py|json|sh)\b/iu.test(value) || /\bsee\s+(?:the\s+)?[A-Z][A-Z\d_-]{1,}\b/iu.test(value)) {
    throw new Error(`${component} field ${field}: remove file and source pointers`);
  }
  const found = findShorthand(value, allow);
  if (found) {
    throw new Error(`${component} field ${field}: shorthand "${found.token}" (${found.rule}) needs a plain name or spec.allow entry`);
  }
}

function validateTree(value, component, allow, path = '') {
  if (typeof value === 'string') {
    if (!/(?:^|\.)(?:icon|state|mode|type|id|from|to)$/u.test(path)) validateText(value, component, path || 'value', allow);
    return;
  }
  if (Array.isArray(value)) {
    value.forEach((item, index) => validateTree(item, component, allow, `${path}[${index}]`));
    return;
  }
  if (!isRecord(value)) return;
  for (const [key, child] of Object.entries(value)) {
    if (key === 'allow') continue;
    const childPath = path ? `${path}.${key}` : key;
    if (['title', 'label'].includes(key)) validateText(child, component, childPath, allow, { title: true, required: true });
    else if (key === 'line' || key === 'example') validateText(child, component, childPath, allow, { short: 60 });
    else validateTree(child, component, allow, childPath);
  }
}

function validateBox(item, component, field, allow) {
  if (!isRecord(item)) throw new Error(`${component} field ${field}: expected a BoxItem object`);
  validateText(item.title, component, `${field}.title`, allow, { title: true, required: true });
  validateText(item.line, component, `${field}.line`, allow, { short: 60 });
  validateText(item.example, component, `${field}.example`, allow, { short: 60 });
  if (!Object.hasOwn(STATES, item.state ?? 'neutral')) throw new Error(`${component} field ${field}.state: expected neutral, pass, warn, fail, or highlight`);
  iconMarkup(item.icon, component, `${field}.icon`);
  return { ...item, state: item.state ?? 'neutral' };
}

function stateBadge(state) {
  const config = STATES[state];
  if (!config) return '';
  const svg = `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[config.icon]}</svg>`;
  return `<span class="viz-state viz-state-${state}" aria-label="${config.label}">${svg}<span class="viz-sr">${config.label}</span></span>`;
}

function card(item, component, field, allow) {
  const value = validateBox(item, component, field, allow);
  const icon = iconMarkup(value.icon, component, `${field}.icon`);
  const line = value.line ? `<p class="viz-card-line">${escapeHTML(value.line)}</p>` : '';
  const example = value.example ? `<small class="viz-example">${escapeHTML(value.example)}</small>` : '';
  return `<article class="viz-card viz-state-${value.state}"><h3 class="viz-card-title">${icon}${escapeHTML(value.title)}${stateBadge(value.state)}</h3>${line}${example}</article>`;
}

function ensureArray(value, component, field) {
  if (!Array.isArray(value)) throw new Error(`${component} field ${field}: expected an array`);
  return value;
}

function validateChoices(options, component, field) {
  ensureArray(options, component, field);
  if (options.length > 4) throw new Error(`${component} field ${field}: maximum 4 options`);
}

function normalizeData(type, data) {
  if (Array.isArray(data)) {
    if (type === 'flow') return { steps: data };
    if (type === 'tiles') return { items: data };
    if (type === 'layers') return { bands: data };
    if (type === 'funnel') return { stages: data };
    if (type === 'timeline') return { events: data };
    if (type === 'cascade') return { options: data };
    if (type === 'gauge') return { items: data };
  }
  return isRecord(data) ? data : {};
}

function arrow(className = '') {
  return `<svg class="viz-arrow${className ? ` ${className}` : ''}" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 12h15m-6-6 6 6-6 6"/></svg>`;
}

function renderFlow(data, component, allow) {
  const steps = ensureArray(data.steps, component, 'steps');
  if (steps.length > 6) throw new Error(`${component} field steps: more than 6 steps; split into phases`);
  const html = steps.map((step, index) => `<li class="viz-flow-step">${card(step, component, `steps[${index}]`, allow)}${index < steps.length - 1 ? arrow() : ''}</li>`).join('');
  return `<ol class="viz-flow-steps">${html}</ol>`;
}

function renderLine(data, component, allow) {
  const stations = ensureArray(data.stations, component, 'stations');
  if (stations.length > 6) throw new Error(`${component} field stations: more than 6 steps; split into phases`);
  const endpoint = (value, field, fallbackTitle) => {
    const item = typeof value === 'string' ? { icon: 'file', title: fallbackTitle, line: value } : value;
    return card(item, component, field, allow);
  };
  const stationHtml = stations.map((station, index) => {
    if (!isRecord(station)) throw new Error(`${component} field stations[${index}]: expected an object`);
    const item = station.item ?? station.step ?? Object.fromEntries(Object.entries(station).filter(([key]) => !['in', 'out', 'input', 'output'].includes(key)));
    const input = station.in ?? station.input ?? '';
    const output = station.out ?? station.output ?? '';
    validateText(String(input), component, `stations[${index}].in`, allow, { short: 60 });
    validateText(String(output), component, `stations[${index}].out`, allow, { short: 60 });
    return `<li class="viz-line-station">${card(item, component, `stations[${index}]`, allow)}<div class="viz-transform-strip"><span>In: ${escapeHTML(input)}</span><span>Out: ${escapeHTML(output)}</span></div>${index < stations.length - 1 ? arrow() : ''}</li>`;
  }).join('');
  return `<div class="viz-line"><div class="viz-line-ends">${endpoint(data.raw ?? data.input, 'raw', 'Raw input')}${arrow()}${endpoint(data.product ?? data.output, 'product', 'Product')}</div><ol class="viz-line-stations">${stationHtml}</ol></div>`;
}

function renderFork(data, component, allow) {
  const branches = ensureArray(data.branches, component, 'branches');
  validateChoices(branches, component, 'branches');
  const question = card(data.question, component, 'question', allow);
  const branchHtml = branches.map((branch, index) => {
    validateText(branch.when, component, `branches[${index}].when`, allow, { required: true });
    return `<div class="viz-branch"><div class="viz-condition">${escapeHTML(branch.when)}</div>${card(branch.outcome, component, `branches[${index}].outcome`, allow)}</div>`;
  }).join('');
  return `<div class="viz-fork"><div class="viz-fork-question">${question}</div><div class="viz-fork-connector">${arrow()}</div><div class="viz-fork-branches">${branchHtml}</div></div>`;
}

function renderCompare(data, component, allow) {
  const rows = ensureArray(data.rows, component, 'rows');
  const options = ensureArray(data.options, component, 'options');
  validateChoices(options, component, 'options');
  const labels = rows.map((row, index) => {
    const value = typeof row === 'string' ? row : row?.label ?? row?.title;
    validateText(value, component, `rows[${index}]`, allow, { title: true, required: true });
    return value;
  });
  const html = options.map((option, index) => {
    validateText(option.title, component, `options[${index}].title`, allow, { title: true, required: true });
    const head = `${iconMarkup(option.icon ?? 'target', component, `options[${index}].icon`)}${escapeHTML(option.title)}`;
    const values = ensureArray(option.values ?? [], component, `options[${index}].values`);
    const valueRows = labels.map((label, rowIndex) => {
      const value = values[rowIndex] ?? '';
      const text = isRecord(value) ? (value.text ?? value.title ?? '') : String(value);
      validateText(text, component, `options[${index}].values[${rowIndex}]`, allow);
      return `<div class="viz-compare-value"><span class="viz-compare-label">${escapeHTML(label)}</span><span>${escapeHTML(text)}</span></div>`;
    }).join('');
    const badge = option.badge ? `<small class="viz-example">${escapeHTML(option.badge)}</small>` : '';
    return `<article class="viz-compare-option"><h3 class="viz-compare-head">${head}</h3>${badge}${valueRows}</article>`;
  }).join('');
  return `<div class="viz-compare">${html}</div>`;
}

function renderGauge(data, component, allow) {
  const mode = data.mode ?? 'bar';
  if (!['bar', 'ring', 'ladder'].includes(mode)) throw new Error(`${component} field mode: expected bar, ring, or ladder`);
  const items = ensureArray(data.items, component, 'items');
  const html = items.map((item, index) => {
    const label = item.label ?? item.title;
    validateText(label, component, `items[${index}].label`, allow, { title: true, required: true });
    validateText(item.unit, component, `items[${index}].unit`, allow);
    validateText(item.example, component, `items[${index}].example`, allow, { short: 60 });
    const value = Number(item.value);
    const max = Number(item.max);
    if (!Number.isFinite(value) || !Number.isFinite(max) || max <= 0 || value < 0 || value > max) throw new Error(`${component} field items[${index}].value: value and max must be numbers with 0 <= value <= max and max > 0`);
    const threshold = item.threshold === undefined ? null : Number(item.threshold);
    if (threshold !== null && (!Number.isFinite(threshold) || threshold < 0 || threshold > max)) throw new Error(`${component} field items[${index}].threshold: expected a number between 0 and max`);
    const percent = (value / max) * 100;
    const thresholdStyle = threshold === null ? '' : `--viz-threshold:${(threshold / max) * 100}%;`;
    const common = `role="meter" aria-label="${escapeHTML(label)}" aria-valuemin="0" aria-valuemax="${max}" aria-valuenow="${value}"`;
    const visual = mode === 'ring'
      ? `<div class="viz-ring" style="--viz-meter:${percent}%" ${common}><span class="viz-ring-value">${escapeHTML(value)}${escapeHTML(item.unit ?? '')}</span></div>`
      : mode === 'ladder'
        ? `<div class="viz-ladder" ${common}><span>${escapeHTML(value)} of ${escapeHTML(max)}</span><span class="viz-ladder-track" style="--viz-threshold:${threshold === null ? 100 : (threshold / max) * 100}%">${Array.from({ length: 5 }, (_, rung) => `<span class="viz-ladder-rung${rung < Math.ceil(percent / 20) ? ' viz-ladder-rung-active' : ''}"></span>`).join('')}${threshold === null ? '' : '<span class="viz-ladder-threshold" aria-hidden="true"></span>'}</span></div>`
        : `<div class="viz-meter" ${common} style="${thresholdStyle}--viz-meter:${percent}%"><span class="viz-meter-fill"></span>${threshold === null ? '' : '<span class="viz-meter-threshold" aria-hidden="true"></span>'}</div>`;
    const example = item.example ? `<small class="viz-example">${escapeHTML(item.example)}</small>` : '';
    return `<article class="viz-gauge"><h3>${escapeHTML(label)}</h3><strong>${escapeHTML(value)}${item.unit ? ` ${escapeHTML(item.unit)}` : ''} <span class="viz-example">of ${escapeHTML(max)}${item.unit ? ` ${escapeHTML(item.unit)}` : ''}</span></strong>${visual}${example}</article>`;
  }).join('');
  return `<div class="viz-gauges viz-gauges-${mode}">${html}</div>`;
}

function renderTiles(data, component, allow) {
  const items = ensureArray(data.items, component, 'items');
  return `<div class="viz-tiles">${items.map((item, index) => card(item, component, `items[${index}]`, allow)).join('')}</div>`;
}

function renderLayers(data, component, allow) {
  const bands = ensureArray(data.bands ?? data.items, component, 'bands');
  const mode = data.mode ?? 'stacked';
  if (!['stacked', 'nested'].includes(mode)) throw new Error(`${component} field mode: expected stacked or nested`);
  const cards = bands.map((item, index) => card(item, component, `bands[${index}]`, allow));
  if (mode === 'stacked') return `<div class="viz-layer-stack">${cards.join('')}</div>`;
  return cards.reduceRight((inner, outer) => `<div class="viz-layer-nest">${outer}${inner}</div>`, '<span class="viz-sr">Innermost part</span>');
}

function renderLoop(data, component, allow) {
  validateText(data.condition, component, 'condition', allow, { required: true });
  const step = card(data.step, component, 'step', allow);
  const exit = card(data.exit, component, 'exit', allow);
  return `<div class="viz-loop">${step}<div class="viz-loop-path"><svg viewBox="0 0 48 32" aria-hidden="true" focusable="false"><path d="M42 25H14a9 9 0 0 1 0-18h18m-6-5 6 5-6 5"/></svg><span>${escapeHTML(data.condition)}</span></div>${exit}</div>`;
}

function renderSwimlane(data, component, allow) {
  const actors = ensureArray(data.actors, component, 'actors');
  const hops = ensureArray(data.hops, component, 'hops');
  if (actors.length < 2 || actors.length > 3) throw new Error(`${component} field actors: use 2 or 3 actors`);
  const ids = new Set();
  const actorById = new Map();
  const actorHtml = actors.map((actor, index) => {
    if (typeof actor.id !== 'string' || !actor.id) throw new Error(`${component} field actors[${index}].id: expected an actor id`);
    if (ids.has(actor.id)) throw new Error(`${component} field actors[${index}].id: duplicate actor id`);
    ids.add(actor.id);
    validateText(actor.name, component, `actors[${index}].name`, allow, { title: true, required: true });
    iconMarkup(actor.icon ?? 'user', component, `actors[${index}].icon`);
    actorById.set(actor.id, actor);
    return `<div class="viz-actor">${iconMarkup(actor.icon ?? 'user', component, `actors[${index}].icon`)}${escapeHTML(actor.name)}</div>`;
  }).join('');
  const hopHtml = hops.map((hop, index) => {
    const from = actorById.get(hop.from);
    const to = actorById.get(hop.to);
    if (!from || !to) throw new Error(`${component} field hops[${index}].from/to: actor id is missing`);
    const fromIndex = actors.indexOf(from);
    const toIndex = actors.indexOf(to);
    const handoff = arrow(`viz-lane-handoff${toIndex < fromIndex ? ' viz-lane-handoff-backward' : ''}`);
    return `<li class="viz-lane-card" style="--viz-actor-column:${fromIndex + 1};--viz-hop-row:${index + 1}"><span class="viz-actor-pill">${escapeHTML(from.name)} → ${escapeHTML(to.name)}</span>${card(hop.step, component, `hops[${index}].step`, allow)}${handoff}</li>`;
  }).join('');
  return `<div class="viz-swimlanes" style="--viz-actor-count:${actors.length}"><div class="viz-actor-heads">${actorHtml}</div><ol class="viz-swimlane-hops">${hopHtml}</ol></div>`;
}

function renderDiff(data, component, allow) {
  const before = { ...data.before, state: 'fail' };
  const after = { ...data.after, state: 'pass' };
  validateText(data.change, component, 'change', allow, { required: true });
  return `<div class="viz-diff"><section class="viz-diff-side"><h3>Before</h3>${card(before, component, 'before', allow)}</section><section class="viz-diff-side"><h3>After</h3>${card(after, component, 'after', allow)}</section><div class="viz-diff-change">${escapeHTML(data.change)}</div></div>`;
}

function renderAnatomy(data, component, allow) {
  validateText(data.code, component, 'code', allow, { required: true });
  const parts = ensureArray(data.parts, component, 'parts');
  const matches = parts.map((part, index) => {
    validateText(part.match, component, `parts[${index}].match`, allow, { required: true });
    if (!data.code.includes(part.match)) throw new Error(`${component} field parts[${index}].match: text is not present in code`);
    return { ...part, index };
  }).sort((a, b) => data.code.indexOf(a.match) - data.code.indexOf(b.match));
  let code = data.code;
  for (const part of [...matches].reverse()) {
    const index = code.lastIndexOf(part.match);
    code = `${code.slice(0, index)}\u0000${part.index}\u0000${part.match}\u0000${code.slice(index + part.match.length)}`;
  }
  let escapedCode = escapeHTML(code).replace(/\u0000(\d+)\u0000([\s\S]*?)\u0000/gu, '<mark class="viz-code-mark">$2</mark>');
  const partHtml = parts.map((part, index) => `<article class="viz-part"><h3>${escapeHTML(part.title)}</h3>${part.line ? `<p class="viz-card-line">${escapeHTML(part.line)}</p>` : ''}</article>`).join('');
  return `<div class="viz-anatomy"><pre class="viz-code"><code>${escapedCode}</code></pre><div class="viz-parts">${partHtml}</div></div>`;
}

function renderBoundary(data, component, allow) {
  validateText(data.zone_name, component, 'zone_name', allow, { title: true, required: true });
  const outside = ensureArray(data.outside, component, 'outside');
  const inside = ensureArray(data.inside, component, 'inside');
  return `<div class="viz-boundary"><h3>${escapeHTML(data.zone_name)}</h3><div class="viz-boundary-grid"><section class="viz-zone"><div class="viz-zone-label">Outside the boundary</div>${outside.map((item, index) => card(item, component, `outside[${index}]`, allow)).join('')}</section><section class="viz-zone"><div class="viz-zone-label">Inside the boundary</div>${inside.map((item, index) => card(item, component, `inside[${index}]`, allow)).join('')}</section></div></div>`;
}

function renderFunnel(data, component, allow) {
  const stages = ensureArray(data.stages, component, 'stages');
  const counts = stages.map((stage, index) => {
    validateText(stage.title, component, `stages[${index}].title`, allow, { title: true, required: true });
    validateText(stage.unit, component, `stages[${index}].unit`, allow);
    validateText(stage.example, component, `stages[${index}].example`, allow, { short: 60 });
    const count = Number(stage.count);
    if (!Number.isFinite(count) || count < 0) throw new Error(`${component} field stages[${index}].count: expected a non-negative number`);
    return count;
  });
  const base = Math.max(1, counts[0] ?? 1);
  return `<div class="viz-funnel">${stages.map((stage, index) => `<article class="viz-funnel-stage" style="--viz-width:${Math.min(100, Math.max(38, (counts[index] / base) * 100))}%"><h3>${escapeHTML(stage.title)}</h3><p>${escapeHTML(counts[index])}${stage.unit ? ` ${escapeHTML(stage.unit)}` : ''}</p>${stage.example ? `<small>${escapeHTML(stage.example)}</small>` : ''}</article>`).join('')}</div>`;
}

function renderTimeline(data, component, allow) {
  const events = ensureArray(data.events, component, 'events');
  const html = events.map((event, index) => {
    const time = event.time ?? event.at;
    validateText(time, component, `events[${index}].time`, allow, { required: true });
    return `<li class="viz-timeline-event"><span class="viz-time">${escapeHTML(time)}</span>${card(event, component, `events[${index}]`, allow)}${event.duration ? `<small class="viz-example">${escapeHTML(event.duration)}</small>` : ''}</li>`;
  }).join('');
  return `<ol class="viz-timeline-list">${html}</ol>`;
}

function renderFanout(data, component, allow) {
  const tasks = ensureArray(data.tasks ?? data.branches, component, 'tasks');
  const source = card(data.source, component, 'source', allow);
  const result = data.result ? card(data.result, component, 'result', allow) : '';
  return `<div class="viz-fanout"><div class="viz-fanout-source">${source}</div><div class="viz-fanout-label">Work happens in parallel</div><div class="viz-fanout-tasks">${tasks.map((task, index) => card(task, component, `tasks[${index}]`, allow)).join('')}</div><div class="viz-fanout-label">Join completed work</div>${result ? `<div class="viz-fanout-result">${result}</div>` : ''}</div>`;
}

function renderCascade(data, component, allow) {
  const options = ensureArray(data.options, component, 'options');
  const html = options.map((option, index) => {
    validateText(option.when ?? option.condition, component, `options[${index}].when`, allow);
    const outcome = option.item ?? option.outcome ?? option;
    const when = option.when ?? option.condition ?? `Attempt ${index + 1}`;
    return `<section class="viz-cascade-option"><span class="viz-condition">${escapeHTML(when)}</span>${index < options.length - 1 ? arrow() : '<span class="viz-condition">Done</span>'}${card(outcome, component, `options[${index}].outcome`, allow)}</section>`;
  }).join('');
  return `<div class="viz-cascade">${html}</div>`;
}

function renderTerm(data, component, allow) {
  validateText(data.short, component, 'short', allow, { required: true });
  validateText(data.plain, component, 'plain', allow, { required: true });
  return `<span class="viz-term"><abbr title="${escapeHTML(data.plain)}">${escapeHTML(data.short)}</abbr><span class="viz-term-plain">${escapeHTML(data.plain)}</span></span>`;
}

const RENDERERS = {
  flow: renderFlow,
  line: renderLine,
  fork: renderFork,
  compare: renderCompare,
  gauge: renderGauge,
  tiles: renderTiles,
  layers: renderLayers,
  loop: renderLoop,
  swimlane: renderSwimlane,
  diff: renderDiff,
  anatomy: renderAnatomy,
  boundary: renderBoundary,
  funnel: renderFunnel,
  timeline: renderTimeline,
  fanout: renderFanout,
  cascade: renderCascade,
  term: renderTerm,
};

function build(type, input, options = {}) {
  const renderer = RENDERERS[type];
  if (!Object.hasOwn(RENDERERS, type)) throw new Error(`unknown component "${type}"`);
  const data = normalizeData(type, input);
  const localAllow = options.allow ?? [];
  const dataAllow = data.allow ?? [];
  if (![localAllow, dataAllow].every((value) => Array.isArray(value) && value.every((item) => typeof item === 'string'))) throw new Error(`${type} field allow: expected an array of strings`);
  const allow = allowedTerms([...localAllow, ...dataAllow]);
  validateTree(data, type, allow);
  const body = renderer(data, type, allow);
  let heading = '';
  if (data.heading !== undefined) {
    validateText(data.heading, type, 'heading', allow, { title: true, required: true });
    heading = `<h2 class="viz-heading">${escapeHTML(data.heading)}</h2>`;
  }
  const caption = data.caption ? `<figcaption class="viz-caption">${escapeHTML(data.caption)}</figcaption>` : '';
  return `<figure class="viz viz-${type}">${heading}${body}${caption}</figure>`;
}

export function flow(data, options) { return build('flow', data, options); }
export function line(data, options) { return build('line', data, options); }
export function fork(data, options) { return build('fork', data, options); }
export function compare(data, options) { return build('compare', data, options); }
export function gauge(data, options) { return build('gauge', data, options); }
export function tiles(data, options) { return build('tiles', data, options); }
export function layers(data, options) { return build('layers', data, options); }
export function loop(data, options) { return build('loop', data, options); }
export function swimlane(data, options) { return build('swimlane', data, options); }
export function diff(data, options) { return build('diff', data, options); }
export function anatomy(data, options) { return build('anatomy', data, options); }
export function boundary(data, options) { return build('boundary', data, options); }
export function funnel(data, options) { return build('funnel', data, options); }
export function timeline(data, options) { return build('timeline', data, options); }
export function fanout(data, options) { return build('fanout', data, options); }
export function cascade(data, options) { return build('cascade', data, options); }
export function term(short, plain, options = {}) {
  if (isRecord(short)) return build('term', short, isRecord(plain) ? plain : options);
  return build('term', { short, plain }, options);
}

export function render(type, data, options) { return build(type, data, options); }
export function css() { return STYLES; }

// Theme: light is the default. One head script restores the saved choice before first paint and owns the toggle.
const THEME_SCRIPT = `<script id="viz-theme-init">(function(){var d=document.documentElement,k='viz-theme',t;try{t=localStorage.getItem(k)}catch(e){}if(t==='dark')d.dataset.theme='dark';function l(){var b=document.getElementById('viz-theme-toggle');if(!b)return;var x=d.dataset.theme==='dark';b.textContent=x?'\\u2600':'\\u263E';b.setAttribute('aria-label',x?'Switch to light mode':'Switch to dark mode')}window.vizTheme=function(){d.dataset.theme=d.dataset.theme==='dark'?'light':'dark';try{localStorage.setItem(k,d.dataset.theme)}catch(e){}l()};document.addEventListener('DOMContentLoaded',l)})()</script>`;
const THEME_BUTTON = '<button id="viz-theme-toggle" type="button" aria-label="Switch to dark mode" onclick="vizTheme()">\u263E</button>';
export function themeScript() { return THEME_SCRIPT; }
export function themeButton() { return THEME_BUTTON; }

function renderSpec(spec) {
  if (!isRecord(spec) || !Array.isArray(spec.components)) throw new Error('spec field components: expected an array');
  if (spec.allow !== undefined && (!Array.isArray(spec.allow) || !spec.allow.every((item) => typeof item === 'string'))) throw new Error('spec field allow: expected an array of strings');
  const allow = spec.allow ?? [];
  return spec.components.map((component, index) => {
    if (!isRecord(component) || typeof component.type !== 'string') throw new Error(`spec field components[${index}].type: expected a component type`);
    const { type, ...data } = component;
    return build(type, data, { allow });
  }).join('\n');
}

export function page(spec) {
  const titleText = spec?.title ?? 'Tutorial visuals';
  const allow = allowedTerms(spec?.allow ?? []);
  validateText(titleText, 'page', 'title', allow);
  const title = escapeHTML(titleText);
  const body = renderSpec(spec);
  return `<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>${title}</title>\n<style>\n${css()}\n</style>\n${THEME_SCRIPT}\n</head>\n<body>\n${THEME_BUTTON}\n<main>\n${body}\n</main>\n</body>\n</html>\n`;
}

function decodeEntities(text) {
  return text.replace(/&(?:amp|lt|gt|quot|apos|#39|#x[\da-f]+|#\d+);/giu, (entity) => {
    const named = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&apos;': "'", '&#39;': "'" };
    if (named[entity.toLowerCase()]) return named[entity.toLowerCase()];
    const hex = /^&#x([\da-f]+);$/iu.exec(entity);
    const dec = /^&#(\d+);$/u.exec(entity);
    const point = hex ? Number.parseInt(hex[1], 16) : dec ? Number.parseInt(dec[1], 10) : NaN;
    return Number.isFinite(point) ? String.fromCodePoint(point) : entity;
  });
}

function removeIgnored(html) {
  return String(html)
    .replace(/<!--[\s\S]*?-->/gu, ' ')
    .replace(/<(script|style|svg|code|pre)\b[^>]*>[\s\S]*?<\/\1\s*>/giu, ' ');
}

function parseTextAndBlocks(html) {
  const source = removeIgnored(html);
  const root = { tag: 'root', text: '', children: [] };
  const stack = [root];
  const nodes = [];
  const structural = new Set(['p', 'table', 'tr', 'td', 'th', 'ol', 'ul', 'li']);
  const tags = /<\/?([a-z][\w:-]*)\b[^>]*>/giu;
  const voidElements = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr']);
  let last = 0;
  for (const match of source.matchAll(tags)) {
    const text = decodeEntities(source.slice(last, match.index));
    for (const node of stack) node.text += text;
    const full = match[0];
    const name = match[1].toLowerCase();
    if (full.startsWith('</')) {
      for (let index = stack.length - 1; index > 0; index -= 1) {
        if (stack[index].tag === name) { stack.length = index; break; }
      }
    } else if (!/\/\s*>$/u.test(full) && !voidElements.has(name)) {
      const node = structural.has(name) ? { tag: name, text: '', children: [] } : { tag: name, text: '', children: [] };
      stack.at(-1).children.push(node);
      if (structural.has(name)) nodes.push(node);
      stack.push(node);
    }
    last = match.index + full.length;
  }
  const tail = decodeEntities(source.slice(last));
  for (const node of stack) node.text += tail;
  return { text: root.text, nodes, source };
}

function descendants(node, tag) {
  const result = [];
  const visit = (child) => {
    if (child.tag === tag) result.push(child);
    child.children.forEach(visit);
  };
  node.children.forEach(visit);
  return result;
}

function snippet(text, index = 0, length = 20) {
  const start = Math.max(0, index - 35);
  const end = Math.min(text.length, index + length + 45);
  return text.slice(start, end).replace(/\s+/gu, ' ').trim();
}

export function lint(html, allow = []) {
  const { text, nodes, source } = parseTextAndBlocks(html);
  const definitions = new Set();
  for (const match of source.matchAll(/<abbr\b([^>]*)>([\s\S]*?)<\/abbr\s*>/giu)) {
    const title = /\btitle\s*=\s*(["'])(.*?)\1/iu.exec(match[1]);
    if (title?.[2].trim()) {
      for (const token of match[2].match(/[A-Z][A-Z\d]{1,}/gu) ?? []) definitions.add(token);
    }
  }
  for (const match of text.matchAll(/\b[\p{L}][\p{L}\s-]{1,50}\s+\(([A-Z][A-Z\d]{1,})\)/gu)) definitions.add(match[1]);
  const allowed = new Set([...BUILTIN_TERMS, ...(Array.isArray(allow) ? allow.map(String) : [])]);
  for (const term of definitions) allowed.add(term);
  const findings = [];
  const counts = new Map();
  const messages = {
    'code-id': 'Replace code IDs with plain names.',
    'tag-like-token': 'Replace technical tags with plain names.',
    'named-pack-or-stage': 'Replace pack or stage labels with plain names.',
    abbreviation: 'Define the abbreviation once or add it to the allow list.',
    'file-name': 'Put the needed content on this page.',
    'see-pointer': 'Replace the pointer with the needed content.',
    'sources-pointer': 'Put source details next to the claim.',
    'long-paragraph': 'Break this paragraph into shorter blocks.',
    'wide-table': 'Split this table into smaller comparisons.',
    'long-table': 'Split this table into smaller sections.',
    'list-needs-flow': 'make it a flow',
  };
  const add = (rule, value, position = 0, length = value.length) => {
    const key = `${rule}\u0000${value}`;
    const existing = counts.get(key);
    if (existing) existing.count += 1;
    else {
      const item = { rule, message: messages[rule] ?? rule, count: 1, snippet: snippet(text, position, length), match: value };
      counts.set(key, item);
      findings.push(item);
    }
  };
  for (const match of text.matchAll(/\b[A-Z]\d+\b/gu)) {
    if (!allowed.has(match[0])) add('code-id', match[0], match.index, match[0].length);
  }
  for (const match of text.matchAll(/\b[\p{L}\d]+(?:[-_][\p{L}\d]+)+\b/gu)) {
    const value = match[0];
    const hyphens = (value.match(/-/gu) ?? []).length;
    if ((/\d/u.test(value) || hyphens >= 2) && !allowed.has(value)) add('tag-like-token', value, match.index, value.length);
  }
  for (const match of text.matchAll(/\b(?:Pack|Package|Stage|Level)\s+[A-Z\d]\b/giu)) {
    if (!allowed.has(match[0])) add('named-pack-or-stage', match[0], match.index, match[0].length);
  }
  for (const match of text.matchAll(/\b[A-Z][A-Z\d]{1,}\b/gu)) {
    const token = match[0];
    if (allowed.has(token)) continue;
    if (/^[A-Z]\d+$/u.test(token)) continue;
    add('abbreviation', token, match.index, token.length);
  }
  for (const match of text.matchAll(/\b[\w./-]+\.(?:md|py|json|sh)\b/giu)) add('file-name', match[0], match.index, match[0].length);
  for (const match of text.matchAll(/\bsee\s+(?:the\s+)?[\w./-]+/giu)) add('see-pointer', match[0], match.index, match[0].length);
  for (const match of text.matchAll(/\bSources\s*:/giu)) add('sources-pointer', match[0], match.index, match[0].length);
  for (const node of nodes.filter((item) => item.tag === 'p')) {
    if (wordCount(node.text) > 60) add('long-paragraph', node.text.trim(), Math.max(0, text.indexOf(node.text.trim())), node.text.trim().length);
  }
  for (const table of nodes.filter((item) => item.tag === 'table')) {
    const rows = descendants(table, 'tr');
    const columns = Math.max(0, ...rows.map((row) => row.children.filter((cell) => cell.tag === 'td' || cell.tag === 'th').length));
    if (columns > 4) add('wide-table', `${columns} columns`, Math.max(0, text.indexOf(table.text.trim())), table.text.trim().length);
    if (rows.length > 8) add('long-table', `${rows.length} rows`, Math.max(0, text.indexOf(table.text.trim())), table.text.trim().length);
  }
  for (const list of nodes.filter((item) => item.tag === 'ol' || item.tag === 'ul')) {
    const items = descendants(list, 'li');
    if (items.length && items.reduce((sum, item) => sum + wordCount(item.text), 0) / items.length > 20) {
      add('list-needs-flow', 'list items average over 20 words', Math.max(0, text.indexOf(list.text.trim())), list.text.trim().length);
    }
  }
  return { count: findings.reduce((sum, item) => sum + item.count, 0), findings };
}

function loadAllow(file) {
  const raw = readFileSync(file, 'utf8');
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) return parsed.map(String);
  } catch {}
  return raw.split(/\r?\n/u).map((value) => value.trim()).filter((value) => value && !value.startsWith('#'));
}

function cli() {
  const [command, ...args] = process.argv.slice(2);
  try {
    if (command === 'css') {
      process.stdout.write(css());
      return;
    }
    if (command === 'render') {
      if (!args[0]) throw new Error('usage: node viz.mjs render spec.json [--page]');
      const spec = JSON.parse(readFileSync(resolve(args[0]), 'utf8'));
      process.stdout.write(args.includes('--page') ? page(spec) : `${renderSpec(spec)}\n`);
      return;
    }
    if (command === 'gallery') {
      const spec = JSON.parse(readFileSync(new URL('./examples/gallery.json', import.meta.url), 'utf8'));
      process.stdout.write(page(spec));
      return;
    }
    if (command === 'sync') {
      // Replace or add the <style id="viz-css"> block in each page, so pages keep the current factory CSS.
      if (!args.length) throw new Error('usage: node viz.mjs sync page.html [more.html]');
      for (const file of args) {
        const path = resolve(file);
        const html = readFileSync(path, 'utf8');
        const block = `<style id="viz-css">${css()}</style>`;
        const re = /<style id="viz-css">[\s\S]*?<\/style>/u;
        const sre = /<script id="viz-theme-init">[\s\S]*?<\/script>/u;
        const bre = /<button id="viz-theme-toggle"[\s\S]*?<\/button>/u;
        if (!re.test(html) && !/<\/head>/iu.test(html)) throw new Error(`${file}: no viz-css block and no </head>`);
        let next = re.test(html) ? html.replace(re, () => block) : html.replace(/<\/head>/iu, () => `${block}</head>`);
        next = sre.test(next) ? next.replace(sre, () => THEME_SCRIPT) : next.replace(re, () => `${block}${THEME_SCRIPT}`);
        next = bre.test(next) ? next.replace(bre, () => THEME_BUTTON) : /<\/body>/iu.test(next) ? next.replace(/<\/body>/iu, () => `${THEME_BUTTON}</body>`) : `${next}${THEME_BUTTON}`;
        writeFileSync(path, next);
        process.stdout.write(`synced ${file}\n`);
      }
      return;
    }
    if (command === 'lint') {
      if (!args[0]) throw new Error('usage: node viz.mjs lint page.html [--allow file] [--json]');
      const allowAt = args.indexOf('--allow');
      const allow = allowAt >= 0 && args[allowAt + 1] ? loadAllow(resolve(args[allowAt + 1])) : [];
      const result = lint(readFileSync(resolve(args[0]), 'utf8'), allow);
      if (args.includes('--json')) process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
      else if (!result.count) process.stdout.write('Clean: 0 findings\n');
      else process.stdout.write(`${result.count} findings\n${result.findings.map((item) => `- ${item.message} (${item.count}): ${item.snippet}`).join('\n')}\n`);
      if (result.count) process.exitCode = 1;
      return;
    }
    throw new Error('usage: node viz.mjs {render spec.json [--page]|css|gallery|sync page.html|lint page.html [--allow file] [--json]}');
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) cli();
