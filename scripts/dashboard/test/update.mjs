// The one Update dialog: Software update on an Installed row and on a
// Library card opens it for a coding agent, a toolchain and a tool pack
// alike, drawn from what the server says the update is (updates.plan): the
// versions, what it interrupts on the node, what changed between the two as
// the entry's own history has it, the maker's link where no notes are kept,
// and for a pack whose pin moved what its manifest fetches and runs now.
// Update then runs the one way for each: a shipped agent's own job, the
// store's job, the newer manifest kept first where the pin moved. The
// server's answers are stood in for here (unit/test_updates.py holds them);
// its real answer for a real row is asked once.
import { launch, newPage, ok, done, ready, URL, section, call } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

await page.evaluate(() => openInstalledTab());
await page.waitForFunction(() => inst && !inst.nonode && Array.isArray(inst.rows), null, { timeout: 20000 });
const node = await page.evaluate(() => instNode);

// What the server would say of each, stood in for; the posts an Update makes
// are held and recorded, so nothing is installed anywhere.
const A = 'a'.repeat(40), C = 'c'.repeat(40);
const PLANS = {
  'agent:codex': { key: 'agent:codex', kind: 'agent', label: 'Codex CLI', node: 'sandbox', from: '0.171.0', to: '0.173.0',
    interrupts: { sessions: 2, projects: ['alpha', 'beta'], says: "Codex CLI's 2 sessions on sandbox end first, and start again from their spaces' rows." },
    changes: [{ on: '2026-12-02', version: '0.173.0', was: '0.172.0', notes: '## New\n\n- A thing <b>bold</b>\n- Another', url: 'https://example.org/notes/0.173.0' },
              { on: '2026-11-20', version: '0.172.0', says: 'A fix for sign-in.' }],
    more: false, link: 'https://example.org/notes/0.173.0', repin: null, seen: null },
  'toolchain:flutter': { key: 'toolchain:flutter', kind: 'toolchain', label: 'Flutter', node: 'sandbox', from: '3.0', to: '3.1',
    interrupts: { sessions: 0, projects: [], says: 'Nothing is interrupted: sandbox refuses the update while a session or a build runs from its folder.' },
    changes: [], more: false, link: 'https://example.org/flutter/3.1', repin: null, seen: null, accept: [{ label: 'The Flutter terms', url: 'https://example.org/terms' }] },
  'agent:kite': { key: 'agent:kite', kind: 'agent', label: 'Kite', node: 'sandbox', from: '1.4.0', to: '1.5.0',
    interrupts: { sessions: 1, projects: ['alpha'], says: "Kite's 1 session on sandbox ends first, and starts again from its space's row." },
    changes: [{ on: '2026-12-02', version: '1.5.0', was: '1.4.0', moved: [{ what: 'dl/kite', from: '1.4.0 0a1b', to: '1.5.0 2c3d' }] }], more: true, link: '',
    repin: { url: 'https://example.org/cat', commit: C, sha256: 'e'.repeat(64), path: 'packs/kite' },
    seen: { commit: C, manifest: { name: 'kite', label: 'Kite', about: 'A coding agent.', platforms: ['linux/amd64'], steps: [['sh', '{dir}/install.sh', '--new']],
                                   verbs: {}, fetch: [] }, held: { word: 'pinned', why: '' }, downloads: [] } },
};
const posts = [];
// The rows this suite needs, written into every read of the node's list on
// its way in: the page re-reads on its revisions, and a row planted on the
// page alone is gone at the next one.
let staged = [], real = false;
// What an update is stays unanswered while this is held: opened() reads the
// dialog as it stands before the answer, and a fixed 300 ms was sometimes
// over before a machine slow to run the press and the read had looked.
let planHeld = null;
await page.route(/\/api\/library\?/, async r => {
  const u = new globalThis.URL(r.request().url());
  if (real) return r.continue();
  if (u.searchParams.get('update') === '1'){
    const key = decodeURIComponent(u.searchParams.get('key') || '');
    await (planHeld || new Promise(res => setTimeout(res, 300)));
    return r.fulfill({ json: { rows: [], update: PLANS[key] || { error: 'not staged' } } });
  }
  const res = await r.fetch(), j = await res.json();
  if (Array.isArray(j.rows) && !u.searchParams.get('key')){
    j.rows = [...staged, ...j.rows.filter(x => !staged.some(y => y.kind === x.kind && y.name === x.name))];
    j.may = { ...(j.may || {}), install: true, packs: true };
    if (Array.isArray(j.shelves)) j.shelves = [{ kind: 'toolchain', total: 1, rows: staged.filter(x => x.kind === 'toolchain').slice(0, 1) }, ...j.shelves.filter(sh => sh.kind !== 'toolchain')];
  }
  return r.fulfill({ response: res, json: j });
});
await page.route(/\/api\/(toolchains|toolpacks|agents)(\?|$)/, async r => {
  if (r.request().method() !== 'POST') return r.continue();
  const body = r.request().postDataJSON();
  posts.push([new globalThis.URL(r.request().url()).pathname, body]);
  return r.fulfill({ json: /toolpacks/.test(r.request().url()) ? { ok: true, pack: { name: body.url }, replaced: true } : { ok: true, queued: body.names || [], job: '' } });
});

