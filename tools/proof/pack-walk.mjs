// The walk that proves a toolchain or a tool pack on a running install: a
// drive for `aerie capture shot URL OUT.png --drive tools/proof/pack-walk.mjs`
// (tools/proof/pack-walk.sh runs it and reads its verdict).
//
// Every observation is the outcome read back, never the absence of a
// symptom: an install whose own verify passes says nothing of whether the
// tool can be used.
//
//   listed     the Library lists the entry for the space's node
//   installed  after the Library's own Install (the job the page starts),
//              the node's row says it is there; with WALK_FRESH it is
//              removed first, so the install itself is what is walked
//   checked    the row says how its download was checked when installed
//   use        it is used for real, in a shell of the space on that node:
//              each use its own manifest carries (the row's `use`,
//              framework 7.10) in an empty folder of its own, its files
//              written, its words run as they stand, exit 0 and what it
//              prints held to what it expects; or, for an entry whose
//              manifest carries none, WALK_USE, a shell line, in an empty
//              folder; or, for a pack that is its agent skills alone, by
//              an agent: the space is given the pack (`on`: switched on
//              for the walk where it was off, and put back), a session of
//              WALK_AGENT starts (`session`), and its own list of what it
//              can be asked for names the pack's first skill with what it
//              is for, no model asked
//
// What it is told, all by environment: WALK_NAME, WALK_SPACE, WALK_USER,
// WALK_PASS, WALK_OUT (the result file), WALK_USE (the use of an entry whose
// manifest carries none), WALK_FRESH (1 to remove
// it first), WALK_UPDATE (1 to take the Library's Update of a copy that is
// behind), WALK_INSTALL_S (seconds an install may take, 1800), WALK_USE_S
// (seconds the use may take, 300), WALK_AGENT (the coding agent a skills
// pack is used by, claude where none is named).
import fs from 'node:fs';

// What runs a manifest's uses on the node: handed the uses as a file of
// JSON and the seconds each may take, it gives each an empty folder, writes
// its files there, runs its words as the list they are (no shell reads
// them) and holds what it prints to what it expects. It stops at the first
// that misses, and its last line is the walk's mark with that use's exit.
const RUNNER = `import base64, json, os, subprocess, sys, tempfile
uses = json.loads(base64.b64decode(open(sys.argv[1]).read()))
code = 0
for n, u in enumerate(uses, 1):
    d = os.path.realpath(tempfile.mkdtemp(prefix="walkuse-"))
    out = err = ""
    try:
        for name, text in (u.get("files") or {}).items():
            p = os.path.realpath(os.path.join(d, name))
            if not p.startswith(d + os.sep):
                raise OSError(name + " is outside the folder")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
        r = subprocess.run(u["run"], cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=float(sys.argv[2]))
        code, out, err = r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        code, err = 124, "it ran out its time"
    except OSError as e:
        code, err = 127, str(e)
    want = (u.get("expect") or {}).get("stdout")
    if code == 0 and want is not None and out.strip() != want.strip():
        code, err = 90, "it printed " + repr(out.strip()[:120]) + " where " + repr(want.strip()[:120]) + " is expected"
    print("use %d of %d (%s): exit %d" % (n, len(uses), u.get("about", ""), code))
    if code:
        print("\\n".join((err or out).strip().splitlines()[-4:]))
        break
print("WALK" + "USE=%d=" % code)
`;

