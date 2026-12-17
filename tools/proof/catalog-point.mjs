// Points a dev instance at a test catalog, or back at the vetted one: a
// drive for `aerie capture shot URL OUT.png --drive tools/proof/catalog-point.mjs`.
//
// A catalog branch is proven before it merges by an index signed with a
// throwaway key, which only an install told that key reads (Controller
// settings' catalog_test_key: a build from a branch with dev features on,
// never a release's). This sets the two settings, reads the index fresh and
// says what it is: whether it is a test catalog, when it was made, and each
// coding agent's pin.
//
// By environment: WALK_USER, WALK_PASS, WALK_OUT (the result file), TC_URL
// (the test catalog's address; empty to go back), TC_KEY (its public half,
// 64 hex), TC_DEFAULT (the vetted catalog's address, to go back to).
import fs from 'node:fs';

export default async function drive(page, { url }) {
  const base = new URL(url).origin, out = {};
  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  out.set = await page.evaluate(async (a) => {
    const r = await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ set: a.url ? { catalog_url: a.url, catalog_test_key: a.key } : { catalog_url: a.def, catalog_test_key: '' } }) });
    const j = await r.json().catch(() => ({}));
    return { status: r.status, error: j.error || '' };
  }, { url: process.env.TC_URL || '', key: process.env.TC_KEY || '', def: process.env.TC_DEFAULT || '' });
  await page.waitForTimeout(1500);
  out.index = await page.evaluate(async () => {
    const j = await (await fetch('/api/catalog?fresh=1')).json(), packs = j.index?.packs || [];
    return { error: j.error || '', url: j.url, test: !!j.index?.test, generated: j.index?.generated || '', entries: packs.length,
             agents: packs.filter(p => p.agent || p.kind === 'agent').map(p => [p.name, (p.commit || '').slice(0, 12), p.framework || '']) };
  });
  fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');
}
