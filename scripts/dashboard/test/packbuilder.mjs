// The pack builder on the page, and the loop it starts: Build a pack in the
// Library's Add your own writes a pack's files and its pointer; the files
// go into a repository (one on disk here, which the harness lets the server
// fetch: AERIE_TOOLPACKS_FILE_URLS); Add your own takes the pointer, fills
// the repository, the folder and the commit from it, looks at that commit
// and says where the pointer's copy of the manifest is not the
// repository's; the pack is kept as sideloaded; and Check for updates reads
// its repository at once, so its card says a newer commit is there.
// A Docker app goes the same way: the builder's bbapp.json and compose.yml
// in a repository, its pointer taken by Add your own, the app's facts shown
// before Add, kept as sideloaded, and its repository read at Check.
// The core's own checks, with no browser, are unit/packbuilder-core.mjs.
import { launch, newPage, ok, done, ready, URL, DIR, until, section, libraryShow } from './lib.mjs';
import { readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 }, acceptDownloads: true });
await page.goto(URL);
await ready(page);

const api = (path, body) => page.evaluate(async ([p, b]) => {
  const r = await fetch(p, b ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) } : {});
  const j = await r.json().catch(() => ({}));
  return { ...j, status: r.status };
}, [path, body]);
const sb = (await api('/api/v1/nodes')).nodes.find(n => n.name === 'sandbox');
const toLibrary = async (kind = 'pack') => {
  await page.evaluate(id => openLibraryOn(id), sb.id);
  await page.waitForFunction(id => libNode === id && lib && Array.isArray(lib.rows)
    && !!document.querySelector(`.pane .doc.on .librarytab [data-libnode="${id}"]`), sb.id, { timeout: 20000 });
  await libraryShow(page, { kind });
};
const ADD = '.pane .doc.on .librarytab [data-libadd], .pane .bar [data-libadd]';
const addYourOwn = async () => {
  await page.click(ADD);
  await page.waitForSelector('#tpmodal:not([hidden]) [data-tpwhat="pack"]', { timeout: 15000 });
  await page.click('#tpmodal [data-tpwhat="pack"]');
};
const closeAdd = async () => {
  await page.evaluate(() => tpClose());
  await page.waitForFunction(() => document.getElementById('tpmodal').hidden, null, { timeout: 5000 }).catch(() => {});
};
const B = '#pbmodal:not([hidden])';
const said = () => page.$eval(`${B} [data-pbsaid]`, e => e.textContent.replace(/\s+/g, ' '));
// What the form would write now, read from the page's own handle on it.
const built = () => page.evaluate(() => packBuilder().toManifest(tpBuilder.state()));
const saved = async press => {
  const [d] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), press()]);
  return { name: d.suggestedFilename(), bytes: readFileSync(await d.path()) };
};
// A zip's entries, read from its central directory: {name: text}.
const unzip = bytes => {
  const end = bytes.length - 22, out = {};
  let at = bytes.readUInt32LE(end + 16);
  for (let i = 0; i < bytes.readUInt16LE(end + 10); i++){
    const size = bytes.readUInt32LE(at + 24), nameLen = bytes.readUInt16LE(at + 28), local = bytes.readUInt32LE(at + 42);
    const from = local + 30 + bytes.readUInt16LE(local + 26) + bytes.readUInt16LE(local + 28);
    out[bytes.toString('utf8', at + 46, at + 46 + nameLen)] = bytes.toString('utf8', from, from + size);
    at += 46 + nameLen + bytes.readUInt16LE(at + 30) + bytes.readUInt16LE(at + 32);
  }
  return out;
};

const repo = `${DIR}/builtrepo`;
const g = (...a) => execFileSync('git', a, { cwd: repo, encoding: 'utf8',
  env: { ...process.env, GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@t', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@t' } }).trim();
let files = {}, commit = '', pointer = null;

