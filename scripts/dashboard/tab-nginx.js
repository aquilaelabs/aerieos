// The nginx tab: one reverse proxy per node,
// AerieOS's own. One node at a time, picked in the bar like Toolchains
// (the node-switcher rule: every tab about settings
// on nodes picks one the same way): a state row saying whether its nginx
// is deployed, the routes (a hostname or path, to a port a container on
// that node publishes, each serving 443 with a pair it picks or the one
// its hostname resolves to, or 80 alone), the certificate pairs the node
// holds (kept on the controller under the domain their names say, pushed
// inside the compose file; a key never comes back; no default), and
// what else on the node holds 80 or 443. Deploy makes the container on a
// node without one; Save writes the routes and certificate and rebuilds a
// deployed one so the change is up; Remove takes it out of the manager.
// The image: what each node's nginx is pinned to, the newest line
// the registry listed (checked weekly, or by Check now), and Update on a
// node that is behind, which pins the new digest and rebuilds.
//
// Chrome from docSurface; the hard rules are uniform.mjs's. Data from
// /api/nginx, read when the tab opens and after every change; redrawn on
// the nodes revision too, since a node coming or going moves the list.

"use strict";

let nginxList = null;             // last answer, or null before the first
let nginxErr = "";
let nginxNode = "";               // the node the tab shows
let nginxWant = "";               // a node asked for that the last read did not list yet
let nginxLatest = {};             // the image nginx's entry names, from the same answer
let nginxCertOpen = false;        // Add a certificate pressed: its form unrolled
let nginxAcmeOpen = false;  // the Let's Encrypt form unrolled
let nginxHostnames = {};          // node id: its own hostnames, [{name, used: [{path, port}], elsewhere: [node names]}]
// The picked node's list: a hostname is a node's own, as its routes are.
function nginxHosts(){ return nginxHostnames[nginxNode] || []; }
let nginxHostTyped = "";          // a hostname being typed to add, kept across a redraw as the forms are
// The routes being edited, per node, until Save or Revert; absent while a
// node shows what is saved.
const nginxDraft = {};

function openNginxTab(node){
  if (node) nginxNode = node;
  // One the last read has not listed (enrolled since): kept until a read
  // does, or the fallback in nginxPick would stand in for it for good.
  if (node && nginxList && !nginxList.some(n => n.node === node)){ nginxWant = node; loadNginx(); }
  openTab({kind: "nginx", arg: "__nginx", label: "nginx"});
}

// One read at a time (reading): a read started before a Save and slowed by
// a node's daemon landed after the Save's own and put the old port and the
// plain "deployed" back for seconds.
function loadNginx(){
  return reading("nginx", async () => {
    const j = await getLast("/api/nginx", loadNginx);
    nginxErr = j.error || "";
    if (!j.error){
      nginxList = j.nodes || [];
      nginxLatest = j.latest || {};
      nginxHostnames = Object.fromEntries(nginxList.map(n => [n.node, n.hostnames || []]));
      if (nginxWant && nginxList.some(n => n.node === nginxWant)){ nginxNode = nginxWant; nginxWant = ""; }
    } else nginxList = nginxList || [];
    if (tabs.some(t => t.kind === "nginx")) nginxKeepTyping();
  });
}

// What is being typed survives a re-read: the rows are read into the
// node's draft before the poll's redraw, which draws the form from it, so a
// hostname half typed is drawn as the box it is typed in and not as the
// pulldown it was typed in place of; the patch keeps that box, its
// focus and its caret.
function nginxKeepTyping(){
  const sect = document.querySelector(".nginxtab [data-ngnode]");
  const n = sect && (nginxList || []).find(x => x.node === sect.dataset.ngnode);
  if (!n || !sect.querySelector("#ngCert")) return;    // undeployed: no rows to read
  nginxReadDraft(sect, n);
}

async function nginxAct(body){
  const ahead = nginxBuilding(body.node);
  const j = await postJSON("/api/nginx", body);
  if (j.error) notify(j.error, true);
  return nginxLanded(body, j, ahead);
}
// Whether nginx's own build is at work on a node: a job pressed meanwhile is
// queued behind it (one compose job at a time on a container), never
// refused, and the press says so. Read at the press.
function nginxBuilding(nid){
  return !!nid && !!(nginxList || []).find(x => x.node === nid)?.state?.job?.running;
}
// ...and what its answer changes, for a press that said a refusal itself
// (drawNow, which draws its result on the click). `ahead`: a build was at
// work when it was pressed.
async function nginxLanded(body, j, ahead = false){
  if (j.error){ loadNginx(); return j; }
  // A hostname's note is a word beside a yes (another node routes it too);
  // any other says what did not come of the press.
  if (j.note) notify(j.note, body.action !== "host-add");
  else if (j.job){
    const what = body.action === "deploy" ? "deploying nginx" : body.action === "update" ? `updating nginx to ${j.to}` : "rebuilding nginx";
    notify(ahead ? queuedSaid(what, "the build already running") : `${what}: its row on the Containers page has the build`);
  }
  // A hostname added or deleted comes back with its node's list as it now
  // is, so the pull-downs hold it and the press is over the moment the
  // answer lands, not after the whole tab is read again (every node's daemon).
  if (Array.isArray(j.hostnames) && j.node){
    nginxHostnames = {...nginxHostnames, [j.node]: j.hostnames};
    readMoved("nginx");
    loadNginx();
    return j;
  }
  // What was saved is what the row says at once, and a rebuild it started
  // says so on the pill, before the tab is read again: the read waits on
  // the node's daemon, and the row went on showing the old port.
  // A pair pasted or taken off is the read's to say (its names and dates are
  // the server's), so that Save waits for it as before.
  const n = !j.error && body.node && body.action === "save" && !body.cert && !body.drop_cert
    && (nginxList || []).find(x => x.node === body.node);
  if (n){
    n.routes = Array.isArray(j.routes) ? j.routes : (body.routes || []).map(r => ({...r}));
    if (j.job) n.state = {...(n.state || {}), job: {...(n.state?.job || {}), id: j.job, running: true}};
    readMoved("nginx");
    loadNginx();
    return j;
  }
  await loadNginx();
  return j;
}

