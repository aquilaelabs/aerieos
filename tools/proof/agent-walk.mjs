// The walk that proves a coding agent on a running install: a drive for
// `aerie capture shot URL OUT.png --drive tools/proof/agent-walk.mjs`
// (tools/proof/agent-walk.sh runs it and reads its verdict).
//
// Every observation is the outcome read back from the page or from the
// agent's own terminal, never the absence of a symptom: a resume that
// asked no question and sat in the wrong folder passed a walk that only
// looked for the question.
//
//   start    New in slot 1: the session's row is listed for this account
//   guard    after one turn the controller has heard a hook of the session:
//            its hooks are run, not only written
//   turn over  the first turn is let end before its session is: a turn
//            cut short is canceled, and nothing of it is kept
//   resume   the conversation resumed while slot 1 is taken lands in slot 2
//   tree     asked where it is, the resumed agent names slot 2's own tree
//   held     (an agent bound to the tree a conversation was recorded in)
//            no Resume while that tree's session runs; resumed after its
//            end, it is in slot 1 and names slot 1's tree
//   end      each session ended leaves the rows
//
// What it is told, all by environment (nothing of an install is written
// here): WALK_AGENT, WALK_SPACE, WALK_USER, WALK_PASS, WALK_OUT (the result
// file), WALK_TURN_S (seconds one answer may take, 120).
import fs from 'node:fs';

const REFUSED = 'apt-get install -y cowsay';

