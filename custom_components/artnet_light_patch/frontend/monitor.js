const INPUT_LABELS = {
  live: "Receiving", no_frame: "No frame", stale: "Signal stale", short_frame: "Frame too short",
};
const OUTPUT_LABELS = {
  released: "Art-Net control released", blackout: "Blackout active", sending: "Sending to HA",
  retry_wait: "Retry pending", unavailable: "Light unavailable", waiting_for_on: "Waiting for light to be on",
  unchanged: "Values unchanged", rate_limited: "Waiting for rate limit", queued: "Queued",
  waiting_input: "Waiting for input", ...INPUT_LABELS,
};
const RESULT_LABELS = { accepted: "HA accepted", sending: "Sending", error: "Error", cancelled: "Cancelled" };
const PARAMETER_LABELS = {
  dimmer: "Dimmer", cct: "CCT", hue: "H (Hue)", saturation: "S (Saturation)",
  lightness: "L (Lightness)", color_mode: "Color Mode",
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function put(node, value) {
  const text = String(value ?? "—");
  if (node.textContent !== text) node.textContent = text;
}

function percent(value) {
  return value == null ? "Keep current" : `${Math.round(value / 255 * 100)}%`;
}

function age(value) {
  if (value == null) return "Never received";
  return value < 1000 ? `${value} ms ago` : `${(value / 1000).toFixed(1)} s ago`;
}

function json(value) {
  return value == null ? "—" : JSON.stringify(value, null, 2);
}

function timestamp(value) {
  return value == null ? "—" : new Date(value).toLocaleTimeString();
}

class ArtNetLightMonitor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rows = new Map();
    this._selected = null;
    this._filter = "";
    this._generation = 0;
    this._unsubscribe = null;
    this._retryTimer = null;
    this._connection = null;
    this._snapshot = null;
  }

  set hass(value) {
    this._hass = value;
    if (value.connected === false) this._connectionStatus("Disconnected from Home Assistant", true);
    if (this.isConnected && this._connection !== value.connection) this._subscribe();
  }

  set panel(value) {
    const changed = this._panel?.config?.entry_id !== value?.config?.entry_id;
    this._panel = value;
    if (changed && this.isConnected) this._subscribe();
  }

  connectedCallback() {
    if (!this._built) this._build();
    this._subscribe();
  }

  disconnectedCallback() {
    this._disconnect();
  }

  _disconnect() {
    this._generation++;
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
    const unsubscribe = this._unsubscribe;
    this._unsubscribe = null;
    this._connection = null;
    if (unsubscribe) Promise.resolve(unsubscribe()).catch(() => {});
  }

  async _subscribe() {
    this._disconnect();
    const connection = this._hass?.connection;
    const entryId = this._panel?.config?.entry_id;
    if (!this.isConnected || !connection || !entryId || !this._built) return;
    const generation = this._generation;
    this._connection = connection;
    this._connectionStatus("Connecting…");
    const request = { type: "artnet_light_patch/monitor/subscribe", entry_id: entryId };
    if (this._selected) request.entity_id = this._selected;
    try {
      const unsubscribe = await connection.subscribeMessage((snapshot) => {
        if (generation !== this._generation || !this.isConnected) return;
        if (!snapshot.available) {
          this._connectionStatus(snapshot.error || "Integration stopped", true);
          if (!this._retryTimer) {
            this._retryTimer = setTimeout(() => this._subscribe(), 2000);
          }
          return;
        }
        this._snapshot = snapshot;
        this._connectionStatus("Live · refreshes every 0.5 s");
        this._render();
      }, request);
      if (generation !== this._generation || !this.isConnected) {
        await unsubscribe();
      } else {
        this._unsubscribe = unsubscribe;
      }
    } catch (error) {
      if (generation !== this._generation || !this.isConnected) return;
      this._connectionStatus(error.message || String(error), true);
      if (error.code === "not_loaded") {
        this._retryTimer = setTimeout(() => this._subscribe(), 2000);
      }
    }
  }

  _connectionStatus(message, error = false) {
    if (!this._built) return;
    put(this._status, message);
    this._status.classList.toggle("error", error);
  }

  _build() {
    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; height:100%; overflow:auto; color:var(--primary-text-color,#192229);
          background:var(--primary-background-color,#f4f6f8); font:14px/1.5 var(--paper-font-body1_-_font-family,system-ui,sans-serif); }
        * { box-sizing:border-box; } button,input { font:inherit; }
        header { display:flex; align-items:center; gap:16px; padding:20px 28px;
          background:var(--card-background-color,#fff); border-bottom:1px solid var(--divider-color,#dce1e6); }
        h1 { margin:0; font-size:22px; letter-spacing:-.5px; } h2 { margin:0; font-size:17px; }
        h3 { margin:0 0 12px; font-size:13px; text-transform:uppercase; letter-spacing:.08em; color:var(--secondary-text-color,#5c6b75); }
        .menu { border:0; background:transparent; color:inherit; padding:8px; font-size:20px; cursor:pointer; }
        .subtitle,.muted { color:var(--secondary-text-color,#5c6b75); font-size:12px; }
        #status { margin-left:auto; font-size:12px; } .error { color:var(--error-color,#b42532)!important; }
        main { max-width:1600px; margin:auto; padding:24px 28px 48px; }
        .summary { display:flex; flex-wrap:wrap; gap:10px; margin-bottom:20px; }
        .pill { padding:6px 12px; border:1px solid var(--divider-color,#dce1e6); border-radius:18px;
          background:var(--card-background-color,#fff); font-size:12px; }
        .toolbar { display:flex; gap:16px; align-items:center; justify-content:space-between; margin-bottom:12px; }
        input { min-width:220px; padding:9px 12px; border:1px solid var(--divider-color,#ccd5dc); border-radius:8px;
          color:inherit; background:var(--card-background-color,#fff); }
        .card { background:var(--card-background-color,#fff); border:1px solid var(--divider-color,#dce1e6);
          border-radius:12px; overflow:hidden; }
        .scroll { overflow:auto; } table { width:100%; border-collapse:collapse; text-align:left; }
        th { color:var(--secondary-text-color,#5c6b75); font-size:11px; letter-spacing:.06em; text-transform:uppercase;
          font-weight:600; padding:12px 16px; background:var(--secondary-background-color,#f7f9fa); white-space:nowrap; }
        td { padding:13px 16px; border-top:1px solid var(--divider-color,#e6eaed); vertical-align:top; }
        #fixtures { min-width:840px; } tr.selected { background:var(--primary-color-light,rgba(3,169,244,.08)); }
        .fixture { display:block; border:0; padding:0; color:var(--primary-color,#007da8); background:transparent;
          cursor:pointer; text-align:left; font-weight:600; } .fixture:hover { text-decoration:underline; }
        .state { font-weight:600; } .good { color:var(--success-color,#25814d); }
        #empty { text-align:center; padding:26px; color:var(--secondary-text-color,#5c6b75); }
        #detail { margin-top:24px; } .detail-heading { margin-bottom:14px; }
        .grid { display:grid; grid-template-columns:1fr 1fr; gap:16px; }
        .detail-card { padding:18px; min-width:0; } pre { margin:8px 0 0; font:12px/1.6 ui-monospace,monospace;
          white-space:pre-wrap; overflow-wrap:anywhere; color:inherit; }
        .channel-table th,.channel-table td { padding:6px 10px 6px 0; background:transparent; }
        .channel-table td { border:0; } .history { margin-top:16px; } .history td { font-size:12px; }
        .history pre { margin:0; min-width:200px; } .note { margin:12px 0 0; color:var(--secondary-text-color,#5c6b75); font-size:12px; }
        .placeholder { margin-top:24px; padding:20px; text-align:center; color:var(--secondary-text-color,#5c6b75); }
        @media(max-width:700px) { header { padding:14px 12px; gap:8px; } main { padding:16px 12px 32px; }
          h1 { font-size:18px; } #status { max-width:140px; text-align:right; } .grid { grid-template-columns:1fr; }
          .toolbar { flex-wrap:wrap; } input { width:100%; } }
      </style>
      <header><button class="menu" aria-label="Open sidebar">☰</button>
        <div><h1>HA DMX Link Monitor</h1><div class="subtitle">DMX input · decoded targets · Home Assistant feedback</div></div>
        <span id="status" role="status">Connecting…</span></header>
      <main><div class="summary"><span class="pill" id="control"></span><span class="pill" id="sender"></span>
          <span class="pill" id="universes"></span><span class="pill" id="rate"></span></div>
        <div class="toolbar"><h2>Patched lights <span id="count" class="muted"></span></h2>
          <input type="search" placeholder="Find a light or entity…" aria-label="Filter lights"></div>
        <div class="card"><div class="scroll"><table id="fixtures"><thead><tr>
          <th>Light</th><th>DMX input</th><th>Mode</th><th>Decoded target</th><th>HA reported</th><th>Output</th>
        </tr></thead><tbody></tbody></table></div><div id="empty" hidden></div></div>
        <div id="placeholder" class="card placeholder">Select a light to inspect its channels and last 20 commands.</div>
        <section id="detail" hidden><div class="detail-heading"><h2 id="detail-name"></h2><div id="detail-id" class="muted"></div></div>
          <div class="grid"><div class="card detail-card"><h3>1 · Raw DMX channels</h3><div id="frame-meta" class="muted"></div>
            <table class="channel-table"><thead><tr><th>Parameter</th><th>Address</th><th>Value</th></tr></thead><tbody id="channels"></tbody></table><div id="unpatched" class="note"></div></div>
            <div class="card detail-card"><h3>2 · Decoded target</h3><div id="decode-status" class="muted"></div><pre id="decoded"></pre></div>
            <div class="card detail-card"><h3>3 · Last actual HA command</h3><div id="command-status" class="muted"></div><pre id="command"></pre></div>
            <div class="card detail-card"><h3>4 · HA reported state</h3><div id="reported-time" class="muted"></div><pre id="reported"></pre></div></div>
          <div class="card history"><div class="detail-card"><h3>Recent commands · latest first</h3>
            <div class="scroll"><table><thead><tr><th>Time</th><th>Action</th><th>Result</th><th>Duration</th><th>Service data / error</th></tr></thead><tbody id="history"></tbody></table></div>
            <p class="note">HA accepted means the service call completed. HA reported values come from the device integration. History is kept in memory for this session.</p>
          </div></div></section>
      </main>`;
    this._built = true;
    this._status = this.shadowRoot.querySelector("#status");
    this._body = this.shadowRoot.querySelector("#fixtures tbody");
    this.shadowRoot.querySelector(".menu").addEventListener("click", () => {
      this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
    });
    this.shadowRoot.querySelector("input").addEventListener("input", (event) => {
      this._filter = event.target.value.toLowerCase();
      this._renderRows();
    });
  }

  _target(row) {
    if (this._snapshot.blackout) return "Off · Blackout";
    if (!row.decoded) return "—";
    if (row.decoded.error) return "Decode error";
    if (row.decoded.action === "light.turn_off") return "Off";
    const data = row.decoded.data || {};
    const color = data.color_temp_kelvin != null ? ` · ${data.color_temp_kelvin} K` : "";
    return percent(row.decoded.brightness) + color;
  }

  _render() {
    const snapshot = this._snapshot;
    if (!snapshot) return;
    put(this.shadowRoot.querySelector("#control"), snapshot.blackout ? "Blackout active" : snapshot.enabled ? "Art-Net control enabled" : "Art-Net control released");
    put(this.shadowRoot.querySelector("#sender"), `Sender ${snapshot.sender || "—"}`);
    put(this.shadowRoot.querySelector("#universes"), `${snapshot.fresh_universes} live universe(s)`);
    put(this.shadowRoot.querySelector("#rate"), `Output limit ${snapshot.update_rate}/s per light`);
    this._renderRows();
    this._renderDetail();
  }

  _renderRows() {
    if (!this._snapshot) return;
    const fixtures = this._snapshot.fixtures;
    const present = new Set(fixtures.map((row) => row.entity_id));
    for (const [key, nodes] of this._rows) {
      if (!present.has(key)) { nodes.tr.remove(); this._rows.delete(key); }
    }
    let shown = 0;
    fixtures.forEach((row, index) => {
      let nodes = this._rows.get(row.entity_id);
      if (!nodes) {
        const tr = element("tr");
        const cells = Array.from({ length: 6 }, () => tr.appendChild(element("td")));
        const button = cells[0].appendChild(element("button", "", "fixture"));
        const entity = cells[0].appendChild(element("div", row.entity_id, "muted"));
        button.addEventListener("click", () => {
          this._selected = row.entity_id;
          this._render();
          this._subscribe();
        });
        const input = cells[1].appendChild(element("div"));
        const address = cells[1].appendChild(element("div", "", "muted"));
        const reported = cells[4].appendChild(element("div"));
        const reportedTime = cells[4].appendChild(element("div", "", "muted"));
        const output = cells[5].appendChild(element("div"));
        const result = cells[5].appendChild(element("div", "", "muted"));
        nodes = { tr, cells, button, entity, input, address, reported, reportedTime, output, result };
        this._rows.set(row.entity_id, nodes);
      }
      if (this._body.children[index] !== nodes.tr) this._body.insertBefore(nodes.tr, this._body.children[index] || null);
      nodes.tr.hidden = !`${row.name} ${row.entity_id}`.toLowerCase().includes(this._filter);
      if (!nodes.tr.hidden) shown++;
      nodes.tr.classList.toggle("selected", row.entity_id === this._selected);
      nodes.button.setAttribute("aria-pressed", String(row.entity_id === this._selected));
      put(nodes.button, row.name);
      put(nodes.input, INPUT_LABELS[row.input_status]);
      nodes.input.className = row.input_status === "live" ? "good" : "muted";
      put(nodes.address, `U${row.universe} · ${row.channels.length} mapped · ${age(row.age_ms)}`);
      put(nodes.cells[2], row.mode);
      put(nodes.cells[3], this._target(row));
      const reported = row.reported;
      const brightness = reported?.attributes?.brightness;
      put(nodes.reported, reported ? `${reported.state}${brightness != null ? " · " + percent(brightness) : ""}` : "Entity missing");
      put(nodes.reportedTime, reported ? `Updated ${timestamp(reported.updated_at)}` : "");
      put(nodes.output, OUTPUT_LABELS[row.output_status] || row.output_status);
      const last = row.last_command;
      put(nodes.result, last ? `${RESULT_LABELS[last.status]} · ${timestamp(last.started_at)}` : "No command sent this session");
      nodes.result.classList.toggle("error", last?.status === "error");
    });
    put(this.shadowRoot.querySelector("#count"), `${shown} / ${fixtures.length}`);
    const empty = this.shadowRoot.querySelector("#empty");
    empty.hidden = shown > 0;
    put(empty, fixtures.length ? "No lights match your search." : "No lights are patched. Add a patch in the integration's Configure menu.");
  }

  _renderDetail() {
    const row = this._snapshot.fixtures.find((fixture) => fixture.entity_id === this._selected);
    this.shadowRoot.querySelector("#detail").hidden = !row;
    const placeholder = this.shadowRoot.querySelector("#placeholder");
    placeholder.hidden = Boolean(row);
    if (!row) {
      put(placeholder, this._selected ? "This light is no longer patched. Select another light." : "Select a light to inspect its channels and last 20 commands.");
      return;
    }
    put(this.shadowRoot.querySelector("#detail-name"), row.name);
    put(this.shadowRoot.querySelector("#detail-id"), row.entity_id);
    put(this.shadowRoot.querySelector("#frame-meta"), `Universe ${row.universe} · ${row.slot_count} slots · sequence ${row.sequence ?? "—"} · ${age(row.age_ms)}`);
    const channels = row.channels.map((channel) => {
      const tr = element("tr");
      tr.append(element("td", PARAMETER_LABELS[channel.parameter] || channel.label), element("td", `CH ${channel.address}`),
        element("td", channel.value == null ? "Missing from frame" : channel.value));
      return tr;
    });
    this.shadowRoot.querySelector("#channels").replaceChildren(...channels);
    put(this.shadowRoot.querySelector("#unpatched"), row.unpatched?.length ? `Unassigned: ${row.unpatched.join(", ")}` : "All parameters are assigned.");
    put(this.shadowRoot.querySelector("#decode-status"), `${row.mode || "No complete frame"} · ${OUTPUT_LABELS[row.output_status]}`);
    put(this.shadowRoot.querySelector("#decoded"), row.decoded ? json({
      mode: row.mode, brightness: row.decoded.brightness, hs_color: row.decoded.hs_color,
      cct_value: row.decoded.cct_value, service_preview: row.decoded.data, error: row.decoded.error,
    }) : "Waiting for a frame that covers all assigned channels.");
    const last = row.last_command;
    put(this.shadowRoot.querySelector("#command-status"), last ? `${RESULT_LABELS[last.status]} · ${timestamp(last.started_at)} · ${last.duration_ms ?? "—"} ms` : "No command sent this session");
    put(this.shadowRoot.querySelector("#command"), last ? json({ action: last.action, data: last.data, error: last.error }) : "—");
    put(this.shadowRoot.querySelector("#reported-time"), row.reported ? `Last update ${new Date(row.reported.updated_at).toLocaleString()}` : "Entity missing");
    put(this.shadowRoot.querySelector("#reported"), json(row.reported));
    const history = row.history.map((record) => {
      const tr = element("tr");
      const result = element("td", RESULT_LABELS[record.status], record.status === "error" ? "error" : "");
      const payload = element("td");
      payload.append(element("pre", record.error ? `${json(record.data)}\n${record.error}` : json(record.data)));
      tr.append(element("td", timestamp(record.started_at)), element("td", record.action || "Preparing command"), result,
        element("td", record.duration_ms == null ? "Pending" : `${record.duration_ms} ms`), payload);
      return tr;
    });
    if (!history.length) { const tr = element("tr"); const td = element("td", "No commands recorded."); td.colSpan = 5; tr.append(td); history.push(tr); }
    this.shadowRoot.querySelector("#history").replaceChildren(...history);
  }
}

if (!customElements.get("artnet-light-monitor")) customElements.define("artnet-light-monitor", ArtNetLightMonitor);