await section('the builder writes a pack', async () => {
  await toLibrary();
  await addYourOwn();
  ok(!!(await page.$('#tpmodal [data-tpbuild]')), 'Add your own offers Build a pack');
  await page.click('#tpmodal [data-tpbuild]');
  await page.waitForSelector(`${B} [data-pbkind]`, { timeout: 15000 });
  const kinds = await page.$$eval(`${B} [data-pbkind]`, bs => bs.map(b => `${b.dataset.pbkind}${b.classList.contains('on') ? '*' : ''}`).join());
  ok(kinds === 'toolchain,pack*,skills,agent,app', `the builder opens on a tool pack, one of five kinds (${kinds})`);
  // A blank form says nothing of what it lacks until it is worked on: no
  // red line before the first edit, whatever the validator answered.
  await page.waitForTimeout(1200);
  ok(!(await page.$(`${B} [data-pbsaid] .hint.bad`)) && /Nothing is filled in yet/.test(await said()), `a blank form shows no missing line before anything is typed (${(await said()).slice(0, 140)})`);
  ok(await page.$eval(`${B} [data-pbpointer]`, b => b.disabled) && /waits for the repository/.test(await page.$eval(`${B} [data-pbwhy]`, e => e.textContent)),
     'Download the pointer is dead until the repository is typed, and its row says why');
  // The first edit, and it is told what it lacks by the install's own validator.
  await page.fill(`${B} [data-pb="label"]`, 'Built kit');
  await until(async () => /name is 2 to 40/.test(await said()), 10000, 200);
  ok(/name is 2 to 40/.test(await said()) && !!(await page.$(`${B} [data-pbsaid] .hint.bad`)), `from the first edit the form says what the validator says of it (${(await said()).slice(0, 140)})`);
  await page.fill(`${B} [data-pb="name"]`, 'builtkit');
  await page.fill(`${B} [data-pb="about"]`, 'A pack the builder wrote.');
  await page.fill(`${B} [data-pb="layout.bin"]`, 'bin');
  await page.fill(`${B} [data-pb="layout.tool"]`, 'bin/builtkit');
  await page.fill(`${B} [data-pb="install.verify"]`, `{dir}/bin/builtkit --say 'two words'`);
  await page.click(`${B} [data-pbadd="verbs"]`);
  await page.fill(`${B} [data-pb="verbs"][data-pbrow="0"][data-pbsub="*"]`, 'dump');
  await page.fill(`${B} [data-pb="verbs"][data-pbrow="0"][data-pbsub="usage"]`, 'FILE');
  await page.fill(`${B} [data-pb="verbs"][data-pbrow="0"][data-pbsub="run"]`, '{dir}/bin/builtkit dump {args}');
  await page.click(`${B} [data-pbfileadd]`);
  await page.fill(`${B} [data-pbfile="0"][data-pbsub="path"]`, 'bin/builtkit');
  await page.fill(`${B} [data-pbfile="0"][data-pbsub="text"]`, '#!/bin/sh\necho builtkit\n');
  await until(async () => /validator takes it as it is/.test(await said()), 10000, 200);
  const now = await said();
  ok(/validator takes it as it is/.test(now) && /For the catalog, use is missing/.test(now),
     `filled in, the validator takes it, and what the catalog would still ask is said beside (${now.slice(0, 200)})`);
  const m = await built();
  ok(m.name === 'builtkit' && m.install.verify.join('|') === '{dir}/bin/builtkit|--say|two words' && m.verbs.dump.run.join(' ') === '{dir}/bin/builtkit dump {args}',
     `a command typed on a line is its words (${JSON.stringify(m.install.verify)})`);
  const text = JSON.parse(await page.$eval(`${B} [data-pbtext]`, t => t.value));
  ok(JSON.stringify(text) === JSON.stringify(m), 'the manifest\'s text beside the form is what the form holds');
  // The text edited by hand: a key no field draws is kept, and a field's own is drawn.
  await page.fill(`${B} [data-pbtext]`, JSON.stringify({ ...m, 'x-own': { kept: true }, about: 'Typed as text.' }, null, 2));
  ok(await page.$eval(`${B} [data-pb="about"]`, i => i.value) === 'Typed as text.' && (await built())['x-own']?.kept === true,
     'the manifest edited as text fills the form, and a key the form does not draw stays');
  await page.fill(`${B} [data-pbtext]`, '{"name": ');
  ok(/not a JSON object yet/.test(await said()) && await page.$eval(`${B} [data-pbzip]`, b => b.disabled),
     'text that is not JSON yet is said, the form keeps what it held, and the downloads wait');
  await page.fill(`${B} [data-pb="about"]`, 'A pack the builder wrote.');
  ok(!(await page.$eval(`${B} [data-pbzip]`, b => b.disabled)), '...and typing in the form again writes the text whole');
  // Its files, as a zip for the repository.
  const zip = await saved(() => page.click(`${B} [data-pbzip]`));
  files = unzip(zip.bytes);
  ok(zip.name === 'builtkit.zip' && Object.keys(files).join() === 'bbtool.json,bin/builtkit' && JSON.parse(files['bbtool.json']).name === 'builtkit'
     && files['bin/builtkit'] === '#!/bin/sh\necho builtkit\n', `Download the pack's files gives a zip of the manifest and the script (${zip.name}: ${Object.keys(files).join(', ')})`);
  // The files pushed, the pointer says where.
  mkdirSync(`${repo}/bin`, { recursive: true });
  for (const [name, body] of Object.entries(files)) writeFileSync(`${repo}/${name}`, body, { mode: name.startsWith('bin/') ? 0o755 : 0o644 });
  g('init', '-q'); g('add', '-A'); g('commit', '-qm', 'pack');
  commit = g('rev-parse', 'HEAD');
  await page.fill(`${B} [data-pbwhere="repository"]`, `https://example.org/you/builtkit`);
  ok(await page.$eval(`${B} [data-pbpointer]`, b => b.disabled) && /full 40 characters/.test(await page.$eval(`${B} [data-pbwhy]`, e => e.textContent)),
     '...and with the repository typed, it waits for the commit');
  await page.fill(`${B} [data-pbwhere="commit"]`, commit);
  ok(!(await page.$eval(`${B} [data-pbpointer]`, b => b.disabled)) && (await page.$eval(`${B} [data-pbwhy]`, e => e.textContent)) === '', 'with both, Download the pointer is live');
  const got = await saved(() => page.click(`${B} [data-pbpointer]`));
  pointer = JSON.parse(got.bytes.toString('utf8'));
  ok(got.name === 'builtkit-pointer.json' && pointer.aeriepack === 1 && pointer.commit === commit && pointer.path === ''
     && JSON.stringify(pointer.manifest) === JSON.stringify(JSON.parse(files['bbtool.json'])),
     `the pointer names the repository and the commit and carries the manifest as typed (${got.name})`);
  // Closed and opened again, the form holds what was typed.
  await page.click(`${B} [data-pbclose]`);
  await page.waitForFunction(() => document.getElementById('pbmodal').hidden, null, { timeout: 5000 });
  await page.click('#tpmodal [data-tpbuild]');
  await page.waitForSelector(`${B} [data-pb="name"]`, { timeout: 15000 });
  ok(await page.$eval(`${B} [data-pb="name"]`, i => i.value) === 'builtkit' && await page.$eval(`${B} [data-pbwhere="commit"]`, (i, c) => i.value === c, commit),
     'the builder closed and opened again holds what was typed');
  // Another kind is another form: an app has a compose file and no verbs.
  await page.click(`${B} [data-pbkind="app"]`);
  await page.waitForSelector(`${B} [data-pbcompose]`, { timeout: 10000 });
  ok(!(await page.$(`${B} [data-pbadd="verbs"]`)) && await page.$eval(`${B} [data-pb="name"]`, i => i.value) === 'builtkit'
     && await page.$eval(`${B} #pbText`, t => JSON.parse(t.value).compose) === 'compose.yml', 'a Docker app is its own fields and its compose file, the name carried over');
  await page.click(`${B} [data-pbkind="pack"]`);
  await page.click(`${B} [data-pbclose]`);
  await page.waitForFunction(() => document.getElementById('pbmodal').hidden, null, { timeout: 5000 });
  await closeAdd();
});