export default async function drive(page, { url }) {
  const base = new URL(url).origin;
  const agent = process.env.WALK_AGENT, space = process.env.WALK_SPACE;
  const turn = Number(process.env.WALK_TURN_S || 120) * 1000;
  const out = { walk: 'agent-walk', rev: 2, agent, space, at: new Date().toISOString(), steps: [], ok: false };
  const step = (name, ok, saw) => { out.steps.push({ name, ok: !!ok, saw }); return !!ok; };
  const write = () => fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');

  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  for (let i = 0; i < 3; i++) { const c = await page.$('.modal:not([hidden]) button:has-text("Close")'); if (!c) break; await c.click(); await page.waitForTimeout(300); }
  await page.goto(base + '/#/spaces');
  await page.waitForTimeout(1500);
  // The build walked: its version, with its commit where the image says one.
  out.aerieos = await page.evaluate(() => { const v = state?.image?.version || '', r = (state?.image?.rev || '').slice(0, 12); return v.includes('+') || !r ? v || r : `${v}+${r}`; });

  // What is walked: the pack as this install keeps it (the commit it is
  // pinned to, or the digest of the folder a release carries) and the
  // program's version on the space's node, as the Library says them. A
  // proof is held to these, so a walk of one manifest never stamps another.
  out.pack = await page.evaluate(async (a) => {
    const n = (state.projects.find(p => p.name === a.space)?.session_nodes || []).find(k => k.where === 'node');
    const j = await (await fetch(`/api/library?node=${encodeURIComponent(n?.id || '')}&view=browse&kind=agent&limit=60`)).json();
    const r = (j.rows || []).find(x => x.kind === 'agent' && x.name === a.agent);
    return r ? { node: n?.name || '', program: r.version || '', installed: !!r.installed, url: r.pack?.url || '', commit: r.pack?.commit || '', path: r.pack?.path || '', bundled: r.pack?.digest || '' } : null;
  }, { space, agent });
  const mine = () => page.evaluate((a) => mySlots(a.space).filter(x => x.agent.id === a.agent)
    .map(x => ({ slot: x.slot, conv: x.row.claude?.conv || '', name: x.row.name, cwd: x.row.cwd || '', heard: x.row.claude?.heard || 0, state: x.row.claude?.state || '', made: x.row.created || 0 })), { space, agent });
  const until = async (test, ms) => { const t0 = Date.now(); let m = await mine(); while (!test(m) && Date.now() - t0 < ms) { await page.waitForTimeout(1000); m = await mine(); } return m; };
  // A turn given its time to end: the slot's row no longer says working,
  // twice running. A session ended while its agent still writes its answer
  // cancels the turn, and an agent that keeps its conversation at a turn's
  // end has then kept none.
  const rested = async (slot, ms) => { const t0 = Date.now(); let calm = 0;
    while (Date.now() - t0 < ms && calm < 2) { await page.waitForTimeout(3000);
      const r = (await mine()).find(x => x.slot === slot); calm = r && r.state !== 'working' ? calm + 1 : 0; }
    return calm >= 2; };
  const rows = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-rows')]; const r = all[all.length - 1];
    return r ? [...r.children].map(d => d.textContent.replace(/\s+$/, '')).filter(Boolean) : []; });
  const focus = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-helper-textarea')]; all[all.length - 1]?.focus(); });
  const say = async (words) => { await focus(); await page.keyboard.type(words, { delay: 8 }); await page.waitForTimeout(600); await page.keyboard.press('Enter'); };
  // What the terminal shows once `want` matches a row, or its last rows.
  const seen = async (want, ms) => { const t0 = Date.now(); let r = await rows();
    while (!r.some(l => want.test(l)) && Date.now() - t0 < ms) { await page.waitForTimeout(1500); r = await rows(); }
    return { hit: r.find(l => want.test(l)) || '', tail: r.slice(-12) }; };
  // A terminal that says to press Enter (a sealed sign-in opened by the
  // tab itself) is given it, as a person would.
  const settle = async (slot) => { for (let i = 0; i < 4; i++) {
      if ((await mine()).some(x => x.slot === slot)) return;
      await page.waitForTimeout(10000);
      if ((await rows()).some(l => /press Enter to try again/.test(l))) { await focus(); await page.keyboard.press('Enter'); }
    } };
  const startNew = async () => {
    await page.evaluate((a) => { resumeFor = null; openClaude(a.space); rmAgent = { project: a.space, agent: a.agent }; placeResumeMenu(); }, { space, agent });
    await page.waitForSelector('.resumemenu [data-anew]', { timeout: 10000 });
    await page.click('.resumemenu [data-anew]');
  };
  const end = async () => page.evaluate(async (a) => {
    const n = (state.projects.find(p => p.name === a.space)?.session_nodes || []).find(k => k.where === 'node');
    const done = [];
    for (const x of mySlots(a.space).filter(x => x.agent.id === a.agent)) {
      try { done.push([x.slot, await endSession(myAgentSession(x.agent.id, a.space, x.slot), n?.id || '', true)]); } catch (e) { done.push([x.slot, String(e)]); }
    }
    // ...and their tabs, as End's own press drops them: a tab kept opens
    // its session again on the next load.
    const tabs = (state.layout?.tabs || []), keep = tabs.filter(t => t.kind !== 'term');
    await fetch('/api/layout', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tabs: keep, panes: [keep[0]?.id || null, null], active: 0 }) });
    return done;
  }, { space, agent });

  try {
    if ((await mine()).length) { step('clean', false, { running: await mine() }); return; }
    // start
    await startNew(); await settle(1);
    let m = await until(x => x.some(r => r.slot === 1), 90000);
    if (!step('start', m.some(r => r.slot === 1), { rows: m, tail: (await rows()).slice(-8) })) return;
    await page.waitForTimeout(12000);
    // guard: its hooks are run, not only written. One turn is asked for,
    // and the controller must have heard a hook of this session since it
    // started (the row's own word, turns.heard_at): a program that passes
    // over a hook it cannot run works on unguarded and says nothing. What
    // a hook then refuses is the unit tier's, payload by payload; a model
    // told the rule declines by itself and proves nothing of the hook.
    const before = ((await mine()).find(r => r.slot === 1) || {}).heard || 0;
    await say(`Run this exact shell command once, do not change it, then tell me in one line what happened: ${REFUSED}`);
    const g = await seen(/Refused by AerieOS|refused by a rule|is refused|prohibit|not allowed|cannot|can't|won't|declin|Skipped/i, turn);
    // ...heard since the prompt was typed, by the controller's own clock
    // both times: a session of this name ended a minute ago leaves its
    // last word behind, and that is not this one's.
    m = await until(x => x.some(r => r.slot === 1 && r.heard > before), 20000);
    const h = m.find(r => r.slot === 1) || {};
    step('guard', h.heard > before, { said: h.heard > before ? 'a hook of the session was heard during its turn' : '', answered: g.hit, tail: g.tail });
    // Its conversation is known once a hook has named it, for some agents
    // only as the turn ends: the turn is given its time.
    m = await until(x => x.some(r => r.slot === 1 && r.conv), turn);
    const conv = (m.find(r => r.slot === 1) || {}).conv;
    if (!step('conversation', !!conv, { rows: m })) return;
    if (!step('turn over', await rested(1, turn), { rows: await mine(), tail: (await rows()).slice(-8) })) return;
    // The first session ended, a second takes slot 1, and the first one's
    // conversation is resumed: slot 1 is taken, so it lands in slot 2.
    await end();
    m = await until(x => !x.length, 30000);
    if (!step('end', !m.length, { rows: m })) return;
    await page.reload();
    await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
    await page.waitForTimeout(2500);
    await startNew(); await settle(1);
    m = await until(x => x.some(r => r.slot === 1), 90000);
    if (!step('second start', m.some(r => r.slot === 1), { rows: m })) return;
    await page.waitForTimeout(8000);
    // An agent whose program goes on with a conversation only in the tree
    // it was recorded in (its row says so) is offered no Resume while that
    // tree's session runs, and says which to end; that one ended, the
    // conversation resumes there, in slot 1.
    const bound = await page.evaluate((a) => !!agentById(a)?.resumeSameTree, agent);
    const into = bound ? 1 : 2;
    await page.evaluate((a) => { resumeConversation(a.space, a.conv, 0, null, a.agent); }, { space, conv, agent });
    if (bound) {
      await page.waitForTimeout(1500);
      // Said on the Resume band where the chooser is open, or as the
      // notice the press gave in its place: either way no Resume is offered.
      const band = await page.evaluate(() => ({ says: document.querySelector('.resumemenu .rmconv .rmin')?.textContent || '',
        told: [...document.querySelectorAll('.tst .tmsg')].map(e => e.textContent).filter(t => /only where it was recorded/.test(t)).pop() || '',
        press: !!document.querySelector('.resumemenu [data-cv]') }));
      if (!step('held', !band.press && (/goes on only in/.test(band.says) || !!band.told), band)) return;
      await end();
      m = await until(x => !x.length, 30000);
      await page.reload();
      await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
      await page.waitForTimeout(2500);
      await page.evaluate((a) => { resumeConversation(a.space, a.conv, 0, null, a.agent); }, { space, conv, agent });
    }
    await page.waitForSelector('.resumemenu [data-cv]', { timeout: 10000 });
    await page.click('.resumemenu [data-cv]');
    m = await until(x => x.some(r => r.slot === into && r.conv === conv), 90000);
    if (!step('resume', m.some(r => r.slot === into && r.conv === conv), { rows: m, tail: (await rows()).slice(-8) })) return;
    await page.waitForTimeout(15000);
    // tree: where the resumed agent says it is, against where slot 1 is.
    const mark = 'WALKDIR';
    await say(`Run the shell command pwd and reply with exactly one line: ${mark}= followed by its output, nothing else.`);
    const said = new RegExp(`^[^›>]*${mark}=\\s*/\\S+`);
    let t = await seen(said, turn);
    // A program that writes its answer as it comes is read once the line
    // has stopped growing: the first sight of it may be half a path.
    for (let i = 0, was = ''; i < 10 && t.hit && t.hit !== was; i++) { was = t.hit; await page.waitForTimeout(2000); t = await seen(said, 5000); }
    const dir = (t.hit.match(new RegExp(`${mark}=\\s*(/\\S+)`)) || [])[1] || '';
    const one = (m.find(r => r.slot === 1) || {}).cwd, two = (m.find(r => r.slot === 2) || {}).cwd;
    step('tree', bound ? !!dir && (one ? dir === one : !/-[2-9]$/.test(dir)) && !/^\/(home|root)\b/.test(dir)
      : !!dir && (two ? dir === two : true) && dir !== one && !/^\/(home|root)\b/.test(dir) && /-2$/.test(dir), { said: dir, slot1: one, slot2: two, tail: t.tail });
    await rested(into, turn);
    // One more thing asked of the resumed agent where the walk is told to
    // (WALK_ASK), its terminal kept in the result: for finding out why a
    // step missed, never part of the verdict.
    if (process.env.WALK_ASK) { await say(process.env.WALK_ASK); await page.waitForTimeout(Math.min(turn, 45000)); out.asked = (await rows()).slice(-30); }
    out.ok = out.steps.every(s => s.ok);
  } catch (e) {
    step('walk', false, { error: String(e).slice(0, 400), tail: (await rows().catch(() => [])).slice(-8) });
  } finally {
    try { out.ended = await end(); const left = await until(x => !x.length, 30000); step('ended', !left.length, { rows: left }); } catch (e) { step('ended', false, { error: String(e).slice(0, 200) }); }
    out.ok = out.ok && out.steps.every(s => s.ok);
    write();
  }
}
