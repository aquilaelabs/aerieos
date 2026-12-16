// The pack builder: one form that writes a pack's manifest, for a toolchain,
// a tool pack, a coding agent or a Docker app, and the two things a
// developer takes away from it. The pack's own files (bbtool.json, or
// bbapp.json with its compose.yml, and the scripts typed here) are a zip to
// put in a repository of their own; the pointer is one small JSON file that
// says where that repository is and at which commit, with a copy of what
// was typed so the form can be opened again. Nothing the builder writes is
// installed from here: an install takes a pack from its repository alone.
//
// The same file serves the dashboard and the public website, so it reaches
// for nothing of either. It is three declarations:
//
//   PB_TABLE                     the form's fields as data, held to the pack
//                                format's own table of keys by a unit test
//                                (unit/test_packbuilder.py), so a key the
//                                format gains is a failure there until it is
//                                a field here or named as left to hand editing
//   packBuilder()                the core: plain objects and strings in and
//                                out, no document and no network
//   packBuilderMount(host, ui)   the form drawn into `host` with the page's
//                                own form helpers, handed in as `ui`; what a
//                                form lacks is said once it was worked on
//
// What `ui` carries:
//   field(id, label, control, {help, hint, wide, short})   one labeled cell
//   box({groups, foot, state})                             the form around them
//   esc(text)                                              text made safe in markup
//   draw(el, html)      optional: how the page writes markup (innerHTML without it)
//   help(text)          optional: the page's help mark, for a tick's label
//   check({kind, text, compose})   optional: the install's own validator,
//                       answering {ok, errors, gaps, unread, held}; a page
//                       with no install behind it leaves it out, and the
//                       form says its checks are of shape alone
//   save(name, data, type)   optional: how a file is handed over (a download
//                       link without it)
//
// A classic script beside index.html: pure declarations, nothing runs at load.

"use strict";

