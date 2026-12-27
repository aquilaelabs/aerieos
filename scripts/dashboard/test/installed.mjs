// The Installed page: under Machines beside Nodes and Storage, one
// node picked, what the Library put there by kind, each row opening on
// what the catalog's card does not show: an agent's sign-in, a toolchain's
// path and system packages, a service's Configure from its config block
// (the model router's providers, endpoints, Ollama and projects, saved to
// the router's own record), and Remove.
import { launch, newPage, ok, done, ready, URL, DIR, section, until, libraryShow, refreshUntil, ownNode, holdsAgents } from './lib.mjs';
import { readFileSync, writeFileSync } from 'node:fs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

// ---- on the rail -------------------------------------------------------
ok(await page.evaluate(() => railGroups().some(g => g.key === 'machines' && g.tools.some(([k]) => k === 'installed')) && railAllows('installed')),
   'Installed is a page under Machines, beside Nodes and Storage');

// ---- the page ----------------------------------------------------------
await page.evaluate(() => openInstalledTab());
await page.waitForSelector('.pane .bar #ndPick', { timeout: 20000 });
await page.waitForFunction(() => inst && !inst.nonode && Array.isArray(inst.rows), null, { timeout: 20000 });
ok(await page.waitForFunction(() => location.hash === '#/machines/installed/' + encodeURIComponent(instNode), null, { timeout: 10000 }).then(() => true, () => false),
   `the address names the page and its node (${await page.evaluate(() => location.hash)})`);
const sects = await page.$$eval('.doc .installedtab details.sect', ds => ds.map(d => d.dataset.sect));
ok(sects.includes('installed:service') && !sects.includes('installed:app'),
   `a section per kind with anything on the node, never apps or companions (${sects.join(', ')})`);
ok(await page.evaluate(() => inst.rows.filter(r => r.kind === 'agent' && !r.installed).length > 0
   && [...document.querySelectorAll('.doc .installedtab .irow[data-irow^="agent:"]')].every(e => { const r = inst.rows.find(x => `${x.kind}:${x.name}` === e.dataset.irow); return r.installed || r.unknown; })),
   'a coding agent a node is known not to hold is not a row here, whichever it is: the Library installs it');
ok(await page.$$eval('.doc .installedtab [data-instact="install"]', bs => bs.every(b => b.dataset.instkind === 'service')) && await page.$('.doc .installedtab [data-libact]') === null,
   'nothing installs from here but a configured service: the Library installs');
// A node that has not listed its store says nothing of what it holds: its
// rows say so, never installed, and the head counts them apart from what
// is installed.
await section('rows with nothing to say of their versions', async () => {
  const unsaid = await page.evaluate(() => {
    const kept = inst;
    inst = { ...kept, error: '', name: 'quietbox', rows: [
      { kind: 'toolchain', tier: 'official', name: 'zz-one', label: 'Zz one', about: '', version: '', latest: '', pinned: [], platforms: [], terms: [], credits: [], maker: '', unknown: true, installed: false },
      { kind: 'toolchain', tier: 'official', name: 'zz-two', label: 'Zz two', about: '', version: '', latest: '', pinned: [], platforms: [], terms: [], credits: [], maker: '', unknown: true, installed: false }] };
    try{
      readMoved('installed'); drawPanes();
      const tab = document.querySelector('.doc .installedtab');
      return { head: tab?.querySelector('.pghead')?.textContent.replace(/\s+/g, ' ').trim() || '',
               states: [...(tab?.querySelectorAll('.irow[data-irow^="toolchain:zz-"] .state') || [])].map(s => s.textContent.trim()) };
    }finally{ inst = kept; readMoved('installed'); drawPanes(); }
  });
  ok(/\b0 installed/.test(unsaid.head) && /\b2 not reported by quietbox yet/.test(unsaid.head)
     && unsaid.states.length === 2 && unsaid.states.every(s => /not reported by the node yet/.test(s) && !/installed/.test(s)),
     `a node that has not listed its store draws its rows as not reported, never as installed, and its head counts them apart (${JSON.stringify(unsaid)})`);
});

