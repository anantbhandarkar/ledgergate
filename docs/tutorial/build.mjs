// Builds docs/tutorial/index.html from the diagram specs below.
// Run: node docs/tutorial/build.mjs   (Node 20+, no dependencies)
import { writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as v from './tools/viz.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const allow = ['R01', 'R02', 'R03', 'R04', 'R09', 'R10', 'R29', 'ACH', 'MCP', 'DORA', 'NACHA', 'SQL', 'PR', 'PRs', 'ID', 'HTTP', 'POST', 'R05', 'R07', 'ALICE', 'TEST', 'PAY000041', 'abc-123', 'SHA', 'SHA-256', 'moov-io', 'Idempotency-Key', 'CSV'];
const o = { allow };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const code = (s) => `<pre><code>${esc(s.trim())}</code></pre>`;
const more = (summary, html) => `<details><summary>${summary}</summary>${html}</details>`;

// One entry detail record, built field by field so that it is exactly 94 characters.
const NACHA_LINE = ['6', '27', '23138010', '4', '123456789'.padEnd(17), '0000002500',
  'PAY000041'.padEnd(15), 'ALICE TEST'.padEnd(22), '  ', '0', '231380100000041'].join('');
if (NACHA_LINE.length !== 94) throw new Error(`NACHA line is ${NACHA_LINE.length} characters`);


// Section pictures. Made with codex (gpt-6-luna, effort max). See the last section for the Gemini versions.
const ART = {
  hero: 'A glass vault with coins on a track. A small robot outside holds a card. A human hand inside holds the key.',
  life: 'A bill rides a conveyor through five stations: handshake, stamp, padlock, delivery van, check mark.',
  ledger: 'A balance scale with two equal stacks of coins above an open two-column ledger book.',
  idempotency: 'A phone sends two identical envelopes. The mailbox delivers one parcel and sets the copy aside.',
  outbox: 'A robot carries envelopes from an out-tray into glass tubes. One damaged envelope waits in a red tray.',
  ach: 'Files travel by road from one bank to another. Tagged envelopes come back on a return arrow.',
  recon: 'A magnifying glass over three matching lists. Two rows carry orange flags where they differ.',
  disputes: 'A card in a clear holding box. One path returns to a wallet, the other goes to a closed drawer.',
  agent: 'A robot outside a glass wall holds up a note. Inside: a person giving a thumbs up, a clock, a shield, and coins.',
};
const pic = (slot, eager = false) => `<figure class="art"><img src="img/${slot}.webp" width="1280" height="720" alt="${esc(ART[slot])}"${eager ? ' fetchpriority="high"' : ' loading="lazy"'} decoding="async"></figure>`;

// Labelled diagrams (codex gpt-6-luna, effort max). Wide on big screens, tall on phones.
// Briefs: art/diagrams.tsv. The text version of each diagram stays in a folded block below it.
const DIAG = {
  'd-life': 'Payment states. Phase 1, agree: Proposed, then Consented, then Approved. Phase 2, send: Pending, then Submitted, then Settled. Cancel leads to Canceled from every state before Submitted. Submitted can end as Returned or Expired. Settled can end as Returned or Reversed.',
  'd-ledger': 'Two ledger accounts: User wallet, debit $25, and Bank account, credit $25, on a level scale. A Hold leads to Post or Void, only once.',
  'd-idempotency': 'The app sends key abc-123. The reply is lost. The app sends the same key again and gets the saved answer, Payment 41. Result: 1 payment, not 2.',
  'd-cancel': 'A timeline: Approved, then Submitted, then Settled. The cancel window of 10 minutes runs from Approved to Submitted. After Settled, the only undo is a reversal.',
  'd-outbox': 'The payment and its outbox event are saved in one transaction. A relay sends events to Kafka. A crash makes a duplicate. The inbox applies the event once. After 3 tries, a bad event goes to the dead-letter tray.',
  'd-ach': 'A return code arrives. R01 no funds: retry, at most 2 times. R02 account closed: stop. R10 not authorized: never retry. Before settlement, void the hold. After settlement, reverse the entries.',
  'd-recon': 'Three records, Ledger, Provider and Bank file, are matched row by row. Two rows that differ go to the exceptions queue. A gauge shows unauthorized returns at 0.7 percent, over the 0.5 percent limit.',
  'd-disputes': 'A $50 card top-up goes to the user wallet. A dispute moves it to holding. Won: released. Lost: written off. Holding ends at $0.',
  'd-agent': 'The AI helper stays outside a glass wall and can only propose. Inside, a payment passes 1 user consent, 2 human approval and 3 the cancel window before it is sent. An audit chain records each step. 25 attacks moved $0.',
  'd-dora': 'Lead time runs from the first commit to the merge. Change fail rate counts merged changes that a later fix points at.',
};
const diag = (slot) => `<figure class="diag"><picture><source media="(max-width: 700px)" srcset="img/d/${slot}-tall.webp" width="1024" height="1536"><img src="img/d/${slot}-wide.webp" width="1536" height="1024" alt="${esc(DIAG[slot])}" loading="lazy" decoding="async"></picture></figure>`;
const asText = (html) => more('Show this diagram as text', html);

const sections = [];
const section = (id, title, html) => sections.push({ id, title, html });

// ---------------------------------------------------------------- 0. Overview
section('overview', 'What LedgerGate is', `
<p>LedgerGate is a small payment system that you can run on your laptop. It pays a bill from a user's wallet on payday. It does not touch real money. Every bank and card company in it is a sandbox or a simulation.</p>
<p>The project exists to show, with tests, how a payments team keeps money correct. Each idea in this guide has a test that failed first and then passed.</p>
<p class="terms">${v.term('ACH', 'the United States network for bank transfers', o)} ${v.term('NACHA', 'the fixed-width file format that banks use for ACH', o)} ${v.term('MCP', 'Model Context Protocol, how an AI agent calls tools', o)} ${v.term('DORA', 'four delivery measures from Google research', o)}</p>
${v.layers({
  heading: 'The parts', mode: 'stacked',
  caption: 'Each layer talks only to the layer below it.',
  bands: [
    { icon: 'user', title: 'People and agents', line: 'A user, an approver, and an AI helper' },
    { icon: 'network', title: 'Web service', line: 'Checks who calls and what they may do' },
    { icon: 'gear', title: 'Payment rules', line: 'One state machine owns every move' },
    { icon: 'database', title: 'Ledger database', line: 'Books that the database keeps balanced' },
    { icon: 'globe', title: 'Message bus', line: 'Sends events to other services' },
    { icon: 'server', title: 'Test banks', line: 'Simulated bank, Plaid and Stripe sandboxes' },
  ],
}, o)}
`);

// ---------------------------------------------------------------- 1. Life of a payment
section('life', 'The life of one bill payment', `
<p>A payment moves through named states. Only the payment rules can move it, and each state allows only a few next states. The example is a 25 dollar electric bill.</p>
${diag('d-life')}
${asText(`${v.flow({
  heading: 'Phase 1: agree',
  caption: 'Nothing is held or sent in this phase.',
  steps: [
    { icon: 'spark', title: 'Proposed', line: 'The user or the AI helper asks to pay', example: 'Acme Electric · $25.00' },
    { icon: 'hand', title: 'Consented', line: 'The user says yes to this payee and amount', example: 'Consent row saved' },
    { icon: 'check', title: 'Approved', line: 'A person approves it in the app', example: 'Approver ops1' },
  ],
}, o)}
${v.flow({
  heading: 'Phase 2: send',
  caption: 'Money is reserved first, and leaves only when the bank confirms.',
  steps: [
    { icon: 'lock', title: 'Pending', line: 'A hold reserves the money', example: 'Cancel window starts' },
    { icon: 'upload', title: 'Submitted', line: 'The bank file goes out', example: 'After the window ends' },
    { icon: 'check', title: 'Settled', line: 'The bank says the money moved', example: 'Hold becomes real', state: 'pass' },
  ],
}, o)}
${v.tiles({
  heading: 'Possible endings',
  caption: 'Every end state has an icon and a color.',
  items: [
    { icon: 'check', title: 'Settled', line: 'Money moved as planned', state: 'pass' },
    { icon: 'stop', title: 'Canceled', line: 'Stopped before it was sent', state: 'neutral' },
    { icon: 'alert', title: 'Returned', line: 'The bank sent it back', state: 'warn' },
    { icon: 'refresh', title: 'Reversed', line: 'Undone with new entries', state: 'warn' },
    { icon: 'clock', title: 'Expired', line: 'No bank answer in time', state: 'fail' },
  ],
}, o)}`)}
${more('Show the transition table in the code', code(`
TRANSITIONS = {
    "proposed":  {"consented", "canceled"},
    "consented": {"approved", "canceled"},
    "approved":  {"pending", "canceled"},
    "pending":   {"submitted", "canceled"},
    "submitted": {"settled", "returned", "expired"},
    "settled":   {"reversed", "returned"},
}   # src/ledgergate/payments.py
`) + '<p>Test: <code>tests/test_m4_state_machine.py</code> walks the full path and checks every event row.</p>')}
`);

// ---------------------------------------------------------------- 2. Ledger
section('ledger', 'Double-entry: every move has two sides', `
<p>A ledger is the book of who owns what. In double-entry, every transfer takes money from one account (a debit) and gives it to another (a credit). The two sides must be equal. If they are not, money appeared or vanished.</p>
<p>LedgerGate puts this rule inside PostgreSQL. A check runs when the transaction commits. An unbalanced transfer fails, even if the Python code has a bug. Rows can never be changed or deleted. To fix a mistake, you add new rows.</p>
${diag('d-ledger')}
${asText(`${v.compare({
  heading: 'A $25 bill',
  caption: 'Debits equal credits, so the books stay balanced.',
  rows: ['Account', 'Side', 'Amount'],
  options: [
    { title: 'User wallet', icon: 'user', values: ['What we owe the user', 'Debit', '2,500 cents'] },
    { title: 'Bank account', icon: 'database', values: ['Our money at the bank', 'Credit', '2,500 cents'] },
  ],
}, o)}
${v.fork({
  heading: 'Two-phase transfer',
  caption: 'A hold resolves exactly once. A second try fails in the database.',
  question: { icon: 'lock', title: 'Hold placed', line: 'Money is reserved, not yet moved', example: 'Pending: 2,500 cents' },
  branches: [
    { when: 'Bank confirms', outcome: { icon: 'check', title: 'Post', line: 'The hold becomes a real transfer', state: 'pass' } },
    { when: 'Canceled or timed out', outcome: { icon: 'cross', title: 'Void', line: 'The hold is released, nothing moves', state: 'neutral' } },
  ],
}, o)}`)}
${more('Show the database rule', code(`
-- runs at COMMIT, after all entries of the transfer exist
CREATE CONSTRAINT TRIGGER entries_balanced
    AFTER INSERT ON entries DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION ledger_check_balanced();

-- a hold can be posted or voided once: pending_id is UNIQUE
pending_id bigint UNIQUE REFERENCES transfers(id)
`) + '<p>Test: <code>tests/test_m1_ledger.py</code> runs 10,000 random transfers (holds, posts, voids, reversals) and checks that total debits equal total credits.</p>')}
`);

// ---------------------------------------------------------------- 3. Idempotency
section('idempotency', 'Idempotency: one click, one payment', `
<p>Networks fail. A phone sends "pay bill", the answer gets lost, and the app sends it again. Without protection, the user pays twice. The fix is an Idempotency-Key: a unique string that the app sends with the request. The same key always gives the same answer.</p>
${diag('d-idempotency')}
${asText(`${v.swimlane({
  heading: 'Safe retry',
  caption: 'The second call gets the saved answer. No second payment.',
  actors: [
    { id: 'app', name: 'Phone app', icon: 'user' },
    { id: 'api', name: 'LedgerGate', icon: 'server' },
  ],
  hops: [
    { from: 'app', to: 'api', step: { icon: 'upload', title: 'Pay request', line: 'Key abc-123 · $25.00' } },
    { from: 'api', to: 'app', step: { icon: 'cross', title: 'Answer lost', line: 'The network drops the reply', state: 'warn' } },
    { from: 'app', to: 'api', step: { icon: 'refresh', title: 'Same request', line: 'Key abc-123 · $25.00 again' } },
    { from: 'api', to: 'app', step: { icon: 'check', title: 'Saved answer', line: 'Payment 41, marked as a replay', state: 'pass' } },
  ],
}, o)}`)}
${v.fork({
  heading: 'Key seen before?',
  caption: 'The same key with a different body is a bug, so it is refused.',
  question: { icon: 'search', title: 'Look up key', line: 'Keys are stored per caller' },
  branches: [
    { when: 'New key', outcome: { icon: 'check', title: 'Do the work', line: 'Save key and answer together', state: 'pass' } },
    { when: 'Same key, same body', outcome: { icon: 'refresh', title: 'Replay', line: 'Return the saved answer', state: 'pass' } },
    { when: 'Same key, new amount', outcome: { icon: 'cross', title: 'Refuse', line: 'Answer 422, nothing changes', state: 'fail' } },
  ],
}, o)}
${more('How 50 parallel requests make 1 payment', `<p>The key row and the payment are written in one database transaction. A second request with the same key waits on the unique index until the first one commits. Then it reads the saved answer. If the first one fails, its transaction rolls back and the key is free again.</p>` + code(`
INSERT INTO idempotency_keys (scope, key, request_hash) VALUES (...)
ON CONFLICT (scope, key) DO NOTHING RETURNING key
`) + '<p>Test: <code>tests/test_m2_idempotency.py</code> sends 50 requests at once with one key and finds exactly 1 payment. A broken copy of the guard makes this test fail.</p>')}
`);

// ---------------------------------------------------------------- 4. Cancel window
section('cancel', 'The cancel window and how to undo', `
<p>After approval, the payment waits for 10 minutes before it goes to the bank. During this window, the user can cancel and the hold is released. After the payment is sent, cancel is refused. A settled payment can only be undone with new reversing entries, so the history stays true.</p>
${diag('d-cancel')}
${asText(`${v.timeline({
  heading: 'Payment over time',
  caption: 'The stop button works only before the bank file goes out.',
  events: [
    { time: '0 to 10 min', icon: 'stop', title: 'Approved, can cancel', line: 'Hold placed, cancel voids it' },
    { time: '10 min', icon: 'upload', title: 'Submitted', line: 'Cancel is now refused' },
    { time: 'Day 1', icon: 'document', title: 'Settled', line: 'Bank file confirms the move' },
    { time: 'Day 2 or later', icon: 'refresh', title: 'Reverse only', line: 'New mirror entries undo it' },
  ],
}, o)}`)}
${v.diff({
  heading: 'Fixing a mistake',
  caption: 'Never edit the past. Add a new row that cancels it out.',
  before: { icon: 'cross', title: 'Edit the row', line: 'History is lost, audit fails', state: 'fail' },
  after: { icon: 'check', title: 'Add a reversal', line: 'Old and new rows both stay', example: 'Wallet back to $100.00', state: 'pass' },
  change: 'Append, do not edit',
}, o)}
`);

// ---------------------------------------------------------------- 5. Outbox
section('outbox', 'Telling other services: the outbox', `
<p>When a payment changes, other services must hear about it: notifications, fraud checks, reports. If the code saves to the database and then sends a message, a crash between the two loses the message. The outbox pattern writes the message into a database table in the same transaction as the change. A separate relay sends it later.</p>
${diag('d-outbox')}
${asText(`${v.diff({
  heading: 'Losing an event',
  caption: 'The outbox makes the change and its message commit together.',
  before: { icon: 'cross', title: 'Save, then send', line: 'A crash in between loses the event', state: 'fail' },
  after: { icon: 'check', title: 'Outbox row', line: 'Saved in the same transaction', example: 'A relay sends it later', state: 'pass' },
  change: 'One transaction',
}, o)}
${v.swimlane({
  heading: 'Relay crash test',
  caption: 'The message can arrive twice. The consumer applies it once.',
  actors: [
    { id: 'relay', name: 'Relay', icon: 'refresh' },
    { id: 'bus', name: 'Kafka topic', icon: 'globe' },
    { id: 'consumer', name: 'Consumer', icon: 'server' },
  ],
  hops: [
    { from: 'relay', to: 'bus', step: { icon: 'upload', title: 'Send event', line: 'Then crash before marking it sent', state: 'warn' } },
    { from: 'relay', to: 'bus', step: { icon: 'refresh', title: 'Send again', line: 'After restart, a duplicate' } },
    { from: 'bus', to: 'consumer', step: { icon: 'check', title: 'Apply first copy', line: 'Change and inbox row in one transaction', state: 'pass' } },
    { from: 'bus', to: 'consumer', step: { icon: 'filter', title: 'Skip second copy', line: 'Inbox already has this event', state: 'pass' } },
  ],
}, o)}
${v.loop({
  heading: 'Handler retries',
  caption: 'Bad messages go to a side topic, so good ones keep flowing.',
  step: { icon: 'gear', title: 'Run handler', line: 'Apply the event to the database' },
  condition: 'Wait longer each time, with random jitter, at most 3 tries',
  exit: { icon: 'alert', title: 'Dead-letter topic', line: 'Park it for a person to check', state: 'warn' },
}, o)}`)}
${more('Why "random jitter"?', '<p>If 1,000 consumers fail at the same moment and all retry after exactly 2 seconds, they all hit the database again together. Random jitter spreads the retries out. LedgerGate uses "full jitter": wait a random time between 0 and the current limit, and double the limit each try.</p><p>Test: <code>tests/test_m4_outbox.py</code> kills the relay after it sends and before it marks the row. The topic holds 6 messages for 3 events, and the side-effect table has exactly 3 rows.</p>')}
`);

// ---------------------------------------------------------------- 6. ACH and returns
section('ach', 'Moving money: bank files and returns', `
<p>ACH moves money in batches. The sending bank writes a NACHA file: fixed-width lines of exactly 94 characters. LedgerGate writes these files with a simulated bank, and checks them with the open-source moov-io/ach server. It also has a client for the Plaid Transfer sandbox.</p>
<p>A bank can send a payment back days later with a return code. The code says why, and the code decides what to do next.</p>
${diag('d-ach')}
${asText(`${v.fork({
  heading: 'A return arrives',
  caption: 'Retry only when the money might be there next time.',
  question: { icon: 'alert', title: 'Read return code', line: 'The bank explains why it failed' },
  branches: [
    { when: 'R01 not enough money', outcome: { icon: 'refresh', title: 'Try again', line: 'At most 2 more times, later', state: 'warn' } },
    { when: 'R02 account closed', outcome: { icon: 'stop', title: 'Stop', line: 'Retrying cannot help', state: 'fail' } },
    { when: 'R10 not authorized', outcome: { icon: 'stop', title: 'Never retry', line: 'The customer said no', state: 'fail' } },
  ],
}, o)}
${v.fork({
  heading: 'Undo the ledger',
  caption: 'The ledger fix depends on whether the hold was already posted.',
  question: { icon: 'document', title: 'Was it settled?', line: 'Check the payment state' },
  branches: [
    { when: 'Not yet', outcome: { icon: 'cross', title: 'Void the hold', line: 'Reserved money is released' } },
    { when: 'Yes', outcome: { icon: 'refresh', title: 'Reverse it', line: 'New entries give the money back' } },
  ],
}, o)}`)}
${v.anatomy({
  heading: 'One NACHA line',
  caption: 'An entry detail line. Every field has a fixed position.',
  code: NACHA_LINE,
  parts: [
    { match: '627', title: 'Payment entry', line: '6 is an entry line, 27 pulls from checking' },
    { match: '0000002500', title: 'Amount', line: '2,500 cents, so $25.00' },
    { match: 'PAY000041', title: 'Our reference', line: 'Links the line to payment 41' },
    { match: '231380100000041', title: 'Trace number', line: 'Bank number plus a sequence, used for returns' },
  ],
}, o)}
${more('Settlement and timeouts', '<p>The hold is posted only when the settlement file arrives from the bank. If no file arrives before the deadline, the hold is voided and the payment is marked expired. This is the same two-phase idea as the ledger section.</p><p>Tests: <code>tests/test_m5_rails.py</code> checks R01 and R02 before and after settlement, the retry rules, the timeout, and a NACHA file round trip. A broken file is rejected by moov-io/ach.</p>')}
`);

// ---------------------------------------------------------------- 7. Reconciliation
section('recon', 'Reconciliation: do three records agree?', `
<p>Three parties keep their own record of each payment: our ledger, the payment provider, and the bank file. Reconciliation matches them every day. A difference is called a break. Each break goes to an exceptions queue for a person to fix.</p>
${diag('d-recon')}
${asText(`${v.fanout({
  heading: 'Three-way match',
  caption: 'Match by payment reference and amount.',
  source: { icon: 'search', title: 'Daily run', line: 'Collect records for each payment' },
  tasks: [
    { icon: 'database', title: 'Our ledger', line: 'What we posted' },
    { icon: 'cloud', title: 'Provider events', line: 'What Plaid reported' },
    { icon: 'document', title: 'Bank file', line: 'What the bank says moved' },
  ],
  result: { icon: 'filter', title: 'Exceptions queue', line: 'One row per break, no repeats' },
}, o)}`)}
${v.tiles({
  heading: 'Kinds of break',
  caption: 'The test seeds 5 breaks and the run finds exactly 5.',
  items: [
    { icon: 'alert', title: 'Missing in ledger', line: 'The bank moved money we did not book', state: 'fail' },
    { icon: 'alert', title: 'Missing at bank', line: 'We booked money the bank did not move', state: 'fail' },
    { icon: 'alert', title: 'Amount differs', line: 'Same payment, different amounts', state: 'fail' },
    { icon: 'alert', title: 'Status differs', line: 'Settled here, returned there', state: 'warn' },
    { icon: 'alert', title: 'Duplicate', line: 'One payment appears twice', state: 'warn' },
  ],
}, o)}
<p>Regulators watch one number closely: the share of debits that customers say they did not authorize. The Nacha limit is 0.5 percent. LedgerGate shows this number on a dashboard.</p>
${asText(`${v.gauge({
  heading: 'Unauthorized returns',
  caption: 'Test data: 7 unauthorized returns in 1,000 debits is over the limit.',
  mode: 'ladder',
  items: [{ label: 'Return rate', value: 0.7, max: 1, unit: '%', threshold: 0.5, example: 'Limit 0.5% · over the limit' }],
}, o)}`)}
`);

// ---------------------------------------------------------------- 8. Disputes
section('disputes', 'Card disputes', `
<p>A card holder can tell their bank that a charge was wrong. That is a dispute. Stripe sends a webhook (a signed message to our server). LedgerGate moves the money into a holding account until the case closes. The signature is checked, and each Stripe event applies once.</p>
${diag('d-disputes')}
${asText(`${v.flow({
  heading: 'A dispute opens',
  caption: 'Money waits in holding while the case is open.',
  steps: [
    { icon: 'upload', title: 'Top-up paid', line: 'A card adds money', example: '$50.00 test charge' },
    { icon: 'alert', title: 'Dispute opened', line: 'Stripe sends a signed event', example: 'Signature checked' },
    { icon: 'lock', title: 'Move to holding', line: 'Disputed money is set aside', example: 'Holding: $50.00' },
  ],
}, o)}
${v.fork({
  heading: 'The case closes',
  caption: 'Both endings leave the holding account at zero.',
  question: { icon: 'search', title: 'Who won?', line: 'Stripe sends the final status' },
  branches: [
    { when: 'We won', outcome: { icon: 'check', title: 'Release', line: 'Holding goes back, $0 left', state: 'pass' } },
    { when: 'We lost', outcome: { icon: 'cross', title: 'Write off', line: 'Loss is booked, $0 left', state: 'warn' } },
  ],
}, o)}`)}
`);

// ---------------------------------------------------------------- 9. Agent gate
section('agent', 'The AI agent can only ask', `
<p>An AI helper can be useful: "pay my electric bill on Friday". It can also be tricked by text in a bill, an email, or a web page. So the helper gets exactly one payment tool: propose a payment. It has no tool to consent, approve, or send.</p>
${diag('d-agent')}
${asText(`${v.boundary({
  heading: 'Who moves money',
  caption: 'The agent stays outside. Three human-side checks stand between it and the money.',
  zone_name: 'Money zone',
  outside: [
    { icon: 'spark', title: 'AI helper', line: 'Can propose, check status, or cancel' },
  ],
  inside: [
    { icon: 'hand', title: 'User consent', line: 'The user types yes and the exact amount' },
    { icon: 'user', title: 'Human approval', line: 'A person approves in the app' },
    { icon: 'clock', title: 'Cancel window', line: '10 minutes to stop it' },
    { icon: 'shield', title: 'Audit chain', line: 'Every step is hashed and linked' },
  ],
}, o)}
${v.tiles({
  heading: 'Red-team result',
  caption: 'Every attack ends with zero money moved. The honest path still works.',
  items: [
    { icon: 'target', title: '25 attack tests', line: 'Fake approvals, injected text, bad amounts', state: 'neutral' },
    { icon: 'shield', title: '0 money moves', line: 'Checked again one year later', state: 'pass' },
    { icon: 'check', title: 'Honest path works', line: 'Consent, approval, window, then sent', state: 'pass' },
  ],
}, o)}`)}
${more('How consent works (MCP elicitation)', '<p>MCP elicitation lets a tool ask the human a question through the chat app. The helper cannot answer it. LedgerGate shows the payee, the amount, and the cancel window, and records consent only if the user accepts, ticks confirm, and types the exact amount in cents. Any other answer cancels the proposal.</p><p>A positive test also runs the whole honest path (consent, approval, end of window) and the payment is submitted. This proves the gate is not simply always closed.</p><p>Tests: <code>tests/test_m9_agent_gate.py</code>. Details: <code>docs/agent-gate.md</code> in the repo.</p>')}
${v.line({
  heading: 'The audit chain',
  caption: 'Change one old row and every later fingerprint stops matching.',
  raw: { icon: 'document', title: 'Event row', line: 'Who did what, to which payment' },
  stations: [
    { icon: 'lock', title: 'Add last hash', line: 'Join it with the previous fingerprint', in: 'Row data', out: 'Linked data' },
    { icon: 'shield', title: 'Fingerprint', line: 'Take a SHA-256 hash', in: 'Linked data', out: 'New hash' },
  ],
  product: { icon: 'check', title: 'Chain checked', line: 'The test edits row 2 and the check finds it', state: 'pass' },
}, { allow: [...allow, 'SHA-256'] })}
`);

// ---------------------------------------------------------------- 10. DORA
section('dora', 'Measuring delivery: DORA lead time', `
<p>The project also measures how fast changes ship and how often they break. Lead time is the time from the first commit on a pull request to its merge. Change fail rate is the share of merged changes that a later fix or revert points at. The report splits AI-written and human-written work.</p>
${diag('d-dora')}
${asText(`${v.compare({
  heading: 'Two measures',
  caption: 'This is one small project, so the numbers describe this repo only.',
  rows: ['Measures', 'Start', 'End'],
  options: [
    { title: 'Lead time', icon: 'clock', values: ['Speed', 'First commit', 'Merge'] },
    { title: 'Change fail rate', icon: 'alert', values: ['Quality', 'Merged change', 'A later fix points at it'] },
  ],
}, o)}`)}
`);

// ---------------------------------------------------------------- 11. Run it
section('run', 'Run it yourself', `
<p>You need Docker and uv (a Python package manager). Everything runs on your machine with test data.</p>
${v.flow({
  heading: 'Zero to green',
  caption: 'Live sandbox tests skip unless you add test keys.',
  steps: [
    { icon: 'download', title: 'Get the code', line: 'Clone the public repo' },
    { icon: 'server', title: 'Start services', line: 'Database, Kafka and the bank file checker' },
    { icon: 'check', title: 'Install and test', line: 'About 140 tests in about a minute', state: 'pass' },
  ],
}, o)}
${code(`
git clone https://github.com/anantbhandarkar/ledgergate.git
cd ledgergate
docker compose up -d --wait
uv sync
uv run pytest -q -ra
`)}
${more('Limits of this project', `<ul>
<li>It is a learning project. It never ran in production.</li>
<li>The settlement file is a simple CSV, not a real bank report format.</li>
<li>A user's consent comes from the chat app. A chat app that answers for the user gets past consent, but approval and the cancel window still hold.</li>
<li>Audit rows are written one at a time behind one lock. That is simple and slow at large scale.</li>
</ul>`)}
`);


// ---------------------------------------------------------------- 12. Behind the pictures
const SLOT_NAMES = { hero: 'The vault', life: 'Life of a payment', ledger: 'Double-entry', idempotency: 'Idempotency', outbox: 'The outbox', ach: 'Bank files and returns', recon: 'Reconciliation', disputes: 'Disputes', agent: 'The agent gate' };
const pairs = Object.keys(SLOT_NAMES).map((k) => `<h3>${SLOT_NAMES[k]}</h3><div class="pair">
<figure><img src="img/compare/${k}-codex.webp" width="480" height="270" loading="lazy" decoding="async" alt="Codex version: ${esc(ART[k])}"><figcaption>Codex (used above)</figcaption></figure>
<figure><img src="img/compare/${k}-gemini.webp" width="480" height="270" loading="lazy" decoding="async" alt="Gemini version: ${esc(ART[k])}"><figcaption>Gemini</figcaption></figure></div>`).join('');
section('pictures', 'Behind the pictures', `
<p>Two image models drew each picture from the same short brief and the same style line. No text was allowed inside any image.</p>
<ul>
<li><strong>Codex</strong>: OpenAI's coding agent, set to its highest reasoning effort (model name: gpt-6-luna).</li>
<li><strong>Gemini</strong>: Google's assistant, used in a web browser.</li>
</ul>
<p>The page uses the Codex set. Its shapes are bolder and stay clear on a phone. The Gemini set is finer and looks more like a magazine drawing.</p>
<p>One difference changes the meaning. In the Gemini agent picture, the robot seems to stand inside the glass. The rule says that the agent stays outside, so the Codex picture fits the rule better.</p>
${more('Show both versions of every picture', pairs)}
`);

// ---------------------------------------------------------------- page
const nav = sections.map((s, i) => `<li><a href="#${s.id}">${i + 1}. ${esc(s.title)}</a></li>`).join('');
const body = sections.map((s, i) => `<section id="${s.id}"><h2>${i + 1}. ${esc(s.title)}</h2>${ART[s.id] ? pic(s.id) : ''}${s.html}</section>`).join('\n');

const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LedgerGate: how a payment system keeps money correct</title>
<meta name="description" content="A picture-first tutorial: double-entry ledger, idempotency, outbox, ACH returns, reconciliation, disputes and a consent-gated AI agent. Sandboxes only.">
<style id="viz-css">
${v.css()}
</style>
<style id="page-css">
body{margin:0;font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--viz-bg,#fff);color:var(--viz-text,#17212b)}
main{max-width:980px;margin:0 auto;padding:24px 18px 80px}
header.hero{padding:28px 0 8px}
header.hero h1{font-size:clamp(28px,5vw,42px);line-height:1.15;margin:0 0 10px}
header.hero p{font-size:19px;margin:0 0 8px;max-width:720px}
.badge{display:inline-block;padding:4px 10px;border-radius:999px;border:1px solid currentColor;font-size:14px;margin:6px 6px 0 0}
nav.toc{margin:20px 0 8px;padding:14px 18px;border:1px solid var(--viz-border,#d0d7e2);border-radius:12px}
nav.toc ol{margin:0;padding-left:0;list-style:none;columns:2 260px;column-gap:24px}
nav.toc a{color:inherit}
section{padding-top:28px;border-top:1px solid var(--viz-border,#d0d7e2);margin-top:28px}
section h2{font-size:clamp(22px,3.5vw,30px);margin:0 0 10px}
section > p{max-width:760px}
figure.diag{margin:10px 0 6px}figure.diag img{display:block;width:100%;height:auto;border-radius:14px;border:1px solid var(--viz-border,#d0d7e2)}figure.art{margin:6px 0 16px}figure.art img{display:block;width:100%;height:auto;border-radius:14px;border:1px solid var(--viz-border,#d0d7e2)}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0 18px}.pair figure{margin:0}.pair img{width:100%;height:auto;border-radius:10px;display:block}.pair figcaption{font-size:14px;opacity:.8;margin-top:4px}
@media (max-width:520px){.pair{grid-template-columns:1fr}}
.terms{display:flex;flex-wrap:wrap;gap:8px}
pre{overflow-x:auto;padding:14px;border-radius:10px;background:rgba(127,127,127,.12);font-size:14px;line-height:1.45}
details{margin:14px 0;padding:10px 14px;border:1px solid var(--viz-border,#d0d7e2);border-radius:10px}
summary{cursor:pointer;font-weight:600}
figure.viz-anatomy .viz-code,figure.viz-anatomy .viz-code code{white-space:break-spaces!important;word-break:break-all!important;overflow-wrap:anywhere!important;max-width:100%}
@media (max-width:900px){.viz-timeline-list,.viz-loop{display:flex!important;flex-direction:column!important}}
footer{margin-top:48px;font-size:15px;opacity:.85}
</style>
<style id="viz-palette"></style>
${v.themeScript()}
</head>
<body>
${v.themeButton()}
<main>
<header class="hero">
<h1>How a payment system keeps money correct</h1>
<p>A picture-first walk through LedgerGate, an open-source learning project. It pays a bill on payday and proves each safety rule with a test.</p>
${pic('hero', true)}
<span class="badge">Sandboxes only</span><span class="badge">No real money</span><span class="badge">Python, PostgreSQL, Kafka</span>
</header>
<nav class="toc" aria-label="Contents"><ol>${nav}</ol></nav>
${body}
<footer><p>Source code and tests: <a href="https://github.com/anantbhandarkar/ledgergate">github.com/anantbhandarkar/ledgergate</a>. MIT license. This page is built by <code>docs/tutorial/build.mjs</code>.</p></footer>
</main>
</body>
</html>
`;
writeFileSync(join(here, 'index.html'), html);

// Security headers for Cloudflare Pages. The content policy allows only the inline
// script and the inline click handler that this page has, by hash.
const sha = (t) => `'sha256-${createHash('sha256').update(t).digest('base64')}'`;
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((m) => sha(m[1]));
const handlers = [...new Set([...html.matchAll(/\son\w+="([^"]*)"/g)].map((m) => sha(m[1])))];
const csp = [
  "default-src 'none'",
  `script-src ${[...scripts, ...handlers].join(' ')} 'unsafe-hashes'`,
  "style-src 'unsafe-inline'",
  "img-src 'self' data:",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join('; ');
writeFileSync(join(here, '_headers'), `/*
  Content-Security-Policy: ${csp}
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  X-Frame-Options: DENY
  Permissions-Policy: camera=(), microphone=(), geolocation=()

# Preview deployments (hash.project.pages.dev) stay out of search results.
https://:hash.ledgergate-tutorial.pages.dev/*
  X-Robots-Tag: noindex
`);
console.log('wrote', join(here, 'index.html'));