// The node the tab opens on: the one it showed last (remembered in this
// browser), else the first in the answer, else nothing. Re-asked on every
// draw, so a node retired under the tab is not shown as if it were there.
function nginxPick(){
  const have = nginxList || [];
  nginxNode = keptNode("nginx", {have, idOf: n => n.node});
  return have.find(n => n.node === nginxNode) || null;
}

// The pair a route serves 443 with: none (80 alone), the one its
// hostname resolves to (its own, else its domain's: `resolved` from the
// server, drawn with the pair's key so the automatic pick is seen), or one
// picked by its key from what the node holds.
function nginxCertPick(n, r){
  const keys = Object.keys(n.certs || {}).filter(k => n.certs[k]?.set).sort();
  const auto = nginxResolve(n, r.host);
  const pick = r.tls === false ? "none" : (keys.includes(r.cert) ? r.cert : "");
  return `<select data-ng="cert" aria-label="the certificate this route serves 443 with" id="ngRtTls">
    ${optionList([["none", "80 only"], ["", `443, ${auto ? `whichever pair covers it (now ${auto}'s)` : "no pair covers it yet"}`],
                  ...keys.map(k => [k, `443, ${k}'s pair`])], pick)}
  </select>`;
}
// What a hostname resolves to with no pick of its own: the server's answer
// for a saved route, and the same rule here for one being typed.
function nginxResolve(n, host){
  if (!host || host === "*") return "";
  if (n.resolved && host in n.resolved) return n.resolved[host];
  const parts = host.split(".");
  for (let i = 0; i < parts.length - 1; i++){
    const cand = parts.slice(i).join(".");
    if (n.certs?.[cand]?.set) return cand;
  }
  return "";
}

// A route's hostname, picked from its node's own list: made once under
// Hostnames, then any route on this node picks it. Every name (*) beside
// them.
function nginxHostPick(r){
  const names = nginxHosts().map(h => h.name);
  if (r.host && r.host !== "*" && !names.includes(r.host)) names.push(r.host);
  // ...and one typed here (a subdomain not yet under
  // Hostnames could not be picked): the last choice turns the pick into a
  // box, and Save puts the name on the node's list. A row typed into is
  // drawn as the box again: the draft remembers, so a redraw from
  // the poll does not hand the pulldown back mid-word.
  if (r.typed) return `<input data-ng="host" value="${esc(r.host || "")}" placeholder="app.example.com" aria-label="hostname" autocomplete="off" spellcheck="false" id="ngRtHost">`;
  return `<select data-ng="host" aria-label="hostname" id="ngRtHost">
    ${r.host ? "" : `<option value="" selected>pick a hostname</option>`}
    ${optionList(names, r.host)}
    <option value="*"${r.host === "*" ? " selected" : ""}>every name (*)</option>
    <option value="__type">type a hostname…</option>
  </select>`;
}

// The list itself, as records the way Routes is:
// each name with the routes here that use it (and the other nodes that route
// the same name), Delete on one no route here uses, and the box to add one
// over the table (the record-lists rule).
const NG_HOST_COLS = [{label: "Hostname"}, {label: "Routed to", w: "minmax(0,.7fr)"}, {act: true, w: "3rem"}];
function nginxHostUse(h){
  const here = h.used.map(u => `${u.path === "/" ? "" : u.path + " to "}port ${u.port}`).join(", ");
  const others = (h.elsewhere || []).join(", ");
  const also = others ? ` (routed on ${others}${here ? " too" : ""})` : "";
  return here ? esc(here + also) : `<span class="dim">${esc((others ? "nothing here" : "nothing yet") + also)}</span>`;
}
function nginxHostLines(){
  const rows = nginxHosts().map(h => `<div class="row nghost">${tblLine(NG_HOST_COLS, [
      `<code>${esc(h.name)}</code>`,
      nginxHostUse(h),
      h.used.length ? "" : rmIcon(`data-nghostrm="${esc(h.name)}"`, `delete ${h.name}`)])}</div>`).join("");
  return `<div class="field"><div class="addbar ctlrow"><input id="ngHostNew" data-nghostnew value="${esc(nginxHostTyped)}" placeholder="www.example.com" aria-label="a hostname to add" autocomplete="off" spellcheck="false">
      <button type="button" data-nghostadd>Add</button></div></div>
    ${rows ? `<div class="field">${tblWrap(NG_HOST_COLS, rows, "nghosts")}</div>` : ""}`;
}

// Routes as records (the design's record-lists rule:
// lists like Cloudflare's DNS page): a table, a row a route
// read-only with Edit at its right; Edit opens that row in place into its
// form (Delete, Cancel, Save), Add route opens the same form at the table's
// top, one open at a time, and Save writes that one route.
const NG_ROUTE_COLS = [{label: "Hostname"}, {label: "Path", w: "minmax(0,.6fr)"}, {label: "Port", w: "5rem", num: true},
  {label: "TLS"}, {act: true, w: "5rem"}];
let nginxEdit = null;            // {node, i}: the route open in its form, i -1 for a new one
let nginxForm = null;            // that form's fields as typed, kept across a poll's redraw
function nginxTls(n, r){
  if (r.tls === false) return "80 only";
  if (r.cert) return `443, ${esc(r.cert)}'s pair`;
  const auto = nginxResolve(n, r.host);
  return auto ? `443, ${esc(auto)}'s pair` : `<span class="warn">443, no pair covers it yet</span>`;
}
function nginxRouteForm(n, r, i){
  return formBox({cls: "ngform ngroute recform", attrs: `data-i="${i}"`, fields: [
    formField("ngRtHost", "Hostname", nginxHostPick(r)),
    formField("ngRtPath", "Path", `<input id="ngRtPath" data-ng="path" value="${esc(r.path || "/")}" placeholder="/" aria-label="path" autocomplete="off" spellcheck="false">`),
    formField("ngRtPort", "Port", `<input id="ngRtPort" data-ng="port" value="${esc(String(r.port ?? ""))}" placeholder="8080" aria-label="port on the node" inputmode="numeric" autocomplete="off">`, {short: true}),
    formField("ngRtTls", "TLS", nginxCertPick(n, r))],
    foot: [i >= 0 ? `<button type="button" class="danger lead" data-ngdel>Delete</button>` : "",
      `<button type="button" data-ngcancel>Cancel</button>`, `<button type="button" class="primary" data-ngsave>Save</button>`]});
}
// A route's hostname opens the site it serves in a new tab, over https when
// the route has TLS and http when it is 80 only; every name (*) has no one site.
function nginxSite(r){
  if (r.host === "*") return "every name (*)";
  if (!r.host) return "";
  const url = `${r.tls === false ? "http" : "https"}://${r.host}${r.path && r.path !== "/" ? r.path : "/"}`;
  return `<a class="namelink" href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="open ${esc(url)} in a new tab">${esc(r.host)}</a>`;
}
function nginxRoutesTable(n){
  const ed = nginxEdit && nginxEdit.node === n.node ? nginxEdit.i : null;
  const rec = (r, i) => `<div class="row ngrec${ed === i ? " open" : ""}" data-i="${i}">${tblLine(NG_ROUTE_COLS, [
      nginxSite(r), esc(r.path || "/"), esc(String(r.port)), nginxTls(n, r),
      ed === i ? "" : `<button type="button" data-ngedit="${i}">Edit</button>`])}${
      ed === i ? nginxRouteForm(n, nginxForm || r, i) : ""}</div>`;
  const fresh = ed === -1 ? `<div class="row ngrec open" data-i="-1">${nginxRouteForm(n, nginxForm || {host: "", path: "/", port: "", tls: true}, -1)}</div>` : "";
  const routes = n.routes || [];
  if (!routes.length && ed !== -1) return `<div class="hint">no route yet: Add route sends a hostname to a port a container publishes</div>`;
  return tblWrap(NG_ROUTE_COLS, fresh + routes.map(rec).join(""), "ngrecords");
}