// A folder on the store named for a node never enrolled here is said on
// the head with a Remove in the danger tone, its question naming each
// folder and that another AerieOS may still use it; a retired
// node's is never offered, since it goes with its retirement.
await section('a folder from a node not enrolled here', async () => {
  const seen = await page.evaluate(() => {
    const was = inst.cleanable;
    inst.cleanable = [{ dir: 'n_0ldd0ne1', what: "a node's no longer enrolled here", why: 'unknown' },
                      { dir: 'n_dead2222', what: "gone's, a node since retired", why: 'retired' }];
    try{
      readMoved('installed'); drawPanes();
      const head = document.querySelector('.doc .installedtab .pghead');
      return { head: (head?.textContent || '').replace(/\s+/g, ' ').trim(), rm: !!head?.querySelector('[data-instclean].danger') };
    }finally{ inst.cleanable = was; readMoved('installed'); drawPanes(); }
  });
  ok(/\b1 folder on the store from a node not enrolled here/.test(seen.head) && seen.rm,
     `the head says the one never enrolled here, not the retired one, with Remove in the danger tone (${seen.head})`);
  page.answers.push(() => false);
  const asked = page.dialogs.length;
  await page.evaluate(() => { const was = inst.cleanable; inst.cleanable = [{ dir: 'n_0ldd0ne1', what: '', why: 'unknown' }];
    readMoved('installed'); drawPanes(); document.querySelector('.doc .installedtab [data-instclean]')?.click(); inst.cleanable = was; });
  for (let i = 0; i < 40 && page.dialogs.length === asked; i++) await new Promise(r => setTimeout(r, 100));
  ok(/n_0ldd0ne1/.test(page.dialogs.at(-1) || '') && /Another AerieOS sharing this store may still use it/.test(page.dialogs.at(-1) || ''),
     `...and Remove's question names the folder and that another AerieOS may still use it (${(page.dialogs.at(-1) || '').slice(0, 120)})`);
  await page.evaluate(() => { readMoved('installed'); drawPanes(); });
});

// ---- an agent's page: its sign-in -------------------------
await section("an agent's page", async () => {
  // A node of this file's own whose store holds two coding agents, picked
  // for this part: the page's first node holds none.
  const first = await page.evaluate(() => instNode);
  const box = await ownNode('instbox', holdsAgents({ claude: '2.1.0', codex: '0.170.0' }));
  // (enrolled since the page listed its nodes: the list is read until it
  // holds the node, as it would be by the time a person could name it)
  await page.waitForFunction(async id => { await loadNodes(); return (nodesList || []).some(n => n.id === id && n.live); }, box.id, { timeout: 20000, polling: 500 });
  await page.evaluate(id => openInstalledOn(id), box.id);
  await page.waitForFunction(id => instNode === id && inst && !inst.nonode
    && !!document.querySelector('.doc .installedtab details.sect[data-sect="installed:agent"] .irow[data-irow="agent:claude"]'), box.id, { timeout: 20000 });
  ok(await page.$$eval('.doc .installedtab details.sect[data-sect="installed:agent"] .irow', rs => rs.map(r => r.dataset.irow).sort().join()) === 'agent:claude,agent:codex',
     'a node whose store holds coding agents lists each under Coding agents, and no agent it does not hold');
  const CL = '.doc .installedtab .irow[data-irow="agent:claude"]';
  ok(await page.$eval(CL, r => !r.querySelector('.idetail') && r.querySelector('[data-instopen]')?.textContent.trim() === 'Open'),
     'a row is a row: Open beside its name, nothing opened in place');
  await page.click(`${CL} [data-instopen]`);
  await page.waitForSelector('.doc .thingtab [data-signin][data-siagent="claude"]', { timeout: 10000 });
  const pg = await page.evaluate(() => ({ facts: /Claude Code, the program a Claude session runs/.test(document.querySelector('.doc .thingtab').textContent)
      // No coding agent comes with AerieOS: it says the catalog it was kept from.
      && /From https:\/\/github\.com\/aquilaelabs\/aerieos-catalog/.test(document.querySelector('.doc .thingtab').textContent),
    hash: location.hash, want: '#/machines/installed/' + encodeURIComponent(instNode) + '/' + encodeURIComponent('agent:claude'),
    back: document.querySelector('.pane .bar .backhead [data-shellback]')?.textContent.trim() || '',
    name: document.querySelector('.pane .bar .backhead .backof')?.textContent.trim() || '',
    said: document.querySelector('.doc .thingtab').textContent.replace(/\s+/g, ' ').slice(0, 400) }));
  ok(pg.facts && pg.hash === pg.want && /Installed/.test(pg.back) && /^Claude/.test(pg.name),
     `Open is Claude Code's own page: its address, the top header's Back to Installed, its facts and this person's sign-in (${JSON.stringify(pg)})`);
  await page.click('.pane .bar [data-shellback]');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'installed', null, { timeout: 10000 });
  ok(true, '...and Back returns to the Installed page');
  // Every agent's page has the same sections, whichever it is.
  const sectsOf = async key => { await page.evaluate(([id, k]) => openThing(id, k), [box.id, key]);
    await page.waitForSelector(`.doc .thingtab [data-thing="${key}"] details.sect`, { timeout: 10000 });
    return page.$$eval(`.doc .thingtab [data-thing="${key}"] details.sect`, ds => ds.map(d => d.dataset.sect).join()); };
  const a = await sectsOf('agent:claude'), b = await sectsOf('agent:codex');
  ok(a === b && /thing:about/.test(a) && /thing:signin/.test(a), `each agent's page is the same sections (${a} / ${b})`);
  await page.evaluate(id => openInstalledOn(id), first);
  await page.waitForFunction(id => instNode === id && inst && !inst.nonode && Array.isArray(inst.rows), first, { timeout: 20000 });
});

