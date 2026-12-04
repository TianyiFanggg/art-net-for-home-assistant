const PARAMETERS = {
  dimmer: "Dimmer", color_mode: "Color Mode", cct: "CCT",
  hue: "H (Hue)", saturation: "S (Saturation)", lightness: "L (Lightness)",
};
const clone = (value) => structuredClone(value);
function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (className) item.className = className;
  return item;
}
function button(text, action, className) {
  const item = node("button", text, className);
  item.type = "button";
  item.addEventListener("click", action);
  return item;
}
function numberInput(value, min, max) {
  const item = node("input");
  item.type = "number"; item.min = min; item.max = max; item.step = 1; item.value = value;
  return item;
}
function textInput(value, placeholder = "") {
  const item = node("input"); item.value = value; item.placeholder = placeholder; return item;
}
function field(label, input) {
  const item = node("label", null, "field"); item.append(node("span", label), input); return item;
}
function patchText(fixture) {
  if (!fixture) return "Removed";
  if (!fixture.patch) return "Unpatched";
  return "U" + fixture.patch.universe + " · " + Object.entries(fixture.channels)
    .map(([key, address]) => PARAMETERS[key] + " CH " + address).join(" · ");
}

let selectorLoader;
async function ensureHASelectors() {
  if (customElements.get("ha-selector")) return;
  if (!selectorLoader) {
    selectorLoader = (async () => {
      // A direct visit to a custom panel can precede the dashboard's lazy load.
      if (!window.loadCardHelpers) {
        const resolver = document.createElement("partial-panel-resolver");
        const routes = resolver._getRoutes?.({
          lovelace: {component_name: "lovelace", url_path: "lovelace"},
        });
        if (!routes?.routes?.lovelace?.load) throw new Error("Home Assistant's selector loader is unavailable. Refresh the page and try again.");
        await routes.routes.lovelace.load();
      }
      const helpers = await window.loadCardHelpers();
      const card = helpers.createCardElement({type: "entities", entities: []});
      await card.constructor.getConfigElement();
      if (!customElements.get("ha-selector")) throw new Error("Home Assistant's selector did not load. Refresh the page and try again.");
    })().catch((error) => { selectorLoader = null; throw error; });
  }
  let timeout;
  try {
    await Promise.race([
      selectorLoader,
      new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error("Loading Home Assistant controls timed out. Try again.")), 15000); }),
    ]);
  } finally { clearTimeout(timeout); }
}

function resolvedTargetEntities(explanation) {
  // Apply HA's per-target exclusions before combining entity, area, and device selections.
  const removed = new Map();
  for (const exclude of explanation.excludes) for (const item of exclude.removed) {
    const key = item.type + ":" + item.id;
    if (!removed.has(key)) removed.set(key, new Set());
    for (const entityId of item.entities) removed.get(key).add(entityId);
  }
  const entities = new Set();
  for (const item of explanation.includes) {
    const excluded = removed.get(item.type + ":" + item.id);
    for (const entityId of item.entities) if (!excluded?.has(entityId)) entities.add(entityId);
  }
  return [...entities];
}