// A repaint of the tab: its live key is the revision, so a draft's change
// moves it (drawPanes repaints a tab only when its key has).
function nginxRedraw(){ readMoved("nginx"); drawPanes(); }

// Routes are filled from the node when they are not drafted (null), so
// Routes' Save and Revert can let go of the routes and keep a pair half
// pasted under Certificates, and Add the other way about.
function nginxDraftOf(n){
  const d = nginxDraft[n.node] || (nginxDraft[n.node] = {routes: null, cert: "", key: "", certFor: ""});

  return d;
}

// Each pair the node holds, one line: the key it is known by, its
// subject and names, when it ends, and a way to take it off. A pair a
// route picked is said to be in use; taking one off leaves its routes to
// what their hostnames resolve to, or 80 alone.
// What is being asked for from Let's Encrypt, per hostname: its
// state as it goes, or why it stopped.
function nginxAcmeLines(n){
  const pend = Object.entries(n.acme?.pending || {});
  if (!pend.length) return "";
  return pend.map(([h, p]) => `<div class="field"><div class="sub${p.state === "failed" ? " bad" : ""}">${esc(h)}: ${
    p.state === "failed" ? `no certificate: ${esc(p.error || "it failed")}` : `${esc(p.state || "asking")} (${esc(p.method || "http-01")}, ${esc(ago(p.at))})`}</div></div>`).join("");
}

// The pairs as records (the record-lists rule): a row a pair, read-only, its
// domain, the names it covers, when it ends and the routes that serve it,
// its bin at the right; a pair from Let's Encrypt says so as a pill, and a
// public box's warning about a wide pair is said under its line.
const NG_CERT_COLS = [{label: "Domain"}, {label: "Covers", w: "minmax(0,1fr)"}, {label: "Until", w: "7rem"},
  {label: "Routes", w: "5rem", num: true}, {act: true, w: "3rem"}];