// ---- the model router's page: Configure, saved to its own record ----------
await section("the model router's page", async () => {
  const RTROW = '.doc .installedtab .irow[data-irow="service:model-router"]';
  const RT = '.doc .thingtab';
  ok(await page.$(RTROW) !== null && await page.$eval(RTROW, r => r.querySelector('[data-instact="install"]')?.disabled === true
       && !!r.querySelector('[data-instopen][data-instat="configure"]')),
     'the model router is a Services row with Configure, its Install dead while nothing is behind it');
  await page.click(`${RTROW} [data-instopen][data-instat="configure"]`);
  await page.waitForSelector(`${RT} .icform`, { timeout: 10000 });
  const fields = await page.$$eval(`${RT} .icform [data-icf], ${RT} .icform [data-icadd], ${RT} .icform [data-icproj]`, es => es.map(e => e.dataset.icf || e.dataset.icadd || `proj:${e.value}`));
  ok(fields.includes('anthropic') && fields.includes('openai') && fields.includes('ollama') && fields.includes('custom') && fields.some(f => f.startsWith('proj:')),
     `its page's Configure form is the pack's config block: the providers' keys, the endpoints, Ollama and the spaces (${fields.join(', ')})`);
  await page.fill(`${RT} .icform [data-icf="anthropic"]`, 'sk-ant-test-0000');
  await page.click(`${RT} .icform [data-icadd="custom"]`);
  await page.waitForSelector(`${RT} .icform .icrow[data-iclist="custom"]`, { timeout: 5000 });
  ok(await page.$eval(`${RT} .icform [data-icf="anthropic"]`, i => i.value === 'sk-ant-test-0000'), 'a row added keeps what was typed, as a draft');
  await page.fill(`${RT} .icform .icrow [data-icsub="name"]`, 'groq');
  await page.fill(`${RT} .icform .icrow [data-icsub="base"]`, 'https://api.groq.com/openai/v1');
  await page.fill(`${RT} .icform .icrow [data-icsub="key"]`, 'gsk-test');
  await page.click(`${RT} .icform [data-icsave]`);
  await page.waitForFunction(() => { const r = inst?.rows.find(x => x.kind === 'service'); return r && r.values.anthropic === true && r.values.custom.length === 1; }, null, { timeout: 15000 });
  const saved = await page.evaluate(() => { const r = inst.rows.find(x => x.kind === 'service'); return { anthropic: r.values.anthropic, custom: r.values.custom, ready: r.ready }; });
  ok(saved.anthropic === true && saved.custom[0].name === 'groq' && saved.custom[0].key === true && saved.ready === '',
     `Save keeps the key sealed and shows it only as set, the endpoint with its key as set, and the service is ready to deploy (${JSON.stringify(saved)})`);
  ok(await page.$eval(`${RT} .icform [data-icf="anthropic"]`, i => i.value === '' && /type to replace/.test(i.placeholder))
     && await page.$eval(`${RT} [data-instact="install"]`, b => !b.disabled),
     '...the field empties with "type to replace" in its place, and Install comes live');
  const st = await page.evaluate(async () => (await (await fetch('/api/router?node=' + encodeURIComponent(instNode))).json()));
  ok(st.providers?.anthropic === true && st.custom?.[0]?.name === 'groq', 'what the row saved is the router\'s own record');
  // Connected services: the key saved is listed, shared by
  // spaces, with who added it, and never its value.
  {
    const conn = await page.evaluate(async () => (await (await fetch('/api/connections')).json()));
    const node = await page.evaluate(() => instNode);
    const row = (conn.rows || []).find(r => r.kind === 'router' && r.ref === `${node}/anthropic`);
    ok(row && row.whose === 'shared' && row.by && row.at && !/sk-|ant-/.test(JSON.stringify(conn)),
       `Connected services lists the router's key as shared by spaces, with who added it and never its value (${JSON.stringify(row)})`);
    // ...and a space the router allows says so in its settings (step 10),
    // read-only, the router's node a link to its page.
    // Allow needs a deployed router answering its API, which this world has
    // none of: the grant it leaves on the router's record is written here.
    const rf = `${DIR}/state/router.json`, was = readFileSync(rf, 'utf8');
    const rec = JSON.parse(was);
    rec[node] = { ...(rec[node] || {}), projects: { ...(rec[node]?.projects || {}), alpha: { key: '', made: 1 } } };
    writeFileSync(rf, JSON.stringify(rec));
    await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.router_on?.length > 0, { timeout: 20000 });
    await page.evaluate(() => openProjectSettings('alpha', 'sees'));
    await page.waitForSelector('#rnRouterSaid [data-rnrouter]', { timeout: 20000 });
    const said = await page.$eval('#rnRouterSaid', e => e.textContent.replace(/\s+/g, ' '));
    ok(/may use the router on .+: granted on its page/.test(said), `a space the router allows says so in its settings, read-only (${said})`);
    writeFileSync(rf, was);
  }
  // ...and the Library's card for it says Install is live now, its Details the entry alone.
  await page.evaluate(() => { libNode = instNode; lib = null; openLibrary(); });
  await page.waitForFunction(() => lib && Array.isArray(lib.rows), null, { timeout: 20000 });
  ok(await page.$eval('.doc .librarytab .lcard[data-lrow="service:model-router"]', c => !c.querySelector('[data-libact="install"]').disabled && !c.querySelector('.lcform')),
     'the Library\'s card for it offers Install now and draws no Configure of its own');
});