export default async function drive(page, { url }) {
  const base = new URL(url).origin;
  const name = process.env.WALK_NAME, space = process.env.WALK_SPACE, use = process.env.WALK_USE || '';
  const fresh = process.env.WALK_FRESH === '1', update = process.env.WALK_UPDATE === '1';
  const installS = Number(process.env.WALK_INSTALL_S || 1800) * 1000, useS = Number(process.env.WALK_USE_S || 300) * 1000;
  const out = { walk: 'pack-walk', rev: 1, agent: name, space, at: new Date().toISOString(), fresh, steps: [], ok: false };
  const step = (n, ok, saw) => { out.steps.push({ name: n, ok: !!ok, saw }); return !!ok; };
  const write = () => fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');

  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  for (let i = 0; i < 3; i++) { const c = await page.$('.modal:not([hidden]) button:has-text("Close")'); if (!c) break; await c.click(); await page.waitForTimeout(300); }
  await page.goto(base + '/#/spaces');
  await page.waitForTimeout(1500);
  out.aerieos = await page.evaluate(() => { const v = state?.image?.version || '', r = (state?.image?.rev || '').slice(0, 12); return v.includes('+') || !r ? v || r : `${v}+${r}`; });
  const node = await page.evaluate((s) => { const n = (state.projects.find(p => p.name === s)?.session_nodes || []).find(k => k.where === 'node'); return n ? { id: n.id, name: n.name } : null; }, space);

  // The entry's row for that node, as the Library reads it.
  const row = () => page.evaluate(async (a) => {
    for (const kind of ['toolchain', 'pack', 'skills']) {
      const j = await (await fetch(`/api/library?node=${encodeURIComponent(a.node)}&view=browse&kind=${kind}&limit=200`)).json();
      const r = (j.rows || []).find(x => x.name === a.name && x.kind === kind);
      if (r) return r;
    }
    return null;
  }, { node: node?.id || '', name });
  const settled = async (test, ms) => { const t0 = Date.now(); let r = await row();
    while (!(r && test(r)) && Date.now() - t0 < ms) { await page.waitForTimeout(5000); r = await row(); } return r; };
  const job = (action, more = {}) => page.evaluate(async (a) => {
    let j = await (await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(a) })).json();
    // An agreement it installs under is accepted by name, as the page's own question is answered: said in the result.
    if (Array.isArray(j.accept) && j.accept.length) {
      const labels = j.accept.map(t => t.label);
      j = await (await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...a, accept: labels }) })).json();
      j.accepted = labels;
    }
    return j;
  }, { action, names: [name], node: node?.id || '', ...more });
  const rows = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-rows')]; const r = all[all.length - 1];
    return r ? [...r.children].map(d => d.textContent.replace(/\s+$/, '')).filter(Boolean) : []; });
  const pin = r => ({ kind: r.kind, program: r.version || '', installed: !!r.installed, url: r.pack?.url || r.catalog?.url || '', commit: r.pack?.commit || r.receipt?.commit || r.catalog?.commit || '',
    path: r.pack?.path || r.catalog?.path || '', bundled: r.pack?.digest || '', tree: r.receipt?.tree || '' });

  // The use of a skills pack. The space's own switch for it is turned on
  // for the walk where it was off and put back after; the session is
  // WALK_AGENT's (claude where none is named), started as a person starts
  // one and ended with its tab; nothing is asked of a model: the agent's
  // own slash list is read for the skill's name with what it is for.
  const skillsUse = async (r) => {
    const agent = process.env.WALK_AGENT || 'claude', skill = ((r.pack?.skills || [])[0] || {}).name || '';
    out.use_from = 'a session of ' + agent;
    if (!skill) { step('use', false, { said: 'the pack lists no skill' }); return; }
    const prefs = () => page.evaluate(async s => ((await (await fetch('/api/status')).json()).projects.find(p => p.name === s)?.prefs || {}), space);
    const setOn = on => page.evaluate(async a => (await fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project: a.space, packs_on: a.on.join(',') }) })).json(), { space, on });
    const was = (await prefs()).packs_on || [];
    const mine = () => page.evaluate((a) => mySlots(a.space).filter(x => x.agent.id === a.agent).map(x => x.slot), { space, agent });
    const end = () => page.evaluate(async (a) => {
      const n = (state.projects.find(p => p.name === a.space)?.session_nodes || []).find(k => k.where === 'node');
      for (const x of mySlots(a.space).filter(x => x.agent.id === a.agent)) { try { await endSession(myAgentSession(x.agent.id, a.space, x.slot), n?.id || '', true); } catch (e) { /* said by the rows left */ } }
    }, { space, agent });
    if ((await mine()).length) { step('use', false, { said: `a ${agent} session of this account is running on ${space}: end it, and walk again` }); return; }
    try {
      if (!was.includes(name)) { const said = await setOn([...was, name]); if (said.error) { step('on', false, { said: said.error }); return; } }
      step('on', ((await prefs()).packs_on || []).includes(name), { was: was.includes(name) ? 'on already' : 'switched on for the walk' });
      await page.evaluate((a) => { resumeFor = null; openClaude(a.space); rmAgent = { project: a.space, agent: a.agent }; placeResumeMenu(); }, { space, agent });
      await page.waitForSelector('.resumemenu [data-anew]', { timeout: 10000 });
      await page.click('.resumemenu [data-anew]');
      const t0 = Date.now(); while (!(await mine()).includes(1) && Date.now() - t0 < 90000) await page.waitForTimeout(1000);
      if (!step('session', (await mine()).includes(1), { agent, tail: (await rows()).slice(-6) })) return;
      await page.waitForTimeout(15000);
      await page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-helper-textarea')]; all[all.length - 1]?.focus(); });
      await page.keyboard.type('/' + skill, { delay: 30 }); await page.waitForTimeout(3000);
      const seen = await rows();
      // Its line in the agent's list: the name, then what it is for.
      const hit = seen.find(l => new RegExp(`/${skill.replace(/[^a-z0-9-]/gi, '')}\\s{2,}\\S`).test(l)) || '';
      for (let i = 0; i < skill.length + 1; i++) await page.keyboard.press('Backspace');
      step('use', !!hit, { skill, agent, said: hit.trim().slice(0, 200), from: out.use_from, tail: hit ? [] : seen.slice(-8).map(l => l.slice(0, 200)) });
    } finally {
      await end();
      if (!was.includes(name)) await setOn(was);
    }
  };

  try {
    let r = node && await row();
    if (!step('listed', !!r, r ? { kind: r.kind, version: r.version, installed: !!r.installed } : { node })) return;
    if (fresh && r.installed) {
      const gone = await job('remove');
      r = await settled(x => !x.installed && !x.running && !x.queued, 600000);
      if (!step('removed', r && !r.installed, { said: gone.error || '', installed: !!r?.installed })) return;
    }
    if (update && r.installed && !r.update) {
      // What the Library offers is known once it has checked: its own Check
      // for updates, asked of every row as the page asks it.
      await page.evaluate(async (n) => { await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'check', names: [], node: n }) }); }, node.id);
      await page.waitForTimeout(10000);
      r = await settled(x => !x.running && !x.queued && (x.update || !!x.latest), 180000) || r;
    }
    let sent = null;
    if (!r.installed) {
      sent = await job('install');
      r = await settled(x => x.installed && !x.running && !x.queued, installS);
    } else if (update && r.update) {
      // The copy there is behind what the Library offers: its Update is
      // taken first, so what is walked is the pin being served.
      sent = await job('install');
      await page.waitForTimeout(8000);
      r = await settled(x => x.installed && !x.running && !x.queued && !x.update, installS);
      if (!step('updated', r && !r.update, { said: sent.error || '', version: r?.version || '', still: !!r?.update })) return;
    }
    out.pack = r ? pin(r) : null;
    if (!step('installed', r && r.installed && !r.running, { said: sent?.error || '', accepted: sent?.accepted || [], walked: sent ? (update && !fresh ? 'the update or the install' : 'the install') : 'the copy already there', version: r?.version || '' })) return;
    // How its download was checked when it was installed, in the row's own words.
    // ...or, for one its maker's own installer fetches (held installer, the
    // entry's sentence), that the entry says so.
    const v = r.verified, held = r.held || {};
    step('checked', (!!v && !!v.algo && v.algo !== 'none') || held.word === 'installer',
      { algo: v?.algo || '', where: String(v?.where || v?.why || '').slice(0, 160), held: held.word || '', said: held.word === 'installer' ? String(held.why || '').slice(0, 200) : '' });
    // A pack that is its agent skills alone is used by an agent, not a
    // shell: the space is given it, a session of the agent starts, and the
    // agent's own list of what it can be asked for names one of its skills.
    if (r.kind === 'skills') { await skillsUse(r); out.ok = out.steps.every(s => s.ok); return; }
    // Its own uses, as the row carries them from its manifest, with the
    // pack's directory on the node in {dir}'s place; an entry whose
    // manifest carries none is used as config/proofs/uses.json says.
    const own = Array.isArray(r.use) && r.use.length ? r.use : null;
    out.use_from = own ? 'manifest' : 'config/proofs/uses.json';
    if (!own && !use) { step('use', false, { said: 'its manifest carries no use, and none is named for it (config/proofs/uses.json)' }); return; }
    if (own && !r.path && own.some(u => u.run.some(w => w.includes('{dir}')))) { step('use', false, { said: 'a use names {dir}, and the row says no path for the pack on the node' }); return; }
    await page.evaluate((s) => newShell(s), space);
    await page.waitForSelector('.xterm', { state: 'attached', timeout: 20000 });
    await page.waitForTimeout(8000);
    await page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-helper-textarea')]; all[all.length - 1]?.focus(); });
    const line = async (text) => { await page.keyboard.type(text, { delay: 1 }); await page.keyboard.press('Enter'); await page.waitForTimeout(150); };
    if (own) {
      // Nothing of the manifest is a word of a line the shell reads: the
      // uses and the runner go over as base64 (letters, digits, + / =), in
      // pieces short enough for a terminal's line, and the runner is
      // handed the file.
      const put = async (file, text) => { const b = Buffer.from(text).toString('base64');
        for (let i = 0; i < b.length; i += 900) await line(`printf %s ${b.slice(i, i + 900)} >> ${file}`); };
      const sent = own.map(u => ({ about: u.about, files: u.files || {}, run: u.run.map(w => w.split('{dir}').join(r.path || '')), ...(u.expect ? { expect: u.expect } : {}) }));
      await line('d=$(mktemp -d) && cd "$d"');
      await put('run.b64', RUNNER);
      await put('uses.b64', JSON.stringify(sent));
      await line(`clear; base64 -d run.b64 > run.py && python3 run.py uses.b64 ${Math.round(useS / 1000)}`);
    } else {
      const b64 = Buffer.from(use + '\n').toString('base64');
      await line(`clear; d=$(mktemp -d) && cd "$d" && echo ${b64} | base64 -d > use.sh && { bash -e use.sh > out 2>&1; echo WALKUSE=$?=; tail -n 4 out; }`);
    }
    const t0 = Date.now(), most = useS * (own ? own.length : 1); let seen = await rows();
    while (!seen.some(l => /WALKUSE=\d+=/.test(l)) && Date.now() - t0 < most) { await page.waitForTimeout(2000); seen = await rows(); }
    const hit = seen.find(l => /WALKUSE=\d+=/.test(l)) || '';
    step('use', /WALKUSE=0=/.test(hit), { said: hit, from: out.use_from, uses: own ? own.map(u => u.about) : [], tail: seen.slice(-8).map(l => l.slice(0, 200)) });
    await page.keyboard.type('exit', { delay: 3 }); await page.keyboard.press('Enter');
    await page.waitForTimeout(1500);
    out.ok = out.steps.every(s => s.ok);
  } catch (e) {
    step('walk', false, { error: String(e).slice(0, 400) });
  } finally {
    // The shell's tab goes with it: a tab kept opens its session again on the next load.
    await page.evaluate(async () => { const tabs = (state.layout?.tabs || []), keep = tabs.filter(t => t.kind !== 'term');
      await fetch('/api/layout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tabs: keep, panes: [keep[0]?.id || null, null], active: 0 }) }); }).catch(() => {});
    out.ok = out.ok && out.steps.every(s => s.ok);
    write();
  }
}