const plant = async rows => {
  staged = rows;
  await page.evaluate(() => loadInstalled());
  await page.waitForFunction(ks => ks.every(k => (inst?.rows || []).some(r => `${r.kind}:${r.name}` === k)
    && !!document.querySelector(`.doc .installedtab .irow[data-irow="${k}"] [data-instact="update"]`)), rows.map(r => `${r.kind}:${r.name}`), { timeout: 20000 });
};
const ROWS = [
  { kind: 'agent', name: 'codex', label: 'Codex CLI', installed: true, version: '0.171.0', latest: '0.173.0', update: true, tier: 'official', about: '',
    pack: { url: 'https://github.com/aquilaelabs/aerieos-catalog', commit: A, path: 'packs/agents/codex', tier: 'official', runs: {}, steps: [['sh', '{dir}/install.sh']], fetch: [] } },
  { kind: 'toolchain', name: 'flutter', label: 'Flutter', installed: true, version: '3.0', latest: '3.1', update: true, tier: 'official', about: '', platforms: [] },
  { kind: 'agent', name: 'kite', label: 'Kite', installed: true, version: '1.4.0', latest: 'newer', update: true, tier: 'vetted', about: '',
    pack: { url: 'https://example.org/cat', commit: A, path: 'packs/kite', tier: 'vetted', runs: {}, steps: [['sh', '{dir}/install.sh']], fetch: [] },
    repin: { url: 'https://example.org/cat', commit: C, sha256: 'e'.repeat(64), path: 'packs/kite', tier: 'vetted' } },
];
const ROW = k => `.doc .installedtab .irow[data-irow="${k}"]`;
const DLG = '.modal.upddlg:not([hidden])';
const read = () => page.$eval(DLG, m => ({
  title: m.querySelector('h3')?.textContent || '', labels: [...m.querySelectorAll('.box > [data-updbody] label')].map(l => l.textContent),
  span: m.querySelector('.updspan')?.textContent.trim() || '', said: [...m.querySelectorAll('.asksaid')].map(p => p.textContent.replace(/\s+/g, ' ').trim()),
  warn: !!m.querySelector('.asksaid.warn'), heads: [...m.querySelectorAll('.updhead')].map(h => h.textContent.trim()),
  notes: [...m.querySelectorAll('.updnotes')].map(n => n.textContent), bold: !!m.querySelector('.updnotes b'),
  links: [...m.querySelectorAll('a[href]')].map(a => [a.textContent.trim(), a.getAttribute('href'), a.target, a.rel]),
  fold: m.querySelector('details summary')?.textContent.trim() || '', seen: m.querySelector('.tpseen')?.textContent.replace(/\s+/g, ' ') || '',
  go: m.querySelector('[data-updgo]')?.className || '', dead: !!m.querySelector('[data-updgo]')?.disabled,
  foot: [...m.querySelectorAll('.foot button')].map(b => b.textContent.trim()), text: m.textContent.replace(/\s+/g, ' ') }));
// The harness answers a question the moment it is asked (lib.mjs, yes by
// default): this one's answer is held until the dialog has been read, and
// given by put().
let answer = null;
const hold = () => page.answers.push(() => new Promise(res => { answer = res; }));
const opened = async key => {
  hold();
  let letGo, early;
  planHeld = new Promise(res => { letGo = res; });
  try{
    // (a section folded on this account's last visit is opened, as a person would)
    await page.evaluate(sel => { for (let d = document.querySelector(sel)?.closest('details'); d; d = d.parentElement?.closest('details')) d.open = true; }, ROW(key));
    await page.click(`${ROW(key)} [data-instact="update"]`);
    await page.waitForSelector(DLG, { timeout: 10000 });
    // It is there on the press, before the server has answered.
    early = await page.$eval(DLG, m => ({ title: m.querySelector('h3')?.textContent || '', waiting: !!m.querySelector('.dots'), dead: !!m.querySelector('[data-updgo]')?.disabled }));
  } finally{ planHeld = null; letGo(); }
  await page.waitForFunction(sel => !document.querySelector(sel + ' .dots'), DLG, { timeout: 10000 });
  return early;
};
const put = async how => {
  answer?.(how === 'go' ? 0 : -1);
  answer = null;
  await page.waitForFunction(sel => !document.querySelector(sel), DLG, { timeout: 5000 });
};