// ---- nginx and the Scanners are services too ------------------------
// Installed from their cards in the Library, as the router is; on Installed
// once they are on the node, where Open leads to each one's own page.
await section("nginx and the Scanners are services", async () => {
  await page.evaluate(() => { libNode = instNode; lib = null; openLibrary(); });
  await libraryShow(page, { kind: 'service' });
  const cards = await page.$$eval('.doc .librarytab .lcard[data-lrow^="service:"]', cs => cs.map(c => [c.dataset.lrow, !!c.querySelector('[data-libact="install"]')]));
  ok(['service:nginx', 'service:scanners'].every(k => cards.some(([n, install]) => n === k && install)),
     `the Library's Services hold nginx and the Scanners beside the model router, each with Install (${JSON.stringify(cards)})`);
  await page.evaluate(() => openInstalledTab());
  await page.waitForFunction(() => inst && Array.isArray(inst.rows) && !readBusy('installed'), null, { timeout: 20000 });
  ok(await page.$('.doc .installedtab .irow[data-irow="service:nginx"]') === null
     && await page.evaluate(() => inst.rows.some(r => r.kind === 'service' && r.name === 'nginx' && !r.installed)),
     'one that asks nothing is not on Installed until the Library put it on the node');
  const asked = await page.evaluate(async () => (await postJSON('/api/library', { action: 'install', node: instNode, pack: 'nginx' })));
  ok(asked && !asked.error, `its Install is the nginx page's Deploy (${JSON.stringify(asked).slice(0, 120)})`);
  const row = await until(() => page.evaluate(async () => {
    await loadInstalled();
    const r = document.querySelector('.doc .installedtab .irow[data-irow="service:nginx"]');
    return r && inst.rows.find(x => x.name === 'nginx')?.installed ? r.textContent.replace(/\s+/g, ' ').trim() : null;
  }), 60000, 1500);
  ok(row && /nginx/.test(row) && /deployed/.test(row) && /Open/.test(row) && /Remove/.test(row),
     `once deployed it is a row under Services with Open and Remove (${row})`);
  await page.click('.doc .installedtab .irow[data-irow="service:nginx"] [data-instopen]');
  const there = await page.waitForFunction(() => !!document.querySelector('.doc.on .nginxtab'), null, { timeout: 15000 }).then(() => true, () => false);
  ok(there, 'Open leads to its own page: the routes and certificates for this node');
  page.dialogs.length = 0;
  await page.evaluate(() => openInstalledTab());
  await page.waitForFunction(() => !!document.querySelector('.doc.on .installedtab .irow[data-irow="service:nginx"] [data-instact="remove"]'), null, { timeout: 20000 });
  await page.click('.doc.on .installedtab .irow[data-irow="service:nginx"] [data-instact="remove"]');
  const gone = await until(() => page.evaluate(async () => { await loadInstalled(); return !inst.rows.find(x => x.name === 'nginx')?.installed; }), 60000, 1500);
  ok(gone && /Remove nginx from .*routes and certificates are kept/.test(page.dialogs.join(' ')),
     `Remove asks in the service's own words and takes it off the node (${(page.dialogs.at(-1) || '').slice(0, 120)})`);
});

