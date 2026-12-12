#!/usr/bin/env node
// Surfaces are lit and carry color, and what is written on one still reads:
// a heading's band, the header's, a tile's fill, a state pill's and the
// sheet's glow take their hue from the scheme at a lightness the skin fixes,
// so the ink, the quiet voice and the marks hold AA on each of them in every
// scheme and both halves, whatever the scheme's own colors are. Measured as
// the engine paints them, through a canvas.
import { URL, launch, newPage, ok, done, ready, section } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);
const AA = 4.5;

const measure = ([th, mode]) => {
  const root = document.documentElement;
  if (th === 'default') delete root.dataset.theme; else root.dataset.theme = th;
  if (mode === 'light') root.dataset.mode = 'light'; else delete root.dataset.mode;
  const c = document.createElement('canvas'); c.width = c.height = 1;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:-9999px;top:0';
  document.body.appendChild(host);
  // A color as the page resolves it, laid over `under` where it is see-through.
  const px = (value, under) => {
    const el = document.createElement('div');
    el.style.backgroundColor = value;
    host.appendChild(el);
    const got = getComputedStyle(el).backgroundColor;
    el.remove();
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = under || '#000'; ctx.fillRect(0, 0, 1, 1);
    ctx.fillStyle = got; ctx.fillRect(0, 0, 1, 1);
    const d = ctx.getImageData(0, 0, 1, 1).data;
    return `rgb(${d[0]}, ${d[1]}, ${d[2]})`;
  };
  const lin = x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
  const lum = rgb => { const [r, g, b] = rgb.match(/\d+/g).map(Number); return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return +((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2); };
  const bg = px('var(--bg)'), panel = px('var(--panel)');
  const words = { ink: 'var(--ink)', dim: 'var(--dim)', pass: 'var(--pass)', warn: 'var(--warn)', bad: 'var(--bad)', note: 'var(--note)', accent: 'var(--accent)' };
  const hues = { accent: 'var(--accent)', note: 'var(--note)', purple: 'var(--purple)', pass: 'var(--pass)', warn: 'var(--warn)', bad: 'var(--bad)', gold: 'var(--gold)' };
  const out = { under: [], lum: {} };
  const hold = (surface, ground, names) => { for (const n of names){ const r = ratio(px(words[n] || hues[n], ground), ground); if (!(r >= 4.5)) out.under.push(`${n} on ${surface} ${r}`); } };
  // A heading's band and the header's: every voice a heading or a status on it speaks in.
  for (const t of ['--band-a', '--band-b']) hold(`a heading's band (${t})`, px(`var(${t})`, panel), ['ink', 'dim', 'pass', 'warn', 'bad', 'note']);
  for (const t of ['--bar-a', '--bar-b']) hold(`the header's band (${t})`, px(`var(${t})`, panel), ['ink', 'dim']);
  // The sheet's glow at its strongest, where a page's head and its status line stand.
  for (const t of ['--glow-a', '--glow-b']) hold(`the sheet's glow (${t})`, px(`var(${t})`, bg), ['ink', 'dim', 'accent', 'note', 'pass', 'warn', 'bad']);
  // A tile in each hue: its number is the hue, its label the quiet voice, on its brighter stop.
  for (const [n, v] of Object.entries(hues)){
    if (n === 'gold') continue;
    const fill = px(`oklch(from ${v} var(--tile-l1) var(--tile-c1) h)`, panel), low = px(`oklch(from ${v} var(--tile-l2) var(--tile-c2) h)`, panel);
    for (const [where, g] of [['top', fill], ['foot', low]]){
      const r = ratio(px(v, g), g), d = ratio(px('var(--dim)', g), g);
      if (!(r >= 4.5)) out.under.push(`a ${n} tile's number at its ${where} ${r}`);
      if (!(d >= 4.5)) out.under.push(`a ${n} tile's label at its ${where} ${d}`);
    }
  }
  // A state's pill: its word in its own hue on its own fill.
  for (const n of ['pass', 'warn', 'bad', 'note', 'purple', 'gold']){
    const fill = px(`oklch(from ${hues[n]} var(--pill-l) var(--pill-c) h)`, panel), r = ratio(px(hues[n], fill), fill);
    if (!(r >= 4.5)) out.under.push(`a ${n} pill's word on its fill ${r}`);
    out.lum[`pill ${n}`] = lum(fill);
  }
  out.lum.panel = lum(panel); out.lum.bg = lum(bg);
  for (const t of ['--band-a', '--band-b', '--bar-a', '--bar-b']) out.lum[t] = lum(px(`var(${t})`, panel));
  for (const t of ['--glow-a', '--glow-b']) out.lum[t] = lum(px(`var(${t})`, bg));
  host.remove();
  return out;
};

await section('what is written on a lit surface reads, on every scheme', async () => {
  const SCHEMES = await page.evaluate(() => THEMES.map(t => t[0]));
  const bad = [], order = [];
  for (const [t, mode] of SCHEMES.flatMap(t => [[t, 'dark'], [t, 'light']])){
    const r = await page.evaluate(measure, [t, mode]);
    for (const u of r.under) bad.push(`${t} (${mode}): ${u}`);
    // The color is hue and chroma, never lightness: no lit surface brighter
    // than a step over the panel in a dark half, none darker than the page
    // in a light one (a hair of tolerance for the gamut's rounding).
    const L = r.lum;
    for (const [k, v] of Object.entries(L)){
      if (k === 'panel' || k === 'bg') continue;
      if (mode === 'dark' && v > L.panel * 1.35 + 0.004) order.push(`${t} (dark): ${k} is brighter than the panel allows (${v.toFixed(3)} over ${L.panel.toFixed(3)})`);
      if (mode === 'light' && v < L.bg - 0.03) order.push(`${t} (light): ${k} is darker than the page (${v.toFixed(3)} under ${L.bg.toFixed(3)})`);
    }
  }
  await page.evaluate(() => { delete document.documentElement.dataset.theme; delete document.documentElement.dataset.mode; });
  ok(SCHEMES.length >= 12, `every scheme was measured (${SCHEMES.length})`);
  ok(bad.length === 0, `the ink, the quiet voice and the marks read at ${AA}:1 on every band, glow, tile and pill, in both halves${bad.length ? `; under: ${(process.env.LIT_ALL ? bad : bad.slice(0, 14)).join('; ')}${bad.length > 14 && !process.env.LIT_ALL ? ` and ${bad.length - 14} more` : ''}` : ''}`);
  ok(order.length === 0, `a lit surface keeps its lightness beside the panel's and the page's${order.length ? `: ${order.slice(0, 8).join('; ')}` : ''}`);
});

await section('the surfaces wear them', async () => {
  await page.evaluate(() => { location.hash = '#/home'; });
  await page.waitForSelector('.hometiles .tile', { timeout: 15000 });
  const got = await page.evaluate(() => {
    const cs = e => e && getComputedStyle(e);
    const tile = document.querySelector('.hometiles .tile'), tv = tile.querySelector('.tv'), head = document.querySelector('.hcard h3, .hsect h3');
    const stack = document.querySelector('.pane .stack:has(> .doc.on)'), header = document.querySelector('header');
    return { tile: cs(tile).backgroundImage.includes('gradient'), number: cs(tv).color !== cs(document.body).color,
      head: !!head && cs(head).backgroundImage.includes('gradient'), sheet: cs(stack).backgroundImage.includes('radial-gradient'),
      header: cs(header).backgroundImage.includes('gradient') };
  });
  ok(got.sheet, "the page's sheet carries its glow");
  ok(got.header, 'the header is a band');
  ok(got.head, "a card's heading is a band");
  ok(got.tile && got.number, `a tile is filled with its hue and its number wears it (${JSON.stringify(got)})`);
});

// A color that differs says something differs: nothing is colored for its
// place in a list or for what kind of thing it counts.
await section('a color says a state or where one is, never a place in a list', async () => {
  // At rest: the item just left fades back to the quiet voice, and a
  // pointer over one lights it.
  await page.mouse.move(640, 500);
  await page.waitForFunction(() => new Set([...document.querySelectorAll('.rail .ritem:not(.on) svg')].map(s => getComputedStyle(s).color)).size === 1,
                             null, { timeout: 5000 }).catch(() => {});
  const got = await page.evaluate(() => {
    const cs = e => getComputedStyle(e);
    const rest = [...document.querySelectorAll('.rail .ritem:not(.on)')], on = document.querySelector('.rail .ritem.on');
    const plain = [...document.querySelectorAll('.hometiles .tile:not(.ok):not(.warn):not(.bad)')];
    const said = [...document.querySelectorAll('.hometiles .tile:is(.ok,.warn,.bad)')];
    return { rail: [...new Set(rest.map(i => cs(i.querySelector('svg')).color))], n: rest.length,
      quiet: rest.every(i => cs(i.querySelector('svg')).color === cs(i).color),
      on: !!on && cs(on).backgroundColor !== cs(rest[0]).backgroundColor && cs(on.querySelector('svg')).color === cs(on).color,
      tiles: [...new Set(plain.map(t => cs(t.querySelector('.tv')).color))], plain: plain.length,
      states: said.map(t => [t.className.match(/\b(ok|warn|bad)\b/)[1], cs(t.querySelector('.tv')).color]) };
  });
  ok(got.n > 3 && got.rail.length === 1 && got.quiet, `every rail picture not chosen is one color, its item's own quiet voice (${got.n} items: ${got.rail.join(', ')})`);
  ok(got.on, 'and the group one is in is the one filled');
  ok(got.plain > 1 && got.tiles.length === 1, `Home's tiles that report no state are all one hue, whatever each counts (${got.plain} tiles: ${got.tiles.join(', ')})`);
  ok(got.states.every(([, c]) => c !== got.tiles[0]), `and one that reports a state wears that state's (${got.states.map(s => s.join(' ')).join('; ') || 'none on show'})`);
});

await done(browser);
