/**
 * Files Browser — sidebar panel: folder tree on the left, the content of the selected folder in
 * the middle (as a list or as a grid of thumbnails), images and videos opened in a viewer.
 *
 * Thin client over the files_browser/* WebSocket commands and the media views. Security rules:
 *  - the DOM is built with textContent and properties only: there is no innerHTML in this
 *    file, so a file name is never parsed as HTML;
 *  - only images and videos have a URL; other files are shown by name and cannot be opened;
 *  - a download (any file, when the folder allows it) goes through a one-minute ticket asked
 *    over the WebSocket for that one file, and is always sent as an attachment;
 *  - media URLs carry the token handed out by files_browser/token (never the login token);
 *    the server answers 404 to anything it refuses, so a stale URL cannot get the IP banned.
 * The address bar carries the open folder (/<panel>/<path>), so back/forward and bookmarks work.
 */

const DOMAIN = "files_browser";
const MEDIA_PREFIX = "/api/files_browser/media/";
const THUMB_PREFIX = "/api/files_browser/thumb/";
const DOWNLOAD_PREFIX = "/api/files_browser/download/";
const TOKEN_MARGIN_S = 15 * 60;
const BATCH = 200;
const FULL_IMAGE_FALLBACK_MAX = 15 * 1024 * 1024;
const STORAGE_KEY = "files-browser-view";

const I18N = {
  en: {
    refresh: "Reload",
    tree: "Folders",
    filter: "Filter",
    loading: "Loading…",
    empty: "This folder is empty.",
    noMatch: "Nothing matches.",
    truncated: "Very large folder: only part of it is listed.",
    notFound: "Folder not found.",
    error: "Error: {msg}",
    grid: "Thumbnails",
    list: "List",
    sortName: "Name",
    sortDate: "Date",
    sortSize: "Size",
    sortType: "Type",
    ascending: "Ascending",
    descending: "Descending",
    blocked: "This type of file cannot be opened.",
    close: "Close",
    previous: "Previous",
    next: "Next",
    unplayable: "This file cannot be shown by the browser.",
    counts: "{dirs} folders · {files} files",
    folder: "Folder",
    image: "Image",
    video: "Video",
    file: "File",
    download: "Download",
    downloadFailed: "Download refused: {msg}",
  },
  fr: {
    refresh: "Recharger",
    tree: "Dossiers",
    filter: "Filtrer",
    loading: "Chargement…",
    empty: "Ce dossier est vide.",
    noMatch: "Aucun élément ne correspond.",
    truncated: "Dossier très volumineux : seule une partie est listée.",
    notFound: "Dossier introuvable.",
    error: "Erreur : {msg}",
    grid: "Vignettes",
    list: "Liste",
    sortName: "Nom",
    sortDate: "Date",
    sortSize: "Taille",
    sortType: "Type",
    ascending: "Croissant",
    descending: "Décroissant",
    blocked: "Ce type de fichier ne peut pas être ouvert.",
    close: "Fermer",
    previous: "Précédent",
    next: "Suivant",
    unplayable: "Le navigateur ne sait pas afficher ce fichier.",
    counts: "{dirs} dossiers · {files} fichiers",
    folder: "Dossier",
    image: "Image",
    video: "Vidéo",
    file: "Fichier",
    download: "Télécharger",
    downloadFailed: "Téléchargement refusé : {msg}",
  },
};

const FILE_ICONS = [
  [/\.(pdf)$/i, "mdi:file-pdf-box"],
  [/\.(mp3|flac|ogg|oga|wav|m4a|aac|opus|wma)$/i, "mdi:file-music-outline"],
  [/\.(zip|7z|rar|tar|gz|bz2|xz|tgz)$/i, "mdi:folder-zip-outline"],
  [/\.(txt|md|markdown|rtf|odt|doc|docx)$/i, "mdi:file-document-outline"],
  [/\.(xls|xlsx|ods|csv)$/i, "mdi:file-table-outline"],
  [/\.(ppt|pptx|odp)$/i, "mdi:file-presentation-box"],
  [/\.(sh|bash|py|js|mjs|ts|html?|css|php|pl|rb|bat|cmd|ps1|exe|dll|so|jar|yaml|yml|json|xml|svg)$/i, "mdi:file-code-outline"],
  [/\.(heic|heif|tif|tiff|raw|cr2|nef|arw|dng|psd|ico)$/i, "mdi:file-image-outline"],
  [/\.(avi|wmv|flv|mpg|mpeg|3gp|ts|mts|m2ts)$/i, "mdi:file-video-outline"],
];