// ---- a pack that brings a coding agent sits with the agents ---------------
await section("a pack that brings a coding agent sits with the agents", async () => {
  await page.evaluate(() => openInstalledTab());
  await page.waitForFunction(() => inst && !inst.nonode && Array.isArray(inst.rows)
    && !!document.querySelector('.doc.on .installedtab details.sect'), null, { timeout: 20000 });
  // Drawn and read in one turn of the page: its next read of the node would
  // take a row the fixture's node does not hold away again.
  const got = await page.evaluate(() => {
    agentsAdopt({ ...state.agents_table, agents: [...state.agents_table.agents, { id: 'kite', name: 'Kite', product: 'Kite CLI', command: 'kite', provider: 'Example' }] });
    // What it is is its kind, a coding agent; that it came as a pack is its pack.
    const row = { kind: 'agent', tier: 'vetted', name: 'kite', label: 'Kite', about: 'A coding agent from a pack.', installed: true,
                  version: '1.0', pack: { url: 'https://example.test/kite', commit: 'a'.repeat(40), tier: 'vetted' } };
    inst.rows.push(row);
    readMoved('installed'); drawPanes();
    const at = sel => !!document.querySelector(`.doc.on .installedtab details.sect[data-sect="${sel}"] .irow[data-irow="agent:kite"]`);
    const signin = THING_SECTS.agent.find(s => s[0] === 'signin')[2];
    const out = { agents: at('installed:agent'), packs: at('installed:pack'),
                  says: signin(row).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(),
                  plain: THING_SECTS.pack.some(s => s[0] === 'signin') ? 'a sign-in' : '', away: signin({ ...row, installed: false }) };
    // One whose manifest says how it signs in is signed in here: the card by what the flow says of itself, a
    // field for a code pasted back, the code itself for one typed on the
    // provider's page.
    agentsAdopt({ ...state.agents_table, agents: [...state.agents_table.agents, { id: 'kite', name: 'Kite', product: 'Kite CLI', command: 'kite', provider: 'Example', signin: true }] });
    const text = h => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const was = state.signin;
    out.here = signin(row);
    state.signin = { node: instNode, agent: 'kite', running: true, url: 'https://accounts.example.test/o/auth?x=1', paste: true, waiting: true };
    out.paste = signin(row);
    state.signin = { node: instNode, agent: 'kite', running: true, url: 'https://accounts.example.test/device', paste: false, code: 'WXYZ-1234' };
    out.device = signin(row);
    state.signin = was;
    out.here = { text: text(out.here), button: /data-si="in"/.test(out.here) };
    out.paste = { text: text(out.paste), field: /id="authCode"/.test(out.paste) && !/id="authCode"[^>]* disabled/.test(out.paste), link: /href="https:\/\/accounts\.example\.test\/o\/auth\?x=1"/.test(out.paste) };
    out.device = { text: text(out.device), field: /id="authCode"/.test(out.device), code: /class="sicode">WXYZ-1234</.test(out.device) };
    // Edit is for a pack a person added themselves, here as on the Library.
    out.edit = { catalog: /data-instact="edit"/.test(instActs(row, { install: true })), own: /data-instact="edit"/.test(instActs({ ...row, tier: 'sideloaded' }, { install: true })),
                 remove: /data-instact="remove"/.test(instActs(row, { install: true })) };
    inst.rows.pop(); agentsAdopt(state.agents_table); readMoved('installed'); drawPanes();
    return out;
  });
  ok(!got.edit.catalog && got.edit.own && got.edit.remove,
     `a pack kept from the catalog has Remove and no Edit on its row, and one a person added has Edit (${JSON.stringify(got.edit)})`);
  // Edit reads the store's rows before it opens the pack's dialog: opened by
  // itself the page holds only a stand-in for them, and the dialog, finding no
  // pack in it, opened as Add your own with an empty address.
  const editOrder = await page.evaluate(async () => {
    toolchains = { name: 'stand-in', job: null, items: [], stub: true };
    const order = [], open0 = tpOpen, load0 = loadToolchains;
    window.loadToolchains = async (...a) => { order.push('read'); const r = await load0(...a); return r; };
    window.tpOpen = name => { order.push(`open ${name} on ${toolchains?.stub ? 'the stand-in' : 'the rows'}`); };
    inst.rows.push({ kind: 'pack', pack: true, name: 'walk-pack', label: 'Walk pack', tier: 'sideloaded', installed: true });
    await instAct(document.createElement('button'), 'edit', 'pack', 'walk-pack');
    inst.rows.pop(); window.tpOpen = open0; window.loadToolchains = load0;
    return order;
  });
  ok(editOrder.join('; ') === 'read; open walk-pack on the rows',
     `Edit on a pack a person added reads the store's rows first, so its own dialog opens (${editOrder.join('; ')})`);
  ok(got.here.button && /You are not signed in to Kite on \S+: sign in here, or in the terminal of a Kite session there/.test(got.here.text),
     `an agent whose manifest says how it signs in has Sign in on its page, and one that starts signed out is told its terminal is the other way (${got.here.text.slice(0, 120)})`);
  ok(got.paste.field && got.paste.link && /sign in to Example, and paste the code it gives you/.test(got.paste.text),
     `its flow that takes a code back draws the link and the field for the code (${got.paste.text.slice(0, 120)})`);
  ok(got.device.code && !got.device.field && /enter this code there/.test(got.device.text),
     `one that shows a code draws the code and no field (${got.device.text.slice(0, 120)})`);
  ok(got.agents && !got.packs, 'a pack that brings a coding agent is a row under Coding agents, not under Tool packs');
  ok(/Kite signs in with an Example account in its own terminal: start a Kite session/.test(got.says) && got.plain === '' && got.away === '',
     `its page says where it signs in, which a plain pack's page and one not installed do not (${got.says.slice(0, 140)})`);
});

