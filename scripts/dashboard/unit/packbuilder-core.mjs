#!/usr/bin/env node
// The pack builder's core (page-packbuilder.js, packBuilder()), held with no
// browser and nothing of the harness: run as `node packbuilder-core.mjs`.
// It reads the page script as text and evaluates its declarations, which is
// all that file is, then holds the core to what the form promises:
//
//   a manifest read into the form and written back is the manifest, with
//   every key no field draws still there, for each kind;
//   a field that is typed over changes its own key and nothing else;
//   the zip is one every unzip reads (its entries, sizes and CRCs are read
//   back here from its central directory);
//   a pointer file written and read back is the same form, and one that is
//   not a pointer is refused in a sentence.
//
// `node packbuilder-core.mjs --zip FILE` writes the zip of a known pack to
// FILE and exits: unit/test_packbuilder.py opens it with python's zipfile.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const src = readFileSync(join(here, '..', 'page-packbuilder.js'), 'utf8');
const { PB_TABLE, packBuilder, packBuilderMount } = new Function(`${src}\nreturn {PB_TABLE, packBuilder, packBuilderMount};`)();
const pb = packBuilder();

let failed = 0;
function ok(cond, what){
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${what}`);   // the harness's own two words, so a whole run counts these too
  if (!cond) failed++;
}
const text = v => JSON.stringify(v);

const TOOL = {
  name: 'hexkit', label: 'Hex kit', about: 'Looks inside binaries: dumps, strings, headers.', maker: 'Hexkit Project',
  format: 7, framework: '7.10', platforms: ['linux/amd64', 'linux/arm64'],
  terms: [{label: 'MIT', url: 'https://opensource.org/license/mit'}, {label: 'An agreement', url: 'https://example.org/eula', accept: true}],
  touches: {hosts: ['github.com']},
  install: {
    fetch: [{url: 'https://example.org/hexkit-1.4.2.tgz', sha256: 'a'.repeat(64), to: 'dl/hexkit.tgz', platform: 'linux/amd64', version: '1.4.2',
             track: {how: 'github-release', repo: 'hexkit/hexkit'}, 'x-own': 7}],
    steps: [['sh', '{dir}/install.sh'], ['sh', '-c', "echo 'it is' done"]],
    verify: ['{dir}/bin/hexkit', '--version'],
    keyring: {maker: '-----BEGIN PGP PUBLIC KEY BLOCK-----'},
  },
  layout: {bin: ['bin'], tool: 'bin/hexkit', env: {HEXKIT_HOME: '', HEXKIT_MODE: '=fast'}},
  system: {apt: ['libmagic1'], dnf: ['file-libs']},
  verbs: {dump: {about: "A file's bytes as hex.", usage: 'FILE', run: ['{dir}/bin/hexkit', 'dump', '{args}']},
          report: {run: ['python3', '{dir}/verbs/report.py', '--out', '{dist}', '{args}'], 'x-note': 'kept'}},
  use: [{about: 'Dumps a file.', files: {'a.txt': 'hello\n', 'sub/b.txt': 'no newline at its end'}, run: ['hexkit', 'dump', 'a.txt'], expect: {stdout: '68 65 6c 6c 6f'}}],
  guidance: 'GUIDE.md',
  config: [{name: 'token', label: 'Token', kind: 'secret'}],
  'x-future': {anything: [1, 2, {three: null}]},
};
const AGENT = {
  name: 'kite', label: 'Kite', maker: 'Kite Labs', framework: '2.2', platforms: ['linux/amd64'],
  install: {steps: [['sh', '{dir}/install.sh']], verify: ['{dir}/bin/kite', '--version']},
  layout: {bin: ['bin'], tool: 'bin/kite'},
  agent: {name: 'Kite', product: 'Kite CLI', provider: 'Kite Labs', command: 'kite',
          briefing: {how: 'flag-file', flag: '--rules-file'},
          hooks: {file: '.kite/hooks/aerieos.json', shape: 'grouped', payload: 'snake',
                  events: {pre: 'PreToolUse', prompt: 'UserPromptSubmit', stop: 'Stop'}, tools: {shell: ['run_command'], edit: ['edit_file']}},
          env: {KITE_DISABLE_AUTOUPDATER: '1'}, respawn: ['--continue'],
          signin: {login: ['kite', 'login', '--device'], flow: {url: 'https://auth.kite.example/device', ends: 'exit'}},
          models: ['kite-1', 'kite-1-mini'], model_flag: '--model'},
};
const APP = {
  name: 'whoami', label: 'whoami', about: 'A tiny web server.', maker: 'Traefik Labs', format: 5, framework: '7.10',
  license: {label: 'MIT', url: 'https://github.com/traefik/whoami/blob/master/LICENSE'}, compose: 'compose.yml', port: 8089,
  fields: [{var: 'WHOAMI_NAME', kind: 'text', label: 'Its name', default: 'whoami', help: 'the name it answers with'},
           {var: 'MODE', kind: 'choice', label: 'Mode', choices: [{value: 'a', label: 'A'}]}],
  check: {how: 'http', port: 8089, path: '/health', status: [200, 401], within: 60},
  platforms: ['linux/amd64', 'linux/arm64'], topics: ['web'],
};
// Shapes the form cannot draw: each is left where it is, and marked held.
const ODD = {name: 'odd', platforms: ['linux/amd64', 'plan9/mips'], install: {steps: 'sh install.sh', verify: ['a\nb']}, terms: 'MIT',
             verbs: {x: {run: ['{dir}/x'], about: 7}}, layout: {env: {A: ['list']}}, format: '7'};

// ---- a manifest through the form and back ----
for (const [what, m, app] of [['a tool pack', TOOL, false], ['a toolchain', {...TOOL, kind: 'toolchain'}, false], ['a coding agent', AGENT, false],
                              ['a Docker app', APP, true], ['one with shapes the form does not draw', ODD, false], ['an empty one', {}, false]]){
  const st = pb.fromManifest(m, {app});
  ok(text(pb.toManifest(st)) === text(m), `${what} read into the form and written back is the same text, key for key and in its order`);
}
ok(pb.fromManifest(TOOL).kind === 'pack' && pb.fromManifest({...TOOL, kind: 'toolchain'}).kind === 'toolchain'
   && pb.fromManifest(AGENT).kind === 'agent' && pb.fromManifest(APP, {app: true}).kind === 'app', 'each manifest is read as the kind it is');
const odd = pb.fromManifest(ODD);
ok(['platforms', 'install.steps', 'install.verify', 'terms', 'verbs', 'layout.env', 'format'].every(p => odd.held.includes(p)) && !odd.held.includes('name'),
   `what the form cannot draw is held, and nothing else: ${odd.held.join(', ')}`);

// ---- one field typed over ----
{
  const st = pb.fromManifest(TOOL);
  st.form.about = '  A new line about it.  ';
  st.form['install.verify'] = `{dir}/bin/hexkit --say 'two words'`;
  st.form['install.fetch'][0].v.version = '1.5.0';
  st.form.verbs[1].v.about = 'A report.';
  st.form.verbs.push({v: {'*': 'strings', usage: 'FILE', about: '', run: '{dir}/bin/hexkit strings {args}'}});
  st.form.system.push({v: {k: 'pacman', v: 'file  libmagic'}});
  st.form.use[0].v.files = '== a.txt\nhello\nagain\n';
  const m = pb.toManifest(st);
  const want = JSON.parse(text(TOOL));
  want.about = 'A new line about it.';
  want.install.verify = ['{dir}/bin/hexkit', '--say', 'two words'];
  want.install.fetch[0].version = '1.5.0';
  want.verbs.report.about = 'A report.';
  want.verbs.strings = {usage: 'FILE', run: ['{dir}/bin/hexkit', 'strings', '{args}']};
  want.system.pacman = ['file', 'libmagic'];
  want.use[0].files = {'a.txt': 'hello\nagain\n'};
  ok(pb.same(m, want), 'a field typed over changes its own key and nothing else');
  ok(m.install.fetch[0]['x-own'] === 7 && m.install.fetch[0].track.how === 'github-release' && m.verbs.report['x-note'] === 'kept'
     && text(m['x-future']) === text(TOOL['x-future']) && text(m.config) === text(TOOL.config) && text(m.install.keyring) === text(TOOL.install.keyring),
     'the keys no field draws are still there: a row\'s own, a verb\'s own, and the manifest\'s');
  st.form.guidance = '';
  st.form['touches.hosts'] = '';
  const less = pb.toManifest(st);
  ok(!('guidance' in less) && !('touches' in less), 'a field emptied takes its key out, and the object that held nothing else with it');
}
{
  const st = pb.fromManifest(ODD);
  st.form.platforms = ['linux/amd64'];
  st.form['install.steps'] = 'sh x';
  ok(text(pb.toManifest(st)) === text(ODD), 'a held field is not written whatever the form holds for it');
}

// ---- a command's words ----
for (const words of [['sh', '{dir}/install.sh'], ['sh', '-c', "echo 'a b'  \"c\" \\ d"], ['a', '', 'b c'], ['--flag=x y', "it's"], ['{dir}/bin/x', '{args}']])
  ok(text(pb.cmdSplit(pb.cmdJoin(words))) === text(words), `a command's words as a line and back: ${text(words)}`);
ok(pb.cmdSplit(`sh -c "echo open`) === null && pb.cmdSplit(`it's`) === null, 'a line that leaves a quote open has no words');
ok(text(pb.cmdSplit(`sh -c "echo \\"hi\\"" 'a b'`)) === text(['sh', '-c', 'echo "hi"', 'a b']), 'quotes group a word, as a person types them');
{
  const files = {'main.go': 'package main\n\nfunc main(){}\n', 'empty': '', 'dir/x': 'no end'};
  const back = pb.filesSplit(pb.filesJoin(files));
  ok(!back.stray && !back.twice && text(back.files) === text({...files, 'dir/x': 'no end\n'}), 'files as one text and back, a last line given its end');
  ok(pb.filesSplit('stray\n== a\nx\n').stray && pb.filesSplit('== a\n== a\n').twice, 'text before the first name, and a name written twice, are said');
}

// ---- kinds ----
{
  const blank = pb.blank('pack');
  ok(text(pb.toManifest(blank)) === text(PB_TABLE.blank.tool), 'a blank form writes the format and the framework this build reads, and the two usual platforms');
  ok(pb.toManifest(pb.blank('toolchain')).kind === 'toolchain' && pb.toManifest(pb.blank('app')).compose === 'compose.yml', 'a blank toolchain says its kind, a blank app names its compose file');
  const st = pb.fromManifest(AGENT);
  const pack = pb.setKind(st, 'pack');
  ok(pack.kind === 'pack' && !('agent' in pb.toManifest(pack)) && pb.toManifest(pack).name === 'kite', 'a coding agent made a tool pack loses its agent block and nothing else');
  const tc = pb.setKind(pack, 'toolchain');
  ok(pb.toManifest(tc).kind === 'toolchain' && !('kind' in pb.toManifest(pb.setKind(tc, 'pack'))), 'a toolchain says its kind, and a tool pack leaves it out');
  const sk = pb.toManifest(pb.setKind(tc, 'skills')), back = pb.toManifest(pb.setKind(pb.setKind(tc, 'skills'), 'pack'));
  ok(sk.kind === 'skills' && sk.format === 8 && sk.framework === '8.11' && !('verbs' in sk) && back.format === 7 && /^7\./.test(back.framework),
     'a skills pack says the format that first knew its kind, and made a tool pack again says the builder\'s own');
  const app = pb.setKind(pb.fromManifest(TOOL), 'app');
  const am = pb.toManifest(app);
  ok(app.kind === 'app' && am.name === 'hexkit' && am.compose === 'compose.yml' && !('install' in am) && !('verbs' in am), 'a pack made an app carries what both manifests say and nothing of its install');
  ok(pb.fields('pack').some(d => d.path === 'verbs') && !pb.fields('agent').some(d => d.path === 'verbs') && pb.fields('agent').some(d => d.path === 'agent.command')
     && pb.fields('app').some(d => d.path === 'check.how'), 'each kind draws its own fields');
}

// ---- its own checks ----
{
  const none = pb.validate(pb.fromManifest(TOOL));
  ok(none.errors.length === 0 && none.files.length === 0, 'a whole pack has nothing said of its shape');
  const st = pb.blank('pack');
  const said = pb.validate(st).errors.join(' | ');
  ok(/name is missing/.test(said) && /verbs names at least one/.test(said) && !/platforms/.test(said), `a blank pack is told its name and a verb are missing: ${said}`);
  st.form.format = 'seven';
  st.form['install.verify'] = `sh -c "open`;
  st.files.push({path: '../x.sh', text: 'x'}, {path: 'bbtool.json', text: '{}'}, {path: 'a.sh', text: ''}, {path: 'a.sh', text: ''});
  const more = pb.validate(st);
  ok(/format is a whole number/.test(more.errors.join('|')) && /install.verify leaves a quote open/.test(more.errors.join('|')), 'a number that is none and an open quote are said');
  ok(more.files.length === 3 && /plain path/.test(more.files[0]) && /builder's own/.test(more.files[1]) && /named twice/.test(more.files[2]), `a script's path is held: ${more.files.join(' | ')}`);
  const app = pb.blank('app');
  ok(pb.validate(app).files.some(f => /compose.yml is empty/.test(f)) && pb.validate(app).errors.some(e => /port is missing/.test(e)), 'a blank app is told its compose file and its port are missing');
}

// ---- the zip ----
function unzip(bytes){
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), dec = new TextDecoder();
  const end = bytes.length - 22;
  if (v.getUint32(end, true) !== 0x06054b50) return null;
  const n = v.getUint16(end + 10, true);
  let at = v.getUint32(end + 16, true);
  const out = [];
  for (let i = 0; i < n; i++){
    if (v.getUint32(at, true) !== 0x02014b50) return null;
    const method = v.getUint16(at + 10, true), crc = v.getUint32(at + 16, true), size = v.getUint32(at + 24, true);
    const nameLen = v.getUint16(at + 28, true), local = v.getUint32(at + 42, true);
    const name = dec.decode(bytes.subarray(at + 46, at + 46 + nameLen));
    if (v.getUint32(local, true) !== 0x04034b50) return null;
    const from = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true);
    const data = bytes.subarray(from, from + size);
    out.push({name, method, crc, size, data, text: dec.decode(data)});
    at += 46 + nameLen + v.getUint16(at + 30, true) + v.getUint16(at + 32, true);
  }
  return out;
}
const ZIPPED = (() => {
  const st = pb.fromManifest(TOOL);
  st.files = [{path: 'install.sh', text: '#!/bin/sh\nset -eu\necho "café"\n'}, {path: 'verbs/report.py', text: ''}];
  return st;
})();
if (process.argv[2] === '--zip'){
  writeFileSync(process.argv[3], pb.zip(pb.toFiles(ZIPPED)));
  process.exit(0);
}
{
  ok(pb.crc32(new TextEncoder().encode('123456789')) === 0xCBF43926 && pb.crc32(new Uint8Array(0)) === 0, 'the CRC is the zip format\'s (its check value)');
  const files = pb.toFiles(ZIPPED), bytes = pb.zip(files), back = unzip(bytes);
  ok(back && back.length === 3 && back.map(e => e.name).join() === 'bbtool.json,install.sh,verbs/report.py', 'the zip holds the manifest first, then the scripts, at its top');
  ok(back && back.every((e, i) => e.method === 0 && e.text === files[i].text && e.crc === pb.crc32(e.data)), 'each entry is stored as it is, its text and its CRC read back');
  ok(back && text(JSON.parse(back[0].text)) === text(TOOL) && back[0].text.endsWith('}\n'), 'the manifest in the zip is the manifest');
  ok(text([...pb.zip(files)]) === text([...bytes]), 'the same files are the same bytes');
  const app = pb.fromManifest(APP, {app: true, compose: 'services:\n  whoami:\n    image: traefik/whoami:v1'});
  ok(pb.toFiles(app).map(f => f.path).join() === 'bbapp.json,compose.yml' && pb.toFiles(app)[1].text.endsWith(':v1\n'), 'an app is bbapp.json and compose.yml');
  ok(unzip(pb.zip([]))?.length === 0, 'a zip of nothing is still a zip');
}

// ---- the pointer ----
{
  const st = pb.fromManifest(TOOL);
  st.files = [{path: 'install.sh', text: '#!/bin/sh\n'}];
  ok(/waits for the repository/.test(pb.toPointer(st).error || ''), 'no pointer without a repository');
  st.where = {repository: 'https://github.com/you/hexkit-pack', path: '/packs/hexkit/', commit: 'abc'};
  ok(/full 40 characters/.test(pb.toPointer(st).error || ''), 'no pointer without the whole commit');
  st.where.commit = '0123456789abcdef0123456789abcdef01234567';
  const got = pb.toPointer(st), doc = JSON.parse(got.text);
  ok(!got.error && got.name === 'hexkit-pointer.json' && doc.aeriepack === 1 && doc.repository === 'https://github.com/you/hexkit-pack'
     && doc.path === 'packs/hexkit' && doc.commit === st.where.commit && text(doc.manifest) === text(TOOL),
     'the pointer names the repository, the folder and the commit, and carries the manifest as typed');
  ok(text(Object.keys(doc).slice(0, 5)) === text(['aeriepack', 'repository', 'path', 'commit', 'manifest']), 'its keys are the format\'s five, in their order, before the builder\'s own');
  const back = pb.fromPointer(got.text);
  ok(!back.error && back.state.kind === 'pack' && text(pb.toManifest(back.state)) === text(TOOL) && text(back.state.files) === text(st.files)
     && back.state.where.path === 'packs/hexkit' && pb.toPointer(back.state).text === got.text, 'a pointer read back is the same form, and writes the same pointer');
  const app = pb.fromManifest(APP, {app: true, compose: 'services: {}\n'});
  app.where = {...st.where};
  const ab = pb.fromPointer(pb.toPointer(app).text);
  ok(ab.state.kind === 'app' && ab.state.compose === 'services: {}\n' && ab.state.files.length === 0 && text(pb.toManifest(ab.state)) === text(APP), 'an app\'s pointer carries its compose file back');
  const bare = pb.fromPointer(text({aeriepack: 1, repository: 'https://github.com/you/x', commit: st.where.commit}));
  ok(!bare.error && bare.state.kind === 'pack' && text(pb.toManifest(bare.state)) === '{}', 'a pointer with no copy of the manifest opens an empty form at its address');
  for (const [bad, why] of [['{', /not JSON/], ['[]', /not a pointer file/], [text({aeriepack: 2, repository: 'x', commit: 'y'}), /not a pointer file/],
                            [text({aeriepack: 1, repository: ['x'], commit: 'y'}), /repository is text/], [text({aeriepack: 1, repository: 'x', commit: 'y', path: 3}), /path is text/],
                            [text({aeriepack: 1, repository: 'x', commit: 'y', manifest: 'no'}), /manifest is an object/], ['x'.repeat(PB_TABLE.pointer_max + 1), /up to 256 KB/]])
    ok(why.test(pb.fromPointer(bad).error || ''), `a file that is no pointer is refused in a sentence: ${pb.fromPointer(bad).error}`);
  const odd = pb.fromPointer(text({aeriepack: 1, repository: 'https://h/o/r', commit: 'c', manifest: {name: 'x', __proto__: {evil: 1}}, builder: {kind: 'nonsense', files: {'a.sh': 3, 'b.sh': 'ok'}}}));
  ok(!odd.error && odd.state.kind === 'pack' && text(odd.state.files) === text([{path: 'b.sh', text: 'ok'}]) && ({}).evil === undefined, 'what a pointer says beyond its shape is data: an unknown kind is read from the manifest, a file that is no text is passed over');
  st.files.push({path: 'big.sh', text: 'x'.repeat(PB_TABLE.pointer_max)});
  ok(/more than 256 KB/.test(pb.toPointer(st).error || ''), 'a pointer past its size is not written');
}

// ---- a file handed to the form ----
{
  const keep = pb.fromManifest(TOOL);
  keep.files = [{path: 'install.sh', text: 'x'}];
  keep.where.repository = 'https://github.com/you/x';
  const a = pb.readFile('bbtool.json', text(AGENT), keep);
  ok(a.what === 'manifest' && a.state.kind === 'agent' && a.state.files.length === 1 && a.state.where.repository === 'https://github.com/you/x', 'a bbtool.json dropped on the form fills it, the scripts and the address kept');
  ok(pb.readFile('bbapp.json', text(APP)).state.kind === 'app' && pb.readFile('whatever.json', text(APP)).state.kind === 'app' && pb.readFile('x.json', text(TOOL)).state.kind === 'pack', 'a bbapp.json is known by its name, or by what it carries');
  ok(pb.readFile('p.json', text({aeriepack: 1, repository: 'https://h/o/r', commit: 'c', manifest: TOOL})).what === 'pointer', 'a pointer is known by its mark');
  ok(/not JSON/.test(pb.readFile('notes.txt', 'hello').error) && /not a JSON object/.test(pb.readFile('a.json', '[1]').error), 'anything else is refused in a sentence');
}

// ---- the table ----
{
  const paths = [...PB_TABLE.tool, ...PB_TABLE.app].map(d => d.path);
  ok(new Set(PB_TABLE.tool.map(d => d.path)).size === PB_TABLE.tool.length && new Set(PB_TABLE.app.map(d => d.path)).size === PB_TABLE.app.length, 'no field is in the table twice');
  ok([...PB_TABLE.tool, ...PB_TABLE.app].every(d => PB_TABLE.groups.some(g => g.key === d.group) && d.label && d.type), `every one of the ${paths.length} fields has a label, a type and a group the form draws`);
  ok([...PB_TABLE.tool, ...PB_TABLE.app].filter(d => ['rows', 'named', 'list', 'map', 'lists'].includes(d.type)).every(d => d.add && Array.isArray(d.rows)), 'every field of rows says its rows and its Add');
}

// ---- the form's markup ----
// No browser here, so the form is mounted on a stand-in that keeps what was
// drawn: enough to hold that every kind's form is written whole, each field
// handed to the page's own form parts, and that a press on a row's Add, a
// kind and a typed value reach the state the core writes from.
{
  const esc = t => String(t).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const calls = {field: 0, box: 0, checks: []};
  const ui = {
    esc,
    field: (id, label, control, o = {}) => { calls.field++; return `<cell id="${id}" label="${esc(label)}">${control}${o.hint || ''}</cell>`; },
    box: ({groups = [], foot = [], state = ''}) => { calls.box++; return groups.map(g => `<group head="${esc(g.head)}">${g.fields.join('')}</group>`).join('') + state + foot.join(''); },
    check: async body => { calls.checks.push(body); return {ok: true, errors: [], gaps: [], unread: [], held: null}; },
  };
  const parts = {};
  const part = () => ({innerHTML: '', value: '', textContent: '', disabled: false, focus(){}});
  const host = {innerHTML: '', contains: () => true, querySelectorAll: () => [],
    querySelector: sel => { const k = /^\[data-(pb\w+)\]$/.exec(sel)?.[1]; return k ? (parts[k] ||= part()) : null; }};
  const drawnAs = () => (parts.pbform?.innerHTML || host.innerHTML) + (parts.pbrest?.innerHTML || '');
  const b = packBuilderMount(host, ui, pb.fromManifest(TOOL));
  const first = host.innerHTML;
  ok(calls.box === 2 && calls.field > 20 && !/undefined|\[object/.test(first), `the form is drawn whole through the page's two form parts (${calls.field} fields, ${calls.box} boxes)`);
  ok(pb.fields('pack').every(d => first.includes(`data-pb="${d.path}"`) || first.includes(`data-pbadd="${d.path}"`)), 'every field of a tool pack is on the form');
  ok(first.includes('data-pbtext') && first.includes('data-pbwhere="repository"') && first.includes('data-pbzip') && first.includes('data-pbpointer') && first.includes('data-pbopen'),
     'the manifest as text, where it lives, and the two downloads are on it');
  ok(first.includes('value="{dir}/bin/hexkit --version"') && first.includes('sh -c &quot;echo &#39;it is&#39; done&quot;') === false && first.includes('data-pbrm="verbs" data-pbrow="1"'),
     'a command is shown as a line, and each row has its Remove');
  ok(parts.pbzip.disabled === false && parts.pbpointer.disabled === true && /waits for the repository/.test(parts.pbwhy.textContent), 'the pointer is dead until its address is typed, the reason on its row');
  const press = ds => host.onclick({target: {closest: () => ({dataset: ds})}});
  const type = (ds, value, more = {}) => host.oninput({type: 'input', target: {dataset: ds, value, ...more}});
  press({pbadd: 'verbs'});
  ok(b.state().form.verbs.length === 3 && parts.pbform.innerHTML.includes('data-pbrm="verbs" data-pbrow="2"'), 'Add a verb draws another row');
  type({pb: 'verbs', pbrow: '2', pbsub: '*'}, 'strings');
  type({pb: 'verbs', pbrow: '2', pbsub: 'run'}, '{dir}/bin/hexkit strings {args}');
  type({pb: 'about'}, 'Typed.');
  type({pb: 'touches.root'}, '', {checked: true});
  const typed = pb.toManifest(b.state());
  ok(typed.about === 'Typed.' && typed.verbs.strings.run.length === 3 && typed.touches.root === true && JSON.parse(parts.pbtext.value).about === 'Typed.',
     'what is typed reaches the manifest, and the text beside the form');
  press({pbrm: 'verbs', pbrow: '2'});
  ok(!('strings' in pb.toManifest(b.state()).verbs), 'Remove takes a row out');
  type({pbtext: ''}, '{"name": "fromtext", "platforms": ["linux/amd64"], "x-kept": 1}');
  ok(b.state().form.name === 'fromtext' && pb.toManifest(b.state())['x-kept'] === 1 && parts.pbform.innerHTML.includes('value="fromtext"'), 'the manifest typed as text fills the form');
  type({pbtext: ''}, '{"name": ');
  ok(/not a JSON object yet/.test(parts.pbsaid.innerHTML) && b.state().form.name === 'fromtext' && parts.pbzip.disabled === true && /not JSON yet/.test(parts.pbwhy.textContent),
     'text that is not JSON yet is said, the form kept, the downloads dead with the reason on their row');
  type({pbwhere: 'repository'}, 'https://github.com/you/x');
  type({pbwhere: 'commit'}, '0123456789abcdef0123456789abcdef01234567');
  type({pb: 'name'}, 'fromform');
  ok(parts.pbpointer.disabled === false && parts.pbwhy.textContent === '' && JSON.parse(parts.pbtext.value).name === 'fromform', 'with the address and the commit typed, the pointer is live');
  for (const kind of ['toolchain', 'skills', 'agent', 'app', 'pack']){
    type({pbkind: ''}, kind);
    const html = host.innerHTML;
    ok(b.state().kind === kind && pb.fields(kind).every(d => html.includes(`data-pb="${d.path}"`) || html.includes(`data-pbadd="${d.path}"`)) && !/undefined|\[object/.test(html)
       && html.includes(kind === 'app' ? 'data-pbcompose' : 'data-pbfileadd'), `a ${kind}'s form is drawn whole`);
  }
  const heldForm = packBuilderMount(host, ui, pb.fromManifest(ODD));
  ok(/does not draw/.test(host.innerHTML) && host.innerHTML.includes('disabled') && heldForm.state().held.length === 7, 'a field the form cannot draw is dead, and says why on its row');
  await new Promise(r => setTimeout(r, 700));
  ok(calls.checks.length >= 1 && calls.checks.every(c => typeof c.text === 'string' && typeof c.kind === 'string' && 'compose' in c), 'the install\'s validator is asked a moment after the typing stops, with the manifest\'s text and its kind');
  // A blank form says nothing of what it lacks until it is worked on: the
  // first edit says it, and so does a press of a download; the reason a
  // download is dead stays on its row throughout.
  const alone = packBuilderMount(host, {...ui, check: undefined});
  const quiet = parts.pbsaid.innerHTML;
  ok(alone.edited() === false && !/hint bad/.test(quiet) && !/is missing/.test(quiet) && /Nothing is filled in yet/.test(quiet) && alone.state().kind === 'pack',
     `a blank form shows no missing line before anything is typed (${quiet.replace(/<[^>]+>/g, ' ').trim()})`);
  ok(parts.pbpointer.disabled === true && /waits for the repository/.test(parts.pbwhy.textContent), '...and its dead download still says why on its row');
  type({pbkind: ''}, 'app');
  ok(alone.edited() === false && !/hint bad/.test(parts.pbsaid.innerHTML), 'another kind picked is no edit: a blank app says nothing in red either');
  type({pbkind: ''}, 'pack');
  type({pb: 'label'}, 'Hex kit');
  ok(alone.edited() === true && /hint bad[^>]*>name is missing/.test(parts.pbsaid.innerHTML) && /checked fully when you add it to an install/.test(parts.pbsaid.innerHTML),
     'the first edit says what is missing, and, with no install behind it, that its checks are of shape and where the whole check is');
  let handed = '';
  const pressed = packBuilderMount(host, {...ui, check: undefined, save: name => { handed = name; }});
  ok(!/is missing/.test(parts.pbsaid.innerHTML) && parts.pbzip.disabled === false, 'a blank form\'s files download is live');
  host.onclick({target: {closest: () => ({dataset: {pbzip: ''}})}});
  ok(pressed.edited() === true && handed === 'pack.zip' && /hint bad[^>]*>name is missing/.test(parts.pbsaid.innerHTML), 'a press of a download says what the files it hands over still lack');
  const kept = packBuilderMount(host, {...ui, check: undefined}, pressed.state(), pressed.edited());
  ok(kept.edited() === true && /is missing/.test(parts.pbsaid.innerHTML), 'opened again on what it held, a form that was worked on still says it');
  ok(packBuilderMount(host, {...ui, check: undefined}, pb.blank('pack'), false).edited() === false && !/is missing/.test(parts.pbsaid.innerHTML), '...and one that was not is still quiet');
  // With an install behind it, its validator's refusals wait for the first edit too.
  const refusing = {...ui, check: async () => ({ok: false, errors: ['name is 2 to 40 lower-case letters'], gaps: [], unread: [], held: null})};
  packBuilderMount(host, refusing);
  await new Promise(r => setTimeout(r, 700));
  ok(!/hint bad/.test(parts.pbsaid.innerHTML), 'the validator\'s answer for a blank form is not shown in red before an edit');
  type({pb: 'label'}, 'Hex kit');
  await new Promise(r => setTimeout(r, 700));
  ok(/hint bad[^>]*>name is 2 to 40/.test(parts.pbsaid.innerHTML), '...and is from the first edit');
}

console.log(failed ? `\n${failed} failed` : '\nall passed');
process.exit(failed ? 1 : 0);