const STYLE = `
  :host { display: flex; flex-direction: column; height: 100vh; height: 100dvh; background: var(--primary-background-color); color: var(--primary-text-color); }
  .toolbar { flex: none; display: flex; align-items: center; gap: 4px; height: var(--header-height, 56px); padding: 0 12px 0 4px;
    box-sizing: border-box; background: var(--app-header-background-color); color: var(--app-header-text-color, white);
    border-bottom: var(--app-header-border-bottom, none); }
  .toolbar .title { flex: 1; font-size: 20px; margin-left: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  button.icon { background: none; border: none; color: inherit; cursor: pointer; padding: 8px; border-radius: 50%; display: inline-flex; }
  button.icon:hover { background: rgba(127,127,127,.15); }
  button.icon.active { color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3,169,244), .15); }
  .layout { display: flex; flex: 1; min-height: 0; position: relative; }
  aside { width: 280px; min-width: 200px; max-width: 40%; display: flex; flex-direction: column; border-right: 1px solid var(--divider-color);
    background: var(--card-background-color, var(--primary-background-color)); }
  .tree { flex: 1; overflow: auto; padding: 8px 4px 16px; font-size: 14px; }
  .tree ul { list-style: none; margin: 0; padding-left: 14px; }
  .tree > ul { padding-left: 0; }
  .node { display: flex; align-items: center; gap: 2px; padding: 3px 6px 3px 0; border-radius: 6px; cursor: pointer; user-select: none; white-space: nowrap; }
  .node:hover { background: rgba(127,127,127,.12); }
  .node.selected { background: rgba(var(--rgb-primary-color, 3,169,244), .18); color: var(--primary-color); font-weight: 500; }
  .node ha-icon { --mdc-icon-size: 18px; flex: none; color: var(--secondary-text-color); }
  .node.selected ha-icon { color: var(--primary-color); }
  .node .chevron { width: 22px; height: 22px; display: inline-flex; align-items: center; justify-content: center; flex: none; border-radius: 4px; }
  .node .chevron:hover { background: rgba(127,127,127,.2); }
  .node .label { overflow: hidden; text-overflow: ellipsis; margin-left: 4px; }
  main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  .bar { flex: none; display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px; padding: 8px 16px; border-bottom: 1px solid var(--divider-color); }
  .crumbs { flex: 1; min-width: 160px; font-size: 14px; color: var(--secondary-text-color); word-break: break-all; }
  .crumbs a { color: var(--primary-color); cursor: pointer; text-decoration: none; }
  .crumbs a:hover { text-decoration: underline; }
  .crumbs .here { color: var(--primary-text-color); font-weight: 500; }
  .bar input, .bar select { padding: 6px 8px; border-radius: 6px; border: 1px solid var(--divider-color); font: inherit; font-size: 14px;
    background: var(--card-background-color, var(--primary-background-color)); color: var(--primary-text-color); }
  .bar input { width: 140px; }
  .bar .group { display: flex; align-items: center; gap: 2px; color: var(--secondary-text-color); }
  .content { flex: 1; overflow: auto; padding: 12px 16px 48px; }
  .status { font-size: 12px; color: var(--secondary-text-color); padding: 4px 0 10px; }
  .notice { padding: 24px; color: var(--secondary-text-color); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .tile { display: flex; flex-direction: column; border-radius: 10px; overflow: hidden; cursor: pointer; background: var(--card-background-color, rgba(127,127,127,.08));
    border: 1px solid var(--divider-color); }
  .tile:hover, .tile:focus-visible { border-color: var(--primary-color); outline: none; }
  .tile.blocked { cursor: default; }
  .tile.blocked .name, .tile.blocked .thumb > ha-icon { opacity: .65; }
  .tile.blocked:hover { border-color: var(--divider-color); }
  .thumb { position: relative; aspect-ratio: 1; display: flex; align-items: center; justify-content: center; background: rgba(127,127,127,.1); overflow: hidden; }
  .thumb img, .thumb video { width: 100%; height: 100%; object-fit: cover; display: block; }
  .thumb ha-icon { --mdc-icon-size: 56px; color: var(--secondary-text-color); }
  .thumb .badge { position: absolute; right: 6px; bottom: 6px; background: rgba(0,0,0,.6); color: white; border-radius: 50%; display: flex; padding: 2px; }
  .thumb .badge ha-icon { --mdc-icon-size: 20px; color: white; }
  .tile .name { font-size: 13px; padding: 6px 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .rows { width: 100%; border-collapse: collapse; font-size: 14px; }
  .rows th { text-align: left; font-weight: 500; color: var(--secondary-text-color); padding: 6px 8px; border-bottom: 1px solid var(--divider-color);
    cursor: pointer; user-select: none; white-space: nowrap; }
  .rows td { padding: 4px 8px; border-bottom: 1px solid rgba(127,127,127,.12); white-space: nowrap; }
  .rows td.name { white-space: normal; word-break: break-word; width: 100%; }
  .rows tr.item { cursor: pointer; }
  .rows tr.item:hover, .rows tr.item:focus-visible { background: rgba(127,127,127,.1); outline: none; }
  .rows tr.blocked { cursor: default; color: var(--secondary-text-color); }
  .rows .mini { width: 40px; height: 40px; border-radius: 4px; overflow: hidden; display: flex; align-items: center; justify-content: center; background: rgba(127,127,127,.1); }
  .rows .mini img { width: 100%; height: 100%; object-fit: cover; }
  .rows .mini ha-icon { --mdc-icon-size: 24px; color: var(--secondary-text-color); }
  .rows td.num { text-align: right; color: var(--secondary-text-color); }
  .sentinel { height: 1px; }
  .thumb .dl { position: absolute; z-index: 1; right: 6px; top: 6px; background: var(--card-background-color, white); color: var(--primary-color);
    box-shadow: 0 1px 3px rgba(0,0,0,.3); padding: 6px; }
  .thumb .dl ha-icon, .rows .dl ha-icon { --mdc-icon-size: 20px; color: var(--primary-color); }
  .rows td.act { width: 40px; padding: 0 4px; }
  .rows .dl { padding: 6px; }
  .viewer { position: fixed; inset: 0; z-index: 10; background: #000; display: flex; flex-direction: column; color: white; }
  .viewer .top { flex: none; display: flex; align-items: center; gap: 8px; padding: 6px 8px 6px 16px; }
  .viewer .top .caption { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
  .viewer .top .count { font-size: 13px; opacity: .7; }
  .viewer .stage { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; position: relative; }
  .viewer .stage img, .viewer .stage video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .viewer .nav { position: absolute; z-index: 1; top: 50%; transform: translateY(-50%); background: rgba(0,0,0,.4); }
  .viewer .nav ha-icon { --mdc-icon-size: 36px; }
  .viewer .nav.prev { left: 8px; }
  .viewer .nav.next { right: 8px; }
  .viewer .stage { overflow: hidden; }
  .viewer .fail { opacity: .8; padding: 24px; text-align: center; }
  :host([narrow]) aside { position: absolute; z-index: 2; top: 0; bottom: 0; left: 0; width: 85%; max-width: none; box-shadow: 2px 0 8px rgba(0,0,0,.3); }
  :host([narrow]) aside[hidden] { display: none; }
  :host([narrow]) .grid { grid-template-columns: repeat(auto-fill, minmax(105px, 1fr)); gap: 6px; }
  :host([narrow]) .rows .col-date { display: none; }
  :host([narrow]) .content { padding: 8px 8px 48px; }
  :host([narrow]) .bar { padding: 8px; }
  :host([narrow]) .bar input { width: 100px; }
`;