// The table between the two marks is JSON as written, which the unit test
// reads as text. `tool` is a bbtool.json's fields and `app` a bbapp.json's,
// each {path, type, label, group} with what its type needs; `hand` names
// the keys of the format this form does not draw, each a path or the head
// of one, edited in the manifest's text; `auto` the ones the form writes by
// itself. A type is one of
//   text, area, int, bool, choice     one value
//   checks                            a list picked from `choices`
//   words, ints                       a list typed on one line
//   cmd, cmds                         one command's words, or a command a line
//   map, lists                        an object of the manifest's own keys
//   files                             an object of file names to their text
//   list, rows, named                 rows of `rows`, a named one keyed by "*"
// PB-TABLE-BEGIN
const PB_TABLE = {
  "format": 7,
  "framework": "7.11",
  "pointer": 1,
  "pointer_max": 262144,
  "kinds": [["toolchain", "Toolchain"], ["pack", "Tool pack"], ["skills", "Skills pack"], ["agent", "Agent"], ["app", "Docker app"]],
  "groups": [
    {"key": "what", "head": "What it is"},
    {"key": "under", "head": "What it is under"},
    {"key": "fetch", "head": "Its downloads", "says": "each file the install takes from its maker, held to its sha256 before any step runs"},
    {"key": "install", "head": "Its install"},
    {"key": "layout", "head": "Where it lands"},
    {"key": "verbs", "head": "Its verbs", "says": "the commands a session calls as aerie tool NAME VERB"},
    {"key": "use", "head": "Showing that it works", "says": "one to four real uses of the tool, each run in an empty folder after the install"},
    {"key": "skills", "head": "Its agent skills", "says": "the folders it carries that each hold a SKILL.md: a session on a space with the pack switched on finds them among its agent's own"},
    {"key": "agent", "head": "The coding agent", "says": "what a simple agent needs; its sign-in, its launch words and a hook protocol of its own are edited as text"},
    {"key": "panel", "head": "What it asks for", "says": "the fields New container draws as the app's panel"},
    {"key": "check", "head": "How to tell it is working"}
  ],
  "tool": [
    {"path": "name", "type": "text", "label": "Name", "group": "what", "required": true, "ph": "hexkit", "help": "2 to 40 of a-z, 0-9 and -, starting with a letter: the word after aerie tool"},
    {"path": "label", "type": "text", "label": "Label", "group": "what", "ph": "Hex kit", "help": "what its card says"},
    {"path": "about", "type": "text", "label": "About", "group": "what", "wide": true, "ph": "Looks inside binaries: dumps, strings, headers.", "help": "what it is, in a line"},
    {"path": "maker", "type": "text", "label": "Maker", "group": "what", "ph": "Hexkit Project", "help": "the organization or the person the tool itself is by, not who wrote the pack"},
    {"path": "icon", "type": "text", "label": "Icon", "group": "what", "ph": "icon.svg", "help": "optional: a PNG, WebP or SVG file in the repository, up to 64 KB"},
    {"path": "platforms", "type": "checks", "label": "Platforms", "group": "what", "wide": true, "required": true, "choices": ["linux/amd64", "linux/arm64", "linux/*", "darwin/amd64", "darwin/arm64", "darwin/*"], "help": "where it works"},
    {"path": "format", "type": "int", "label": "Pack format", "group": "what", "short": true, "help": "the number of the newest thing it uses that an older AerieOS could not run"},
    {"path": "framework", "type": "text", "label": "Framework", "group": "what", "short": true, "help": "the framework's version the manifest is written for, as 7.10"},
    {"path": "works_with", "type": "words", "label": "Works with", "group": "what", "ph": "0.9 0.10", "help": "optional: the AerieOS release lines it works with; none named is every one"},
    {"path": "guidance", "type": "text", "label": "Guidance", "group": "what", "ph": "GUIDE.md", "help": "optional: a Markdown file in the repository telling a session when and how to use it"},
    {"path": "terms", "type": "rows", "label": "Licenses and agreements", "group": "under", "one": "License", "add": "Add a license or an agreement", "rows": [
      {"key": "label", "type": "text", "label": "its name", "ph": "MIT"},
      {"key": "url", "type": "text", "label": "a link to its text", "ph": "https://opensource.org/license/mit", "wide": true},
      {"key": "accept", "type": "bool", "label": "Installing asks the person to accept it"}]},
    {"path": "credits", "type": "list", "label": "Credits", "group": "under", "add": "Add a credit", "help": "optional: each tool the pack carries and who it is by", "rows": [
      {"key": "name", "type": "text", "label": "the tool"},
      {"key": "maker", "type": "text", "label": "who it is by"}]},
    {"path": "touches.hosts", "type": "words", "label": "Hosts its install fetches from", "group": "under", "ph": "github.com objects.githubusercontent.com", "help": "up to 16 host names; the hosts of its downloads are added by themselves"},
    {"path": "touches.root", "type": "bool", "label": "It needs root on the node to install", "group": "under", "help": "an administrator alone adds such a pack"},
    {"path": "install.fetch", "type": "rows", "label": "Downloads", "group": "fetch", "one": "Download", "add": "Add a download", "rows": [
      {"key": "url", "type": "text", "label": "its address", "ph": "https://github.com/hexkit/hexkit/releases/download/v1.4.2/hexkit-linux-amd64.tar.gz", "wide": true},
      {"key": "sha256", "type": "text", "label": "the sha256 of what it answers", "ph": "64 hex digits", "wide": true},
      {"key": "to", "type": "text", "label": "kept in the pack as", "ph": "dl/hexkit.tgz"},
      {"key": "platform", "type": "text", "label": "for the platform", "ph": "linux/amd64", "help": "left empty, every platform takes it"},
      {"key": "version", "type": "text", "label": "the version it is", "ph": "1.4.2"}]},
    {"path": "install.online", "type": "text", "label": "Its installer keeps the network because", "group": "install", "wide": true, "help": "optional: one sentence saying what a pinned installer downloads by itself; left empty, the steps run with no network once downloads are declared"},
    {"path": "install.steps", "type": "cmds", "label": "Install steps", "group": "install", "wide": true, "lines": 4, "ph": "sh {dir}/install.sh", "help": "a command a line, run after the downloads are in place; {dir} is the pack's directory"},
    {"path": "install.verify", "type": "cmd", "label": "Verify", "group": "install", "wide": true, "ph": "{dir}/bin/hexkit --version", "help": "one command that must succeed for the install to count"},
    {"path": "install.local_disk", "type": "text", "label": "It cannot run from a network share because", "group": "install", "wide": true, "help": "optional, and most tools never need it: one sentence"},
    {"path": "system", "type": "lists", "label": "System packages", "group": "install", "add": "Add a package manager", "keys": ["apt", "dnf", "pacman", "zypper", "apk"], "help": "what the node needs first, in each package manager's own names", "rows": [
      {"key": "k", "type": "text", "label": "apt, dnf, pacman, zypper or apk"},
      {"key": "v", "type": "text", "label": "its packages, a space between them"}]},
    {"path": "layout.bin", "type": "words", "label": "Directories put on PATH", "group": "layout", "ph": "bin"},
    {"path": "layout.tool", "type": "text", "label": "The file that means it is installed", "group": "layout", "ph": "bin/hexkit"},
    {"path": "layout.env", "type": "map", "label": "Variables it sets", "group": "layout", "add": "Add a variable", "help": "each a path inside the pack, or =VALUE", "rows": [
      {"key": "k", "type": "text", "label": "NAME"},
      {"key": "v", "type": "text", "label": "a path inside the pack, or =VALUE"}]},
    {"path": "verbs", "type": "named", "label": "Verbs", "group": "verbs", "kinds": ["toolchain", "pack"], "one": "Verb", "add": "Add a verb", "rows": [
      {"key": "*", "type": "text", "label": "its name", "ph": "dump"},
      {"key": "usage", "type": "text", "label": "its arguments, as help shows them", "ph": "FILE"},
      {"key": "about", "type": "text", "label": "what it does", "wide": true, "ph": "A file's bytes as hex."},
      {"key": "run", "type": "cmd", "label": "the words it runs", "wide": true, "ph": "{dir}/bin/hexkit dump {args}", "help": "a file inside the pack first; {args} is what the session typed after the verb"}]},
    {"path": "use", "type": "rows", "label": "Uses", "group": "use", "kinds": ["toolchain", "pack"], "one": "Use", "add": "Add a use", "rows": [
      {"key": "about", "type": "text", "label": "what it shows, in a sentence", "wide": true, "ph": "Compiles and runs a program."},
      {"key": "run", "type": "cmd", "label": "the command", "wide": true, "ph": "go run main.go", "help": "the words of one command, never a line a shell reads"},
      {"key": "files", "type": "files", "label": "the files it starts from", "wide": true, "lines": 6, "ph": "== main.go\npackage main\n...", "help": "optional: each file starts with a line of == and its name, its text under it"},
      {"key": "expect.stdout", "type": "text", "label": "what it prints", "wide": true, "ph": "42", "help": "optional: what the command's output must equal"}]},
    {"path": "skills", "type": "rows", "label": "Skills", "group": "skills", "kinds": ["toolchain", "pack", "skills"], "one": "Skill", "add": "Add a skill", "rows": [
      {"key": "name", "type": "text", "label": "its name", "ph": "hex-reading", "help": "lowercase letters, digits and hyphens: the name a session calls it by, and its folder's name"},
      {"key": "path", "type": "text", "label": "its folder inside the pack", "ph": "skills/hex-reading", "help": "the folder that holds its SKILL.md, ending in its name"},
      {"key": "about", "type": "text", "label": "what it is for, in a line", "wide": true, "ph": "How to read a hex dump and find a file's type."},
      {"key": "note", "type": "text", "label": "a note on using it on AerieOS", "wide": true, "ph": "Tickets are the space's roadmap: aerie roadmap add.", "help": "optional: put at the head of the copy a session reads, marked as the pack's and not the skill's own words"}]},
    {"path": "agent.name", "type": "text", "label": "The agent's name", "group": "agent", "kinds": ["agent"], "required": true, "ph": "Kite"},
    {"path": "agent.product", "type": "text", "label": "Its product", "group": "agent", "kinds": ["agent"], "required": true, "ph": "Kite CLI"},
    {"path": "agent.provider", "type": "text", "label": "Whose account signs in", "group": "agent", "kinds": ["agent"], "ph": "Kite Labs"},
    {"path": "agent.command", "type": "text", "label": "The command a session runs", "group": "agent", "kinds": ["agent"], "required": true, "ph": "kite"},
    {"path": "agent.models", "type": "words", "label": "Its models", "group": "agent", "kinds": ["agent"], "ph": "kite-1 kite-1-mini"},
    {"path": "agent.model_flag", "type": "text", "label": "The flag that picks a model", "group": "agent", "kinds": ["agent"], "ph": "--model"},
    {"path": "agent.respawn", "type": "words", "label": "The words that continue a conversation", "group": "agent", "kinds": ["agent"], "ph": "--continue"},
    {"path": "agent.briefing.how", "type": "choice", "label": "How it is handed the briefing", "group": "agent", "kinds": ["agent"], "choices": ["flag-text", "flag-file", "env-file", "hook", "none"], "none": "not said"},
    {"path": "agent.briefing.flag", "type": "text", "label": "The briefing's flag", "group": "agent", "kinds": ["agent"], "ph": "--rules-file"},
    {"path": "agent.briefing.env", "type": "text", "label": "The briefing's variable", "group": "agent", "kinds": ["agent"], "ph": "KITE_RULES_FILE"},
    {"path": "agent.hooks.file", "type": "text", "label": "Its hooks file", "group": "agent", "kinds": ["agent"], "wide": true, "ph": ".kite/hooks/aerieos.json", "help": "where its hooks are written, under the session's home"},
    {"path": "agent.hooks.shape", "type": "choice", "label": "The shape of its hooks", "group": "agent", "kinds": ["agent"], "choices": ["grouped", "flat"], "none": "not said"},
    {"path": "agent.hooks.events.pre", "type": "text", "label": "Its event before a tool", "group": "agent", "kinds": ["agent"], "ph": "PreToolUse", "help": "the guards are not optional: an agent names all three events"},
    {"path": "agent.hooks.events.prompt", "type": "text", "label": "Its event on a prompt", "group": "agent", "kinds": ["agent"], "ph": "UserPromptSubmit"},
    {"path": "agent.hooks.events.stop", "type": "text", "label": "Its event at the end of a turn", "group": "agent", "kinds": ["agent"], "ph": "Stop"},
    {"path": "agent.hooks.tools.shell", "type": "words", "label": "Its tools that run a command", "group": "agent", "kinds": ["agent"], "ph": "run_command"},
    {"path": "agent.hooks.tools.edit", "type": "words", "label": "Its tools that edit a file", "group": "agent", "kinds": ["agent"], "ph": "edit_file"},
    {"path": "agent.env", "type": "map", "label": "Variables its sessions run with", "group": "agent", "kinds": ["agent"], "add": "Add a variable", "rows": [
      {"key": "k", "type": "text", "label": "NAME"},
      {"key": "v", "type": "text", "label": "its value"}]}
  ],
  "app": [
    {"path": "name", "type": "text", "label": "Id", "group": "what", "required": true, "ph": "whoami", "help": "its name as a container and in the address: lower-case letters, digits and dashes"},
    {"path": "label", "type": "text", "label": "Name", "group": "what", "ph": "whoami", "help": "what its card says"},
    {"path": "about", "type": "text", "label": "About", "group": "what", "wide": true, "help": "what it is, in a line of up to 200 characters"},
    {"path": "maker", "type": "text", "label": "Maker", "group": "what", "ph": "Traefik Labs", "help": "the organization or the person the app itself is by"},
    {"path": "icon", "type": "text", "label": "Icon", "group": "what", "ph": "icon.svg", "help": "optional: a PNG, WebP or SVG file in its folder"},
    {"path": "port", "type": "int", "label": "Port", "group": "what", "short": true, "required": true, "ph": "8080", "help": "the port it answers on; New container offers it, and a person can pick another"},
    {"path": "platforms", "type": "checks", "label": "Platforms", "group": "what", "wide": true, "choices": ["linux/amd64", "linux/arm64", "linux/*", "darwin/amd64", "darwin/arm64", "darwin/*"], "help": "where its images run"},
    {"path": "format", "type": "int", "label": "Pack format", "group": "what", "short": true, "help": "from 5, every image is named by its digest"},
    {"path": "framework", "type": "text", "label": "Framework", "group": "what", "short": true, "help": "the framework's version the manifest is written for, as 7.10"},
    {"path": "network", "type": "choice", "label": "Its network", "group": "what", "choices": ["host"], "none": "its own, with its ports published", "words": {"host": "the machine's own (host)"}},
    {"path": "going", "type": "text", "label": "It is going, and what replaces it", "group": "what", "wide": true, "help": "optional: one line, for an app being replaced"},
    {"path": "license.label", "type": "text", "label": "Its license", "group": "under", "ph": "MIT (traefik/whoami)"},
    {"path": "license.url", "type": "text", "label": "A link to the license's text", "group": "under", "wide": true, "ph": "https://github.com/traefik/whoami/blob/master/LICENSE"},
    {"path": "fields", "type": "rows", "label": "Fields", "group": "panel", "one": "Field", "add": "Add a field", "rows": [
      {"key": "var", "type": "text", "label": "the variable it fills", "ph": "WHOAMI_NAME"},
      {"key": "kind", "type": "choice", "label": "its kind", "choices": ["folder", "port", "text", "secret", "choice", "switch", "router"], "none": "not said"},
      {"key": "label", "type": "text", "label": "what the panel calls it", "ph": "Its name"},
      {"key": "default", "type": "text", "label": "its default"},
      {"key": "example", "type": "text", "label": "an example"},
      {"key": "help", "type": "text", "label": "a line of help", "wide": true},
      {"key": "required", "type": "bool", "label": "It must be filled in"}]},
    {"path": "check.how", "type": "choice", "label": "How it is asked", "group": "check", "choices": ["http", "tcp", "none"], "none": "not said", "words": {"http": "a GET answers (http)", "tcp": "its port takes a connection (tcp)", "none": "it answers on no port (none)"}},
    {"path": "check.port", "type": "int", "label": "On the port", "group": "check", "short": true, "ph": "8080"},
    {"path": "check.path", "type": "text", "label": "The path asked for", "group": "check", "ph": "/health"},
    {"path": "check.status", "type": "ints", "label": "The statuses that mean it is working", "group": "check", "ph": "200, 401"},
    {"path": "check.within", "type": "int", "label": "Seconds it may take to answer", "group": "check", "short": true, "ph": "120"},
    {"path": "check.says", "type": "text", "label": "Why nothing of it can be asked", "group": "check", "wide": true, "help": "for an app that answers on no port: one sentence"}
  ],
  "auto": ["kind"],
  "hand": [
    "tier", "notes", "config", "shipped", "service", "images",
    "install.keyring", "install.lock", "install.fetch[].signed", "install.fetch[].track", "install.fetch[].found",
    "agent.launch", "agent.first_prompt", "agent.signin", "agent.allow", "agent.transcripts",
    "agent.hooks.document", "agent.hooks.payload", "agent.hooks.answers", "agent.hooks.matchers", "agent.hooks.log", "agent.hooks.background",
    "agent.hooks.events.recall", "agent.hooks.events.asking", "agent.hooks.events.start", "agent.hooks.tools.grep",
    "agent.hooks.plan", "agent.hooks.prompt_fires", "agent.hooks.home_env", "agent.hooks.home", "agent.hooks.keep",
    "agent.efforts", "agent.model_from", "agent.state_from", "agent.title", "agent.pasted", "agent.log", "agent.page", "agent.mcp", "agent.plugins", "agent.skills"
  ],
  "blank": {
    "tool": {"platforms": ["linux/amd64", "linux/arm64"], "format": 7, "framework": "7.11"},
    "app": {"platforms": ["linux/amd64", "linux/arm64"], "format": 7, "framework": "7.11", "compose": "compose.yml"}
  },
  "skillsSays": {"format": 8, "framework": "8.11"},
  "carried": ["name", "label", "about", "maker", "icon", "platforms", "format", "framework"]
};
// PB-TABLE-END

