// The Claude sign-in (signin.py, claudegrant.py, page-signin.js): one
// account's, on one node. A person signs in on each node they work on, from
// that node's Installed page, and signs out there; a project's Claude
// button goes to its node's sign-in when that node has none; and an account
// that does not administer sees a node's settings and changes nothing on it
// but its own sign-in.
//
// Driven against a node this file plays the agent for: it enrolls one, takes
// the sign-in's job the way an agent would, posts the flow's output as that
// job's log and reads the code coming back down. No job here ever runs on a
// real agent, which would find the machine's real Claude Code.
import { launch, newPage, ok, done, ready, until, refreshUntil, URL, DIR, OWNER as H, section, holdsAgents } from './lib.mjs';
import { readFileSync, writeFileSync } from 'node:fs';

const BASE = URL.replace(/\/$/, '');
const call = async (path, body, hdrs) => {
  const r = await fetch(BASE + path, { method: body ? 'POST' : 'GET', headers: { ...H, ...(hdrs || {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, ...(await r.json().catch(() => ({}))) };
};
const uidOf = n => JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users[n].uid;
const me = uidOf('test');

// ---- a node of this file's own ----------------------------------------------
const box = await call('/api/v1/nodes', { action: 'enroll', name: 'signbox' });
// Two coding agents installed there, as its census says what its store holds.
const SE = { up: true, term: true, user: 'bb', workspace: true, writable: true, boot: '4.4', up_s: 5000 };
const agent = await call('/api/v1/agent/enroll',
  { user: 'bb', version: 'harness', census: { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux', session: SE, ...holdsAgents({ claude: '1.0.0', codex: '0.163.0' }) } },
  { Authorization: 'Bearer ' + box.token });
const asNode = { Authorization: 'Bearer ' + agent.token };
// The heartbeat, which is also how an agent takes its next job: what it says
// about sessions and logins rides the sample.
// ...with each project's synced copy there, as an agent says.
const beat = (sample = {}) => call('/api/v1/agent/work', { sample: { cpu_pct: 1, mem_mb: 4096, mem_used_mb: 512,
  sync: { alpha: { ready: true, rev: 1 }, beta: { ready: true, rev: 1 }, gamma: { ready: true, rev: 1 }, delta: { ready: true, rev: 1 } }, ...sample }, running: [], wait: 0 }, asNode);
await beat({ sessions: [] });
// The node's next job of one kind: what else it is handed meanwhile (a
// check of its store, which a node that says it has one is asked for) is
// taken and ended, as its agent would.
const take = async type => {
  for (let i = 0; i < 40; i++){
    const j = await beat();
    if (j?.type === type) return j;
    if (j?.id) await call('/api/v1/agent/result', { job: j.id, state: 'succeeded', exit: 0 }, asNode);
    else await new Promise(r => setTimeout(r, 250));
  }
  return {};
};
await call('/api/prefs', { project: 'beta', node: box.id });
const sandbox = ((await call('/api/v1/nodes')).nodes || []).find(n => n.name === 'sandbox');

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 1000 } });
await page.goto(URL);
await ready(page);
// A node's sign-in lives on the Library, on the agent's card, opened by the door that names it.
// It is on Claude Code's own page on that node.
const block = () => page.$eval(`.thingtab [data-instnode="${box.id}"][data-thing="agent:claude"] [data-signin="${box.id}"][data-siagent="claude"]`, e => e.textContent.replace(/\s+/g, ' ').trim());
const redraw = () => page.evaluate(async () => { await refresh(); readMoved('nodes'); drawPanes(); });

// ---- a Claude press on a node with no sign-in offers that node's sign-in ----
await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'beta')?.session_node);
ok(await page.evaluate(([a, b]) => !!agentOn('claude', a) && !agentOn('claude', b), [sandbox.id, box.id]),
   'signed in on one node is not signed in on another: each is asked about by itself');
// The project's Claude button is on its card on the Projects page.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.pgrid .pcard[data-row="beta"] [data-c]', { timeout: 15000 });
const PC = '.pgrid .pcard[data-row="beta"] [data-c]';
const btn = await page.$eval(PC, b => ({ dead: b.disabled, tip: saidOf(b) }));
ok(!btn.dead && /not signed in on signbox/.test(btn.tip) && /Press for its sign-in/.test(btn.tip),
   `the Claude button of a space whose node has no sign-in stays live and says what a press offers (${btn.tip})`);
await page.evaluate(id => openInstalledOn(id), sandbox.id);
await page.waitForSelector(`.installedtab [data-instnode="${sandbox.id}"]`, { timeout: 20000 });
const terms = () => page.evaluate(() => tabs.filter(t => t.kind === 'term').length);
const before = await terms();
await page.evaluate(() => openProjectsTab());
await page.click(PC);
await page.waitForSelector('#resumemenu [data-asignin]', { timeout: 20000 });
const menu = await page.$eval('#resumemenu', m => ({ head: m.querySelector('.rmhead b')?.textContent.trim() || '',
  lines: [...m.querySelectorAll('.rmline')].map(l => `${[...l.querySelector('.rmwho').children].map(e => e.textContent.trim()).join(' ')}: ${
    [...l.querySelectorAll('button')].map(b => b.textContent.trim()).join('/')}`) }));
// Start is one line, the agents installed there a pulldown:
// Claude first with its sign-in in place of New, and ChatGPT among
// them, Codex CLI being there too, with its own sign-in once picked.
const startOf = () => page.$eval('#resumemenu', m => { const l = m.querySelector('.rmline:has(#rmAgentSel)');
  return { agents: [...(m.querySelector('#rmAgentSel')?.options || [])].map(o => o.textContent.trim()),
           said: l?.querySelector('.rmsays')?.textContent.trim() || '', press: [...(l?.querySelectorAll('button') || [])].map(b => b.textContent.trim()).join('/'),
           sign: l?.querySelector('[data-asignin]')?.dataset.asignin || '' }; });
const start = await startOf();
ok(menu.head === 'signbox' && start.agents[0] === 'Claude' && start.said === 'not signed in here' && start.press === 'Sign in' && start.sign === 'claude',
   `pressing it opens the chooser with that node's sign-in as Claude's one press, in place of New (${menu.head}; ${JSON.stringify(start)})`);
await page.selectOption('#resumemenu #rmAgentSel', { label: 'ChatGPT' });
await page.waitForFunction(() => document.querySelector('#resumemenu #rmAgentSel')?.selectedOptions[0]?.textContent.trim() === 'ChatGPT', null, { timeout: 5000 });
const gpt = await startOf();
ok(start.agents.includes('ChatGPT') && gpt.said === 'not signed in here' && gpt.press === 'Sign in' && gpt.sign === 'codex',
   `...and ChatGPT among the agents, Codex CLI being installed there, offering its own sign-in once picked (${JSON.stringify(gpt)})`);
await page.selectOption('#resumemenu #rmAgentSel', { label: 'Claude' });
await page.click('#resumemenu [data-asignin]');
await page.waitForFunction(id => !!document.querySelector(`.thingtab [data-instnode="${id}"][data-thing="agent:claude"] [data-signin][data-siagent="claude"]`),
  box.id, { timeout: 20000 });
ok(await terms() === before && await page.$('#resumemenu') === null
   && (await page.evaluate(() => location.hash)) === `#/machines/installed/${encodeURIComponent(box.id)}/${encodeURIComponent('agent:claude')}`,
   '...which opens Claude Code\'s own page on that node at its sign-in (R181 step 2), and starts no session');
// On a phone one section stands open at a time, and the door's is the one:
// the page was brought to its sign-in and left it folded.
await section("the door's section on a phone", async () => {
  const was = page.viewportSize();
  await page.setViewportSize({ width: 393, height: 852 });
  await page.evaluate(id => openInstalledOn(id), box.id);
  await page.waitForFunction(id => !!document.querySelector(`.installedtab [data-instnode="${id}"] .irow[data-irow^="agent:"]`), box.id, { timeout: 20000 });
  await page.evaluate(id => openNodeClaude(id, 'claude'), box.id);
  const open = await page.waitForFunction(() => document.querySelector('.thingtab details.sect[data-sect="thing:signin"]')?.open === true
    && [...document.querySelectorAll('.thingtab details.sect')].filter(d => d.open).length === 1, null, { timeout: 20000 }).then(() => true, () => false);
  ok(open, 'at a phone\'s width the door opens the page with its sign-in the one section open');
  await page.setViewportSize(was);
});
// The page holds the coding agents installed on the node, in the agents'
// own order, each saying where it stands: here two are installed, a row
// each on the Installed page.
await page.evaluate(id => openInstalledOn(id), box.id);
await page.waitForFunction(id => !!document.querySelector(`.installedtab [data-instnode="${id}"] .irow[data-irow^="agent:"]`), box.id, { timeout: 20000 });
const secs = await page.evaluate(id => [...document.querySelectorAll(`.installedtab [data-instnode="${id}"] .irow[data-irow^="agent:"]`)].map(c => {
  const r = inst.rows.find(x => `${x.kind}:${x.name}` === c.dataset.irow);
  return [r.name, [...c.querySelectorAll('.name .pill')].map(p => p.textContent.trim()).join(', '), c.querySelector('.acts .state')?.textContent.trim() || ''];
}), box.id);
await page.evaluate(id => openThing(id, 'agent:claude'), box.id);
await page.waitForSelector(`.thingtab [data-thing="agent:claude"] [data-signin="${box.id}"]`, { timeout: 20000 });
ok(secs.map(s => s[0]).sort().join() === 'claude,codex'
   && /\d+\.\d+/.test(secs[0][1]) && /not signed in/.test(await block()) && /\d+\.\d+/.test(secs[1][1])
   && /installed|update available/.test(secs[0][2]) && /installed/.test(secs[1][2]),
   `the Installed page has a row per coding agent installed, each with where it stands here (${JSON.stringify(secs)})`);
await page.evaluate(() => startAgent('', 'beta', null, ''));
ok(/sign in to Claude on signbox first/.test(await page.$eval('#toast', e => e.textContent)) && await terms() === before,
   'anything else that would start a session there is sent to the same sign-in, with a line saying why');
ok(/You are not signed in to Claude on signbox: your Claude sessions will not start here/.test(await block())
   && await page.$eval(`[data-signin="${box.id}"] [data-si="in"]`, b => !b.disabled && b.classList.contains('primary') && b.textContent.trim() === 'Sign in'),
   'the section says this account is not signed in on this node, with Sign in as its one press');

// ---- signing in, on this node ---------------------------------------------
// The record holds this node's sign-in as one the provider refused (the
// agent's own program said no at a session's start), under the account the
// new sign-in will be as. The node then reports that same account, which is
// no news to its heartbeat: the sign-in's success is what takes the mark
// off, or the row would read the account for good.
const grantFile = `${DIR}/home/.claude/.bb-grant.json`;
const grantRec = JSON.parse(readFileSync(grantFile, 'utf8'));
grantRec.nodes = { ...(grantRec.nodes || {}), [box.id]: { email: 'me@example.invalid', plan: '', at: 1, refused: 1 } };
writeFileSync(grantFile, JSON.stringify(grantRec));
await page.click(`[data-signin="${box.id}"] [data-si="in"]`);
await page.waitForFunction(id => state?.signin?.running && state.signin.node === id, box.id, { timeout: 20000 });
const job = await take('agent-login');          // the agent takes it
ok(job.type === 'agent-login' && job.spec?.agent === 'claude' && job.spec?.uid === me && /^bbs_/.test(job.spec?.token || ''),
   `Sign in queues an agent-login job for it on that node, for this account, with a token to report with (${job.type || job.error})`);
ok(/Starting the sign-in on signbox/.test(await block())
   && await page.$eval('#authCode', f => f.disabled),
   'until the flow has printed its link the row says it is starting, and the code field waits');
const log = (seq, chunk) => call('/api/v1/agent/log', { job: job.id, chunks: chunk ? [{ seq, chunk }] : [] }, asNode);
await log(1, '[aerieos] open this link to sign in: https://claude.com/cai/oauth/authorize?code=true&state=abc\n'
  + '[aerieos] Paste code: the one that page gives you once you have signed in there\n');
await page.waitForFunction(() => !!document.querySelector('[data-signin] a[href^="https://claude.com/"]')
                                 && !document.getElementById('authCode')?.disabled, null, { timeout: 20000 });
ok(await page.$eval('[data-signin] a', a => a.target === '_blank' && /authorize\?code=true/.test(a.href))
   && await page.$eval('#bAuthCode', b => !b.disabled),
   'the link the flow printed is a link to tap, and the code field and Send come alive when it asks');
// What is half typed survives the repaint a heartbeat brings, focus included.
await page.click('#authCode');
await page.keyboard.type('abc#de');
await page.evaluate(() => { readMoved('nodes'); drawPanes(); });
const kept = await page.evaluate(() => ({ value: document.getElementById('authCode').value, active: document.activeElement?.id || document.activeElement?.tagName,
  n: document.querySelectorAll('#authCode').length, held: signinCode }));
ok(kept.value === 'abc#de' && kept.active === 'authCode',
   `a repaint under a half-typed code keeps the text and the focus (${JSON.stringify(kept)})`);
await page.keyboard.type('f');
await page.keyboard.press('Enter');
const down = await until(async () => (await log(0, '')).input, 15000, 250) || '';
ok(down === 'abc#def', `Enter sends the code, which goes down to the node on the job's own channel (${down})`);
// The flow ends and the node says who signed in: its heartbeat, the way an
// agent says it after the job.
await call('/api/v1/agent/result', { job: job.id, state: 'succeeded', exit: 0 }, asNode);
await beat({ logins: [{ uid: me, email: 'me@example.invalid' }] });
await redraw();
await page.waitForFunction(id => /You are signed in here as me@example\.invalid/.test(
  document.querySelector(`[data-signin="${id}"]`)?.textContent || ''), box.id, { timeout: 20000 });
ok(await page.$eval(`[data-signin="${box.id}"] [data-si="out"]`, b => !b.disabled)
   && !await page.$('#authCode'),
   'signed in, the row names the Anthropic account this node reported and offers Sign out');
ok(await page.evaluate(id => !!agentOn('claude', id) && !state.agent_auth.claude.nodes[id].refused, box.id),
   '...and a sign-in that took lifts the refusal the record held for the same account on that node');
await section("A flow that ended signed in does not hold its row", async () => {
  // A flow that ended signed in, and a program that has since refused the
  // sign-in: the row says so and offers Sign in. It was held on "reading
  // the account", with no button, for as long as the flow was kept.
  const row = await page.evaluate(id => {
    const n = { id, name: 'box' }, was = [state.signin, state.agent_auth];
    state.signin = { running: false, done: true, ok: true, node: id, agent: 'claude' };
    state.agent_auth = { claude: { nodes: { [id]: { email: 'me@example.invalid', refused: 1 } } } };
    const refused = signinBlock(n, 'claude');
    state.agent_auth = { claude: { nodes: {} } };
    const reading = signinBlock(n, 'claude');
    [state.signin, state.agent_auth] = was;
    return { again: /data-si="in"/.test(refused) && /sign in again/.test(refused) && !/reading the account/.test(refused),
             reading: /reading the account/.test(reading) && !/data-si="in"/.test(reading) };
  }, box.id);
  ok(row.again && row.reading,
     `a flow that ended signed in reads the account until the node says whose, and a sign-in the program has refused since is offered again (${JSON.stringify(row)})`);
});
ok(await page.evaluate(([a, b]) => agentOn('claude', a)?.email === 'tester@example.com' && agentOn('claude', b)?.email === 'me@example.invalid', [sandbox.id, box.id]),
   '...and another node\'s sign-in is its own: a different Anthropic account there is not this one\'s business');
// The page is drawn while it is on show: brought to the front, it reads the
// sign-in that just landed.
await page.evaluate(() => openProjectsTab());
await page.waitForFunction(sel => !/not signed in/.test(saidOf(document.querySelector(sel))), PC, { timeout: 15000 }).catch(() => {});
const tip = await page.$eval(PC, b => saidOf(b));
ok(!/not signed in/.test(tip) && await page.evaluate(id => agentSigninFirst('', 'beta', id), box.id) === false,
   `the space's Claude button goes to a session again (${tip.slice(0, 50)})`);
await page.evaluate(id => openInstalledOn(id, 'claude'), box.id);   // back to Claude Code's page on the node

// ---- signing out, on this node ----------------------------------------------
// Not while this account's own session is open there, said on the row.
await beat({ sessions: [{ name: `${me}~claude-beta`, attached: false, cwd: '/workspace/beta', title: '' }] });
await redraw();
await page.waitForFunction(id => document.querySelector(`[data-signin="${id}"] [data-si="out"]`)?.disabled, box.id, { timeout: 20000 });
ok(/End your Claude session on beta before signing out here/.test(await block()),
   'Sign out is dead while this account has a Claude session open on the node, and the row says which');
// A second session alone is in the way as much: the server counts every
// slot, and the row left Sign out live for a press that was then refused.
await beat({ sessions: [{ name: `${me}~claude-beta~2`, attached: false, cwd: '/workspace/beta', title: '' }] });
await redraw();
await page.waitForFunction(id => (state.sessions || []).some(s => /~2$/.test(s.name))
  && document.querySelector(`[data-signin="${id}"] [data-si="out"]`)?.disabled, box.id, { timeout: 20000 }).catch(() => {});
ok(/End your Claude session on beta before signing out here/.test(await block())
   && await page.$eval(`[data-signin="${box.id}"] [data-si="out"]`, b => b.disabled),
   '...and while its only session there is a second one of the same space');
await beat({ sessions: [] });
await redraw();
await page.waitForFunction(id => document.querySelector(`[data-signin="${id}"] [data-si="out"]`)?.disabled === false, box.id, { timeout: 20000 });
const nd = page.dialogs.length;
await page.click(`[data-signin="${box.id}"] [data-si="out"]`);
await page.waitForFunction(id => /You are not signed in to Claude on signbox/.test(
  document.querySelector(`[data-signin="${id}"]`)?.textContent || ''), box.id, { timeout: 20000 });
const oj = await take('agent-logout');
ok(page.dialogs.length === nd + 1 && /Sign out of Claude on signbox\?/.test(page.dialogs[nd]) && /any other node stays/.test(page.dialogs[nd])
   && oj.type === 'agent-logout' && oj.spec?.agent === 'claude' && oj.spec?.uid === me,
   `Sign out asks first, naming the node, and is an agent-logout job for it there for this account (${oj.type || oj.error})`);
ok(await page.evaluate(([a, b]) => agentOn('claude', a)?.email === 'tester@example.com' && !agentOn('claude', b), [sandbox.id, box.id]),
   '...and the sign-in on the other node is untouched');
await call('/api/v1/agent/result', { job: oj.id, state: 'succeeded', exit: 0 }, asNode);

// ---- a sign-in that did not finish, and a node that takes no work -----------
await page.click(`[data-signin="${box.id}"] [data-si="in"]`);
await page.waitForFunction(id => state?.signin?.running && state.signin.node === id, box.id, { timeout: 20000 });
const j2 = await beat();
await call('/api/v1/agent/log', { job: j2.id, chunks: [{ seq: 1, chunk: 'Login failed: Request failed with status code 400\n' }] }, asNode);
await call('/api/v1/agent/result', { job: j2.id, state: 'failed', exit: 1, error: 'exit 1' }, asNode);
await redraw();
await page.waitForFunction(id => /Login failed: Request failed with status code 400/.test(
  document.querySelector(`[data-signin="${id}"]`)?.textContent || ''), box.id, { timeout: 20000 });
ok(await page.$eval(`[data-signin="${box.id}"] [data-si="in"]`, b => b.textContent.trim() === 'Try again' && !b.disabled),
   'a sign-in that ended without signing in says why on the row, in the flow\'s own words, with Try again');
await call('/api/v1/nodes', { action: 'drain', id: box.id });
await page.evaluate(() => loadNodes());
await page.waitForFunction(id => document.querySelector(`[data-signin="${id}"] [data-si="in"]`)?.disabled, box.id, { timeout: 20000 });
const drained = await call('/api/signin', { node: box.id });
ok(/signbox is paused and takes no new work/.test(await block()) && drained.status === 400 && /paused/.test(drained.error || ''),
   `a node that takes no work offers no sign-in, with the reason on the row, and the server says the same (${drained.error})`);
await call('/api/v1/nodes', { action: 'online', id: box.id });

// ---- another coding agent's sign-in, on this node --------------
// ChatGPT's, for Codex CLI: a device flow, so the section shows the link and
// the one-time code the flow printed, for the person to enter on OpenAI's
// page; nothing is pasted back. The node's report names the account.
await section("another coding agent's sign-in, on this node", async () => {
  const CX = `.thingtab [data-instnode="${box.id}"][data-thing="agent:codex"] [data-signin="${box.id}"][data-siagent="codex"]`;
  await page.evaluate(id => openInstalledOn(id, 'codex'), box.id);
  await page.waitForSelector(`${CX} [data-si="in"]`, { timeout: 20000 });
  ok(/You are not signed in to ChatGPT on signbox/.test(await page.$eval(CX, e => e.textContent)),
     'the ChatGPT section holds its own sign-in, beside Claude\'s, saying this account has none here');
  await page.click(`${CX} [data-si="in"]`);
  await page.waitForFunction(id => state?.signin?.running && state.signin.node === id && state.signin.agent === 'codex', box.id, { timeout: 20000 });
  const cj = await take('agent-login');
  ok(cj.type === 'agent-login' && cj.spec?.uid === me && cj.spec?.agent === 'codex',
     `Sign in queues the same agent-login job on that node, for this account, naming the agent (${cj.type || cj.error})`);
  await call('/api/v1/agent/log', { job: cj.id, chunks: [{ seq: 1, chunk:
    '[aerieos] open this link to sign in: https://auth.openai.com/codex/device\n[aerieos] then enter this code there: ABCD-1234\n' }] }, asNode);
  await page.waitForFunction(sel => document.querySelector(sel + ' .sicode')?.textContent === 'ABCD-1234', CX, { timeout: 20000 });
  ok(await page.$eval(`${CX} a`, a => a.href === 'https://auth.openai.com/codex/device' && a.target === '_blank')
     && !await page.$(`${CX} #authCode`),
     'the section shows the link to OpenAI\'s page and the code to enter there, and no field to paste one back');
  await call('/api/v1/agent/result', { job: cj.id, state: 'succeeded', exit: 0 }, asNode);
  await beat({ logins: [{ uid: me, email: '', agents: { codex: { email: 'me@openai.invalid', plan: 'plus' } } }] });
  await redraw();
  await page.waitForFunction(sel => /You are signed in here as me@openai\.invalid · plus/.test(document.querySelector(sel)?.textContent || ''),
                             CX, { timeout: 20000 });
  ok(await page.evaluate(id => agentOn('codex', id)?.email === 'me@openai.invalid' && !agentOn('claude', id), box.id),
     '...and the node\'s report names the ChatGPT account, which is no Claude sign-in');
  const n0 = page.dialogs.length;
  await page.click(`${CX} [data-si="out"]`);
  // The press asks first and then queues the job: taken once it is there.
  let xo = {};
  xo = await take('agent-logout');
  ok(page.dialogs.length === n0 + 1 && /Sign out of ChatGPT on signbox\?/.test(page.dialogs[n0])
     && xo.type === 'agent-logout' && xo.spec?.agent === 'codex' && xo.spec?.uid === me,
     `Sign out asks first and is the same agent-logout job there for this account (${xo.type || xo.error})`);
  await call('/api/v1/agent/result', { job: xo.id, state: 'succeeded', exit: 0 }, asNode);
});

// ---- the agent a project's Start opens --------------------------
await section("the agent a project's Start opens", async () => {
  const set = await call('/api/prefs', { project: 'beta', agent_default: 'codex' });
  await page.evaluate(() => openProjectsTab());
  // One word on every card: Start agent, the agent it
  // opens named in its title and first in its chooser.
  await refreshUntil(page, () => (b => !!b && /^ChatGPT:/.test(saidOf(b)))(document.querySelector('.pgrid .pcard[data-row="beta"] [data-c]')));
  ok(!set.error && await page.$eval(PC, b => b.textContent.trim() === 'Start agent' && /^ChatGPT:/.test(saidOf(b))),
     `a space whose settings name ChatGPT says Start agent on its card, its title naming ChatGPT (${set.error || 'saved'})`);
  // Every agent in the table starts a session now (Any model), so
  // the one that cannot is one the table does not have.
  const refused = await call('/api/prefs', { project: 'beta', agent_default: 'nope' });
  ok(refused.status === 400 || /agent_default is one of/.test(refused.error || ''),
     `...and an agent that cannot start a session is refused as the one Start opens (${refused.error})`);
  await call('/api/prefs', { project: 'beta', agent_default: 'claude' });
  await refreshUntil(page, () => (b => !!b && /^Claude:/.test(saidOf(b)))(document.querySelector('.pgrid .pcard[data-row="beta"] [data-c]')));
  // Who may: an agent a project switches off is offered
  // nowhere there, and its terminal is refused on the server whoever asks.
  await call('/api/prefs', { project: 'beta', agents_off: 'codex' });
  await refreshUntil(page, () => ((state?.projects || []).find(p => p.name === 'beta')?.prefs?.agents_off || []).includes('codex'));
  const term = await page.evaluate(async () => {
    const r = await fetch('/termws?arg=' + encodeURIComponent('codex:beta'), { headers: { Accept: 'application/json' } });
    return { status: r.status, error: (await r.json().catch(() => ({}))).error || '' };
  });
  await page.evaluate(() => openProjectsTab());
  await page.click(PC);
  await page.waitForSelector('#resumemenu', { timeout: 15000 });
  const offeredCodex = await page.$('#resumemenu [data-asignin="codex"], #resumemenu [data-anew="codex"]');
  await page.evaluate(() => { resumeFor = null; drawProjects(state.projects); });
  ok(term.status >= 400 && /do not allow ChatGPT sessions/.test(term.error) && !offeredCodex,
     `an agent the space switches off is refused at its terminal and missing from its chooser (${term.status} ${term.error.slice(0, 60)})`);
  await call('/api/prefs', { project: 'beta', agents_off: '' });
});

// ---- an account that does not administer ------------------------------------
// It is shown the nodes its own projects work on, no install or update, and
// its own sign-in live: the one thing on the page that is its to change.
await call('/api/users', { action: 'add', name: 's.user', password: 's.user-pass-1', role: 'user' });
await call('/api/users', { action: 'edit', name: 's.user', projects: ['beta'] });
// A Claude session is work on the project, so it holds Projects Write there,
// and a terminal to watch it in (Start Claude is dead without them).
await call('/api/roles', { action: 'set', name: 'si-worker', scope: 'projects', perms: { projects: 'write', terminal: 'write' } });
await call('/api/roles', { action: 'assign', name: 's.user', project_roles: { beta: ['si-worker'] } });
// ...with the name and email its commits carry, which a session waits for.
await call('/api/users', { action: 'edit', name: 's.user', profile: { full_name: 'S User', email: 's.user@example.invalid' } });
await section("the Claude Code versions it is sent are those nodes", async () => {
  const auth = 'Basic ' + Buffer.from('s.user:s.user-pass-1').toString('base64');
  const up = await newPage(browser, { viewport: { width: 1280, height: 1000 },
    httpCredentials: { username: 's.user', password: 's.user-pass-1' }, extraHTTPHeaders: { Authorization: auth } });
  // The Spaces page by its address: the bare one opens Home.
  await up.goto(URL.replace(/\/?$/, '/') + '#/spaces');
  await ready(up);
  // A new account's first page opens the welcome panel over everything.
  await up.waitForSelector('#aboutModal:not([hidden])', { timeout: 15000 }).then(() => up.evaluate(() => closeAbout()), () => {});
  await up.waitForSelector('#aboutModal', { state: 'hidden', timeout: 15000 });
  // A new account pins what it wants: beta, here.
  await up.evaluate(() => fetch('/api/project-pin', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: 'beta', pinned: true }) }));
  await refreshUntil(up, () => (state?.projects || []).some(p => p.name === 'beta' && p.session_node)
                               && document.querySelector('.pgrid .pcard[data-row="beta"] [data-c]')?.disabled === false);
  await up.click('.pgrid .pcard[data-row="beta"] [data-c]');
  await up.click('#resumemenu [data-asignin]');
  // ...which lands on Claude Code's own page on that node.
  const PG = `.thingtab [data-instnode="${box.id}"][data-thing="agent:claude"]`;
  await up.waitForSelector(`${PG} [data-signin="${box.id}"][data-siagent="claude"]`, { timeout: 20000 });
  const seen = await up.evaluate(pg => {
    const card = document.querySelector(pg);
    const all = [...card.querySelectorAll('button, input, select, textarea')];
    return { live: all.filter(c => !c.disabled).map(c => c.id || c.dataset.si || c.dataset.instact || c.textContent.trim().slice(0, 20)),
             installs: card.querySelectorAll('[data-instact]').length,
             said: card.textContent.replace(/\s+/g, ' ') || '',
             open: !!card };
  }, PG);
  // ...and the Installed page's node picker, which that page wears.
  await up.evaluate(() => openInstalledTab());
  await up.waitForSelector('.pane .bar #ndPick', { timeout: 20000 });
  Object.assign(seen, await up.evaluate(() => ({ picker: [...document.querySelectorAll('.pane .bar #ndPick option')].map(o => o.textContent.split(':')[0]),
                                                 pickerLive: !document.querySelector('.pane .bar #ndPick')?.disabled })));
  const ar = await up.evaluate(async id => (await fetch('/api/agents?node=' + id)).json(), box.id);
  ok((ar.rows || []).some(r => r.agent === 'claude' && r.here) && (ar.rows || []).some(r => r.agent === 'codex' && r.here),
     `the coding agents on its own space's node are answered to it too, so its page reads what an administrator's does (${(ar.rows || []).map(r => r.agent).join()})`);
  ok(seen.picker.join() === 'signbox', `its node picker lists the nodes its own spaces are on, and no others (${seen.picker.join()})`);
  ok(seen.open && seen.live.includes('in') && seen.pickerLive,
     `its chooser's sign-in lands on Claude Code's page, where its own Sign in is live (${seen.live.join()})`);
  ok(seen.installs === 0 && !/administrator/i.test(seen.said),
     `it is offered no install, update or removal, and nothing says why (the operator, 21 Oct: a role somebody lacks is not advertised) (${seen.installs})`);
  // Its sign-in works: the job is for that account, on its project's node,
  // pressed on Claude Code's page again.
  await up.evaluate(id => openThing(id, 'agent:claude'), box.id);
  await up.waitForSelector(`${PG} [data-signin="${box.id}"] [data-si="in"]:not([disabled])`, { timeout: 20000 });
  await up.click(`${PG} [data-signin="${box.id}"] [data-si="in"]`);
  await up.waitForFunction(id => state?.signin?.running && state.signin.node === id, box.id, { timeout: 20000 });
  const uj = await take('agent-login');
  ok(uj.type === 'agent-login' && uj.spec?.agent === 'claude' && uj.spec?.uid === uidOf('s.user'),
     `its Sign in starts the flow on that node for that account (${uj.type || uj.error})`);
  ok(await page.evaluate(async () => (await (await fetch('/api/status')).json()).signin?.running) === false,
     '...and the flow, with the link it will print, is not shown to anybody else');
  await up.click(`[data-signin="${box.id}"] [data-si="cancel"]`);
  await up.waitForFunction(() => !state?.signin?.running, null, { timeout: 20000 });
  const told = await call('/api/v1/agent/log', { job: uj.id, chunks: [] }, asNode);
  ok(told.cancel === true, 'Cancel tells the node to stop the flow, on the job\'s own channel');
  await call('/api/v1/agent/result', { job: uj.id, state: 'canceled', exit: 130 }, asNode);
  ok(/You are not signed in to Claude on signbox/.test(await up.$eval('[data-signin]', e => e.textContent)),
     'Cancel stops the flow and the row is back to where it was');
  // ...and the settings it can see are refused by the server too, not only
  // ghosted on the page.
  const denied = await up.evaluate(async id => (await fetch('/api/agents', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'install', node: id, agent: 'claude' }) })).status, box.id);
  ok(denied === 403, `the verbs behind the ghosted controls are an administrator's on the server as well (${denied})`);
  up.errors = [];
  await up.context().close();
});