class FilesBrowserPanel extends HTMLElement {
  constructor() {
    super();
    this._dirs = new Map(); // folder path -> [subfolder names] (tree, loaded on demand)
    this._expanded = new Set([""]);
    this._current = null; // folder shown
    this._listing = null; // {path, entries, truncated}
    this._filter = "";
    this._request = 0;
    this._treeOpen = false;
    this._token = null;
    this._tokenExpires = 0;
    this._tokenPromise = null;
    this._tokenFetchedAt = 0;
    this._viewer = null;
    this._observer = null;
    const saved = readSaved();
    this._mode = saved.mode === "list" ? "list" : "grid";
    this._sortKey = ["name", "mtime", "size", "type"].includes(saved.sortKey) ? saved.sortKey : "name";
    this._sortDesc = !!saved.sortDesc;
    this._onKey = (ev) => this._viewerKey(ev);
    this.attachShadow({ mode: "open" });
  }

  disconnectedCallback() {
    this._closeViewer();
    this._observer?.disconnect();
  }

  // --- Properties given by Home Assistant ---------------------------------------------------

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (first) {
      this._lang = (hass.language || "en").startsWith("fr") ? "fr" : "en";
      this._build();
      if (this._route) this._showRoute();
    }
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this.toggleAttribute("narrow", !!narrow);
    if (this._menu) this._menu.narrow = narrow;
    this._syncTreeVisibility();
  }

  set panel(panel) {
    this._panel = panel;
    if (this._titleEl) this._titleEl.textContent = this._title;
  }

  set route(route) {
    const changed = route?.path !== this._route?.path;
    this._route = route;
    if (this._hass && changed) this._showRoute();
  }

  get _entryId() {
    return this._panel?.config?.entry_id;
  }

  get _panelUrl() {
    return "/" + (this._panel?.url_path || "");
  }

  get _title() {
    return this._panel?.title || "Files Browser";
  }

  _t(key, vars = {}) {
    const text = (I18N[this._lang] || I18N.en)[key] || I18N.en[key] || key;
    return text.replace(/\{(\w+)\}/g, (_, name) => vars[name] ?? "");
  }

  // --- Layout -------------------------------------------------------------------------------

  _build() {
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = document.createElement("style");
    style.textContent = STYLE;

    const toolbar = el("div", "toolbar");
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._titleEl = el("div", "title", this._title);
    this._treeButton = iconButton("mdi:file-tree", this._t("tree"), () => {
      this._treeOpen = !this._treeOpen;
      this._syncTreeVisibility();
    });
    const refresh = iconButton("mdi:refresh", this._t("refresh"), () => this._refresh());
    toolbar.append(this._menu, this._titleEl, this._treeButton, refresh);

    const layout = el("div", "layout");
    this._aside = document.createElement("aside");
    this._treeEl = el("nav", "tree");
    this._aside.append(this._treeEl);

    const main = document.createElement("main");
    const bar = el("div", "bar");
    this._crumbsEl = el("div", "crumbs");
    const filter = document.createElement("input");
    filter.type = "search";
    filter.placeholder = this._t("filter");
    filter.setAttribute("aria-label", this._t("filter"));
    filter.addEventListener("input", () => {
      this._filter = filter.value.trim().toLowerCase();
      this._renderListing();
    });
    this._filterInput = filter;

    const sort = document.createElement("select");
    sort.setAttribute("aria-label", "Sort");
    for (const [value, key] of [["name", "sortName"], ["mtime", "sortDate"], ["size", "sortSize"], ["type", "sortType"]]) {
      const option = el("option", "", this._t(key));
      option.value = value;
      sort.append(option);
    }
    sort.value = this._sortKey;
    sort.addEventListener("change", () => this._setSort(sort.value, this._sortDesc));
    this._sortSelect = sort;
    this._dirButton = iconButton("mdi:sort-ascending", this._t("ascending"), () =>
      this._setSort(this._sortKey, !this._sortDesc),
    );
    this._gridButton = iconButton("mdi:view-grid-outline", this._t("grid"), () => this._setMode("grid"));
    this._listButton = iconButton("mdi:view-list-outline", this._t("list"), () => this._setMode("list"));
    const sortGroup = el("div", "group");
    sortGroup.append(sort, this._dirButton);
    const modeGroup = el("div", "group");
    modeGroup.append(this._gridButton, this._listButton);
    bar.append(this._crumbsEl, filter, sortGroup, modeGroup);

    this._content = el("div", "content");
    main.append(bar, this._content);
    layout.append(this._aside, main);
    root.append(style, toolbar, layout);
    this._syncControls();
    this._syncTreeVisibility();
  }

  _syncTreeVisibility() {
    if (!this._aside) return;
    this._aside.hidden = !!this._narrow && !this._treeOpen;
    this._treeButton.style.display = this._narrow ? "" : "none";
  }

  _syncControls() {
    this._gridButton.classList.toggle("active", this._mode === "grid");
    this._listButton.classList.toggle("active", this._mode === "list");
    this._sortSelect.value = this._sortKey;
    const label = this._t(this._sortDesc ? "descending" : "ascending");
    this._dirButton.title = label;
    this._dirButton.setAttribute("aria-label", label);
    this._dirButton.firstChild.icon = this._sortDesc ? "mdi:sort-descending" : "mdi:sort-ascending";
  }

  _setMode(mode) {
    this._mode = mode;
    this._save();
    this._syncControls();
    this._renderListing();
  }

  _setSort(key, desc) {
    this._sortKey = key;
    this._sortDesc = desc;
    this._save();
    this._syncControls();
    this._renderListing();
  }

  _save() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ mode: this._mode, sortKey: this._sortKey, sortDesc: this._sortDesc }));
    } catch (_err) {
      /* private browsing: not remembered */
    }
  }

  async _refresh() {
    this._dirs.clear();
    await this._loadDirs([...this._expanded]);
    this._renderTree();
    this._loadListing(this._current ?? "");
  }

  // --- Tree (folders only, loaded on demand) ------------------------------------------------

  async _loadDirs(paths) {
    await Promise.all(
      paths
        .filter((path) => !this._dirs.has(path))
        .map(async (path) => {
          try {
            const result = await this._hass.callWS({
              type: `${DOMAIN}/list`,
              entry_id: this._entryId,
              path,
              dirs_only: true,
            });
            this._dirs.set(path, result.entries.map((e) => e.name));
          } catch (_err) {
            this._dirs.set(path, []);
          }
        }),
    );
  }

  async _toggle(path) {
    if (this._expanded.has(path) && path !== "") {
      this._expanded.delete(path);
    } else {
      this._expanded.add(path);
      await this._loadDirs([path]);
    }
    this._renderTree();
  }

  _renderTree() {
    if (!this._treeEl) return;
    const list = el("ul");
    list.append(this._treeItem("", this._title));
    this._treeEl.replaceChildren(list);
  }

  _treeItem(path, name) {
    const item = el("li");
    const open = this._expanded.has(path);
    const children = this._dirs.get(path);
    const row = el("div", "node" + (path === this._current ? " selected" : ""));
    row.title = path || name;
    const chevron = el("span", "chevron");
    if (path === "") {
      chevron.append(icon("mdi:home-outline"));
    } else if (!children || children.length) {
      chevron.append(icon(open ? "mdi:chevron-down" : "mdi:chevron-right"));
      chevron.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._toggle(path);
      });
    }
    row.append(chevron, icon(open && path ? "mdi:folder-open" : "mdi:folder"), el("span", "label", name));
    row.addEventListener("click", () => {
      this._treeOpen = false;
      this._syncTreeVisibility();
      this._navigate(this._urlFor(path));
    });
    item.append(row);
    if (open && children?.length) {
      const list = el("ul");
      for (const child of children) list.append(this._treeItem(path ? `${path}/${child}` : child, child));
      item.append(list);
    }
    return item;
  }

  // --- Navigation ---------------------------------------------------------------------------

  _urlFor(path) {
    return path ? `${this._panelUrl}/${encodePath(path)}` : this._panelUrl;
  }

  _navigate(url) {
    history.pushState(null, "", url);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _routePath() {
    const raw = (this._route?.path || "").replace(/^\/+|\/+$/g, "");
    if (!raw) return "";
    try {
      return raw.split("/").map(decodeURIComponent).join("/");
    } catch (_err) {
      return null;
    }
  }

  async _showRoute() {
    const path = this._routePath();
    this._closeViewer();
    if (path === null) {
      this._current = null;
      this._renderCrumbs("");
      return this._showNotice(this._t("notFound"));
    }
    if (path !== this._current) {
      this._filter = "";
      if (this._filterInput) this._filterInput.value = "";
    }
    this._current = path;
    const parts = path ? path.split("/") : [];
    const ancestors = [""];
    for (let i = 1; i < parts.length; i++) ancestors.push(parts.slice(0, i).join("/"));
    if (path) ancestors.push(path);
    for (const ancestor of ancestors) this._expanded.add(ancestor);
    this._renderTree();
    this._loadListing(path);
    await this._loadDirs(ancestors);
    this._renderTree();
  }

  async _loadListing(path) {
    const request = ++this._request;
    this._renderCrumbs(path);
    this._showNotice(this._t("loading"));
    let listing;
    try {
      [listing] = await Promise.all([
        this._hass.callWS({ type: `${DOMAIN}/list`, entry_id: this._entryId, path }),
        this._mediaToken().catch(() => null),
      ]);
    } catch (err) {
      if (request !== this._request) return;
      this._listing = null;
      if (err.code === "not_found") return this._showNotice(this._t("notFound"));
      return this._showNotice(this._t("error", { msg: err.message || err.code }));
    }
    if (request !== this._request) return; // the user has moved on
    this._listing = listing;
    this._dirs.set(path, listing.entries.filter((e) => e.type === "dir").map((e) => e.name));
    this._renderTree();
    this._renderListing();
    this._content.scrollTop = 0;
  }

  _renderCrumbs(path) {
    const crumbs = this._crumbsEl;
    const parts = path ? path.split("/") : [];
    const home = el(parts.length ? "a" : "span", parts.length ? "" : "here", this._title);
    if (parts.length) home.addEventListener("click", () => this._navigate(this._panelUrl));
    crumbs.replaceChildren(home);
    parts.forEach((part, i) => {
      crumbs.append(document.createTextNode(" / "));
      if (i === parts.length - 1) {
        crumbs.append(el("span", "here", part));
      } else {
        const link = el("a", "", part);
        const target = parts.slice(0, i + 1).join("/");
        link.addEventListener("click", () => this._navigate(this._urlFor(target)));
        crumbs.append(link);
      }
    });
  }

  _showNotice(text) {
    this._observer?.disconnect();
    this._content.replaceChildren(el("div", "notice", text));
  }

  // --- Folder content -----------------------------------------------------------------------

  _visibleEntries() {
    if (!this._listing) return [];
    let entries = this._listing.entries;
    if (this._filter) entries = entries.filter((e) => e.name.toLowerCase().includes(this._filter));
    const dir = this._sortDesc ? -1 : 1;
    const byName = (a, b) => collator.compare(a.name, b.name);
    const key = this._sortKey;
    return [...entries].sort((a, b) => {
      const folders = (b.type === "dir") - (a.type === "dir");
      if (folders) return folders; // folders first, whatever the order
      let diff = 0;
      if (key === "mtime") diff = (a.mtime || 0) - (b.mtime || 0);
      else if (key === "size") diff = (a.size || 0) - (b.size || 0);
      else if (key === "type") diff = collator.compare(extOf(a.name), extOf(b.name));
      return (diff || byName(a, b)) * dir;
    });
  }

  _renderListing() {
    if (!this._listing || !this._content) return;
    this._observer?.disconnect();
    const entries = this._visibleEntries();
    this._entries = entries;
    this._media = entries.filter((e) => e.type === "image" || e.type === "video");

    const dirs = this._listing.entries.filter((e) => e.type === "dir").length;
    const status = el("div", "status", this._t("counts", { dirs, files: this._listing.entries.length - dirs }));
    const nodes = [status];
    if (this._listing.truncated) nodes.push(el("div", "notice", this._t("truncated")));
    if (!entries.length) {
      nodes.push(el("div", "notice", this._t(this._filter ? "noMatch" : "empty")));
      this._content.replaceChildren(...nodes);
      return;
    }

    let container;
    if (this._mode === "grid") {
      container = el("div", "grid");
    } else {
      container = el("table", "rows");
      const head = el("tr");
      const columns = [
        ["", null],
        [this._t("sortName"), "name"],
        [this._t("sortDate"), "mtime", "col-date"],
        [this._t("sortSize"), "size"],
        ["", null],
      ];
      for (const [label, key, extra] of columns) {
        const th = el("th", extra || "", label);
        if (key) {
          if (key === this._sortKey) th.textContent += this._sortDesc ? " ↓" : " ↑";
          th.addEventListener("click", () => this._setSort(key, key === this._sortKey ? !this._sortDesc : false));
        }
        head.append(th);
      }
      const thead = el("thead");
      thead.append(head);
      container.append(thead, el("tbody"));
    }
    const target = this._mode === "grid" ? container : container.lastChild;
    nodes.push(container);

    // Large folders: items are added by batches as the user scrolls.
    const sentinel = el("div", "sentinel");
    let shown = 0;
    const more = () => {
      const end = Math.min(shown + BATCH, entries.length);
      for (; shown < end; shown++) {
        target.append(this._mode === "grid" ? this._tile(entries[shown]) : this._row(entries[shown]));
      }
      if (shown >= entries.length) {
        this._observer?.disconnect();
        sentinel.remove();
      }
    };
    more();
    if (shown < entries.length) {
      nodes.push(sentinel);
      this._observer = new IntersectionObserver((items) => items.some((i) => i.isIntersecting) && more(), {
        root: this._content,
        rootMargin: "600px",
      });
    }
    this._content.replaceChildren(...nodes);
    if (shown < entries.length) this._observer.observe(sentinel);
  }

  _tile(entry) {
    const tile = el("div", "tile");
    const thumb = el("div", "thumb");
    thumb.append(this._preview(entry, false));
    if (entry.type === "video") {
      const badge = el("span", "badge");
      badge.append(icon("mdi:play"));
      thumb.append(badge);
    }
    if (this._canDownload(entry)) thumb.append(this._downloadButton(entry));
    tile.append(thumb, el("div", "name", entry.name));
    tile.title = this._describe(entry);
    this._activate(tile, entry);
    return tile;
  }

  _row(entry) {
    const row = el("tr", "item");
    const mini = el("div", "mini");
    mini.append(this._preview(entry, true));
    const cell = el("td");
    cell.append(mini);
    const size = entry.type === "dir" ? "" : formatSize(entry.size, this._lang);
    const date = entry.mtime ? formatDate(entry.mtime, this._lang) : "";
    const action = el("td", "act");
    if (this._canDownload(entry)) action.append(this._downloadButton(entry));
    row.append(cell, el("td", "name", entry.name), el("td", "num col-date", date), el("td", "num", size), action);
    row.title = this._describe(entry);
    this._activate(row, entry);
    return row;
  }

  _describe(entry) {
    if (entry.type === "file") return `${entry.name}\n${this._t("blocked")}`;
    return entry.name;
  }

  _canDownload(entry) {
    return entry.type !== "dir" && !!this._listing?.download;
  }

  _downloadButton(entry) {
    const button = iconButton("mdi:download", `${this._t("download")} — ${entry.name}`, (ev) => {
      ev.stopPropagation();
      this._download(entry);
    });
    button.classList.add("dl");
    return button;
  }

  /**
   * Ask the server for a one-minute ticket for this one file, then let the browser fetch it.
   * The server sends it as an attachment of unknown type: it is saved, never shown or run.
   */
  async _download(entry) {
    let result;
    try {
      result = await this._hass.callWS({ type: `${DOMAIN}/download`, entry_id: this._entryId, path: this._pathOf(entry) });
    } catch (err) {
      this._toast(this._t("downloadFailed", { msg: err.message || err.code }));
      return;
    }
    if (typeof result?.url !== "string" || !result.url.startsWith(DOWNLOAD_PREFIX)) return;
    const link = document.createElement("a");
    link.href = result.url;
    link.download = entry.name;
    link.rel = "noopener noreferrer";
    link.style.display = "none";
    this.shadowRoot.append(link);
    link.click();
    link.remove();
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  _activate(node, entry) {
    if (entry.type === "file") {
      node.classList.add("blocked");
      return;
    }
    node.tabIndex = 0;
    const open = () => {
      if (entry.type === "dir") {
        const path = this._current ? `${this._current}/${entry.name}` : entry.name;
        this._navigate(this._urlFor(path));
      } else {
        this._openViewer(this._media.indexOf(entry));
      }
    };
    node.addEventListener("click", open);
    node.addEventListener("keydown", (ev) => {
      if (ev.target !== node) return; // a key on the download button is for the button
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        open();
      }
    });
  }

  /** Thumbnail (image), first frame (video, grid only) or icon. */
  _preview(entry, small) {
    if (entry.type === "dir") return icon("mdi:folder");
    if (entry.type === "file") return icon(fileIcon(entry.name));
    const path = this._pathOf(entry);
    const fallbackIcon = entry.type === "image" ? "mdi:file-image-outline" : "mdi:file-video-outline";
    if (!this._token) return icon(fallbackIcon);
    if (entry.type === "image") {
      const img = document.createElement("img");
      img.loading = "lazy";
      img.decoding = "async";
      img.alt = "";
      img.draggable = false;
      const sources = [() => this._url(THUMB_PREFIX, path)];
      if ((entry.size || 0) <= FULL_IMAGE_FALLBACK_MAX) sources.push(() => this._url(MEDIA_PREFIX, path));
      this._loadWithFallback(img, sources, fallbackIcon);
      return img;
    }
    if (small) return icon(fallbackIcon);
    // Videos: the browser shows the first frame, fetched only when the tile comes into view.
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.preload = "metadata";
    video.disablePictureInPicture = true;
    video.setAttribute("aria-hidden", "true");
    this._loadWithFallback(video, [() => this._url(MEDIA_PREFIX, path) + "#t=0.5"], fallbackIcon, true);
    return video;
  }

  /**
   * Try each URL in turn; replace the element by an icon when none works. Before giving up on
   * a URL, check once whether the token is still known to the server (it is forgotten when
   * Home Assistant restarts): if a new one comes back, retry with it.
   */
  _loadWithFallback(node, sources, fallbackIcon, whenVisible = false) {
    let index = 0;
    let retried = false;
    const load = () => {
      node.src = sources[index]();
    };
    node.addEventListener("error", async () => {
      if (!node.isConnected) return;
      if (!retried) {
        retried = true;
        const before = this._token;
        const after = await this._mediaToken(true).catch(() => before);
        if (after && after !== before) return load();
      }
      index += 1;
      retried = true;
      if (index < sources.length) return load();
      node.replaceWith(icon(fallbackIcon));
    });
    if (!whenVisible) return load();
    const observer = new IntersectionObserver(
      (items) => {
        if (items.some((i) => i.isIntersecting)) {
          observer.disconnect();
          load();
        }
      },
      { root: this._content, rootMargin: "200px" },
    );
    requestAnimationFrame(() => observer.observe(node));
  }

  _pathOf(entry) {
    return this._current ? `${this._current}/${entry.name}` : entry.name;
  }

  _url(prefix, path) {
    return `${prefix}${encodeURIComponent(this._entryId)}/${encodePath(path)}?token=${encodeURIComponent(this._token)}`;
  }

  /** The media token, asked again when it is about to expire (or when `force`, at most every 10 s). */
  _mediaToken(force = false) {
    const now = Date.now() / 1000;
    if (this._tokenPromise) return this._tokenPromise;
    if (this._token && !force && this._tokenExpires - now > TOKEN_MARGIN_S) return Promise.resolve(this._token);
    if (this._token && force && now - this._tokenFetchedAt < 10) return Promise.resolve(this._token);
    this._tokenPromise = this._hass
      .callWS({ type: `${DOMAIN}/token`, entry_id: this._entryId })
      .then((result) => {
        this._token = result.token;
        this._tokenExpires = result.expires;
        this._tokenFetchedAt = Date.now() / 1000;
        return result.token;
      })
      .finally(() => {
        this._tokenPromise = null;
      });
    return this._tokenPromise;
  }

  // --- Viewer -------------------------------------------------------------------------------

  async _openViewer(index) {
    if (index < 0 || !this._media?.length) return;
    await this._mediaToken().catch(() => null);
    if (!this._viewer) {
      const viewer = el("div", "viewer");
      viewer.setAttribute("role", "dialog");
      viewer.setAttribute("aria-modal", "true");
      const top = el("div", "top");
      this._caption = el("div", "caption");
      this._counter = el("div", "count");
      this._viewerDownload = iconButton("mdi:download", this._t("download"), () => {
        const entry = this._media[this._index];
        if (entry) this._download(entry);
      });
      this._viewerDownload.classList.add("vdl");
      top.append(
        this._caption,
        this._counter,
        this._viewerDownload,
        iconButton("mdi:close", this._t("close"), () => this._closeViewer()),
      );
      this._stage = el("div", "stage");
      this._stage.addEventListener("click", (ev) => {
        if (ev.target === this._stage) this._closeViewer();
      });
      let touchX = null;
      this._stage.addEventListener("touchstart", (ev) => {
        touchX = ev.touches.length === 1 ? ev.touches[0].clientX : null;
      }, { passive: true });
      this._stage.addEventListener("touchend", (ev) => {
        if (touchX === null) return;
        const dx = ev.changedTouches[0].clientX - touchX;
        touchX = null;
        if (Math.abs(dx) > 60) this._step(dx < 0 ? 1 : -1);
      });
      viewer.append(top, this._stage);
      this._viewer = viewer;
      this.shadowRoot.append(viewer);
      window.addEventListener("keydown", this._onKey);
    }
    this._showInViewer(index);
  }

  _showInViewer(index) {
    const count = this._media.length;
    this._index = (index + count) % count;
    const entry = this._media[this._index];
    this._caption.textContent = entry.name;
    this._viewerDownload.style.display = this._canDownload(entry) ? "" : "none";
    this._counter.textContent = `${this._index + 1} / ${count}`;
    let node;
    const failed = () => {
      if (node.isConnected) node.replaceWith(el("div", "fail", this._t("unplayable")));
    };
    if (entry.type === "image") {
      node = document.createElement("img");
      node.alt = entry.name;
    } else {
      node = document.createElement("video");
      node.controls = true;
      node.autoplay = true;
      node.playsInline = true;
      node.preload = "metadata";
    }
    let retried = false;
    node.addEventListener("error", async () => {
      const before = this._token;
      const after = retried ? before : await this._mediaToken(true).catch(() => before);
      retried = true;
      if (after && after !== before && node.isConnected) node.src = this._url(MEDIA_PREFIX, this._pathOf(entry));
      else failed();
    });
    node.src = this._url(MEDIA_PREFIX, this._pathOf(entry));
    const nodes = [node];
    if (count > 1) {
      const prev = iconButton("mdi:chevron-left", this._t("previous"), () => this._step(-1));
      prev.classList.add("nav", "prev");
      const next = iconButton("mdi:chevron-right", this._t("next"), () => this._step(1));
      next.classList.add("nav", "next");
      nodes.push(prev, next);
    }
    this._stage.replaceChildren(...nodes);
  }

  _step(delta) {
    if (this._viewer) this._showInViewer(this._index + delta);
  }

  _viewerKey(ev) {
    if (!this._viewer) return;
    if (ev.key === "Escape") this._closeViewer();
    else if (ev.key === "ArrowLeft") this._step(-1);
    else if (ev.key === "ArrowRight") this._step(1);
    else return;
    ev.preventDefault();
  }

  _closeViewer() {
    if (!this._viewer) return;
    for (const video of this._viewer.querySelectorAll("video")) video.pause();
    this._viewer.remove();
    this._viewer = null;
    window.removeEventListener("keydown", this._onKey);
  }
}