await section('one press and one dialog, whatever the thing is', async () => {
  await plant(ROWS);
  const words = await page.evaluate(ks => ks.map(k => document.querySelector(`.doc .installedtab .irow[data-irow="${k}"] [data-instact="update"]`)?.textContent.trim()), Object.keys(PLANS));
  ok(words.every(w => w === 'Software update'), `an agent the release carries, a toolchain and an agent from the catalog each offer the same press (${words.join(', ')})`);

  const early = await opened('agent:codex');
  ok(early.title === 'Update Codex CLI on sandbox?' && early.waiting && early.dead,
     `the dialog is up on the press, saying what and where, its Update dead until the server has said what it is (${JSON.stringify(early)})`);
  const d = await read();
  ok(d.span === '0.171.0 to 0.173.0' && d.labels.join() === 'What it interrupts,What changed' && d.foot.join() === 'Update,Cancel',
     `it says the version there and the version served, then what it interrupts and what changed, Update then Cancel (${d.span}; ${d.labels.join(', ')}; ${d.foot.join(', ')})`);
  ok(d.warn && /2 sessions on sandbox end first/.test(d.said.join(' ')) && /caution/.test(d.go) && !d.dead,
     `sessions that end are said in the warning voice, and Update wears amber (${d.go})`);
  ok(d.heads.length === 2 && /^0\.173\.0 · /.test(d.heads[0]) && /2026|Dec/.test(d.heads[0]) && /^0\.172\.0 · /.test(d.heads[1]),
     `each version between the two has its line, the newest first, with its day (${d.heads.join(' | ')})`);
  ok(d.notes.length === 1 && d.notes[0] === '## New\n\n- A thing <b>bold</b>\n- Another' && !d.bold,
     `the maker's notes are read as plain text, line for line, and never as markup (${JSON.stringify(d.notes[0])})`);
  ok(/A fix for sign-in\./.test(d.text) && d.links.some(l => l[0] === 'The whole of it at its maker' && l[1] === 'https://example.org/notes/0.173.0' && l[2] === '_blank' && /noopener/.test(l[3])),
     `the mover's words stand under a version that has them, and the notes link to the whole at their maker (${JSON.stringify(d.links)})`);
  await put('cancel');
  ok(posts.length === 0, 'Cancel sends nothing');
});

await section('a version with no notes kept gives the link', async () => {
  await opened('toolchain:flutter');
  const d = await read();
  ok(d.span === '3.0 to 3.1' && !d.warn && /Nothing is interrupted/.test(d.said.join(' ')) && /primary/.test(d.go),
     `a toolchain's update interrupts nothing and says so, its Update the plain primary (${d.said.join(' | ').slice(0, 120)})`);
  ok(/No notes are kept here for this version/.test(d.text) && d.links.some(l => l[0] === 'its notes at its maker' && l[1] === 'https://example.org/flutter/3.1') && !d.heads.length,
     `with no notes kept it gives the way to its maker's (${JSON.stringify(d.links)})`);
  ok(d.labels.includes('It is under') && d.links.some(l => l[0] === 'The Flutter terms'), 'an agreement it installs under is named there, with its link');
  await put('go');
  await page.waitForFunction(() => true);
  const sent = await (async () => { for (let i = 0; i < 40 && !posts.length; i++) await page.waitForTimeout(100); return posts.splice(0); })();
  ok(sent.length === 1 && sent[0][0] === '/api/toolchains' && sent[0][1].action === 'install' && sent[0][1].names.join() === 'flutter'
     && sent[0][1].node === node && (sent[0][1].accept || []).join() === 'The Flutter terms',
     `Update is the store's job for it on that node, the agreement accepted in the same press (${JSON.stringify(sent)})`);
});

await section("a pack's coding agent is a coding agent, and a moved pin is kept first", async () => {
  await plant(ROWS);
  await opened('agent:kite');
  const d = await read();
  ok(d.warn && /Kite's 1 session on sandbox ends first/.test(d.said.join(' ')) && /caution/.test(d.go),
     `its sessions are counted and said as a shipped agent's are (${d.said[1] || d.said.join(' | ')})`);
  ok(d.heads.length === 1 && /dl\/kite: 1\.4\.0 0a1b to 1\.5\.0 2c3d/.test(d.text) && /Earlier versions are in its maker's notes/.test(d.text),
     `an entry with no notes says what moved, and a history cut short says so (${d.heads.join(' | ')})`);
  ok(/newer manifest is kept first, for every machine/.test(d.text) && d.fold === 'What its manifest fetches and runs now'
     && /install\.sh --new changed/.test(d.seen) && /was .*install\.sh/.test(d.seen),
     `it says the newer manifest is kept first, and what that manifest runs is read out with its changes marked (${d.seen.slice(0, 140)})`);
  await put('go');
  const sent = await (async () => { for (let i = 0; i < 40 && posts.length < 2; i++) await page.waitForTimeout(100); return posts.splice(0); })();
  ok(sent.length === 2 && sent[0][0] === '/api/toolpacks' && sent[0][1].action === 'add' && sent[0][1].commit === C && sent[0][1].sha256 === 'e'.repeat(64)
     && sent[0][1].path === 'packs/kite' && sent[1][0] === '/api/toolchains' && sent[1][1].names.join() === 'kite',
     `Update keeps the catalog's newer pin, then runs the store's job for it (${JSON.stringify(sent.map(s => [s[0], s[1].action, s[1].commit?.slice(0, 6) || s[1].names]))})`);
});

