// An install with no coding agent in its Library (none ships with AerieOS,
// so every new install starts here): every page of the rail, a space's
// card, its notebook and its Start chooser draw, and nothing throws. The
// fixture hands every other suite agents of its own, so this is the one
// that takes them away.
import { launch, newPage, ok, done, ready, sleep, holdPoll, URL } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
await page.goto(URL);
await ready(page);
// The status read brings the agents back with every poll: held, and the
// table it would adopt left empty.
await holdPoll(page);
await page.evaluate(() => { agentsAdopt = () => {}; AGENTS.splice(0, AGENTS.length); render(); });
const failedHere = () => page.evaluate(() => [...document.querySelectorAll('body *')]
  .filter(e => !e.children.length && /renderer failed/.test(e.textContent)).map(e => e.parentElement.textContent.trim().slice(0, 200)));
const threw = [];
const open = async (what, fn, arg) => {
  const said = await page.evaluate(([f, a]) => { try { (0, eval)(`(${f})`)(a); render(); return AGENTS.length ? 'the agents came back' : ''; } catch (e) { return String(e); } }, [fn.toString(), arg]);
  await sleep(500);
  const bad = await failedHere();
  if (said || bad.length) threw.push(`${what}: ${said} ${bad.join(' | ')}`);
};

// The Spaces page with its cards: the button every card carries is the
// door to the Library, not a Start for an agent that is not there.
await open('spaces', () => PAGE_KINDS.projects ? PAGE_KINDS.projects.open() : openTab({kind: 'projects'}));
const card = await page.evaluate(() => {
  const p = state.projects.find(x => x.name === 'alpha');
  try { return { html: agentButton(p), note: typeof projectNote(p) }; } catch (e) { return { error: String(e) }; }
});
ok(!card.error && />Add an agent</.test(card.html) && !/data-c=/.test(card.html),
   `a space's button is Add an agent, and making it throws nothing (${JSON.stringify(card).slice(0, 200)})`);
const drawn = await page.evaluate(() => !!document.querySelector('.pcard [data-tcinst]'));
ok(drawn && !(await failedHere()).length, 'the Spaces page draws its cards, each with that button');

// Every page the rail opens.
// (a page only a press opens, as a space's own or a Library entry's, has no
// open of its own and is reached below or from its list.)
const kinds = await page.evaluate(() => Object.keys(PAGE_KINDS).filter(k => typeof PAGE_KINDS[k].open === 'function'));
for (const k of kinds) await open(k, k => PAGE_KINDS[k].open(), k);
ok(kinds.length > 10 && !threw.length, `every page of the rail draws with no agent known (${kinds.length} pages; ${threw.join('; ').slice(0, 400)})`);

// A space's notebook, whose header carries the same button, and the Start
// chooser's own function, which a stale press could still reach.
const n0 = threw.length;
await open('notebook', () => openNotebook('alpha'));
await open('chooser', () => openClaude('alpha'));
ok(threw.length === n0, `a space's notebook and the Start chooser draw too (${threw.slice(n0).join('; ').slice(0, 300)})`);

// The button pressed: the Library, where an agent is added.
await open('spaces again', () => PAGE_KINDS.projects ? PAGE_KINDS.projects.open() : openTab({kind: 'projects'}));
const pressed = await page.evaluate(() => { const b = document.querySelector('.pcard [data-tcinst]'); if (!b) return 'no button'; b.click(); return ''; });
await sleep(800);
const at = await page.evaluate(() => location.hash);
ok(!pressed && /library/.test(at) && !(await failedHere()).length, `pressing it opens the Library (${pressed}; at ${at})`);
ok(page.errors.length === 0, `zero console errors (${page.errors.slice(0, 3).join(' | ').slice(0, 300)})`);
await done(browser);