// ---- no node ---------------------------------------------------------------
// Emptied again until the page says so: a read of the nodes or of the page
// already out lands after the list is emptied and fills it again, as the
// Library's own no-node step met under a gate's load.
await page.evaluate(() => openInstalledTab());
await page.waitForFunction(() => {
  if (document.querySelector('.doc .installedtab .instnone')) return true;
  if (!readBusy('nodes') && !readBusy('installed') && (nodesList?.length || instNode || inst)){ nodesList = []; nodesStale = false; instNode = ''; inst = null; loadInstalled(); }
  return false;
}, null, { timeout: 20000, polling: 300 });
ok(await page.evaluate(() => !document.querySelector('.doc .installedtab .irow') && !document.querySelector('.pane .bar #ndPick')),
   'with no node enrolled it says to enroll one');
await page.evaluate(() => { nodesList = null; nodesStale = true; instNode = ''; inst = null; loadInstalled(); });
await page.waitForSelector('.pane .bar #ndPick', { timeout: 20000 });

// ---- an install's receipt ----------------------------------------------------
// What a pack's install left on a node (what it
// downloads from somewhere else had no paper trail): the manifest commit the
// copy came from, when, how many files and how big, one hash over them all,
// and each thing the receipt shows that a person would act on.
await section("an install's receipt", async () => {
  const said = await page.evaluate(() => {
    const host = document.createElement('div');
    const at = Date.UTC(2026, 10, 13, 5, 0, 0) / 1000;
    const rc = more => ({ commit: 'a'.repeat(40), tree: '1'.repeat(64), files: 214, bytes: 50331648, at, stale: '', before: '', differs: [], ...more });
    // A pack's row carries its pack; a toolchain AerieOS ships carries none.
    const text = (p, pack = {}) => { host.innerHTML = tcReceiptLines({ pack, ...p }); return [...host.querySelectorAll('.tcreceipt')].map(e => `${e.classList.contains('warn') ? 'WARN ' : ''}${e.textContent}`); };
    const dl = more => ({ to: 'dl/x.tgz', url: 'https://example.com/x.tgz', held: 'sha256', sha256: 'ab'.repeat(32), keys: '', sig: '', platform: '', ...more });
    const line = p => { host.innerHTML = tcHeldLine(p); return host.querySelector('.tcheld')?.textContent || ''; };
    return { plain: text({ installed: true, receipt: rc() }),
             one: text({ installed: true, receipt: rc({ files: 1 }) })[0],
             stale: text({ installed: true, receipt: rc({ stale: 'b'.repeat(40) }) }),
             before: text({ installed: true, receipt: rc({ before: '2'.repeat(64) }) }),
             differs: text({ installed: true, receipt: rc({ differs: [{ node: 'alder', tree: '3'.repeat(64) }, { node: 'birch', tree: '4'.repeat(64) }] }) }),
             cut: text({ installed: true, receipt: rc({ net: 'cut' }) }), open: text({ installed: true, receipt: rc({ net: 'open' }) }),
             // Pack format 5: a download held by its publisher's signature,
             // an installer that keeps the network, and a shipped toolchain's
             // receipt, which has no manifest to name.
             signed: text({ installed: true, receipt: rc({ net: 'cut', downloads: [dl(), dl({ held: 'signed', sha256: '', keys: 'tern.asc' })] }) }),
             online: text({ installed: true, receipt: rc({ net: 'online', why: 'rustup downloads the toolchain from static.rust-lang.org.', downloads: [dl()] }) }),
             shipped: [text({ installed: true, receipt: rc({ net: 'cut', commit: 'd'.repeat(64) }) }, null),
                       text({ installed: true, receipt: rc({ net: 'cut', commit: '' }) }, null),
                       text({ installed: true, receipt: rc({ net: 'online', commit: 'd'.repeat(64), why: 'sdkmanager downloads each package from Google' }) }, null)],
             held: [line({ held: { word: 'pinned', why: 'every download is held' } }),
                    line({ held: { word: 'installer', why: 'rustup downloads the toolchain from static.rust-lang.org.' } }),
                    line({ held: { word: 'open', why: 'its install steps run with the network, and its entry does not say what they fetch' } }),
                    line({}), line({ held: { word: '', why: '' } })],
             seen: (() => {
               // The Look dialog says what a pack declares it downloads, or that it declares none.
               const m = more => ({ manifest: { name: 'hexkit', label: 'Hex kit', platforms: ['linux/amd64'], verbs: {}, steps: [['sh', '{dir}/install.sh']], ...more }, commit: 'c'.repeat(40) });
               const read = seen => { host.innerHTML = tpSeen(seen, null, false); return [...host.querySelectorAll('.sub')].map(e => e.textContent).filter(t => /declares/.test(t)).join(' | '); };
               const one = { url: 'https://example.com/hexkit.tgz', sha256: 'ab'.repeat(32), to: 'dl/hexkit.tgz' };
               return [read(m({ fetch: [one] })), read(m({})), read(m({ steps: [] })),
                       // Pack format 5, as Look answers it: how each is held and for which platform,
                       // a pack that declares it downloads nothing, and an installer that keeps the network.
                       read({ ...m({ fetch: [one, { url: 'https://example.com/tern.tar.xz', sha256: '', to: 'dl/tern.tar.xz' }] }), held: { word: 'pinned', why: '' },
                              downloads: [dl({ to: 'dl/hexkit.tgz', url: one.url, platform: 'linux/amd64' }), dl({ to: 'dl/tern.tar.xz', url: 'https://example.com/tern.tar.xz', held: 'signed', sha256: '', keys: 'tern.asc' })] }),
                       read({ ...m({ fetch: [], offline: true }), held: { word: 'pinned', why: '' }, downloads: [] }),
                       read({ ...m({ fetch: [one], online: 'its installer fetches its models from example.com' }), held: { word: 'installer', why: 'its installer fetches its models from example.com.' },
                              downloads: [dl({ to: 'dl/hexkit.tgz', url: one.url })] })];
             })(),
             none: [text({ installed: true, receipt: null }).length, text({ installed: false, receipt: rc() }).length] };
  });
  ok(said.plain.length === 1 && /^Installed .+ from manifest aaaaaaaaaaaa: 214 files, 48\.0 MB, receipt 111111111111\.$/.test(said.plain[0]) && / 1 file,/.test(said.one),
     `an installed pack says its receipt: the manifest it came from, when, how many files and how big, and one hash over them (${said.plain[0]})`);
  ok(said.stale.length === 2 && /^WARN This copy is from an earlier manifest: the one kept now is bbbbbbbbbbbb\. Install again takes what that one installs\.$/.test(said.stale[1]),
     `...a copy from an earlier manifest than the one kept now says so, and what to do (${said.stale[1]})`);
  // ...and its row and its Library card say it where the state is read,
  // with Install again to press: it read installed, nothing to press.
  const rows = await page.evaluate(() => {
    const r = { kind: 'toolchain', name: 'zig', label: 'Zig', installed: true, pack: null,
                receipt: { commit: 'a'.repeat(40), tree: '1'.repeat(64), stale: 'b'.repeat(40) } };
    const box = document.createElement('div');
    const words = h => { box.innerHTML = h; return box.textContent.trim(); };
    const presses = h => { box.innerHTML = h; return [...box.querySelectorAll('button')].map(b => `${b.dataset.instact || b.dataset.libact}:${b.textContent}`); };
    const prev = libNode; libNode = libNode || 'n_x';
    const out = { row: words(instState(r)), acts: presses(instActs(r, { install: true })),
                  card: words(libState(r)), verb: presses(libActs(r, { install: true, packs: true })),
                  fresh: words(instState({ ...r, receipt: { ...r.receipt, stale: '' } })) };
    libNode = prev;
    return out;
  });
  ok(rows.row === 'installed from an earlier manifest' && rows.acts[0] === 'update:Install again'
     && rows.card === 'installed from an earlier manifest' && rows.verb.includes('install:Install again') && rows.fresh === 'installed',
     `...and its Installed row and Library card say it with Install again to press (${JSON.stringify(rows)})`);
  ok(said.before.length === 2 && /^WARN The same manifest left other files here the time before \(receipt 222222222222\)/.test(said.before[1]),
     `...the same manifest having left other files here before is said (${said.before[1]})`);
  ok(said.differs.length === 2 && /^WARN The same manifest left other files on alder, birch \(receipt 333333333333, 444444444444\): something its install fetches is not pinned\.$/.test(said.differs[1]),
     `...and so is another node's copy of the same manifest being other files (${said.differs[1]})`);
  ok(said.none.join() === '0,0', '...and one installed before receipts were kept, or not installed, says nothing');
  // Declared downloads (pack format 3): each held to its sha256, and the
  // steps run with no network, or with it on a node that cannot cut it.
  ok(said.cut.length === 2 && /^Its downloads are declared: each matched its sha256, and its install steps ran with no network\.$/.test(said.cut[1])
     && said.open.length === 2 && /this node cannot cut the network for a step, so its install steps ran with it\.$/.test(said.open[1]) && !/^WARN/.test(said.open[1]),
     `a pack that declares its downloads says its steps ran with no network, or that this node could not cut it (${said.cut[1]} | ${said.open[1]})`);
  ok(/^It declares what it downloads, each held to its sha256 before its steps run with no network: dl\/hexkit\.tgz from https:\/\/example\.com\/hexkit\.tgz \(abababababab\)\.$/.test(said.seen[0])
     && /^It declares no downloads: what its install steps fetch is not checked/.test(said.seen[1]) && said.seen[2] === '',
     `...and Look says what it declares it downloads, or that it declares none, before it is added (${JSON.stringify(said.seen)})`);
  // Pack format 5: a download may be held by its publisher's
  // signature and be for one platform, a pack may declare that it downloads
  // nothing, and an installer that fetches the rest by itself says so.
  ok(/each held to its sha256 or its publisher's signature before its steps run with no network: dl\/hexkit\.tgz from https:\/\/example\.com\/hexkit\.tgz \(abababababab\) on linux\/amd64; dl\/tern\.tar\.xz from https:\/\/example\.com\/tern\.tar\.xz \(signed, key tern\.asc\)\.$/.test(said.seen[3])
     && said.seen[4] === 'It declares that it downloads nothing: its install steps run with no network.'
     && /^It declares what it downloads, each held to its sha256 before its installer runs, which keeps the network \(its installer fetches its models from example\.com\): dl\/hexkit\.tgz /.test(said.seen[5]),
     `Look says a signed download by its key and a platform's by its platform, a pack that downloads nothing, and an installer that keeps the network (${JSON.stringify(said.seen.slice(3))})`);
  ok(/^Its downloads are declared: each matched its sha256 or its publisher's signature, and its install steps ran with no network\.$/.test(said.signed[1])
     && said.online[1] === 'Its downloads are declared and each matched its sha256; its installer kept the network: rustup downloads the toolchain from static.rust-lang.org.',
     `a receipt says a signature beside a sha256, and an installer that kept the network with its entry's sentence (${said.signed[1]} | ${said.online[1]})`);
  ok(/^Installed .+, its download dddddddddddd: 214 files, 48\.0 MB, receipt 111111111111\.$/.test(said.shipped[0][0])
     && said.shipped[0][1] === 'Its download was checked, and what it ran after that ran with no network.'
     && /^Installed .+: 214 files, 48\.0 MB, receipt 111111111111\.$/.test(said.shipped[1][0]) && !/manifest|download/.test(said.shipped[1][0])
     && said.shipped[2][1] === 'Its download was checked; its installer kept the network: sdkmanager downloads each package from Google.',
     `a toolchain AerieOS ships names no manifest on its receipt: its download's sha256, or nothing where a signature held it (${JSON.stringify(said.shipped)})`);
  ok(said.held[0] === 'Every download is pinned, and its install runs with no network.'
     && said.held[1] === 'Its installer is pinned; rustup downloads the toolchain from static.rust-lang.org.'
     && said.held[2] === 'Its downloads are not pinned: what its install fetches is not checked against anything it carries.'
     && said.held[3] === '' && said.held[4] === '',
     `an entry's Details says in one line what its downloads are held to, and nothing for an entry that does not say (${JSON.stringify(said.held)})`);
});

await done(browser);