// The builder's core. Everything it answers is a plain object, a string or
// bytes, and a state is plain data too:
//   {kind, base, form, held, files, compose, where}
// `base` is the manifest as it was read (or the blank one), `form` what the
// fields hold by their paths, `held` the paths whose value the form cannot
// draw and so leaves alone, `files` the scripts typed here as rows,
// `compose` an app's compose file, and `where` the repository, the folder
// and the commit the pointer names. A field that was not touched is written
// back exactly as it was read, and a key no field draws is never touched.
function packBuilder(){
  const T = PB_TABLE;
  const isObj = v => v !== null && typeof v === "object" && !Array.isArray(v);
  const clone = v => v === undefined ? undefined : JSON.parse(JSON.stringify(v));
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  // A value as text that two equal values share, whatever order their keys were written in.
  const canon = v => Array.isArray(v) ? `[${v.map(canon).join(",")}]`
    : isObj(v) ? `{${Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k])).join(",")}}`
    : JSON.stringify(v === undefined ? null : v);
  const same = (a, b) => canon(a) === canon(b);
  const getAt = (o, path) => path.split(".").reduce((v, k) => isObj(v) && has(v, k) ? v[k] : undefined, o);
  const setAt = (o, path, val) => {
    const ks = path.split(".");
    let at = o;
    for (const k of ks.slice(0, -1)){
      if (!isObj(at[k]) || !has(at, k)) at[k] = {};
      at = at[k];
    }
    at[ks[ks.length - 1]] = val;
  };
  // A key taken out, and each object above it that this left empty.
  const delAt = (o, path) => {
    const ks = path.split("."), chain = [o];
    for (const k of ks.slice(0, -1)){
      const next = chain[chain.length - 1][k];
      if (!isObj(next)) return;
      chain.push(next);
    }
    if (!has(chain[chain.length - 1], ks[ks.length - 1])) return;
    delete chain[chain.length - 1][ks[ks.length - 1]];
    for (let i = chain.length - 1; i > 0 && !Object.keys(chain[i]).length; i--) delete chain[i - 1][ks[i - 1]];
  };

  // ---- a command's words on one line ----
  // A command is a list of words, never a line a shell reads; the form
  // shows one as a line, a word that holds a space written in quotes.
  // cmdSplit answers the words, or null where a quote is left open.
  function cmdSplit(line){
    const out = [];
    let cur = "", open = false, q = "";
    for (let i = 0; i < line.length; i++){
      const c = line[i];
      if (q === "'"){ if (c === "'") q = ""; else cur += c; }
      else if (q === '"'){
        if (c === '"') q = "";
        else if (c === "\\" && i + 1 < line.length && (line[i + 1] === '"' || line[i + 1] === "\\")) cur += line[++i];
        else cur += c;
      }
      else if (c === "'" || c === '"'){ q = c; open = true; }
      else if (c === "\\" && i + 1 < line.length){ cur += line[++i]; open = true; }
      else if (c === " " || c === "\t"){ if (open || cur){ out.push(cur); cur = ""; open = false; } }
      else cur += c;
    }
    if (q) return null;
    if (open || cur) out.push(cur);
    return out;
  }
  function cmdJoin(words){
    return words.map(w => /^[A-Za-z0-9_@%+=:,.\/{}-]+$/.test(w) ? w : "'" + w.replace(/'/g, "'\\''") + "'").join(" ");
  }

  // ---- files as one text ----
  // An object of file names to their text, typed as one text: each file
  // starts with a line of == and its name, its text under it.
  const FILE_MARK = /^== (.+)$/;
  function filesJoin(o){
    return Object.entries(o).map(([k, t]) => `== ${k}\n${t}${t === "" || t.endsWith("\n") ? "" : "\n"}`).join("");
  }
  // {files, stray}: stray is whether text stood before the first name.
  function filesSplit(text){
    const lines = String(text).split("\n");
    if (lines.length && lines[lines.length - 1] === "") lines.pop();
    const got = [];
    let stray = false;
    for (const l of lines){
      const m = FILE_MARK.exec(l);
      if (m) got.push([m[1].trim(), []]);
      else if (got.length) got[got.length - 1][1].push(l);
      else if (l.trim()) stray = true;
    }
    return {files: Object.fromEntries(got.map(([k, ls]) => [k, ls.length ? ls.join("\n") + "\n" : ""])), stray,
            twice: got.length !== new Set(got.map(g => g[0])).size};
  }

  // ---- a value between the manifest and the form ----
  const oneLine = s => typeof s === "string" && !/[\r\n]/.test(s);
  const oneWord = s => typeof s === "string" && /^\S+$/.test(s);
  const ROWS = ["rows", "named", "list", "map", "lists"];
  const blankOf = d => d.type === "bool" ? false : d.type === "checks" || ROWS.includes(d.type) ? [] : "";
  const blankRow = d => ({v: Object.fromEntries(d.rows.map(s => [s.key, blankOf(s)]))});
  // A manifest's value as the form holds it, or undefined where the form
  // cannot draw it (another type, a word with a line break in it).
  function lift(d, v){
    switch (d.type){
      case "text": return oneLine(v) ? v : undefined;
      case "area": return typeof v === "string" ? v : undefined;
      case "int": return Number.isInteger(v) ? String(v) : undefined;
      case "bool": return typeof v === "boolean" ? v : undefined;
      case "choice": return typeof v === "string" && d.choices.includes(v) ? v : undefined;
      case "checks": return Array.isArray(v) && v.every(x => d.choices.includes(x)) ? d.choices.filter(c => v.includes(c)) : undefined;
      case "words": return Array.isArray(v) && v.every(oneWord) ? v.join(" ") : undefined;
      case "ints": return Array.isArray(v) && v.every(Number.isInteger) ? v.join(", ") : undefined;
      case "cmd": return Array.isArray(v) && v.every(oneLine) ? cmdJoin(v) : undefined;
      case "cmds": return Array.isArray(v) && v.every(c => Array.isArray(c) && c.length && c.every(oneLine)) ? v.map(cmdJoin).join("\n") : undefined;
      case "files": return isObj(v) && Object.entries(v).every(([k, t]) => oneLine(k) && k.trim() === k && k && typeof t === "string"
        && !t.split("\n").some(l => FILE_MARK.test(l))) ? filesJoin(v) : undefined;
      case "map": return isObj(v) && Object.values(v).every(oneLine) ? Object.entries(v).map(([k, x]) => ({v: {k, v: x}})) : undefined;
      case "lists": return isObj(v) && Object.values(v).every(x => Array.isArray(x) && x.every(oneWord))
        ? Object.entries(v).map(([k, x]) => ({v: {k, v: x.join(" ")}})) : undefined;
      case "rows": case "list": {
        if (!Array.isArray(v) || !v.every(isObj)) return undefined;
        const rows = v.map(r => liftRow(d, r));
        return rows.includes(undefined) ? undefined : rows;
      }
      case "named": {
        if (!isObj(v) || !Object.values(v).every(isObj)) return undefined;
        const rows = Object.entries(v).map(([k, r]) => liftRow(d, r, k));
        return rows.includes(undefined) ? undefined : rows;
      }
      default: return undefined;
    }
  }
  function liftRow(d, r, name){
    const v = {};
    for (const s of d.rows){
      if (s.key === "*"){ v["*"] = name; continue; }
      const x = getAt(r, s.key);
      const f = x === undefined ? blankOf(s) : lift(s, x);
      if (f === undefined) return undefined;
      v[s.key] = f;
    }
    return {v, was: r};
  }
  const whole = t => /^-?\d{1,15}$/.test(t) ? Number(t) : t;
  // What the form holds as the manifest's value, or undefined for nothing.
  // A number that is none and a command with a quote left open are written
  // as typed, for the validator to refuse in its own words.
  function lower(d, f){
    switch (d.type){
      case "text": return String(f).trim() || undefined;
      case "area": return f === "" ? undefined : String(f);
      case "int": { const t = String(f).trim(); return t === "" ? undefined : whole(t); }
      case "bool": return f ? true : undefined;
      case "choice": return f || undefined;
      case "checks": return f.length ? f.slice() : undefined;
      case "words": { const w = String(f).split(/\s+/).filter(Boolean); return w.length ? w : undefined; }
      case "ints": { const w = String(f).split(/[\s,]+/).filter(Boolean); return w.length ? w.map(whole) : undefined; }
      case "cmd": { const w = cmdSplit(String(f)); return w === null ? String(f) : w.length ? w : undefined; }
      case "cmds": {
        const ls = String(f).split("\n").filter(l => l.trim());
        return ls.length ? ls.map(l => { const w = cmdSplit(l); return w === null ? l : w; }) : undefined;
      }
      case "files": { const got = filesSplit(f).files; return Object.keys(got).length ? got : undefined; }
      case "map": { const e = f.filter(r => r.v.k.trim()).map(r => [r.v.k.trim(), String(r.v.v)]); return e.length ? Object.fromEntries(e) : undefined; }
      case "lists": {
        const e = f.filter(r => r.v.k.trim()).map(r => [r.v.k.trim(), String(r.v.v).split(/\s+/).filter(Boolean)]);
        return e.length ? Object.fromEntries(e) : undefined;
      }
      case "rows": case "list": { const out = f.map(r => lowerRow(d, r)).filter(r => r !== undefined); return out.length ? out : undefined; }
      case "named": {
        const e = f.filter(r => String(r.v["*"]).trim()).map(r => [String(r.v["*"]).trim(), lowerRow(d, r) || {}]);
        return e.length ? Object.fromEntries(e) : undefined;
      }
      default: return undefined;
    }
  }
  // A row as its object: the keys no field draws as they were, a field that
  // was not touched as it was written.
  function lowerRow(d, row){
    const out = clone(row.was) || {};
    for (const s of d.rows){
      if (s.key === "*") continue;
      const was = row.was === undefined ? undefined : getAt(row.was, s.key);
      if (was !== undefined && same(lift(s, was), row.v[s.key])) continue;
      const v = lower(s, row.v[s.key]);
      if (v === undefined) delAt(out, s.key); else setAt(out, s.key, v);
    }
    return Object.keys(out).length ? out : undefined;
  }

  // ---- the fields, and a state ----
  const isApp = kind => kind === "app";
  // The fields a kind's form draws, in the table's order.
  function fields(kind){
    return isApp(kind) ? T.app : T.tool.filter(d => !d.kinds || d.kinds.includes(kind));
  }
  // What a manifest is: `app` is the caller's word that it is a bbapp.json.
  function kindOf(m, app){
    if (app) return "app";
    return isObj(m) && isObj(m.agent) ? "agent" : isObj(m) && SAID_KINDS.includes(m.kind) ? m.kind : "pack";
  }
  // The kinds a manifest says in its own `kind` word, where a tool pack says none.
  const SAID_KINDS = ["toolchain", "skills"];
  function fromManifest(m, {kind = "", app = false, files = [], compose = "", where = null} = {}){
    const base = isObj(m) ? clone(m) : {};
    const st = {kind: kind || kindOf(base, app), base, form: {}, held: [], files: clone(files), compose: String(compose || ""),
                where: {repository: "", path: "", commit: "", ...(where || {})}};
    for (const d of fields(st.kind)){
      const was = getAt(base, d.path);
      const f = was === undefined ? blankOf(d) : lift(d, was);
      if (f === undefined) st.held.push(d.path);
      st.form[d.path] = f === undefined ? blankOf(d) : f;
    }
    return st;
  }
  function blank(kind = "pack"){
    const m = clone(isApp(kind) ? T.blank.app : T.blank.tool);
    if (SAID_KINDS.includes(kind)) m.kind = kind;
    return fromManifest(m, {kind, app: isApp(kind)});
  }
  function toManifest(st){
    const m = clone(st.base);
    for (const d of fields(st.kind)){
      if (st.held.includes(d.path)) continue;
      const was = getAt(st.base, d.path), f = st.form[d.path];
      if (was === undefined ? same(blankOf(d), f) : same(lift(d, was), f)) continue;
      const v = lower(d, f);
      if (v === undefined) delAt(m, d.path); else setAt(m, d.path, v);
    }
    return m;
  }
  // The same pack as another kind: what the two kinds share is carried, a
  // coding agent's block goes with the kind, and between a pack and an app
  // only what both manifests say is kept.
  function setKind(st, kind){
    if (kind === st.kind) return st;
    let m = toManifest(st);
    if (isApp(kind) !== isApp(st.kind)){
      const kept = Object.fromEntries(T.carried.filter(k => has(m, k)).map(k => [k, m[k]]));
      m = {...clone(isApp(kind) ? T.blank.app : T.blank.tool), ...kept};
    }
    if (!isApp(kind)){
      if (kind !== "agent") delete m.agent;
      if (SAID_KINDS.includes(kind)) m.kind = kind; else delete m.kind;
      // A skills pack is its skills alone: it names no verb and shows no use.
      // It says the first format that knows its kind, and a pack turned
      // back into another kind says the builder's own again.
      if (kind === "skills"){ delete m.verbs; delete m.use; Object.assign(m, T.skillsSays); }
      else if (st.kind === "skills"){ m.format = T.blank.tool.format; m.framework = T.blank.tool.framework; }
    }
    return fromManifest(m, {kind, app: isApp(kind), files: st.files, compose: st.compose, where: st.where});
  }

  // ---- what it writes ----
  const manifestName = kind => isApp(kind) ? "bbapp.json" : "bbtool.json";
  const manifestText = st => JSON.stringify(toManifest(st), null, 2) + "\n";
  const FILE_PATH = /^(?!\/)(?!.*(?:^|\/)\.\.?(?:\/|$))[A-Za-z0-9._\/-]{1,200}$/;
  const filesOf = st => (st.files || []).filter(r => String(r.path || "").trim() || String(r.text || ""));
  // The pack's own files, for its repository: the manifest, an app's
  // compose file, and the scripts typed here. [{path, text}].
  function toFiles(st){
    return [{path: manifestName(st.kind), text: manifestText(st)},
            ...(isApp(st.kind) ? [{path: "compose.yml", text: st.compose.endsWith("\n") || !st.compose ? st.compose : st.compose + "\n"}] : []),
            ...filesOf(st).map(r => ({path: String(r.path).trim(), text: String(r.text || "")}))];
  }
  // What is wrong with its shape, as sentences: {errors, files}. `errors`
  // are of the manifest, each one something the install's validator refuses
  // too, so the two never disagree; `files` are of what the builder writes
  // beside it, which no validator sees.
  function validate(st){
    const errors = [], files = [];
    const need = d => d.required === true || (Array.isArray(d.required) && d.required.includes(st.kind));
    const flaw = (d, f, what) => {
      if (d.type === "int" && String(f).trim() && typeof whole(String(f).trim()) !== "number") errors.push(`${what} is a whole number`);
      if (d.type === "ints" && String(f).split(/[\s,]+/).filter(Boolean).some(x => typeof whole(x) !== "number")) errors.push(`${what} lists whole numbers`);
      if (d.type === "cmd" && cmdSplit(String(f)) === null) errors.push(`${what} leaves a quote open`);
      if (d.type === "cmds" && String(f).split("\n").some(l => cmdSplit(l) === null)) errors.push(`${what} leaves a quote open on one of its lines`);
      if (d.type === "files" && filesSplit(f).stray) errors.push(`${what}: each file starts with a line of == and its name`);
      if (d.type === "files" && filesSplit(f).twice) errors.push(`${what} names one file twice`);
    };
    for (const d of fields(st.kind)){
      if (st.held.includes(d.path)) continue;
      const f = st.form[d.path];
      if (need(d) && lower(d, f) === undefined) errors.push(`${d.path} is missing: ${d.label}`);
      if (ROWS.includes(d.type)){
        const key = d.type === "named" ? "*" : d.type === "map" || d.type === "lists" ? "k" : "";
        const names = key ? f.map(r => String(r.v[key]).trim()).filter(Boolean) : [];
        if (names.length !== new Set(names).size) errors.push(`${d.path} names one of its entries twice`);
        f.forEach((r, i) => d.rows.forEach(s => flaw(s, r.v[s.key], `${d.path} ${i + 1}, ${s.label}`)));
      } else flaw(d, f, d.path);
    }
    if (st.kind === "pack" && !st.held.includes("verbs") && !(st.form.verbs || []).some(r => String(r.v["*"]).trim()))
      errors.push("verbs names at least one command a session calls");
    if (isApp(st.kind) && !st.compose.trim()) files.push("compose.yml is empty: an app is its compose file");
    const paths = filesOf(st).map(r => String(r.path || "").trim());
    const taken = [manifestName(st.kind), ...(isApp(st.kind) ? ["compose.yml"] : [])];
    paths.forEach((p, i) => {
      if (!FILE_PATH.test(p)) files.push(`file ${i + 1} is named by a plain path inside the pack: letters, digits, . _ - and /`);
      else if (taken.includes(p)) files.push(`${p} is the builder's own to write: a script takes another name`);
      else if (paths.indexOf(p) !== i) files.push(`${p} is named twice`);
    });
    return {errors, files};
  }

  // ---- the zip ----
  // A zip of files as they are, stored and never compressed, which every
  // unzip reads. The time in it is fixed, so the same files are the same bytes.
  let crcTable = null;
  function crc32(bytes){
    if (!crcTable){
      crcTable = new Uint32Array(256);
      for (let n = 0; n < 256; n++){
        let c = n;
        for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
        crcTable[n] = c >>> 0;
      }
    }
    let c = 0xFFFFFFFF;
    for (let i = 0; i < bytes.length; i++) c = crcTable[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }
  function zip(files){
    const enc = new TextEncoder();
    const parts = files.map(f => ({name: enc.encode(f.path), data: typeof f.text === "string" ? enc.encode(f.text) : f.text}));
    const DATE = (1 << 5) | 1, UTF8 = 0x0800;
    const size = parts.reduce((n, p) => n + 30 + 46 + 2 * p.name.length + p.data.length, 22);
    const out = new Uint8Array(size), view = new DataView(out.buffer);
    let at = 0;
    const u16 = v => { view.setUint16(at, v, true); at += 2; };
    const u32 = v => { view.setUint32(at, v >>> 0, true); at += 4; };
    const raw = b => { out.set(b, at); at += b.length; };
    for (const p of parts){
      p.at = at; p.crc = crc32(p.data);
      u32(0x04034b50); u16(20); u16(UTF8); u16(0); u16(0); u16(DATE);
      u32(p.crc); u32(p.data.length); u32(p.data.length); u16(p.name.length); u16(0);
      raw(p.name); raw(p.data);
    }
    const dir = at;
    for (const p of parts){
      u32(0x02014b50); u16(0x0314); u16(20); u16(UTF8); u16(0); u16(0); u16(DATE);
      u32(p.crc); u32(p.data.length); u32(p.data.length); u16(p.name.length); u16(0); u16(0); u16(0); u16(0);
      u32(0o100644 * 65536); u32(p.at);
      raw(p.name);
    }
    const end = at;
    u32(0x06054b50); u16(0); u16(0); u16(parts.length); u16(parts.length); u32(end - dir); u32(dir); u16(0);
    return out;
  }

  // ---- the pointer ----
  const ADDRESS = /^(https:\/\/|http:\/\/|git@|ssh:\/\/)[A-Za-z0-9._~:\/@+-]{3,300}$/;
  const COMMIT = /^[0-9a-f]{40}$/;
  const FOLDER = /^[a-z0-9][\w.\/-]{0,120}$/;
  const folderOf = st => String(st.where.path || "").trim().replace(/^\/+|\/+$/g, "");
  // Why the pointer cannot be written yet, in a sentence, or "".
  function pointerWaits(st){
    const repo = String(st.where.repository || "").trim(), commit = String(st.where.commit || "").trim(), path = folderOf(st);
    if (!repo) return "The pointer waits for the repository the files were pushed to.";
    if (!ADDRESS.test(repo)) return "The repository is a git repository's address: https://host/owner/repo.";
    if (path && (!FOLDER.test(path) || path.split("/").includes(".."))) return "The folder is a plain relative path inside the repository.";
    if (!COMMIT.test(commit)) return "The pointer waits for the commit the files were pushed at, its full 40 characters.";
    return "";
  }
  // The pointer file: {text} or {error}. Where the pack is, the commit, the
  // builder's copy of the manifest, and under `builder` what else the form
  // holds, so the file opens the form as it was.
  function toPointer(st){
    const waits = pointerWaits(st);
    if (waits) return {error: waits};
    const kept = Object.fromEntries(toFiles(st).slice(1).map(f => [f.path, f.text]));
    const doc = {aeriepack: T.pointer, repository: String(st.where.repository).trim(), path: folderOf(st), commit: String(st.where.commit).trim(),
                 manifest: toManifest(st), builder: {kind: st.kind, files: kept}};
    const text = JSON.stringify(doc, null, 1) + "\n";
    if (new TextEncoder().encode(text).length > T.pointer_max)
      return {error: `The pointer comes to more than ${T.pointer_max / 1024} KB: keep the larger scripts in the repository alone.`};
    return {text, name: `${String(doc.manifest.name || "pack").replace(/[^a-z0-9-]/g, "") || "pack"}-pointer.json`};
  }
  // A pointer file's text as a state: {state} or {error}. Its content is
  // data from anywhere: held to its size, to JSON, and to a string wherever
  // a string is expected, and nothing of it is run.
  function fromPointer(text){
    if (typeof text !== "string" || new TextEncoder().encode(text).length > T.pointer_max) return {error: `A pointer file is up to ${T.pointer_max / 1024} KB.`};
    let doc;
    try{ doc = JSON.parse(text); }catch(e){ return {error: "The pointer file is not JSON."}; }
    if (!isObj(doc) || doc.aeriepack !== T.pointer) return {error: `That is not a pointer file this builder reads: its own says "aeriepack": ${T.pointer}.`};
    for (const k of ["repository", "commit"]) if (typeof doc[k] !== "string") return {error: `The pointer file's ${k} is text.`};
    if (has(doc, "path") && typeof doc.path !== "string") return {error: "The pointer file's path is text."};
    if (has(doc, "manifest") && !isObj(doc.manifest)) return {error: "The pointer file's manifest is an object, or left out."};
    const b = isObj(doc.builder) ? doc.builder : {};
    const kept = isObj(b.files) ? Object.entries(b.files).filter(([k, t]) => typeof k === "string" && typeof t === "string") : [];
    const man = doc.manifest || {};
    const kind = T.kinds.some(([k]) => k === b.kind) ? b.kind : "";
    const app = kind ? isApp(kind) : looksApp(man, "");
    return {state: fromManifest(man, {kind, app,
      files: kept.filter(([k]) => !(app && k === "compose.yml")).map(([path, t]) => ({path, text: t})),
      compose: app ? String((kept.find(([k]) => k === "compose.yml") || ["", ""])[1]) : "",
      where: {repository: doc.repository, path: doc.path || "", commit: doc.commit}})};
  }
  const looksApp = (m, name) => /(^|\/)bbapp\.json$/.test(name) || (!/(^|\/)bbtool\.json$/.test(name) && isObj(m)
    && (has(m, "port") || has(m, "compose")) && !has(m, "install") && !has(m, "verbs"));
  // A file handed to the form, by its name and its text: a pointer, or a
  // manifest (bbtool.json, bbapp.json). {state, what} or {error}; `keep` is
  // the state the form holds, whose scripts and address a manifest leaves
  // as they are.
  function readFile(name, text, keep = null){
    if (typeof text !== "string" || new TextEncoder().encode(text).length > T.pointer_max) return {error: `The builder reads a file of up to ${T.pointer_max / 1024} KB.`};
    let doc;
    try{ doc = JSON.parse(text); }catch(e){ return {error: `${name || "That file"} is not JSON: the builder reads a pointer file, a bbtool.json or a bbapp.json.`}; }
    if (!isObj(doc)) return {error: `${name || "That file"} is not a JSON object.`};
    if (has(doc, "aeriepack")){
      const got = fromPointer(text);
      return got.error ? got : {state: got.state, what: "pointer"};
    }
    const app = looksApp(doc, String(name || ""));
    return {state: fromManifest(doc, {app, files: keep ? keep.files : [], compose: keep && app ? keep.compose : "", where: keep ? keep.where : null}), what: "manifest"};
  }

  return {table: T, fields, kindOf, blank, fromManifest, toManifest, setKind, validate, manifestName, manifestText, toFiles, zip, crc32,
          pointerWaits, toPointer, fromPointer, readFile, cmdSplit, cmdJoin, filesJoin, filesSplit, blankRow, same};
}

// The form, drawn into `host` with the page's own helpers (`ui`, as the head
// of this file lists them) and kept there: packBuilderMount answers
// {state(), load(state), edited()}. `start` is a state to open on (the
// core's), a blank tool pack without one. Typing never draws the form again;
// a row added or taken out, another kind picked and a file read in do.
// `edited` is whether the form was worked on yet: a form nobody has typed
// in says nothing of what it lacks, and says it from the first edit, a
// file read in or a press of a download. A state handed in counts as
// worked on unless the caller says otherwise.
function packBuilderMount(host, ui, start = null, edited = !!start){
  const pb = packBuilder(), T = PB_TABLE, esc = ui.esc;
  // The page's own two form parts, under the names every page calls them by.
  const formField = ui.field, formBox = ui.box;
  const draw = ui.draw || ((el, html) => { el.innerHTML = html; });
  let st = start || pb.blank("pack");
  let textBad = "", read = "", answer = null, asked = 0, timer = null;
  const idOf = (...parts) => "pb-" + parts.join("-").replace(/[^A-Za-z0-9]+/g, "-");
  const rowsOf = d => ["rows", "named"].includes(d.type);
  const linesOf = d => ["list", "map", "lists"].includes(d.type);
  const NOT_DRAWN = "Written in a shape this form does not draw: it is kept as it is, and edited in the manifest's text below.";

  // One control: `v` what it holds, `at` the attributes that say whose it is.
  function control(d, v, id, at, dead){
    const off = dead ? " disabled" : "", ph = d.ph ? ` placeholder="${esc(d.ph)}"` : "";
    if (["area", "cmds", "files"].includes(d.type))
      return `<textarea id="${id}" ${at} class="mono" rows="${d.lines || 4}" spellcheck="false" autocomplete="off"${ph}${off}>${esc(v)}</textarea>`;
    if (d.type === "choice")
      return `<select id="${id}" ${at}${off}>${["", ...d.choices].map(c => `<option value="${esc(c)}"${c === v ? " selected" : ""}>${
        esc(c ? (d.words || {})[c] || c : d.none || "none")}</option>`).join("")}</select>`;
    if (d.type === "checks")
      return `<div class="fticks" id="${id}">${d.choices.map(c => `<label class="ndcap"><input type="checkbox" ${at} value="${esc(c)}"${
        v.includes(c) ? " checked" : ""}${off}> ${esc(c)}</label>`).join("")}</div>`;
    return `<input id="${id}" ${at} type="text"${d.type === "int" ? ` inputmode="numeric"` : ""} value="${esc(v)}" autocomplete="off" spellcheck="false"${ph}${off}>`;
  }
  // One cell of the form: a tick on a line of its own, or a labeled control.
  function cell(d, v, id, at, label, dead){
    if (d.type === "bool")
      return `<div class="fcell fwide"><label class="ndcap"><input id="${id}" type="checkbox" ${at}${v ? " checked" : ""}${dead ? " disabled" : ""}> ${
        esc(label)}${d.help && ui.help ? ui.help(d.help) : ""}</label>${dead ? `<div class="hint">${esc(NOT_DRAWN)}</div>` : ""}</div>`;
    return formField(id, label, control(d, v, id, at, dead), {help: d.help || "", wide: !!d.wide, short: !!d.short, hint: dead ? esc(NOT_DRAWN) : ""});
  }
  const bar = inner => `<div class="fcell fwide"><div class="addbar ctlrow">${inner}</div></div>`;
  // A field as the cells it takes: one, a list of short rows in one cell, or
  // a row of labeled cells for each entry with its Remove under them.
  function cellsOf(d){
    const v = st.form[d.path], dead = st.held.includes(d.path), at = `data-pb="${esc(d.path)}"`;
    if (linesOf(d)){
      const rows = v.map((r, j) => `<div class="ctlrow icrow">${d.rows.map(s =>
        `<input type="text" ${at} data-pbrow="${j}" data-pbsub="${esc(s.key)}" value="${esc(r.v[s.key])}" placeholder="${esc(s.label)}" aria-label="${esc(s.label)}" autocomplete="off" spellcheck="false">`).join("")}
        <button type="button" data-pbrm="${esc(d.path)}" data-pbrow="${j}">Remove</button></div>`).join("");
      return [formField(idOf(d.path), d.label, `<div class="iclist" id="${idOf(d.path)}">${rows}<div class="addbar ctlrow"><button type="button" data-pbadd="${esc(d.path)}"${
        dead ? " disabled" : ""}>${esc(d.add)}</button></div></div>`, {help: d.help || "", wide: true, hint: dead ? esc(NOT_DRAWN) : ""})];
    }
    if (rowsOf(d)){
      const out = [];
      v.forEach((r, j) => {
        d.rows.forEach((s, i) => out.push(cell(s, r.v[s.key], idOf(d.path, j, s.key), `${at} data-pbrow="${j}" data-pbsub="${esc(s.key)}"`,
          i ? s.label.charAt(0).toUpperCase() + s.label.slice(1) : `${d.one} ${j + 1}, ${s.label}`, false)));
        out.push(bar(`<button type="button" data-pbrm="${esc(d.path)}" data-pbrow="${j}">Remove ${esc(d.one.toLowerCase())} ${j + 1}</button>`));
      });
      out.push(dead ? `<div class="fcell fwide"><div class="hint">${esc(d.label)}: ${esc(NOT_DRAWN)}</div></div>`
        : bar(`<button type="button" data-pbadd="${esc(d.path)}">${esc(d.add)}</button>`));
      return out;
    }
    return [cell(d, v, idOf(d.path), at, d.label, dead)];
  }
  function kindCell(){
    // Five answers are a pulldown: a joined control holds two to four.
    return `<div class="fcell fwide"><label class="lbl" for="pbKind">What</label>
      <select id="pbKind" data-pbkind>${T.kinds.map(([k, t]) =>
        `<option value="${k}"${st.kind === k ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>
      <div class="hint">${esc({toolchain: "A compiler, an SDK or a runtime that sessions build with.", pack: "Tools and verbs for sessions.",
        skills: "Agent skills for sessions and nothing else: folders that each hold a SKILL.md.",
        agent: "A tool pack whose manifest also says how AerieOS starts the agent and holds it to its guards.",
        app: "A compose file and what it asks for, run as a container."}[st.kind])}</div></div>`;
  }
  // The scripts the pack runs, typed here to go in the zip beside the manifest.
  function fileCells(){
    const out = [];
    st.files.forEach((r, j) => {
      out.push(formField(idOf("file", j, "path"), `File ${j + 1}, its path in the pack`, `<input id="${idOf("file", j, "path")}" type="text" data-pbfile="${j}" data-pbsub="path" value="${esc(r.path || "")}" placeholder="install.sh" autocomplete="off" spellcheck="false">`, {}));
      out.push(formField(idOf("file", j, "text"), "Its text", `<textarea id="${idOf("file", j, "text")}" class="mono" rows="6" data-pbfile="${j}" data-pbsub="text" spellcheck="false" autocomplete="off" placeholder="#!/bin/sh\nset -eu">${esc(r.text || "")}</textarea>`, {wide: true}));
      out.push(bar(`<button type="button" data-pbfilerm="${j}">Remove file ${j + 1}</button>`));
    });
    out.push(bar(`<button type="button" data-pbfileadd>Add a script</button>`));
    return out;
  }
  function formHtml(){
    const defs = pb.fields(st.kind);
    const groups = T.groups.map(g => ({head: g.head, says: g.says || "", fields: [
      ...(g.key === "what" ? [kindCell()] : []), ...defs.filter(d => d.group === g.key).flatMap(cellsOf)]}))
      .filter(g => g.fields.length);
    if (st.kind === "app") groups.push({head: "Its compose file", says: "written to compose.yml beside bbapp.json", fields: [
      formField("pbCompose", "compose.yml", `<textarea id="pbCompose" class="mono" rows="12" data-pbcompose spellcheck="false" autocomplete="off" placeholder='services:\n  whoami:\n    image: traefik/whoami:v1.10.4@sha256:...\n    ports:\n      - "\${PORT}:80"'>${esc(st.compose)}</textarea>`,
        {help: "every image named by its tag and its digest; ${PORT}, ${PUID}, ${PGID} and ${TZ} are AerieOS's own blanks", wide: true})]});
    else groups.push({head: "Its scripts", says: "what the install steps and the verbs run, written into the zip beside the manifest", fields: fileCells()});
    return formBox({groups});
  }
  function restHtml(){
    const w = st.where;
    return formBox({groups: [
      {head: "Advanced: edit the manifest as text", says: "everything the form does not draw is kept as written here", fields: [
        formField("pbText", pb.manifestName(st.kind), `<textarea id="pbText" class="mono" rows="12" data-pbtext spellcheck="false" autocomplete="off">${esc(pb.manifestText(st))}</textarea>`, {wide: true})]},
      {head: "Where it lives", says: "typed once the files are pushed: the pointer names the repository, the folder and the commit", fields: [
        formField("pbRepo", "Repository", `<input id="pbRepo" type="text" data-pbwhere="repository" value="${esc(w.repository)}" placeholder="https://github.com/you/hexkit-pack" autocomplete="off" spellcheck="false">`,
          {help: "the pack's own repository; a public one on github.com, gitlab.com or codeberg.org is what the catalog takes", wide: true}),
        formField("pbFolder", "Folder", `<input id="pbFolder" type="text" data-pbwhere="path" value="${esc(w.path)}" placeholder="packs/hexkit" autocomplete="off" spellcheck="false">`,
          {help: "the folder the manifest is in; empty for the repository's root"}),
        formField("pbCommit", "Commit", `<input id="pbCommit" type="text" data-pbwhere="commit" value="${esc(w.commit)}" placeholder="40 hex characters" autocomplete="off" spellcheck="false">`,
          {help: "the commit the files were pushed at, in full: git rev-parse HEAD prints it"})]}],
      state: `<span class="state" data-pbwhy></span>`,
      foot: [`<input type="file" data-pbfilein hidden accept=".json,application/json">`,
             `<button type="button" data-pbopen>Open a file</button>`,
             `<button type="button" data-pbzip>Download the pack's files</button>`,
             `<button type="button" class="primary" data-pbpointer>Download the pointer</button>`]});
  }

  const q = sel => host.querySelector(sel);
  // What the checks say, under the form: the builder's own of its shape at
  // once, the install's validator's a moment after the typing stops.
  function saidHtml(){
    const own = pb.validate(st), lines = [];
    const bad = t => lines.push(`<div class="hint bad">${esc(t)}</div>`);
    const warn = t => lines.push(`<div class="hint warn">${esc(t)}</div>`);
    const note = t => lines.push(`<div class="hint">${esc(t)}</div>`);
    if (read) bad(read);
    if (textBad) bad(textBad);
    if (answer && answer.error) bad(answer.error);
    const full = answer && !answer.error;
    // What it lacks is said once it was worked on: a blank form is not wrong yet.
    if (!edited && (own.errors.length || own.files.length || (full && !answer.ok))){
      note("Nothing is filled in yet. What it still lacks is said here from the first edit.");
      return lines.join("");
    }
    (full ? answer.errors : own.errors).forEach(bad);
    own.files.forEach(bad);
    if (full){
      const held = answer.held && answer.held.word ? answer.held : null;
      if (answer.ok && !own.files.length) note(`This install's validator takes it as it is${held && held.word !== "open" ? `; its downloads read ${held.word}` : ""}.`);
      // The one word of the three the catalog lists no pack under.
      if (answer.ok && held && held.word === "open") warn(`For the catalog, its downloads read open (${String(held.why || "").replace(/\.+$/, "")}): the catalog lists a pack that reads pinned or installer.`);
      (answer.unread || []).forEach(k => warn(`Not read by this AerieOS: ${k}. A key written for a later version is passed over, and so is a misspelled one.`));
      (answer.gaps || []).forEach(g => warn(`For the catalog, ${g}`));
    } else if (!ui.check) note(own.errors.length || own.files.length ? "These are the builder's own checks of its shape. It is checked fully when you add it to an install."
      : "Its shape holds. It is checked fully when you add it to an install.");
    else if (!textBad) note("Checking it with this install's validator.");
    return lines.join("");
  }
  // Why a download cannot be taken yet, said on the buttons' own row.
  function footNow(){
    const own = pb.validate(st);
    const zipWhy = textBad ? "The manifest's text is not JSON yet." : own.files[0] ? `The files wait: ${own.files[0]}.` : "";
    const ptrWhy = zipWhy || pb.pointerWaits(st) || (pb.toPointer(st).error || "");
    const zb = q("[data-pbzip]"), pbtn = q("[data-pbpointer]"), why = q("[data-pbwhy]");
    if (zb) zb.disabled = !!zipWhy;
    if (pbtn) pbtn.disabled = !!ptrWhy;
    if (why) why.textContent = zipWhy || ptrWhy;
  }
  function check(){
    clearTimeout(timer);
    if (!ui.check || textBad) return;
    const mine = ++asked;
    timer = setTimeout(async () => {
      let got;
      try{ got = await ui.check({kind: st.kind, text: pb.manifestText(st), compose: st.kind === "app" ? st.compose : ""}); }
      catch(e){ got = {error: "The validator did not answer."}; }
      if (mine !== asked) return;
      answer = got && typeof got === "object" ? got : {error: "The validator did not answer."};
      const said = q("[data-pbsaid]");
      if (said) draw(said, saidHtml());
    }, 500);
  }
  // What follows a change: the text beside the form, the checks, the foot.
  function changed(from = ""){
    answer = null;
    if (from !== "text"){
      textBad = "";
      const text = q("[data-pbtext]");
      if (text) text.value = pb.manifestText(st);
    }
    const said = q("[data-pbsaid]");
    if (said) draw(said, saidHtml());
    footNow();
    check();
  }
  function drawForm(){ const f = q("[data-pbform]"); if (f) draw(f, formHtml()); }
  function drawAll(){
    draw(host, `<div class="field" data-pbform>${formHtml()}</div><div class="field" data-pbrest>${restHtml()}</div><div class="field" data-pbsaid></div>`);
    changed();
  }
  // A file read in: a pointer or a manifest, never run.
  async function take(file){
    if (!file) return;
    read = "";
    if (file.size > T.pointer_max) read = `The builder reads a file of up to ${T.pointer_max / 1024} KB.`;
    else {
      let text = null;
      try{ text = await file.text(); }catch(e){ read = "That file could not be read."; }
      if (text !== null){
        const got = pb.readFile(file.name, text, st);
        if (got.error) read = got.error;
        else { st = got.state; edited = true; drawAll(); return; }
      }
    }
    changed();
  }
  function save(name, data, type){
    if (ui.save) return ui.save(name, data, type);
    const a = document.createElement("a"), url = URL.createObjectURL(new Blob([data], {type}));
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // A file picked is a change; everything typed, ticked or chosen is an input.
  host.onchange = e => {
    const el = e.target;
    if (el.dataset && el.dataset.pbfilein !== undefined){ take(el.files[0]); el.value = ""; }
  };
  host.oninput = e => {
    const el = e.target, ds = el.dataset || {};
    if (ds.pbfilein !== undefined) return;
    // Another kind picked is another form, and no edit of this one.
    if (ds.pbkind !== undefined){ if (el.value !== st.kind){ st = pb.setKind(st, el.value); drawAll(); } return; }
    read = "";
    edited = true;
    if (ds.pbtext !== undefined){
      let doc = null;
      try{ doc = JSON.parse(el.value); }catch(err){ doc = null; }
      if (doc === null || typeof doc !== "object" || Array.isArray(doc)){
        textBad = `The manifest's text is not a JSON object yet: the form keeps what it held.`;
        changed("text");
        return;
      }
      textBad = "";
      const app = st.kind === "app";
      st = pb.fromManifest(doc, {app, kind: app ? "app" : pb.kindOf(doc) === "pack" && st.kind === "agent" && !doc.kind ? "agent" : "",
                                 files: st.files, compose: st.compose, where: st.where});
      drawForm();
      changed("text");
      return;
    }
    if (ds.pbwhere){ st.where[ds.pbwhere] = el.value; footNow(); const said = q("[data-pbsaid]"); if (said) draw(said, saidHtml()); return; }
    if (ds.pbcompose !== undefined){ st.compose = el.value; changed(); return; }
    if (ds.pbfile !== undefined){ st.files[+ds.pbfile][ds.pbsub] = el.value; changed(); return; }
    if (!ds.pb) return;
    const d = pb.fields(st.kind).find(x => x.path === ds.pb);
    if (!d) return;
    const sub = ds.pbrow === undefined ? d : d.rows.find(s => s.key === ds.pbsub);
    // (a path and a row's key are the table's own words, which a selector takes as they are)
    const scope = ds.pbrow === undefined ? `[data-pb="${d.path}"]:not([data-pbrow])`
      : `[data-pb="${d.path}"][data-pbrow="${ds.pbrow}"][data-pbsub="${ds.pbsub}"]`;
    const v = sub.type === "bool" ? el.checked
      : sub.type === "checks" ? [...host.querySelectorAll(scope)].filter(x => x.checked).map(x => x.value)
      : el.value;
    if (ds.pbrow === undefined) st.form[d.path] = v; else st.form[d.path][+ds.pbrow].v[ds.pbsub] = v;
    changed();
  };
  host.onclick = e => {
    const b = e.target.closest ? e.target.closest("button") : null;
    if (!b || !host.contains(b)) return;
    const ds = b.dataset;
    // A row added or taken out is the form worked on, and so is a download
    // pressed, which says what the files it hands over still lack.
    const down = ds.pbzip !== undefined || ds.pbpointer !== undefined;
    if (ds.pbadd || ds.pbrm || ds.pbfileadd !== undefined || ds.pbfilerm !== undefined || down){
      const said = !edited && down ? q("[data-pbsaid]") : null;
      edited = true;
      if (said) draw(said, saidHtml());
    }
    if (ds.pbadd){
      const d = pb.fields(st.kind).find(x => x.path === ds.pbadd);
      st.form[d.path].push(pb.blankRow(d));
      drawForm(); changed();
      const rows = host.querySelectorAll(`[data-pb="${d.path}"][data-pbrow="${st.form[d.path].length - 1}"]`);
      if (rows[0]) rows[0].focus();
      return;
    }
    if (ds.pbrm){ st.form[ds.pbrm].splice(+ds.pbrow, 1); drawForm(); changed(); return; }
    if (ds.pbfileadd !== undefined){
      st.files.push({path: "", text: ""});
      drawForm(); changed();
      const el = q(`[data-pbfile="${st.files.length - 1}"]`);
      if (el) el.focus();
      return;
    }
    if (ds.pbfilerm !== undefined){ st.files.splice(+ds.pbfilerm, 1); drawForm(); changed(); return; }
    if (ds.pbopen !== undefined){ const f = q("[data-pbfilein]"); if (f) f.click(); return; }
    if (ds.pbzip !== undefined){
      const name = String(pb.toManifest(st).name || "pack").replace(/[^a-z0-9-]/g, "") || "pack";
      save(`${name}.zip`, pb.zip(pb.toFiles(st)), "application/zip");
      return;
    }
    if (ds.pbpointer !== undefined){
      const got = pb.toPointer(st);
      if (got.error){ footNow(); return; }
      save(got.name, got.text, "application/json");
    }
  };
  // A file dropped on the form is read as one opened.
  host.ondragover = e => { e.preventDefault(); };
  host.ondrop = e => { e.preventDefault(); take(e.dataTransfer && e.dataTransfer.files ? e.dataTransfer.files[0] : null); };

  drawAll();
  return {state: () => st, edited: () => edited, load: next => { st = next; read = ""; textBad = ""; edited = true; drawAll(); }};
}