await section('Add your own takes the pointer', async () => {
  const give = async doc => {
    await page.setInputFiles('#tpmodal #tpPointer', { name: 'builtkit-pointer.json', mimeType: 'application/json',
      buffer: Buffer.from(typeof doc === 'string' ? doc : JSON.stringify(doc)) });
  };
  const here = { ...pointer, repository: `file://${repo}` };
  await toLibrary();
  await addYourOwn();
  // What is no pointer is refused in a sentence, and nothing is filled.
  await give({ name: 'builtkit' });
  await page.waitForSelector('#tpmodal .hint.bad', { timeout: 15000 });
  ok(/not a pointer file/.test(await page.$eval('#tpmodal .hint.bad', e => e.textContent)) && await page.$eval('#tpUrl', i => i.value) === '',
     'a file that is no pointer is refused in a sentence and fills nothing');
  await give({ ...here, repository: 'ext::sh -c id' });
  await page.waitForFunction(() => /not an address a pack is fetched from/.test(document.querySelector('#tpmodal .hint.bad')?.textContent || ''), null, { timeout: 15000 });
  ok(await page.$eval('#tpUrl', i => i.value) === '', 'a pointer whose repository is no address a typed one may be is refused the same');
  // The builder's own: the three fields filled, the look at that commit, the copy the same.
  await give(here);
  await page.waitForSelector('#tpmodal .tpseen', { timeout: 20000 });
  const filled = await page.evaluate(() => ['tpUrl', 'tpPath', 'tpCommit'].map(id => document.getElementById(id).value).join(' | '));
  ok(filled === `file://${repo} |  | ${commit}`, `a pointer fills the repository, the folder and the commit (${filled})`);
  ok(/Built kit builtkit at [0-9a-f]{12}/.test(await page.$eval('#tpmodal .tpseen', e => e.textContent.replace(/\s+/g, ' ')))
     && await page.$eval('#tpmodal [data-tpdiffers]', e => e.dataset.tpdiffers === '0' && /is the repository's at this commit/.test(e.textContent)),
     '...and the look is the repository\'s at that commit, the pointer\'s copy of the manifest the same');
  // A copy that is not the repository's: said in one sentence before Add, the keys named.
  await give({ ...here, manifest: { ...here.manifest, about: 'As typed before the push.', 'x-late': 1 } });
  await page.waitForFunction(() => document.querySelector('#tpmodal [data-tpdiffers]')?.dataset.tpdiffers === '2', null, { timeout: 20000 });
  const differs = await page.$eval('#tpmodal [data-tpdiffers]', e => e.textContent);
  ok(/differs from the repository's at this commit in about and x-late: Add keeps the repository's/.test(differs) && !!(await page.$('#tpmodal [data-tpadd]')),
     `a copy that differs is said before Add, its keys named (${differs})`);
  // Typing over a field lets go of the pointer.
  await page.fill('#tpmodal #tpCommit', '');
  ok(await page.evaluate(() => tpForm.pointer === '' && tpForm.seen === null && !document.querySelector('#tpmodal [data-tpdiffers]')),
     'a field typed over takes back the look and the pointer\'s hold on it');
  await give(here);
  await page.waitForSelector('#tpmodal [data-tpdiffers="0"]', { timeout: 20000 });
  await page.click('#tpmodal [data-tpadd]');
  await page.waitForFunction(() => (toolchains?.items || []).some(i => i.name === 'builtkit' && i.pack), null, { timeout: 20000 });
  const row = await page.evaluate(() => (toolchains.items || []).find(i => i.name === 'builtkit').pack);
  ok(row.commit === commit && row.url === `file://${repo}` && row.tier !== 'vetted', `Add keeps the repository's pack at the pointer's commit, as sideloaded (${row.commit.slice(0, 12)})`);
});

await section('a sideloaded pack\'s card', async () => {
  await toLibrary();
  await page.evaluate(() => loadLibrary());
  const CARD = '.doc.on .librarytab .lcard[data-lrow="pack:builtkit"]';
  await page.waitForSelector(`${CARD} [data-libact="edit"]`, { timeout: 20000 });
  ok(await page.$eval(`${CARD} [data-libact="edit"]`, b => b.textContent.trim()) === 'Edit', 'kept at its repository\'s newest commit, its card offers Edit');
  // The repository moves on: Check for updates reads it now.
  const m = JSON.parse(files['bbtool.json']);
  writeFileSync(`${repo}/bbtool.json`, JSON.stringify({ ...m, about: 'A newer line.' }));
  g('commit', '-qam', 'later');
  const newer = g('rev-parse', 'HEAD');
  await page.click('.pane .doc.on .librarytab [data-libcheck], .pane .bar [data-libcheck]');
  await page.waitForFunction(c => lib?.rows?.find(r => r.name === 'builtkit')?.newer === c, newer, { timeout: 30000 });
  await page.waitForFunction(sel => /newer commit/.test(document.querySelector(sel)?.textContent || ''), CARD, { timeout: 15000 });
  const card = await page.$eval(CARD, c => ({ state: c.querySelector('.state')?.textContent.trim() || '', edit: c.querySelector('[data-libact="edit"]')?.textContent.trim() || '' }));
  ok(card.state === 'a newer commit is in its repository' && card.edit === 'Manifest update', `Check for updates says at once that its repository has a newer commit (${card.state}; ${card.edit})`);
  const detail = await page.evaluate(() => { const d = document.createElement('div'); d.innerHTML = libDetail(lib.rows.find(r => r.name === 'builtkit')); return d.querySelector('[data-libnewer]')?.textContent || ''; });
  ok(detail.includes(newer.slice(0, 12)) && /before it is kept/.test(detail), `its Details names the commit and that it is shown before it is kept (${detail.slice(0, 120)})`);
  ok((await api('/api/toolpacks', { action: 'where', name: 'builtkit' })).status === 200
     && await page.evaluate(() => (toolchains.items || []).find(i => i.name === 'builtkit').pack.commit) === commit, 'nothing was taken: the pack is kept where a person approved it');
  // Its way in is the dialog, which shows what the newer commit changes.
  await page.click(`${CARD} [data-libact="edit"]`);
  await page.waitForSelector('#tpmodal:not([hidden]) [data-tpadd]', { timeout: 20000 });
  ok(/is newer: Update keeps it/.test(await page.$eval('#tpmodal', e => e.textContent)), 'Manifest update opens the dialog on the newer commit, to be read and approved');
  await page.click('#tpmodal [data-tpadd]');
  await page.waitForFunction(c => (toolchains?.items || []).find(i => i.name === 'builtkit')?.pack?.commit === c, newer, { timeout: 20000 });
  await page.evaluate(() => loadLibrary());
  await page.waitForFunction(() => lib?.rows?.find(r => r.name === 'builtkit') && !lib.rows.find(r => r.name === 'builtkit').newer, null, { timeout: 20000 });
  ok(true, 'kept at the newer commit, the card offers nothing more');
  // Submit to the catalog: only for a pack kept from a public https repository.
  const urls = await page.evaluate(() => {
    const r = lib.rows.find(x => x.name === 'builtkit'), was = lib.catalog_repo;
    lib.catalog_repo = 'https://github.com/aquilaelabs/aerieos-catalog';
    try{
      const at = (url, path = '') => libSubmitUrl({ ...r, pack: { ...r.pack, url, path } });
      return { disk: at(r.pack.url), open: at('https://github.com/you/builtkit', 'packs/builtkit'), keyed: at('https://you:token@github.com/you/builtkit'),
               plain: at('http://git.lan/you/builtkit'), vetted: libSubmitUrl({ ...r, tier: 'vetted', pack: { ...r.pack, url: 'https://github.com/you/builtkit' } }) };
    } finally { lib.catalog_repo = was; }
  });
  const q = new globalThis.URL(urls.open);
  ok(urls.disk === '' && urls.keyed === '' && urls.plain === '' && urls.vetted === '', 'Submit to the catalog is offered for no pack kept from disk, over plain http, with an account in its address, or from the catalog');
  ok(q.origin + q.pathname === 'https://github.com/aquilaelabs/aerieos-catalog/issues/new' && q.searchParams.get('template') === 'submit-a-pack.yml'
     && q.searchParams.get('repository') === 'https://github.com/you/builtkit' && q.searchParams.get('folder') === 'packs/builtkit' && q.searchParams.get('kind') === 'A tool pack',
     `...and for one kept from a public repository it opens the catalog's form with the repository, the folder and the kind filled in (${urls.open})`);
  const refused = await api('/api/toolpacks', { action: 'pointer-of', name: 'builtkit' });
  ok(refused.status === 400 && /not a pack kept from a public https repository/.test(refused.error || ''), `a pack kept from disk has no pointer to submit (${refused.error})`);
  const gone = await api('/api/toolpacks', { action: 'remove', name: 'builtkit' });
  ok(gone.status === 200, 'the pack is removed again');
});

// ---- a Docker app by its repository's address ------------------------------
// The builder's bbapp.json and compose.yml pushed to a repository on disk,
// its pointer handed to Add your own: the look finds an app where a pack's
// manifest would be, shows what it runs and asks for, and Add keeps it as
// sideloaded. Its card then says where it is from, Check for updates reads
// its repository, and Manifest update takes the newer commit after a look.
const appRepo = `${DIR}/builtapp`;
const ga = (...a) => execFileSync('git', a, { cwd: appRepo, encoding: 'utf8',
  env: { ...process.env, GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@t', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@t' } }).trim();
const APP_COMPOSE = `services:\n  builtapp:\n    image: traefik/whoami:v1.10.4@sha256:${'1'.repeat(64)}\n    ports:\n      - "\${PORT}:80"\n`;
let appFiles = {}, appCommit = '', appPointer = null;

await section('the builder writes a Docker app, and Add your own keeps it by its address', async () => {
  await toLibrary('app');
  await addYourOwn();
  await page.click('#tpmodal [data-tpbuild]');
  await page.waitForSelector(`${B} [data-pbkind]`, { timeout: 15000 });
  await page.evaluate(() => tpBuilder.load(packBuilder().blank('app')));
  await page.waitForSelector(`${B} [data-pbcompose]`, { timeout: 10000 });
  await page.fill(`${B} [data-pb="name"]`, 'builtapp');
  await page.fill(`${B} [data-pb="label"]`, 'Built app');
  await page.fill(`${B} [data-pb="about"]`, 'An app the builder wrote.');
  await page.fill(`${B} [data-pb="port"]`, '8089');
  await page.fill(`${B} [data-pbcompose]`, APP_COMPOSE);
  await until(async () => /validator takes it as it is/.test(await said()), 10000, 200);
  ok(/validator takes it as it is/.test(await said()), `the install's validator takes the app as typed (${(await said()).slice(0, 160)})`);
  const zip = await saved(() => page.click(`${B} [data-pbzip]`));
  appFiles = unzip(zip.bytes);
  ok(zip.name === 'builtapp.zip' && Object.keys(appFiles).join() === 'bbapp.json,compose.yml', `its files are bbapp.json and compose.yml (${Object.keys(appFiles).join(', ')})`);
  mkdirSync(`${appRepo}/apps/builtapp`, { recursive: true });
  for (const [name, body] of Object.entries(appFiles)) writeFileSync(`${appRepo}/apps/builtapp/${name}`, body);
  ga('init', '-q'); ga('add', '-A'); ga('commit', '-qm', 'app');
  appCommit = ga('rev-parse', 'HEAD');
  await page.fill(`${B} [data-pbwhere="repository"]`, 'https://example.org/you/builtapp');
  await page.fill(`${B} [data-pbwhere="path"]`, 'apps/builtapp');
  await page.fill(`${B} [data-pbwhere="commit"]`, appCommit);
  const got = await saved(() => page.click(`${B} [data-pbpointer]`));
  appPointer = JSON.parse(got.bytes.toString('utf8'));
  ok(got.name === 'builtapp-pointer.json' && appPointer.path === 'apps/builtapp' && appPointer.builder.kind === 'app'
     && JSON.stringify(appPointer.manifest) === JSON.stringify(JSON.parse(appFiles['bbapp.json'])), `the pointer of an app carries its bbapp.json as typed (${got.name})`);
  await page.click(`${B} [data-pbclose]`);
  await page.waitForFunction(() => document.getElementById('pbmodal').hidden, null, { timeout: 5000 });

  // Add your own takes it: the look answers at once with its ring, then the app's facts.
  const here = { ...appPointer, repository: `file://${appRepo}` };
  const give = doc => page.setInputFiles('#tpmodal #tpPointer', { name: 'builtapp-pointer.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(doc)) });
  await give(here);
  await page.waitForSelector('#tpmodal [data-tpapp="builtapp"]', { timeout: 20000 });
  const facts = await page.$eval('#tpmodal [data-tpapp]', e => e.textContent.replace(/\s+/g, ' '));
  ok(/Built app builtapp a Docker app, at [0-9a-f]{12}/.test(facts) && /An app the builder wrote\./.test(facts) && /answering on port 8089 unless another is picked/.test(facts)
     && /builtapp from traefik\/whoami:v1\.10\.4@sha256:1{64}/.test(facts) && /Every image it runs is named by its digest/.test(facts) && /Kept as Sideloaded/.test(facts),
     `the look shows the app's name, what it is, its port, its image and what it is held to (${facts.slice(0, 200)})`);
  ok(await page.$eval('#tpmodal [data-tpdiffers]', e => e.dataset.tpdiffers === '0') && await page.$eval('#tpmodal [data-tpadd]', b => b.textContent.trim() === 'Add'),
     '...the pointer\'s copy of the manifest is the repository\'s, and Add stands beside it');
  await give({ ...here, manifest: { ...here.manifest, about: 'As typed before the push.' } });
  await page.waitForFunction(() => document.querySelector('#tpmodal [data-tpdiffers]')?.dataset.tpdiffers === '1', null, { timeout: 20000 });
  ok(/differs from the repository's at this commit in about/.test(await page.$eval('#tpmodal [data-tpdiffers]', e => e.textContent)), 'a copy that differs is said before Add, its key named');
  // Typed in place of the pointer, the same address looks the same.
  await page.fill('#tpmodal #tpCommit', '');
  await page.click('#tpmodal [data-tplook]');
  ok(await page.evaluate(() => tpForm.busy === 'look'), 'Look answers on the press');
  await page.waitForSelector('#tpmodal [data-tpapp="builtapp"]', { timeout: 20000 });
  ok(!(await page.$('#tpmodal [data-tpdiffers]')), 'a typed address compares no pointer');
  await page.click('#tpmodal [data-tpadd]');
  await page.waitForFunction(() => document.getElementById('tpmodal').hidden, null, { timeout: 20000 });
  const kept = (await api('/api/nasapps')).apps.find(a => a.id === 'builtapp');
  ok(kept && kept.tier === 'sideloaded' && kept.commit === appCommit && kept.from.url === `file://${appRepo}` && kept.from.path === 'apps/builtapp' && kept.port === 8089,
     `Add keeps the app at the commit shown, as sideloaded, with where it came from (${kept?.commit?.slice(0, 12)})`);
  // The pack's own preview of that address still says what the folder is.
  const asPack = await api('/api/toolpacks', { action: 'preview', url: `file://${appRepo}`, path: 'apps/builtapp', commit: appCommit });
  ok(asPack.status === 200 && asPack.app === 'builtapp' && asPack.kept === appCommit, 'a look at the address answers as the app, and says the commit it is kept at');
});

await section('a sideloaded app\'s card', async () => {
  await toLibrary('app');
  await page.evaluate(() => loadLibrary());
  const CARD = '.doc.on .librarytab .lcard[data-lrow="app:builtapp"]';
  await page.waitForSelector(`${CARD} [data-libact="edit"]`, { timeout: 20000 });
  ok(await page.$eval(`${CARD} [data-libact="edit"]`, b => b.textContent.trim()) === 'Edit' && /sideloaded/i.test(await page.$eval(CARD, c => c.textContent)), 'its card reads Sideloaded and offers Edit');
  const detail = () => page.evaluate(() => { const d = document.createElement('div'); d.innerHTML = libDetail(lib.rows.find(r => r.kind === 'app' && r.name === 'builtapp')); return d.textContent.replace(/\s+/g, ' '); });
  ok(new RegExp(`From file://\\S+builtapp \\(apps/builtapp\\) at ${appCommit.slice(0, 12)}`).test(await detail()), `its Details says where it is from and at which commit (${(await detail()).slice(0, 160)})`);
  // A pasted compose does not take its place.
  const pasted = await api('/api/nasapps', { action: 'add', app: 'builtapp', name: 'x', what: 'x', port: 80, compose: APP_COMPOSE, replace: true });
  ok(pasted.status === 400 && /is kept from/.test(pasted.error || ''), `a pasted compose does not replace one kept from a repository (${pasted.error})`);
  // The repository moves on: Check for updates reads it now, and takes nothing.
  writeFileSync(`${appRepo}/apps/builtapp/bbapp.json`, JSON.stringify({ ...JSON.parse(appFiles['bbapp.json']), about: 'A newer line.' }));
  ga('commit', '-qam', 'later');
  const newer = ga('rev-parse', 'HEAD');
  await page.click('.pane .doc.on .librarytab [data-libcheck], .pane .bar [data-libcheck]');
  await page.waitForFunction(c => lib?.rows?.find(r => r.kind === 'app' && r.name === 'builtapp')?.newer === c, newer, { timeout: 30000 });
  await page.waitForFunction(sel => /newer commit/.test(document.querySelector(sel)?.textContent || ''), CARD, { timeout: 15000 });
  const card = await page.$eval(CARD, c => ({ state: c.querySelector('.state')?.textContent.trim() || '', edit: c.querySelector('[data-libact="edit"]')?.textContent.trim() || '' }));
  ok(card.state === 'a newer commit is in its repository' && card.edit === 'Manifest update', `Check for updates says its repository has a newer commit (${card.state}; ${card.edit})`);
  ok((await api('/api/nasapps')).apps.find(a => a.id === 'builtapp').commit === appCommit, 'nothing was taken: the app is kept where a person approved it');
  // Its way in is the dialog, on the newer commit, read before it is kept.
  await page.click(`${CARD} [data-libact="edit"]`);
  await page.waitForSelector('#tpmodal:not([hidden]) [data-tpappnewer]', { timeout: 20000 });
  const box = await page.$eval('#tpmodal', e => e.textContent.replace(/\s+/g, ' '));
  ok(/Built app, an app you added/.test(box) && /A newer line\./.test(box) && box.includes(`${newer.slice(0, 12)} is newer: Manifest update keeps it`) && !!(await page.$('#tpmodal [data-tprmapp="builtapp"]')),
     'Manifest update opens the dialog on what the newer commit holds, with Remove at its foot');
  await page.click('#tpmodal [data-tpadd]');
  await page.waitForFunction(() => document.getElementById('tpmodal').hidden, null, { timeout: 20000 });
  await page.waitForFunction(() => { const r = lib?.rows?.find(x => x.kind === 'app' && x.name === 'builtapp'); return r && !r.newer && r.about === 'A newer line.'; }, null, { timeout: 20000 });
  ok((await api('/api/nasapps')).apps.find(a => a.id === 'builtapp').commit === newer, 'kept at the newer commit, the card offers nothing more');
  // Opened again, there is nothing newer to take.
  await page.click(`${CARD} [data-libact="edit"]`);
  await page.waitForFunction(() => /No newer commit/.test(document.querySelector('#tpmodal:not([hidden])')?.textContent || ''), null, { timeout: 20000 });
  ok(!(await page.$('#tpmodal [data-tpadd]')), 'at its repository\'s head, Edit offers no update');
  await closeAdd();
  // Submit to the catalog: only for an app kept from a public https repository.
  const urls = await page.evaluate(() => {
    const r = lib.rows.find(x => x.kind === 'app' && x.name === 'builtapp'), was = lib.catalog_repo;
    lib.catalog_repo = 'https://github.com/aquilaelabs/aerieos-catalog';
    try{
      const at = (url, more = {}) => libSubmitUrl({ ...r, from: { ...r.from, url }, ...more });
      return { disk: at(r.from.url), open: at('https://github.com/you/builtapp'), keyed: at('https://you:token@github.com/you/builtapp'),
               plain: at('http://git.lan/you/builtapp'), pasted: libSubmitUrl({ ...r, from: undefined }), vetted: at('https://github.com/you/builtapp', { tier: 'vetted' }) };
    } finally { lib.catalog_repo = was; }
  });
  const q = new globalThis.URL(urls.open);
  ok(urls.disk === '' && urls.keyed === '' && urls.plain === '' && urls.pasted === '' && urls.vetted === '',
     'Submit to the catalog is offered for no app kept from disk, over plain http, with an account in its address, pasted, or from the catalog');
  ok(q.searchParams.get('template') === 'submit-a-pack.yml' && q.searchParams.get('repository') === 'https://github.com/you/builtapp'
     && q.searchParams.get('folder') === 'apps/builtapp' && q.searchParams.get('kind') === 'A Docker app', `...and for one kept from a public repository it opens the catalog's form as a Docker app (${urls.open})`);
  const refused = await api('/api/nasapps', { action: 'pointer-of', app: 'builtapp' });
  ok(refused.status === 400 && /not an app kept from a public https repository/.test(refused.error || ''), `an app kept from disk has no pointer to submit (${refused.error})`);
  const gone = await api('/api/nasapps', { action: 'remove', app: 'builtapp' });
  ok(gone.status === 200, 'the app is removed again');
});

ok(page.errors.filter(e => !/status of (400|409)/.test(e)).length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);
await done(browser);