class ArtNetPatchManager extends HTMLElement {
  constructor() {
    super(); this.attachShadow({mode: "open"});
    this._fixtures = []; this._profiles = []; this._library = []; this._entities = [];
    this._selected = new Set(); this._tab = "fixtures"; this._dirty = false;
    this._generation = 0; this._busy = false; this._filter = "";
    this._beforeUnload = (event) => { if (this._dirty) { event.preventDefault(); event.returnValue = ""; } };
  }
  set hass(value) {
    const changed = this._hass?.connection !== value.connection;
    this._hass = value;
    for (const picker of this.shadowRoot.querySelectorAll("ha-selector")) picker.hass = value;
    if (changed && this.isConnected) this._load();
  }
  set panel(value) {
    const changed = this._panel?.config?.entry_id !== value?.config?.entry_id;
    this._panel = value;
    if (changed && this.isConnected) this._load();
  }
  connectedCallback() {
    if (!this._built) this._build();
    window.addEventListener("beforeunload", this._beforeUnload);
    this._load();
  }
  disconnectedCallback() {
    this._generation++;
    this._rememberDraft();
    window.removeEventListener("beforeunload", this._beforeUnload);
  }
  _draftKey() { return "artnet-patch-draft:" + this._panel?.config?.entry_id; }
  _rememberDraft() {
    if (!this._dirty || !this._revision) return;
    try { sessionStorage.setItem(this._draftKey(), JSON.stringify({
      revision: this._revision, fixtures: this._fixtures, profiles: this._profiles,
    })); } catch (_) { /* A disabled browser store does not prevent saving to HA. */ }
  }
  _status(text, error = false) {
    this.shadowRoot.querySelector("#status").textContent = text;
    this.shadowRoot.querySelector("#status").classList.toggle("error", error);
  }
  async _request(action, extra = {}) {
    return this._hass.connection.sendMessagePromise({
      type: "artnet_light_patch/patch", entry_id: this._panel.config.entry_id, action,
      ...(action === "get" ? {} : {revision: this._revision, fixtures: this._fixtures, profiles: this._profiles}),
      ...extra,
    });
  }
  async _load(discard = false) {
    if (!this._built || !this.isConnected || !this._hass?.connection || !this._panel?.config?.entry_id) return;
    if (this._dirty && !discard) return;
    const generation = ++this._generation;
    this._busy = true; this._updateButtons();
    this._status("Loading patch…");
    try {
      const [result] = await Promise.all([this._request("get"), ensureHASelectors()]);
      if (generation !== this._generation || !this.isConnected) return;
      this._fixtures = result.fixtures; this._profiles = result.profiles;
      this._library = result.library; this._entities = result.entities;
      this._revision = result.revision; this._dirty = false; this._preview = null;
      this._selected.clear();
      if (discard) sessionStorage.removeItem(this._draftKey());
      let restored = false;
      try {
        const draft = JSON.parse(sessionStorage.getItem(this._draftKey()) || "null");
        if (draft) {
          this._fixtures = draft.fixtures; this._profiles = draft.profiles;
          this._revision = draft.revision; this._dirty = true; restored = true;
        }
      } catch (_) { /* Ignore an invalid local draft; the saved book is available. */ }
      this._render();
      this._status(restored ? "Unsaved draft restored · Preview before saving" : "Saved patch loaded");
    } catch (error) { if (generation === this._generation) this._status(error.message || String(error), true); }
    finally { if (generation === this._generation) { this._busy = false; this._updateButtons(); } }
  }
  _markDirty() {
    this._dirty = true; this._preview = null;
    this.shadowRoot.querySelector("#preview").hidden = true;
    this._status("Unsaved draft");
    const pill = this.shadowRoot.querySelector("#summary").lastElementChild;
    if (pill) pill.textContent = "Unsaved draft";
    this._rememberDraft(); this._updateButtons();
  }
  _updateButtons() {
    const acknowledged = !this._preview?.requires_shared_ack || this.shadowRoot.querySelector("#allow-shared").checked;
    this.shadowRoot.querySelector("#save").disabled = this._busy || !this._dirty || !this._preview || !acknowledged;
    this.shadowRoot.querySelector("#validate").disabled = this._busy || !this._revision;
    this.shadowRoot.querySelector("#reload").disabled = this._busy;
    this.shadowRoot.querySelector("#add").disabled = this._busy || !this._revision;
    for (const id of ["allocate", "unpatch", "remove"]) {
      this.shadowRoot.querySelector("#" + id).disabled = this._busy || !this._selected.size;
    }
    this.shadowRoot.querySelector("#selection").textContent = this._selected.size + " selected";
    const visible = this._visibleFixtures();
    const count = visible.filter((fixture) => this._selected.has(fixture.fixture_id)).length;
    const all = this.shadowRoot.querySelector("#select-all");
    all.checked = visible.length > 0 && count === visible.length;
    all.indeterminate = count > 0 && count < visible.length;
    this.shadowRoot.querySelector("main").inert = this._busy;
    this.shadowRoot.querySelector("#dialog").inert = this._busy;
  }
  async _run(action) {
    if (this._busy) return;
    this._busy = true; this._updateButtons();
    try { await action(); } catch (error) {
      const message = error.message || String(error);
      this._status(message, true);
      const dialog = this.shadowRoot.querySelector("#dialog");
      if (dialog.open) {
        let alert = dialog.querySelector(".dialog-error");
        if (!alert) {
          alert = node("p", "", "error dialog-error"); alert.setAttribute("role", "alert");
          dialog.insertBefore(alert, dialog.querySelector(".actions"));
        }
        alert.textContent = message;
      }
    }
    finally { this._busy = false; this._updateButtons(); }
  }
  async _previewDraft(extra = {}) {
    const result = await this._request("preview", extra);
    this._applyPreview(result);
  }
  _applyPreview(result) {
    this._fixtures = result.fixtures; this._profiles = result.profiles; this._library = result.library;
    this._preview = result;
    this._render();
    this._status("Preview ready · " + result.changes.length + " fixture change(s)" +
      (result.requires_shared_ack ? " · Review new shared channels below" : ""));
    this._rememberDraft();
  }
  async _save() {
    if (!this._preview) return;
    const allowShared = this.shadowRoot.querySelector("#allow-shared").checked;
    const result = await this._request("save", {allow_shared: allowShared});
    this._revision = result.revision; this._fixtures = result.fixtures; this._profiles = result.profiles;
    this._library = result.library; this._entities = result.entities;
    this._dirty = false; this._preview = null;
    sessionStorage.removeItem(this._draftKey());
    this._render(); this._status("Patch saved to Home Assistant");
  }
  _build() {
    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; height:100%; overflow:auto; color:var(--primary-text-color,#192229);
          background:var(--primary-background-color,#f4f6f8); font:14px/1.45 var(--paper-font-body1_-_font-family,system-ui,sans-serif); }
        * { box-sizing:border-box; } button,input,select { font:inherit; }
        button { cursor:pointer; padding:8px 13px; border:1px solid var(--divider-color,#ccd5dc); border-radius:7px;
          background:var(--card-background-color,#fff); color:inherit; } button:disabled { opacity:.45; cursor:default; }
        .primary { background:var(--primary-color,#007da8); color:var(--text-primary-color,#fff); border-color:transparent; }
        .danger { color:var(--error-color,#b42532); } .error { color:var(--error-color,#b42532); }
        input,select { color:inherit; background:var(--card-background-color,#fff); border:1px solid var(--divider-color,#ccd5dc);
          border-radius:6px; padding:7px 8px; min-width:0; } input[type=number] { width:76px; } input[type=checkbox] { accent-color:var(--primary-color,#007da8); }
        header { display:flex; align-items:center; gap:12px; padding:18px 24px; border-bottom:1px solid var(--divider-color,#dce1e6);
          background:var(--card-background-color,#fff); } h1 { margin:0; font-size:22px; } h2 { margin:0; font-size:17px; }
        h3 { margin:0 0 12px; font-size:15px; } p { margin:8px 0; } .muted,.note { color:var(--secondary-text-color,#5c6b75); font-size:12px; }
        .menu { border:0; padding:5px; background:transparent; font-size:21px; } #status { margin-left:auto; font-size:12px; text-align:right; }
        main { max-width:1800px; padding:22px 24px 48px; margin:auto; } .toolbar,.tabs,.summary,.bulk { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
        .toolbar { margin-bottom:16px; justify-content:space-between; } .toolbar>div { display:flex; gap:8px; flex-wrap:wrap; }
        .summary { margin-bottom:16px; } .pill { background:var(--card-background-color,#fff); padding:6px 12px; border-radius:16px; border:1px solid var(--divider-color,#dce1e6); font-size:12px; }
        .tabs { margin-bottom:14px; } .tabs button[aria-selected=true] { color:var(--primary-color,#007da8); border-color:var(--primary-color,#007da8); }
        .card { background:var(--card-background-color,#fff); border:1px solid var(--divider-color,#dce1e6); border-radius:10px; overflow:hidden; }
        .pad { padding:18px; } .bulk { margin:0 0 12px; } .bulk input[type=search] { margin-left:auto; min-width:220px; }
        .scroll { overflow:auto; } table { width:100%; border-collapse:collapse; text-align:left; } th { font-size:11px; text-transform:uppercase; letter-spacing:.05em;
          color:var(--secondary-text-color,#5c6b75); background:var(--secondary-background-color,#f7f9fa); white-space:nowrap; }
        th,td { padding:10px 12px; border-bottom:1px solid var(--divider-color,#e6eaed); vertical-align:top; }
        #fixtures { min-width:1120px; } #fixtures td { padding:10px 8px; } td .map { max-width:250px; margin-top:5px; line-height:1.7; }
        .fixture-name { width:170px; } .entity { display:block; width:250px; margin-top:5px; } .profile { max-width:215px; } tr.selected { background:rgba(3,169,244,.06); }
        ha-selector { display:block; margin-top:12px; } ha-selector.entity { margin-top:5px; }
        #preview { margin-top:20px; } #preview h2 { margin-bottom:12px; } .warnings { color:var(--warning-color,#946500); white-space:pre-line; margin:12px 0; }
        #shared-list { padding-left:20px; max-height:220px; overflow:auto; } #shared-ack { display:block; padding:12px 0; }
        #channels { display:grid; grid-template-columns:repeat(32,minmax(0,1fr)); gap:3px; margin-top:14px; }
        .slot { padding:5px 0; min-width:0; font-size:10px; border-radius:3px; height:30px; background:var(--secondary-background-color,#f7f9fa); }
        .slot.used { background:#d4edf8; color:#104d68; } .slot.shared { background:#ffe5a2; color:#674900; }
        .slot.mixed { background:#ffd9dd; color:#842837; } .slot.active { outline:2px solid var(--primary-color,#007da8); }
        #slot-detail { margin-top:14px; min-height:44px; } #library { min-width:640px; } .library-layout { min-width:240px; }
        dialog { color:inherit; background:var(--card-background-color,#fff); border:1px solid var(--divider-color,#ccd5dc); border-radius:12px;
          padding:22px; max-width:min(660px,calc(100vw - 24px)); width:600px; max-height:90vh; overflow:auto; }
        dialog.add-patch { width:1000px; max-width:calc(100vw - 24px); }
        #add-channels { margin-top:14px; } #add-channels th,#add-channels td { padding:8px; }
        #add-channels input { width:76px; } #add-channels .light { min-width:180px; }
        dialog::backdrop { background:rgba(0,0,0,.4); } .fields { display:flex; flex-wrap:wrap; gap:14px; margin:14px 0; }
        .field { display:flex; flex-direction:column; gap:5px; font-size:12px; flex:1; min-width:130px; }
        .field input[type=number] { width:100%; } .actions { display:flex; flex-wrap:wrap; gap:8px; justify-content:flex-end; margin-top:18px; }
        .empty { padding:28px; text-align:center; color:var(--secondary-text-color,#5c6b75); }
        @media(max-width:900px) { #channels { grid-template-columns:repeat(16,minmax(0,1fr)); } }
        @media(max-width:600px) { header { padding:14px 12px; } main { padding:16px 12px 32px; } h1 { font-size:18px; }
          #status { max-width:140px; } .bulk input[type=search] { width:100%; } #channels { grid-template-columns:repeat(8,minmax(0,1fr)); } }
      </style>
      <header><button class="menu" aria-label="Open sidebar">☰</button><div><h1>HA DMX Link</h1>
        <div class="muted">Fixtures · profiles · DMX addresses</div></div><span id="status" role="status">Loading…</span></header>
      <main>
        <div class="toolbar"><div><button id="add" class="primary">Add lights</button><button id="reload">Reload saved</button></div>
          <div><button id="validate">Preview changes</button><button id="save" class="primary" disabled>Save patches</button></div></div>
        <div class="summary" id="summary"></div>
        <div class="tabs" role="tablist"><button role="tab" data-tab="fixtures">Fixtures</button><button role="tab" data-tab="library">Profile library</button>
          <button role="tab" data-tab="universe">Universe map</button></div>
        <section id="tab-fixtures"><div class="bulk"><span id="selection">0 selected</span><button id="allocate">Auto-patch selected</button>
          <button id="unpatch">Unpatch selected</button><button id="remove" class="danger">Remove selected</button>
          <input id="filter" type="search" aria-label="Filter fixtures" placeholder="Find a fixture, entity, or ID"></div>
          <div class="card"><div class="scroll"><table id="fixtures"><thead><tr><th><input id="select-all" type="checkbox" aria-label="Select visible fixtures"></th>
            <th>Fixture ID</th><th>Name / HA target</th><th>Profile / channels</th><th>Status</th><th>Universe</th><th>Start address</th><th>Patch options</th>
          </tr></thead><tbody></tbody></table></div><div id="empty" class="empty" hidden>No fixtures. Add lights to your fixture book.</div></div>
          <p class="note">Edit a draft, preview the complete patch, then save. Unpatching keeps the fixture and its profile in the book.</p></section>
        <section id="tab-library" hidden><div class="toolbar"><h2>Reusable parameter layouts</h2><button id="new-profile">Create profile</button></div>
          <div class="card scroll"><table id="library"><thead><tr><th>Profile</th><th>Offsets from start</th><th>Footprint</th><th>Used by</th><th>Actions</th></tr></thead><tbody></tbody></table></div>
          <p class="note">Profiles define parameter offsets. CCT / HSL uses Color Mode: 0–127 CCT, 128–255 HSL. Editing a custom profile affects every fixture that uses it.</p></section>
        <section id="tab-universe" class="card pad" hidden><div class="toolbar"><h2>512-channel universe</h2>
          <label>Universe <input id="map-universe" type="number" min="0" max="32767" value="0" aria-label="Map universe"></label></div>
          <p class="note">Blue: assigned · Amber: shared parameter · Red: mixed parameters sharing one channel. Select a slot to inspect its owners.</p>
          <div id="channels"></div><div id="slot-detail" class="note">Select a DMX channel.</div></section>
        <section id="preview" class="card pad" hidden><h2>Patch preview</h2><p class="note">This draft is not active until you save.</p>
          <div id="warnings" class="warnings"></div><div class="scroll"><table><thead><tr><th>Fixture</th><th>Saved</th><th>Draft</th></tr></thead><tbody id="changes"></tbody></table></div>
          <h3 style="margin-top:16px">Shared channels</h3><ul id="shared-list"></ul><label id="shared-ack"><input id="allow-shared" type="checkbox"> Allow the new or changed shared channels listed above</label>
        </section>
      </main><dialog id="dialog"></dialog>`;
    this._built = true;
    const q = (id) => this.shadowRoot.querySelector("#" + id);
    this.shadowRoot.querySelector(".menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", {bubbles:true,composed:true}));
    q("reload").onclick = () => {
      if (this._dirty) this._discardDialog(); else this._load(true);
    };
    q("validate").onclick = () => this._run(() => this._previewDraft());
    q("save").onclick = () => this._run(() => this._save());
    q("allow-shared").onchange = () => this._updateButtons();
    q("add").onclick = () => this._run(() => this._addDialog());
    q("allocate").onclick = () => this._allocateDialog();
    q("unpatch").onclick = () => {
      for (const fixture of this._fixtures) if (this._selected.has(fixture.fixture_id)) fixture.patch = null;
      this._markDirty(); this._render();
    };
    q("remove").onclick = () => {
      this._fixtures = this._fixtures.filter((fixture) => !this._selected.has(fixture.fixture_id));
      this._selected.clear(); this._markDirty(); this._render();
    };
    q("filter").oninput = (event) => { this._filter = event.target.value.toLowerCase(); this._renderFixtures(); };
    q("select-all").onchange = (event) => {
      for (const fixture of this._visibleFixtures()) {
        if (event.target.checked) this._selected.add(fixture.fixture_id); else this._selected.delete(fixture.fixture_id);
      }
      this._renderFixtures(); this._updateButtons();
    };
    q("new-profile").onclick = () => this._profileDialog();
    q("map-universe").onchange = () => this._renderUniverse();
    for (const tab of this.shadowRoot.querySelectorAll("[data-tab]")) tab.onclick = () => { this._tab = tab.dataset.tab; this._renderTabs(); };
    this._updateButtons();
  }
  _allProfiles() {
    return [...this._library.filter((item) => item.builtin), ...this._profiles.map((item) => ({
      ...item, builtin:false, footprint:Math.max(...Object.values(item.channels)),
    }))];
  }
  _profile(id) { return this._allProfiles().find((profile) => profile.id === id); }
  _profileSelect(value) {
    const select = node("select", null, "profile");
    for (const profile of this._allProfiles()) {
      const option = node("option", profile.name); option.value = profile.id; select.append(option);
    }
    select.value = value;
    return select;
  }
  _assignmentSelect(value = "profile") {
    const select = node("select");
    select.setAttribute("aria-label", "Channel assignment");
    for (const [key, label] of [["profile", "Start address + overrides"], ["custom", "Fully custom"]]) {
      const option = node("option", label); option.value = key; select.append(option);
    }
    select.value = value;
    return select;
  }
  _effective(fixture) {
    if (fixture.channel_mode === "custom") return {...fixture, channels:fixture.patch ? {...fixture.custom_channels} : {}};
    const profile = this._profile(fixture.profile_id);
    return {
      ...fixture, channels:fixture.patch && profile ? Object.fromEntries(Object.entries(profile.channels).map(([key, offset]) =>
        [key, fixture.patch.overrides?.[key] ?? fixture.patch.address + offset - 1])) : {},
    };
  }
  _fixtureName(fixture) { return fixture.name || this._entities.find((item) => item.entity_id === fixture.entity_id)?.name || fixture.entity_id; }
  _visibleFixtures() {
    return this._fixtures.filter((fixture) =>
      (fixture.fixture_id + " " + this._fixtureName(fixture) + " " + fixture.entity_id).toLowerCase().includes(this._filter));
  }
  _render() {
    const patched = this._fixtures.filter((fixture) => fixture.patch);
    const summary = this.shadowRoot.querySelector("#summary");
    summary.replaceChildren(...[
      this._fixtures.length + " fixtures", patched.length + " patched",
      new Set(patched.map((fixture) => fixture.patch.universe)).size + " universe(s)",
      this._dirty ? "Unsaved draft" : "Saved configuration",
    ].map((text) => node("span", text, "pill")));
    this._renderFixtures(); this._renderLibrary(); this._renderUniverse(); this._renderPreview(); this._renderTabs(); this._updateButtons();
  }
  _renderTabs() {
    for (const name of ["fixtures", "library", "universe"]) {
      this.shadowRoot.querySelector("#tab-" + name).hidden = name !== this._tab;
      this.shadowRoot.querySelector('[data-tab="' + name + '"]').setAttribute("aria-selected", String(name === this._tab));
    }
  }
  _renderFixtures() {
    const body = this.shadowRoot.querySelector("#fixtures tbody"); body.replaceChildren();
    const visible = this._visibleFixtures();
    for (const fixture of visible) {
      const tr = node("tr"); tr.dataset.fid = fixture.fixture_id;
      tr.classList.toggle("selected", this._selected.has(fixture.fixture_id));
      const cells = Array.from({length:8}, () => tr.appendChild(node("td")));
      const check = node("input"); check.type = "checkbox"; check.checked = this._selected.has(fixture.fixture_id);
      check.setAttribute("aria-label", "Select fixture " + fixture.fixture_id);
      check.onchange = () => {
        if (check.checked) this._selected.add(fixture.fixture_id); else this._selected.delete(fixture.fixture_id);
        tr.classList.toggle("selected", check.checked); this._updateButtons();
      };
      cells[0].append(check); cells[1].textContent = fixture.fixture_id;
      const name = textInput(fixture.name, this._fixtureName(fixture)); name.className = "fixture-name";
      name.setAttribute("aria-label", "Fixture " + fixture.fixture_id + " name");
      name.onchange = () => { fixture.name = name.value; this._markDirty(); };
      const entity = node("ha-selector", null, "entity");
      entity.hass = this._hass; entity.label = "Light or light group";
      entity.selector = {entity: {filter: {domain: "light"}, exclude_entities: this._fixtures
        .filter((item) => item.fixture_id !== fixture.fixture_id).map((item) => item.entity_id)}};
      entity.setAttribute("aria-label", "Fixture " + fixture.fixture_id + " entity");
      entity.value = fixture.entity_id;
      entity.title = fixture.entity_id;
      entity.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        if (!entity.isConnected) return;
        fixture.entity_id = typeof event.detail.value === "string" ? event.detail.value : "";
        entity.value = fixture.entity_id; entity.title = fixture.entity_id;
        for (const row of this.shadowRoot.querySelectorAll("#fixtures tbody tr")) {
          const picker = row.querySelector("ha-selector");
          picker.selector = {entity: {filter: {domain: "light"}, exclude_entities: this._fixtures
            .filter((item) => item.fixture_id !== Number(row.dataset.fid)).map((item) => item.entity_id)}};
        }
        this._markDirty();
      });
      cells[2].append(name, node("div"), entity);
      const profile = this._profileSelect(fixture.profile_id); profile.setAttribute("aria-label", "Fixture " + fixture.fixture_id + " profile");
      profile.disabled = fixture.channel_mode === "custom";
      profile.onchange = () => {
        fixture.profile_id = profile.value;
        if (fixture.patch) fixture.patch.overrides = Object.fromEntries(Object.entries(fixture.patch.overrides || {})
          .filter(([key]) => key in this._profile(profile.value).channels));
        this._markDirty(); this._renderFixtures(); this._renderUniverse();
      };
      cells[3].append(profile, node("div", patchText(this._effective(fixture)), "note map"));
      cells[4].append(node("span", fixture.patch ? "Patched" : "Unpatched", "note"));
      const universe = numberInput(fixture.patch?.universe ?? 0, 0, 32767);
      const address = numberInput(fixture.patch?.address ?? 1, 1, 512);
      for (const [key, input] of [["universe",universe],["address",address]]) {
        input.disabled = !fixture.patch || (key === "address" && fixture.channel_mode === "custom");
        input.setAttribute("aria-label", "Fixture " + fixture.fixture_id + " " + key);
        input.onchange = () => {
          fixture.patch[key] = Number(input.value);
          this._markDirty();
          cells[3].querySelector(".map").textContent = patchText(this._effective(fixture)); this._renderUniverse();
        };
      }
      cells[5].append(universe); cells[6].append(address);
      const overrides = button("Edit channels", () => this._overrideDialog(fixture));
      cells[7].append(overrides, node("div", fixture.channel_mode === "custom" ? "Fully custom" : Object.keys(fixture.patch?.overrides || {}).length + " overrides", "note"));
      body.append(tr);
    }
    this.shadowRoot.querySelector("#empty").hidden = visible.length > 0;
    const all = this.shadowRoot.querySelector("#select-all");
    const count = visible.filter((fixture) => this._selected.has(fixture.fixture_id)).length;
    all.checked = visible.length > 0 && count === visible.length; all.indeterminate = count > 0 && count < visible.length;
  }
  _renderLibrary() {
    const body = this.shadowRoot.querySelector("#library tbody"); body.replaceChildren();
    for (const profile of this._allProfiles()) {
      const tr = node("tr"); const count = this._fixtures.filter((fixture) => fixture.profile_id === profile.id).length;
      const actions = node("td");
      if (profile.builtin) actions.textContent = "Built-in";
      else {
        const remove = button("Delete", () => {
          this._profiles = this._profiles.filter((item) => item.id !== profile.id); this._markDirty(); this._render();
        }, "danger");
        remove.disabled = count > 0;
        if (count) remove.title = "Choose another profile on these fixtures before deleting it.";
        actions.append(button("Edit", () => this._profileDialog(profile)), remove);
      }
      tr.append(node("td", profile.name), node("td", Object.entries(profile.channels).map(([key,offset]) => offset + ": " + PARAMETERS[key]).join(" · "), "library-layout"),
        node("td", profile.footprint), node("td", count + " fixtures"), actions); body.append(tr);
    }
  }
  _renderUniverse() {
    const universe = Number(this.shadowRoot.querySelector("#map-universe").value);
    const owners = new Map();
    for (const fixture of this._fixtures) if (fixture.patch?.universe === universe) {
      for (const [parameter,address] of Object.entries(this._effective(fixture).channels)) {
        if (!owners.has(address)) owners.set(address, []);
        owners.get(address).push({fixture,parameter});
      }
    }
    const grid = this.shadowRoot.querySelector("#channels"); grid.replaceChildren();
    for (let address = 1; address <= 512; address++) {
      const items = owners.get(address) || [];
      const mixed = new Set(items.map((item) => item.parameter)).size > 1;
      const slot = button(address, () => {
        const detail = this.shadowRoot.querySelector("#slot-detail");
        detail.replaceChildren(node("strong", "U" + universe + " · CH " + address));
        if (!items.length) detail.append(node("div", "Available"));
        for (const {fixture,parameter} of items) detail.append(node("div",
          "#" + fixture.fixture_id + " " + this._fixtureName(fixture) + " · " + PARAMETERS[parameter]));
        for (const cell of grid.children) cell.classList.remove("active");
        slot.classList.add("active");
      }, "slot" + (items.length ? mixed ? " mixed" : items.length > 1 ? " shared" : " used" : ""));
      slot.title = "CH " + address + (items.length ? " · " + items.map(({fixture,parameter}) => "#" + fixture.fixture_id + " " + PARAMETERS[parameter]).join(" / ") : " · Available");
      grid.append(slot);
    }
  }
  _renderPreview() {
    const preview = this.shadowRoot.querySelector("#preview"); preview.hidden = !this._preview;
    if (!this._preview) return;
    this.shadowRoot.querySelector("#warnings").textContent = this._preview.warnings.join("\n");
    const changes = this.shadowRoot.querySelector("#changes"); changes.replaceChildren();
    for (const change of this._preview.changes) {
      const tr = node("tr");
      const before = change.before; const after = change.after;
      tr.append(node("td", "#" + change.fixture_id + " " + this._fixtureName(after || before)),
        node("td", before ? before.entity_id + " · " + before.profile_name + " · " + patchText(before) : "New fixture"),
        node("td", after ? after.entity_id + " · " + after.profile_name + " · " + patchText(after) : "Removed"));
      changes.append(tr);
    }
    if (!this._preview.changes.length) { const tr = node("tr"); const td = node("td", "No fixture address changes. Profile-library edits will also be saved."); td.colSpan = 3; tr.append(td); changes.append(tr); }
    const shared = this.shadowRoot.querySelector("#shared-list"); shared.replaceChildren();
    for (const item of this._preview.sharing) shared.append(node("li",
      "U" + item.universe + " · CH " + item.address + " · " +
      item.owners.map((owner) => "#" + owner.fixture_id + " " + PARAMETERS[owner.parameter]).join(" / ") +
      (item.kind === "mixed_parameters" ? " — Mixed parameters share this slot" : " — Shared parameter")));
    if (!this._preview.sharing.length) shared.append(node("li", "No shared channels."));
    this.shadowRoot.querySelector("#shared-ack").hidden = !this._preview.requires_shared_ack;
    this.shadowRoot.querySelector("#allow-shared").checked = false;
  }
  _dialog(title) {
    const dialog = this.shadowRoot.querySelector("#dialog"); dialog.replaceChildren(node("h2", title));
    dialog.classList.remove("add-patch");
    if (!dialog.open) dialog.showModal(); return dialog;
  }
  _dialogActions(dialog, label, action) {
    const actions = node("div", null, "actions");
    actions.append(button("Cancel", () => dialog.close()), button(label, action, "primary")); dialog.append(actions);
  }
  _discardDialog() {
    const dialog = this._dialog("Discard unsaved draft?");
    dialog.append(node("p", "Reload the configuration saved in Home Assistant."));
    this._dialogActions(dialog, "Discard and reload", () => { dialog.close(); this._load(true); });
  }
  async _addDialog() {
    await ensureHASelectors();
    const dialog = this._dialog("Add lights and patch channels");
    dialog.classList.add("add-patch");
    const assignment = this._assignmentSelect();
    const profile = this._profileSelect("hsl"); profile.setAttribute("aria-label", "New fixture profile");
    const universe = numberInput(0,0,32767); const address = numberInput(1,1,512); const gap = numberInput(0,0,511);
    universe.setAttribute("aria-label","New lights universe"); address.setAttribute("aria-label","New lights start address"); gap.setAttribute("aria-label","New lights address gap");
    const allocationFields = node("div",null,"fields");
    allocationFields.append(field("Mode / profile",profile),field("Universe (zero-based)",universe),field("Start address",address),field("Address gap",gap));
    const strategy = node("select"); strategy.setAttribute("aria-label","New lights allocation");
    for (const [value,text] of [["sequential","Sequential · skip occupied channels"],["shared","Linked · same start address"]]) {
      const option = node("option",text); option.value=value; strategy.append(option);
    }
    const picker = node("ha-selector");
    picker.hass = this._hass;
    picker.selector = {target: {entity: {domain: "light"}, primary_entities_only: true}};
    picker.value = {}; picker.label = "Lights, devices, or areas";
    picker.setAttribute("aria-label", "Select Home Assistant lights");
    const selection = node("p", "Choose lights using Home Assistant's target selector.", "note");
    selection.id = "target-selection";
    const existing = new Set(this._fixtures.map((fixture) => fixture.entity_id));
    const customDrafts = new Map();
    let picked = []; let generation = 0; let allocationGeneration = 0;
    let pending = null; let pendingIds = [];
    const channels = node("div",null,"scroll"); channels.id = "add-channels"; channels.hidden = true;
    const allocationStatus = node("p","","note"); allocationStatus.id = "add-allocation-status";
    const knownLights = new Set(this._entities.map((entity) => entity.entity_id));
    const hint = node("p", "", "note");
    dialog.append(picker, selection, field("Channel assignment", assignment), allocationFields, field("Allocation",strategy), allocationStatus, channels, hint);
    const prepare = async () => {
      const current = ++allocationGeneration;
      const isCustom = assignment.value === "custom";
      for (const input of [profile,address,gap,strategy]) input.disabled = isCustom;
      hint.textContent = isCustom
        ? "Enter absolute channels (1–512); 0 disables a parameter. H, S and L must be assigned together. Color Mode is required only when using both CCT and HSL. Save patches activates the draft."
        : "Patch adds these lights to the draft. Use Save patches to activate them. Changing the mode or allocation resets channel edits.";
      pending = null; pendingIds = []; patchButton.disabled = true; channels.hidden = true;
      dialog.querySelector(".dialog-error")?.remove();
      allocationStatus.classList.remove("error"); allocationStatus.textContent = "";
      if (!picked.length) return;
      allocationStatus.textContent = "Preparing channel assignments…";
      const firstId = Math.max(0, ...this._fixtures.map((fixture) => fixture.fixture_id)) + 1;
      const ids = picked.map((_,index) => firstId+index);
      const additions = picked.map((entityId,index) => ({
        fixture_id:ids[index],name:"",entity_id:entityId,profile_id:profile.value,patch:null,
      }));
      if (isCustom) {
        for (const fixture of additions) {
          fixture.channel_mode = "custom";
          fixture.custom_channels = {...(customDrafts.get(fixture.entity_id) || {})};
          fixture.patch = {universe:Number(universe.value), address:1, overrides:{}};
        }
        pending = [...clone(this._fixtures), ...additions]; pendingIds = ids;
        const table = node("table"); const head = node("thead"); const header = node("tr");
        header.append(node("th","Light"), ...Object.values(PARAMETERS).map((label)=>node("th",label)));
        head.append(header); table.append(head);
        const body = node("tbody");
        for (const fixture of additions) {
          const row = node("tr"); row.append(node("td",this._fixtureName(fixture),"light"));
          for (const [key,label] of Object.entries(PARAMETERS)) {
            const input = numberInput(fixture.custom_channels[key] || 0,0,512);
            input.setAttribute("aria-label",fixture.entity_id+" "+label+" channel");
            input.oninput = () => {
              const value = Number(input.value);
              if (value === 0) delete fixture.custom_channels[key]; else fixture.custom_channels[key] = value;
              customDrafts.set(fixture.entity_id, {...fixture.custom_channels});
              dialog.querySelector(".dialog-error")?.remove();
            };
            const cell = node("td"); cell.append(input); row.append(cell);
          }
          body.append(row);
        }
        table.append(body); channels.replaceChildren(table); channels.hidden = false;
        allocationStatus.textContent = "Fully custom · each light uses exactly the channels you enter.";
        patchButton.disabled = false;
        return;
      }
      try {
        const result = await this._request("auto",{
          fixtures:[...clone(this._fixtures),...additions],
          allocation:{fixture_ids:ids,universe:Number(universe.value),address:Number(address.value),
            gap:Number(gap.value),shared:strategy.value==="shared"},
        });
        if (current !== allocationGeneration || !dialog.open || !picker.isConnected) return;
        pending = result.fixtures; pendingIds = ids;
        const parameters = Object.keys(this._profile(profile.value).channels);
        const table = node("table"); const head = node("thead"); const header = node("tr");
        header.append(node("th","Light"),node("th","Patch"),...parameters.map((key)=>node("th",PARAMETERS[key])));
        head.append(header); table.append(head);
        const body = node("tbody");
        for (const fixture of pending.filter((item)=>ids.includes(item.fixture_id))) {
          const row = node("tr");
          const light = node("td",this._fixtureName(fixture),"light");
          light.append(node("div",fixture.entity_id,"note"));
          row.append(light,node("td","U"+fixture.patch.universe+" · CH "+fixture.patch.address));
          for (const key of parameters) {
            const defaultAddress = fixture.patch.address + this._profile(fixture.profile_id).channels[key]-1;
            const input = numberInput(defaultAddress,1,512);
            input.setAttribute("aria-label",fixture.entity_id+" "+PARAMETERS[key]+" channel");
            input.onchange = () => {
              dialog.querySelector(".dialog-error")?.remove();
              const value = Number(input.value);
              if (value === defaultAddress) delete fixture.patch.overrides[key];
              else fixture.patch.overrides[key] = value;
            };
            const cell = node("td"); cell.append(input); row.append(cell);
          }
          body.append(row);
        }
        table.append(body); channels.replaceChildren(table); channels.hidden = false;
        allocationStatus.textContent = "Channel assignments ready · edit any channel before patching.";
        patchButton.disabled = false;
      } catch (error) {
        if (current !== allocationGeneration || !dialog.open || !picker.isConnected) return;
        allocationStatus.textContent = error.message || String(error); allocationStatus.classList.add("error");
      }
    };
    for (const input of [assignment,profile,universe,address,gap,strategy]) input.onchange = prepare;
    picker.addEventListener("value-changed", async (event) => {
      event.stopPropagation();
      const current = ++generation;
      const target = clone(event.detail.value || {});
      picker.value = target; picked = []; pending = null; pendingIds = []; ++allocationGeneration;
      patchButton.disabled = true; channels.hidden = true; allocationStatus.textContent = "";
      selection.classList.remove("error");
      const hasSelection = ["entity_id", "device_id", "area_id", "floor_id", "label_id"].some((key) =>
        Array.isArray(target[key]) ? target[key].length : Boolean(target[key]));
      if (!hasSelection) { selection.textContent = "Choose lights using Home Assistant's target selector."; return; }
      selection.textContent = "Resolving selected lights…";
      try {
        const result = await this._hass.connection.sendMessagePromise({
          type: "explain_target", target, expand_group: false, primary_entities_only: true,
        });
        if (current !== generation || !dialog.open || !picker.isConnected) return;
        const lights = resolvedTargetEntities(result).filter((id) => id.startsWith("light.") &&
          (knownLights.has(id) || this._hass.states?.[id]));
        picked = lights.filter((id) => !existing.has(id));
        const skipped = lights.length - picked.length;
        selection.textContent = picked.length + " new light(s)" + (skipped ? " · " + skipped + " already in the fixture book" : "");
        await prepare();
      } catch (error) {
        if (current !== generation || !dialog.open || !picker.isConnected) return;
        selection.textContent = error.message || String(error); selection.classList.add("error");
      }
    });
    this._dialogActions(dialog, "Patch", () => this._run(async () => {
      if (!pending) return;
      const result = await this._request("preview",{fixtures:pending});
      for (const entityId of picked) {
        if (!this._entities.some((item) => item.entity_id === entityId)) this._entities.push({
          entity_id: entityId, name: this._hass.states?.[entityId]?.attributes.friendly_name || entityId,
        });
      }
      this._selected = new Set(pendingIds);
      this._tab = "fixtures"; this._filter = ""; this.shadowRoot.querySelector("#filter").value = "";
      dialog.close(); this._dirty = true; this._applyPreview(result);
    }));
    const patchButton = dialog.querySelector(".actions .primary");
    patchButton.disabled = true;
    await prepare();
  }
  _allocateDialog() {
    const dialog = this._dialog("Auto-patch " + this._selected.size + " fixtures");
    const universe = numberInput(0,0,32767); const address = numberInput(1,1,512); const gap = numberInput(0,0,511);
    universe.setAttribute("aria-label","Allocation universe"); address.setAttribute("aria-label","Allocation start address"); gap.setAttribute("aria-label","Address gap");
    const fields = node("div",null,"fields"); fields.append(field("Universe (zero-based)",universe),field("Start address",address),field("Address gap",gap));
    const strategy = node("select");
    for (const [value,text] of [["sequential","Sequential · skip occupied channels"],["shared","Linked · same start address"]]) { const option = node("option",text); option.value=value; strategy.append(option); }
    strategy.setAttribute("aria-label","Allocation strategy");
    dialog.append(fields,field("Allocation",strategy),node("p","Fixture-ID order. Sequential allocation keeps each profile in one universe. Repatching resets individual overrides on these fixtures.", "note"));
    this._dialogActions(dialog,"Prepare patch",() => this._run(async () => {
      const result = await this._request("auto",{allocation:{
        fixture_ids:[...this._selected].sort((a,b)=>a-b),universe:Number(universe.value),address:Number(address.value),
        gap:Number(gap.value),shared:strategy.value==="shared",
      }});
      this._dirty = true; dialog.close(); this._applyPreview(result);
    }));
  }
  _overrideDialog(fixture) {
    const dialog = this._dialog("Fixture #" + fixture.fixture_id + " · Patch options");
    const assignment = this._assignmentSelect(fixture.channel_mode || "profile");
    const universe = numberInput(fixture.patch?.universe ?? 0,0,32767);
    universe.setAttribute("aria-label", "Patch universe");
    const address = numberInput(fixture.patch?.address ?? 1,1,512);
    address.setAttribute("aria-label", "Patch start address");
    const heading = node("div",null,"fields");
    heading.append(field("Channel assignment",assignment),field("Universe (zero-based)",universe),field("Start address",address));
    const hint = node("p","","note");
    const fields = node("div",null,"fields");
    let inputs = {};
    const drafts = {
      profile:{...fixture.patch?.overrides},
      custom:{...(fixture.custom_channels || this._effective(fixture).channels)},
    };
    const render = () => {
      const isCustom = assignment.value === "custom";
      address.disabled = isCustom;
      hint.textContent = isCustom
        ? "Absolute channels: 1–512. Use 0 to disable a parameter. H, S and L must be assigned together; Color Mode is required only for CCT / HSL switching."
        : "Use 0 to inherit the profile offset. Enter an absolute channel to override it.";
      fields.replaceChildren(); inputs = {};
      const parameters = isCustom ? PARAMETERS : this._profile(fixture.profile_id).channels;
      for (const key of Object.keys(parameters)) {
        const input = numberInput(drafts[assignment.value][key] || 0,0,512);
        input.setAttribute("aria-label",PARAMETERS[key]+(isCustom ? " channel" : " override"));
        input.oninput = () => { drafts[assignment.value][key] = Number(input.value); };
        inputs[key] = input;
        const label = PARAMETERS[key] + (isCustom ? "" : " · default CH " + (Number(address.value) + parameters[key] - 1));
        fields.append(field(label,input));
      }
    };
    assignment.onchange = render; address.onchange = render;
    dialog.append(heading,hint,fields); render();
    this._dialogActions(dialog,"Apply to draft",() => this._run(async () => {
      const fixtures = clone(this._fixtures);
      const target = fixtures.find((item) => item.fixture_id === fixture.fixture_id);
      const values = Object.fromEntries(Object.entries(inputs).map(([key,input]) => [key,Number(input.value)]).filter(([,value]) => value !== 0));
      target.patch = {universe:Number(universe.value),address:Number(address.value),overrides:{...fixture.patch?.overrides}};
      if (assignment.value === "custom") {
        target.channel_mode = "custom"; target.custom_channels = values;
      } else {
        delete target.channel_mode; delete target.custom_channels;
        target.patch.overrides = values;
      }
      const result = await this._request("preview",{fixtures});
      dialog.close(); this._dirty = true; this._applyPreview(result);
    }));
  }
  _profileDialog(profile = null) {
    const dialog = this._dialog(profile ? "Edit profile" : "Create profile");
    const name = textInput(profile?.name || ""); name.setAttribute("aria-label","Profile name");
    dialog.append(field("Profile name",name),node("p","Offsets start at 1. Use 0 to omit a parameter. H, S, and L form a complete set.", "note"));
    const fields = node("div",null,"fields"); const inputs={};
    for (const [key,label] of Object.entries(PARAMETERS)) {
      const input=numberInput(profile?.channels[key] || 0,0,512); input.setAttribute("aria-label",label+" offset");
      inputs[key]=input; fields.append(field(label+" offset",input));
    }
    dialog.append(fields);
    this._dialogActions(dialog,"Apply profile",() => this._run(async () => {
      const updated={id:profile?.id || "custom_"+Date.now().toString(36),name:name.value,
        channels:Object.fromEntries(Object.entries(inputs).filter(([,input])=>Number(input.value)!==0).map(([key,input])=>[key,Number(input.value)]))};
      const profiles=[...this._profiles.filter((item)=>item.id!==updated.id),updated];
      // Removed parameters also lose their overrides; effective channel changes are previewed.
      const fixtures=clone(this._fixtures);
      for (const fixture of fixtures) if (fixture.profile_id===updated.id && fixture.patch) {
        fixture.patch.overrides=Object.fromEntries(Object.entries(fixture.patch.overrides || {}).filter(([key])=>key in updated.channels));
      }
      const result=await this._request("preview",{profiles,fixtures});
      this._dirty=true; dialog.close(); this._applyPreview(result);
    }));
  }
}
if (!customElements.get("artnet-patch-manager")) customElements.define("artnet-patch-manager",ArtNetPatchManager);