function nginxCertLines(n, d){
  const own = Object.entries(n.certs || {}).filter(([, c]) => c?.set).sort(([a], [b]) => a.localeCompare(b));
  if (!own.length) return `<div class="hint">none yet: every route answers on 80 only</div>`;
  const routes = d?.routes || n.routes || [];
  return tblWrap(NG_CERT_COLS, own.map(([k, c]) => {
    const when = c?.expires ? fmtTime(c.expires * 1000, {year: "numeric", month: "numeric", day: "numeric"}) : "";
    const used = routes.filter(r => r.tls !== false && (r.cert === k || (!r.cert && nginxResolve(n, r.host) === k))).length;
    return `<div class="row ngcert">${tblLine(NG_CERT_COLS, [
      `<span class="name">${esc(k)}</span>${c.acme ? ` <span class="pill note" title="${esc(`by ${c.acme.method}, renewed thirty days before it ends`)}">Let's Encrypt</span>` : ""}`,
      esc(c.names || c.subject || ""), esc(when),
      used ? `${used} route${used === 1 ? "" : "s"}` : `<span class="dim">no route</span>`,
      rmIcon(`data-ngcertrm="${esc(k)}"`, `take ${k}'s pair off`, {title: "take this pair off the node"})])}${
      // On a public box its key lives there: a pair wider than the
      // box's own routes lends every other name to whoever takes the box.
      n.wide?.[k]?.length ? `<div class="sub warn ngwide">Its key sits on this public box and also answers for ${esc(n.wide[k].join(", "))}: a box taken over could pass as ${n.wide[k].length === 1 ? "it" : "them"}. A pair for this box's own names alone keeps the rest safe.</div>` : ""}</div>`;
  }).join(""), "ngcerts");
}

// What the tab says about one node: the state row, the routes, the
// certificates, the clash if any, and the action bar.
// A node without nginx: one line saying so and
// Deploy, not the whole form. Routes and certificates come once it is there,
// which is also when they can be tried; a node that already holds routes
// from before says how many Deploy will bring up.
function nginxUndeployed(n){
  const count = (n.routes || []).length, certs = Object.keys(n.certs || {}).length;
  const clash = (n.clash || []).length
    ? `<div class="field"><div class="hint bad">${esc(n.clash.join(", "))} ${n.clash.length === 1 ? "holds" : "hold"} a port nginx needs on this node: it listens on 80 and 443 there, so one of them has to give way.</div></div>` : "";
  // The page's head: not deployed and what
  // Deploy brings, and Deploy at its right (the bar holds no picker and
  // no button, so the page is one shape on every node).
  // A reader without Configure Write here is told so, and offered nothing.
  if (n.may === "read") return `<div data-ngnode="${esc(n.node)}" class="svcro">
    ${pageHead({cls: "toolstate", pills: `<span class="pill stat">not deployed</span>`, line: [{text: SVC_RO}]})}
  </div>`;
  return `<div data-ngnode="${esc(n.node)}">
    ${pageHead({cls: "toolstate", pills: `<span class="pill stat">not deployed</span>`,
      actions: `<button type="button" class="primary" data-ngdeploy>Deploy</button>`, line: [
      {text: count || certs ? `deploy brings ${count} route${count === 1 ? "" : "s"} and ${certs} certificate${certs === 1 ? "" : "s"} kept for it`
                                       : "deploy brings nginx alone: its routes and certificates are set here once it is there"}]})}
    ${clash}
  </div>`;
}

// The page's four sections, named once for the page and its placeholder
// alike (the nginx placeholder was a few gray
// lines while every other page's waited as itself).
// Image first: an update due is the first thing said.
const NG_TITLES = {image: "Image", hostnames: "Hostnames", routes: "Routes", certs: "Certificates"};
function ngSect(key, status, body, opts){ return docSection("nginx", key, NG_TITLES[key], status, body, opts); }

function nginxBody(n){
  if (!n.deployed) return nginxUndeployed(n);
  const d = nginxDraftOf(n);
  const count = (n.routes || []).length;
  // Down only when nothing is bringing it back: a Save rebuilds it, and the
  // read right after one caught it between down and up and said "down"
  // while the build was on its way to running it.
  const pill = n.state?.job?.running ? `<span class="pill stat note">deployed, rebuilding</span>`
    : n.state?.running === false ? `<span class="pill stat warn">deployed, down</span>`
    : `<span class="pill stat ok">deployed</span>`;
  // Its routes on the line; which container it is, beside the link
  // that opens it.
  const ro = n.may === "read";
  const line = [{value: count, label: count === 1 ? "route" : "routes"}, n.host_only ? {text: "on a hosting-only node"} : null,
    ro ? {text: SVC_RO} : null];
  const where = `<div class="field"><div class="hint">It runs as nginx-${esc(n.container.replace(/^nginx-/, ""))} on the ${pageLink("docker", "Containers page")}.</div></div>`;
  // The image it is pinned to, the one this AerieOS names, and Update when
  // behind: nothing asks a registry, so there is nothing to check.
  const im = n.image || {};
  const pinned = `nginx:${im.tag || "?"}${im.digest ? "" : ", not pinned to a digest yet"}`;
  // A newer build of the tag it already runs is said as that, not as the
  // same tag named twice.
  const rebuild = !!n.behind && n.behind === im.tag;
  const out = rebuild ? `a newer build of nginx:${n.behind}` : `nginx:${n.behind}`;
  const news = n.behind ? `${out} is out: Update pins it and rebuilds`
    : "the image this AerieOS names";
  // Four sections: each says its state in its head, opens
  // on one short line with the rest behind its ?, and saves what it writes
  // under itself; Remove stands apart at the page's foot.
  const pairs = Object.values(n.certs || {}).filter(c => c?.set).length;
  const image = ngSect("image", n.behind ? (rebuild ? "a newer build is out" : `${out} is out`) : `nginx:${im.tag || "?"}`,
    `<div class="field">
      <div class="sub data ngimage">${esc(pinned)}</div>
      <div class="hint${n.behind ? " warn" : ""}">${esc(news)}.${helpIcon("A node is pinned to a digest when it is deployed or updated, so a Save never moves it. A newer image comes with an update of AerieOS.")}</div>
      ${n.behind ? `<div class="actbar ngimgbar"><span class="sp"></span>
        <button type="button" class="primary" data-ngupdate>${rebuild ? "Update to the newer build" : `Update to ${esc(n.behind)}`}</button></div>` : ""}
    </div>`, {cls: n.behind ? "warn" : ""});
  const clash = (n.clash || []).length
    ? `<div class="field"><div class="hint bad">${esc(n.clash.join(", "))} ${n.clash.length === 1 ? "holds" : "hold"} a port nginx needs on this node: it listens on 80 and 443 there, so one of them has to give way.</div></div>` : "";
  const hostN = nginxHosts().length;
  const hosts = ngSect("hostnames", hostN ? `${hostN} name${hostN === 1 ? "" : "s"}` : "none yet",
    `<div class="field"><div class="hint">The names nginx on ${esc(n.name)} answers for, picked on any route below.${helpIcon(
      "Each name points at this node (a DNS record, or a tunnel's). Another node keeps a list of its own, and the same name may be on both. Added and deleted at the press.")}</div></div>
      ${nginxHostLines()}`);
  const routes = ngSect("routes", count ? `${count} route${count === 1 ? "" : "s"}` : "no route yet",
    `<div class="field addline"><div class="hint">Each hostname or path to a port a container publishes on ${esc(n.name)}.${helpIcon(
      "nginx runs on the host network and reaches a container at 127.0.0.1. A route serves 443 with the pair it picks, or with its domain's when it picks none; nothing is a default. A name nothing routes is answered by closing the connection.")}</div>
      <div class="addbar ctlrow" data-add="route"><button type="button" data-ngadd${nginxEdit?.node === n.node && nginxEdit.i === -1 ? " disabled" : ""}>Add route</button></div></div>
      <div class="field ngroutes">${nginxRoutesTable(n)}</div>`);
  // The pairs held, and Add a certificate unrolling the form under them: a
  // paste is now and then, not on every visit (the operator, step 29).
  const open = nginxCertOpen || !!(d.cert.trim() || d.key.trim());
  const certs = ngSect("certs", pairs ? `${pairs} pair${pairs === 1 ? "" : "s"}` : "none yet",
    `<div class="field"><div class="hint">The pairs this node holds, each known by its domain.${helpIcon(
      "A pair is known by the domain its names say: a wildcard pair for *.example.com is example.com's, and the same again is a renewal. A key is kept on the controller and never shown.")}</div></div>
    <div class="field ngcertadd"${open ? " hidden" : ""}><div class="addbar ctlrow">
      <button type="button" data-ngacmeopen${nginxAcmeOpen ? " disabled" : ""}>Get one from Let's Encrypt</button>
      <button type="button" data-ngcertopen>Add a certificate</button></div></div>
    <div class="ngacmeform"${nginxAcmeOpen ? "" : " hidden"}>
      <div class="field"><div class="hint">A certificate for one public name, from Let's Encrypt, kept here like a pasted pair and renewed thirty days before it ends.${helpIcon(
        "HTTP-01: Let's Encrypt fetches a token from port 80 at the name, so the name must reach this node and 80 be open to the internet; this node's nginx answers it. DNS-01: a TXT record is written through the Cloudflare API token under Controller settings, so the node need not be reachable at all; the domain must be on that Cloudflare account.")}</div></div>
      <div class="field">${formBox({fields: [
        formField("ngAcmeHost", "Hostname", `<input id="ngAcmeHost" data-ng="acmehost" placeholder="www.example.com" autocomplete="off" spellcheck="false">`),
        formField("ngAcmeMethod", "Challenge", `<select id="ngAcmeMethod" data-ng="acmemethod"><option value="http-01">HTTP-01: port 80 of this node is reachable at the name</option><option value="dns-01"${n.acme?.cf ? "" : " disabled"}>DNS-01: a record through the Cloudflare API token${n.acme?.cf ? "" : " (none set under Controller settings)"}</option></select>`),
        formField("ngAcmeEmail", "Email", `<input id="ngAcmeEmail" data-ng="acmeemail" type="email" value="${esc(n.acme?.email || "")}" placeholder="you@example.com" autocomplete="off" spellcheck="false">`,
          {help: "Where Let's Encrypt writes about this certificate (an expiry it could not renew). Optional, and kept for the renewals."})],
        foot: [`<button type="button" data-ngacmecancel>Cancel</button>`, `<button type="button" class="primary" data-ngacmego>Request</button>`]})}</div>
    </div>
    <div class="ngcertform"${open ? "" : " hidden"}>
      <div class="field">${formBox({fields: [
        formField("ngCert", "Certificate", `<textarea id="ngCert" data-ng="cert" rows="4" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----">${esc(d.cert)}</textarea>`, {wide: true}),
        formField("ngKey", "Private key", `<textarea id="ngKey" data-ng="key" rows="4" spellcheck="false" placeholder="-----BEGIN PRIVATE KEY-----">${esc(d.key)}</textarea>`, {wide: true}),
        formField("ngCertFor", "Filed under", `<input id="ngCertFor" data-ng="certfor" value="${esc(d.certFor)}" placeholder="from the certificate's names" data-ph-short="from the certificate" autocomplete="off" spellcheck="false">`,
          {help: "Left empty, the pair is filed under the domain its own names say (a wildcard's star taken off), and the routes under that domain find it. Name one only for a pair whose names say no domain (an address, localhost), or to file it under another."})],
        foot: [`<button type="button" data-ngcertcancel>Cancel</button>`, `<button type="button" class="primary" data-ngcertsave disabled>Add</button>`]})}</div>
    </div>
    ${nginxAcmeLines(n)}
    <div class="field ngcertlist">${nginxCertLines(n, d)}</div>`);
  // The page's head, deployed as undeployed: its state and what it runs.
  return `<div data-ngnode="${esc(n.node)}"${ro ? ` class="svcro"` : ""}>
    ${pageHead({cls: "toolstate", pills: pill, line})}
    ${clash}
    ${image}
    ${hosts}
    ${routes}
    ${certs}
    ${where}
    <div class="field"><div class="actbar ngfoot"><span class="sp"></span>
      <button type="button" class="danger" data-ngremove>Remove nginx</button></div></div>
  </div>`;
}

// The bar, the page's and its placeholder's:
// the node switcher, and Deploy, an undeployed node's one action, at its
// right; waiting, which node and whether it is deployed are not known yet.
function nginxBar(pnodes, n){
  // The node is its group's header's, the Machines group's, and Deploy sits in
  // an undeployed node's head, so the bar is the same on every node: none.
  return "";
}

function renderNginxInto(i){
  const d = docSurface(i, "nginx");
  if (!d) return;
  if (nginxList === null){
    // Its template: the bar and the state row's words are
    // the page's own; the node and its routes are on their way.
    d.setBar(nginxBar(null));
    drawHTML(d.list, skTpl(`${pageHead({cls: "toolstate", line: [{value: GHOST, label: "routes"}]})}${
      ["image", "hostnames", "routes", "certs"].map(k => ngSect(k, "", `<div class="field">${skRows(2)}</div>`)).join("")}`));
    loadNginx();
    return;
  }
  if (nginxErr){
    drawHTML(d.list, readFailed(nginxErr));
    wireReadAgain(d.list, () => loadNginx());
    return;
  }
  // The controller's own machine is in the header's picker as every node
  // is, and this page is not built for it: said, where its row would be.
  const own = toolOff("nginx", nginxNode) === "not offered on the controller's own machine";
  const n = own ? null : nginxPick();
  const pnodes = nginxList.map(x => ({id: x.node, name: x.name, live: x.live}));
  d.setBar(nginxBar(pnodes, n));
  patch(d.list, n ? nginxBody(n)
    : nodeLacks("nginx", nginxNode, "nginx") || noNodeYet("nginx runs on a node"));
  wireNginxTab(d.el);
}

// The open route's form as typed, into nginxForm, and a pair half pasted
// under Certificates, into the node's draft: both kept across a redraw.
function nginxReadDraft(sect, n){
  const d = nginxDraftOf(n), f = sect.querySelector(".ngform");
  if (f){
    const pick = f.querySelector('[data-ng="cert"]').value, host = f.querySelector('[data-ng="host"]');
    nginxForm = {host: host.value === "__type" ? "" : host.value, typed: host.tagName === "INPUT",
                 path: f.querySelector('[data-ng="path"]').value.trim() || "/",
                 port: f.querySelector('[data-ng="port"]').value.trim(),
                 tls: pick !== "none", cert: pick === "none" ? "" : pick};
  }
  d.cert = sect.querySelector('#ngCert')?.value || "";
  d.key = sect.querySelector('#ngKey')?.value || "";
  d.certFor = sect.querySelector('[data-ng="certfor"]')?.value.trim() || "";
  // ...and the hostname being typed to add, which is every node's list's
  // and no node's draft: a re-read drew its box empty under the typing. The
  // page is patched, so the box keeps its caret; this keeps the text
  // for a draw that writes the page whole.
  const typed = sect.querySelector("[data-nghostnew]");
  if (typed) nginxHostTyped = typed.value;
}

function wireNginxTab(root){
  // One section open at a time on a phone, sliding, as on every page.
  wireSections(root);
  const sect = root.querySelector("[data-ngnode]");
  if (!sect) return;
  const nid = sect.dataset.ngnode;
  const n = nginxList.find(x => x.node === nid);
  if (!n) return;
  // Not deployed: Deploy is the one thing on it.
  if (!n.deployed){
    const dep = root.querySelector("[data-ngdeploy]");
    if (dep) dep.onclick = async e => {
      busy(e.target, "Deploying");
      await nginxAct({action: "deploy", node: nid});
      nginxRedraw();
    };
    return;
  }
  const sync = e => {
    // "type a hostname…" picked: the pick becomes a box in its place, with
    // the same data-ng, so the draft reads it like any hostname.
    const t = e?.target;
    if (t?.matches?.('select[data-ng="host"]') && t.value === "__type"){
      const box = document.createElement("input");
      box.dataset.ng = "host"; box.placeholder = "app.example.com"; box.autocomplete = "off"; box.spellcheck = false;
      box.setAttribute("aria-label", "hostname");
      t.replaceWith(box); box.focus();
    }
    // The pair a route resolves to follows its hostname: the automatic
    // option said "no pair covers it yet" for a name picked after the
    // row was drawn.
    sect.querySelectorAll(".ngform").forEach(row => {
      const host = row.querySelector('[data-ng="host"]')?.value || "";
      const auto = row.querySelector('[data-ng="cert"] option[value=""]');
      if (auto){ const k = nginxResolve(n, host.trim().toLowerCase()); auto.textContent = `443, ${k ? `whichever pair covers it (now ${k}'s)` : "no pair covers it yet"}`; }
    });
    nginxReadDraft(sect, n);
    // A route's Save wants a hostname and a port.
    const save = sect.querySelector(".ngform [data-ngsave]");
    if (save) save.disabled = !(nginxForm?.host?.trim() && nginxForm?.port);
    const d = nginxDraftOf(n), add = sect.querySelector("[data-ngcertsave]");
    if (add) add.disabled = !(d.cert.trim() && d.key.trim());
  };
  // Set, not added: the patch keeps the section across redraws, and
  // this runs after each one.
  sect.oninput = sync;
  sect.onchange = sync;
  // A pair taken off: asked, then saved at once, since what it leaves (a
  // route's pick falling back to its domain's pair, or 80 alone) is drawn
  // from the server's answer.
  sect.querySelectorAll("[data-ngcertrm]").forEach(b => b.onclick = async () => {
    const k = b.dataset.ngcertrm;
    if (!await askYes(`Take ${k}'s pair off ${n.name}?\n\nA route that picked it falls back to what its hostname resolves to, or answers on 80 only.`)) return;
    nginxReadDraft(sect, n);
    busy(b, "Removing");
    const j = await nginxAct({action: "save", node: nid, routes: n.routes || [], drop_cert: k});
    if (!j.error){ nginxDraftOf(n).cert = nginxDraftOf(n).key = nginxDraftOf(n).certFor = ""; }
    nginxRedraw();
  });
  // The node's hostname list is saved at the press, and its draft kept: it
  // is a list beside the routes, not part of what Save sends.
  const hostAdd = sect.querySelector("[data-nghostadd]"), hostNew = sect.querySelector("[data-nghostnew]");
  if (hostAdd) hostAdd.onclick = async () => {
    const name = hostNew.value.trim();
    if (!name) return;
    nginxReadDraft(sect, n);
    busy(hostAdd, "Adding");
    await nginxAct({action: "host-add", node: nid, name});
    // On the list, the box is empty for the next; refused, what was typed stays.
    if (nginxHosts().some(h => h.name === name)) nginxHostTyped = "";
    nginxRedraw();
  };
  if (hostNew) hostNew.onkeydown = e => { if (e.key === "Enter"){ e.preventDefault(); hostAdd.click(); } };
  // Kept as it is typed, so a redraw from anywhere draws the box as it was.
  if (hostNew) hostNew.oninput = () => { nginxHostTyped = hostNew.value; };
  // A hostname's Delete asks first, as a route's does; then it leaves the
  // list on the press, the answer's list replaces it, and a refusal puts it
  // back saying why.
  sect.querySelectorAll("[data-nghostrm]").forEach(b => b.onclick = async () => {
    nginxReadDraft(sect, n);
    const name = b.dataset.nghostrm, body = {action: "host-remove", node: nid, name};
    if (!await askYes(`Delete the hostname ${name}?`)) return;
    const ahead = nginxBuilding(nid);
    const j = await drawNow(() => {
      const was = nginxHostnames;
      nginxHostnames = {...was, [nid]: (was[nid] || []).filter(h => h.name !== name)};
      nginxRedraw();
      return () => { nginxHostnames = was; nginxRedraw(); };
    }, () => postJSON("/api/nginx", body));
    await nginxLanded(body, j, ahead);
    nginxRedraw();
  });
  // A route at a time: Add route and Edit open the one form, Cancel folds it
  // back, Save writes that route into the node's list and Delete takes it
  // out of it, each sent as the list with that one change.
  const open = i => { nginxEdit = {node: nid, i}; nginxForm = null; nginxRedraw(); };
  const shut = () => { nginxEdit = null; nginxForm = null; nginxRedraw(); };
  sect.querySelector("[data-ngadd]").onclick = () => open(-1);
  sect.querySelectorAll("[data-ngedit]").forEach(b => b.onclick = () => open(+b.dataset.ngedit));
  const form = sect.querySelector(".ngform");
  if (form){
    const i = +form.dataset.i;
    form.querySelector("[data-ngcancel]").onclick = shut;
    const save = form.querySelector("[data-ngsave]");
    nginxReadDraft(sect, n);
    save.disabled = !(nginxForm?.host?.trim() && nginxForm?.port);
    save.onclick = async () => {
      nginxReadDraft(sect, n);
      const routes = (n.routes || []).map(r => ({...r}));
      const r = {...nginxForm, host: nginxForm.host.trim()};
      if (i >= 0) routes[i] = r; else routes.push(r);
      busy(save, "Saving");
      const j = await nginxAct({action: "save", node: nid, routes});
      if (!j.error){ nginxEdit = null; nginxForm = null; }
      nginxRedraw();
    };
    const del = form.querySelector("[data-ngdel]");
    if (del) del.onclick = async () => {
      const r = (n.routes || [])[i] || {};
      if (!await askYes(`Delete the route ${r.host === "*" ? "every name" : r.host}${r.path && r.path !== "/" ? r.path : ""} to port ${r.port}?`)) return;
      // Out of the list with its form folded on the press (the operator, 22
      // Nov), the rebuild's word on the row with the answer; a refusal puts
      // both back and says why.
      const body = {action: "save", node: nid, routes: (n.routes || []).filter((_, k) => k !== i)}, ahead = nginxBuilding(nid);
      const j = await drawNow(() => {
        const was = n.routes, at = nginxEdit, typed = nginxForm;
        n.routes = body.routes.map(x => ({...x}));
        nginxEdit = null; nginxForm = null;
        nginxRedraw();
        return () => { n.routes = was; nginxEdit = at; nginxForm = typed; nginxRedraw(); };
      }, () => postJSON("/api/nginx", body));
      await nginxLanded(body, j, ahead);
      nginxRedraw();
    };
  }
  // Add a certificate unrolls the form; Add writes the pair beside the
  // routes as saved (an unsaved route is Routes' to save), Cancel lets the
  // paste go and rolls the form back up.
  const certOpen = sect.querySelector("[data-ngcertopen]");
  if (certOpen) certOpen.onclick = () => {
    nginxCertOpen = true;
    certOpen.closest(".ngcertadd").hidden = true;
    const form = sect.querySelector(".ngcertform");
    slideHidden(form, true, () => form.querySelector("#ngCert")?.focus());
  };
  // A certificate from Let's Encrypt: the form unrolls, Request
  // starts it in the background, and the row follows it.
  const acmeOpen = sect.querySelector("[data-ngacmeopen]");
  if (acmeOpen) acmeOpen.onclick = () => { nginxAcmeOpen = true; nginxRedraw(); setTimeout(() => $("ngAcmeHost")?.focus(), 50); };
  const acmeCancel = sect.querySelector("[data-ngacmecancel]");
  if (acmeCancel) acmeCancel.onclick = () => { nginxAcmeOpen = false; nginxRedraw(); };
  const acmeGo = sect.querySelector("[data-ngacmego]");
  if (acmeGo) acmeGo.onclick = async () => {
    const host = (sect.querySelector('[data-ng="acmehost"]')?.value || "").trim().toLowerCase();
    const method = sect.querySelector('[data-ng="acmemethod"]')?.value || "http-01";
    const email = (sect.querySelector('[data-ng="acmeemail"]')?.value || "").trim();
    if (!host){ notify("which hostname? a public name like www.example.com", true); return; }
    busy(acmeGo, "Asking");
    const j = await nginxAct({action: "acme", node: nid, host, method, email});
    if (!j.error){ notify(`asking Let's Encrypt for ${host}: the row says how it goes, and the bell when it comes`); nginxAcmeOpen = false; }
    nginxRedraw();
  };
  const certSave = sect.querySelector("[data-ngcertsave]");
  if (certSave) certSave.onclick = async () => {
    nginxReadDraft(sect, n);
    const d = nginxDraftOf(n);
    busy(certSave, "Adding");
    const j = await nginxAct({action: "save", node: nid, routes: n.routes || [], cert: d.cert, key: d.key, cert_for: d.certFor});
    if (!j.error){
      // Where it was filed, since the key is the pair's own to say unless
      // a name was typed.
      if (j.host) notify(`${n.name}: the pair is kept as ${j.host}'s`);
      Object.assign(d, {cert: "", key: "", certFor: ""});
      nginxCertOpen = false;
    }
    nginxRedraw();
  };
  const certCancel = sect.querySelector("[data-ngcertcancel]");
  if (certCancel) certCancel.onclick = () => {
    nginxReadDraft(sect, n);
    Object.assign(nginxDraftOf(n), {cert: "", key: "", certFor: ""});
    nginxCertOpen = false;
    nginxRedraw();
  };
  const upd = sect.querySelector("[data-ngupdate]");
  if (upd) upd.onclick = async e => {
    // The dialog every update opens (page-update.js): what is pulled, and
    // that its sites are down meanwhile.
    if (!await updateAsk(nid, {label: "nginx"}, () => ({from: n.image?.tag ? `nginx:${n.image.tag}` : "",
          to: `${n.behind === n.image?.tag ? "the newer build of " : ""}nginx:${n.behind}`,
          interrupts: {sessions: 0, stops: true, says: "Every site this machine's nginx answers for is down while it pulls the new image and starts again."},
          changes: [], more: false, link: ""}))) return;
    nginxReadDraft(sect, n);
    busy(e.target, "Updating");
    await nginxAct({action: "update", node: nid});
    nginxRedraw();
  };
  const rm = sect.querySelector("[data-ngremove]");
  if (rm) rm.onclick = async e => {
    if (!await askYes(`Remove nginx from ${n.name}?\n\nThe container comes down and leaves the Containers page; the routes and certificate stay here for a redeploy.`)) return;
    busy(e.target, "Removing");
    await nginxAct({action: "remove", node: nid});
    nginxRedraw();
  };
  sync();
}