// Your coding agents: a person's sign-ins, every node theirs to
// sign in on, listed on their Profile, Sign in run there with its code field,
// and the nodes their spaces are not on left out.
await section("a person's agents' sign-ins on their Profile", async () => {
  const auth = 'Basic ' + Buffer.from('s.user:s.user-pass-1').toString('base64');
  const up = await newPage(browser, { viewport: { width: 1280, height: 1000 },
    httpCredentials: { username: 's.user', password: 's.user-pass-1' }, extraHTTPHeaders: { Authorization: auth } });
  await up.goto(URL);
  await ready(up);
  await up.waitForSelector('#aboutModal:not([hidden])', { timeout: 5000 }).then(() => up.evaluate(() => closeAbout()), () => {});
  await up.evaluate(() => openProfileTab());
  await up.waitForSelector('.profiletab .snav [data-spick="agents"]', { timeout: 20000 });
  await up.click('.profiletab .snav [data-spick="agents"]');
  const S = '.profiletab details[data-sect="profile:agents"]';
  await up.waitForSelector(`${S} [data-pfagentrow]`, { timeout: 20000 });
  const rows = await up.$$eval(`${S} [data-pfagentrow]`, rs => rs.map(r => r.dataset.pfagentrow));
  ok(rows.length && rows.every(r => r.startsWith(box.id + ':')) && rows.includes(`${box.id}:claude`) && rows.includes(`${box.id}:codex`),
     `Profile lists each agent's sign-in on the nodes its spaces are on, and no other node (${rows.join()})`);
  await up.click(`${S} [data-pfagentrow="${box.id}:claude"] [data-pfagent="in"]`);
  await up.waitForFunction(id => state?.signin?.running && state.signin.node === id, box.id, { timeout: 20000 });
  const uj = await take('agent-login');
  ok(uj.type === 'agent-login' && uj.spec?.agent === 'claude' && uj.spec?.uid === uidOf('s.user'), `its Sign in starts the flow on that node for that account (${uj.type || uj.error})`);
  await up.waitForSelector(`${S} .pfagentflow [data-signin="${box.id}"] [data-si="cancel"]`, { timeout: 20000 });
  const pressed = await up.$eval(`${S} [data-pfagentrow="${box.id}:claude"] button`, b => ({ dead: b.disabled, said: b.textContent.trim() }));
  ok(pressed.dead && pressed.said === 'Signing in', `...the flow under the table while it runs, its row saying so (${JSON.stringify(pressed)})`);
  await up.click(`${S} .pfagentflow [data-si="cancel"]`);
  await up.waitForFunction(() => !state?.signin?.running, null, { timeout: 20000 });
  await call('/api/v1/agent/result', { job: uj.id, state: 'canceled', exit: 130 }, asNode);
  await up.waitForSelector(`${S} [data-pfagentrow="${box.id}:claude"] [data-pfagent="in"]:not([disabled])`, { timeout: 20000 });
  ok(!(await up.$(`${S} .pfagentflow`)), 'Cancel puts the row back, with no flow left under the table');
  ok(up.errors.length === 0, `Profile's coding agents logged no error (${up.errors.slice(0, 2).join(' | ')})`);
  await up.context().close();
});

await call('/api/prefs', { project: 'beta', node: '' });
await call('/api/v1/nodes', { action: 'retire', id: box.id });
ok(page.errors.length === 0, `the administrator's page logged no error through any of it (${page.errors.slice(0, 2).join(' | ')})`);
await done(browser);