await section("an agent the release carries is updated by the job every pack is", async () => {
  await plant(ROWS);
  await opened('agent:codex');
  await put('go');
  const sent = await (async () => { for (let i = 0; i < 40 && !posts.length; i++) await page.waitForTimeout(100); return posts.splice(0); })();
  ok(sent.length === 1 && sent[0][0] === '/api/toolchains' && sent[0][1].action === 'install' && sent[0][1].names.join() === 'codex' && sent[0][1].node === node,
     `Update asks for its pack's install on that node, the same job a pack's agent takes, which ends its sessions (${JSON.stringify(sent)})`);
});

await section('the way out, and an answer that cannot be read', async () => {
  await plant(ROWS);
  await opened('toolchain:flutter');
  await page.keyboard.press('Escape');
  ok(await page.waitForFunction(sel => !document.querySelector(sel), DLG, { timeout: 5000 }).then(() => true, () => false) && posts.length === 0,
     'Escape puts it away and sends nothing');
  answer?.(-1); answer = null;
  await plant([{ kind: 'toolchain', name: 'go', label: 'Go', installed: true, version: '1.0', latest: '1.1', update: true, tier: 'official', about: '', platforms: [] }]);
  await opened('toolchain:go');
  const d = await read();
  ok(/not staged/.test(d.text) && d.dead && d.foot.join() === 'Update,Close',
     `an update that cannot be read says so, with nothing to press but Close (${d.foot.join(', ')})`);
  // (nothing was asked of the harness for it: Close is pressed as a person would)
  page.answers.length = 0; answer = null;
  await page.click(`${DLG} [data-updcancel]`);
  await page.waitForFunction(sel => !document.querySelector(sel), DLG, { timeout: 5000 });
});

await section('the Library card is the same press and the same dialog', async () => {
  staged = ROWS;
  await page.evaluate(id => openLibraryOn(id), node);
  await page.waitForFunction(id => libNode === id && lib && Array.isArray(lib.rows), node, { timeout: 20000 });
  await page.evaluate(() => loadLibrary());
  const CARD = '.doc.on .librarytab .lcard[data-lrow="toolchain:flutter"]';
  await page.waitForSelector(`${CARD} [data-libact="update"]`, { timeout: 10000 });
  ok(await page.$eval(`${CARD} [data-libact="update"]`, b => b.textContent.trim()) === 'Software update', "the card's press is Software update too");
  hold();
  await page.click(`${CARD} [data-libact="update"]`);
  await page.waitForSelector(DLG, { timeout: 10000 });
  await page.waitForFunction(sel => !document.querySelector(sel + ' .dots'), DLG, { timeout: 10000 });
  const d = await read();
  ok(d.title === 'Update Flutter on sandbox?' && d.span === '3.0 to 3.1', `it opens the same dialog (${d.title}: ${d.span})`);
  await put('cancel');
});

await section('what the server really answers for a row', async () => {
  real = true;
  const rows = (await call(`/api/library?node=${encodeURIComponent(node)}`)).body.rows || [];
  const r = rows.find(x => x.kind === 'toolchain' && !x.machine) || rows.find(x => x.kind === 'agent');
  const got = (await call(`/api/library?node=${encodeURIComponent(node)}&key=${encodeURIComponent(`${r.kind}:${r.name}`)}&update=1`)).body;
  const p = got.update || {};
  ok(p.key === `${r.kind}:${r.name}` && p.label === r.label && typeof p.interrupts?.says === 'string' && p.interrupts.says.length > 10
     && Array.isArray(p.changes) && typeof p.link === 'string' && 'from' in p && 'to' in p,
     `asked with a row's key and update=1 the server says what its update is (${JSON.stringify(p).slice(0, 200)})`);
});

ok(page.errors.length === 0, `zero console errors (${page.errors.slice(0, 2).join(' | ')})`);
await browser.close();
done();