// --- Helpers (DOM built with textContent and properties only) --------------------------------

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

function el(tag, className = "", text = undefined) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function icon(name) {
  const node = document.createElement("ha-icon");
  node.icon = name;
  return node;
}

function iconButton(name, label, onClick) {
  const button = el("button", "icon");
  button.type = "button";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.append(icon(name));
  button.addEventListener("click", onClick);
  return button;
}

function encodePath(path) {
  return path.split("/").map(encodeURIComponent).join("/");
}

function extOf(name) {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

function fileIcon(name) {
  for (const [pattern, iconName] of FILE_ICONS) if (pattern.test(name)) return iconName;
  return "mdi:file-outline";
}

function formatSize(bytes, lang) {
  if (bytes === undefined || bytes === null) return "";
  const units = ["o", "Ko", "Mo", "Go", "To"];
  const unitsEn = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  const number = new Intl.NumberFormat(lang, { maximumFractionDigits: unit && value < 10 ? 1 : 0 }).format(value);
  return `${number} ${(lang === "fr" ? units : unitsEn)[unit]}`;
}

function formatDate(seconds, lang) {
  return new Date(seconds * 1000).toLocaleString(lang, { dateStyle: "short", timeStyle: "short" });
}

function readSaved() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
  } catch (_err) {
    return {};
  }
}

if (!customElements.get("files-browser-panel")) {
  customElements.define("files-browser-panel", FilesBrowserPanel);
}
