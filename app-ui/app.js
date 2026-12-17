/* bleed v2.0.0 - frontend controller (vanilla JS, no build step) */
(function () {
  'use strict';

  var T = window.__TAURI__ || {};
  var invoke = function (cmd, args) { return T.core.invoke(cmd, args || {}); };
  var win = T.window && T.window.getCurrentWindow ? T.window.getCurrentWindow() : null;

  var S = {
    boot: null,
    catalog: null,
    status: null,
    view: 'dashboard',
    filter: 'all',
    search: '',
    collapsed: false,
    ping: null,
    dns: null,
    adapters: null,
    caches: null,
    startup: null,
    activity: null,
    licenses: null,
    watcher: null,
    gameId: 'cs2',
    launch: null,
    settings: null,
    update: null,
    specCopied: false,
    busyCount: 0
  };

  // ---------------------------------------------------------------------
  // Utilities
  // ---------------------------------------------------------------------
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmtNum(n, d) {
    if (n == null || isNaN(n)) return '--';
    return Number(n).toFixed(d == null ? 1 : d);
  }
  function fmtBytes(b) {
    b = Number(b) || 0;
    if (b < 1024) return b + ' B';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
    if (b < 1073741824) return (b / 1048576).toFixed(1) + ' MB';
    return (b / 1073741824).toFixed(2) + ' GB';
  }
  function fmtTime(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso).slice(0, 19).replace('T', ' ');
    return d.toLocaleString();
  }
  function timeOnly(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function toast(title, text, kind) {
    var root = $('#toast-root');
    var el = document.createElement('div');
    el.className = 'toast ' + (kind || 'info');
    el.innerHTML = '<div class="toast-title">' + esc(title) + '</div>' +
      (text ? '<div class="toast-text">' + esc(text) + '</div>' : '');
    root.appendChild(el);
    while (root.children.length > 4) root.removeChild(root.firstChild);
    setTimeout(function () {
      el.style.opacity = '0';
      el.style.transition = 'opacity .25s';
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 260);
    }, kind === 'err' ? 6500 : 3800);
  }

  function busy(on, title, detail) {
    if (on) {
      S.busyCount++;
      $('#busy-title').textContent = title || 'Working...';
      $('#busy-detail').textContent = detail || 'Applying changes safely. This can take a moment.';
      $('#busy-overlay').classList.remove('hidden');
    } else {
      S.busyCount = Math.max(0, S.busyCount - 1);
      if (S.busyCount === 0) $('#busy-overlay').classList.add('hidden');
    }
  }

  function isPro() {
    return !!(S.licenses && S.licenses.active);
  }
  function tierLabel() {
    if (!isPro()) return 'Free Tier';
    var lic = S.licenses;
    if (lic && lic.expires_at) {
      var ms = new Date(lic.expires_at).getTime() - Date.now();
      if (!isNaN(ms)) {
        var h = Math.max(0, Math.floor(ms / 3600000));
        if (h >= 1) return 'Pro \u00B7 ' + h + 'h remaining';
        var m = Math.max(0, Math.floor(ms / 60000));
        return 'Pro \u00B7 ' + m + 'm remaining';
      }
    }
    return 'Pro Tier';
  }
  function updateTierPill() {
    var pill = $('#tier-pill');
    if (!pill) return;
    pill.textContent = tierLabel();
    pill.className = 'tier-pill ' + (isPro() ? 'pro' : 'free');
  }

  function tweakById(id) {
    if (!S.catalog) return null;
    for (var i = 0; i < S.catalog.tweaks.length; i++) if (S.catalog.tweaks[i].id === id) return S.catalog.tweaks[i];
    return null;
  }
  function isOn(id) { return !!(S.status && S.status.tweaks && S.status.tweaks[id]); }
  function activeCount() {
    if (!S.status) return 0;
    var n = 0;
    for (var k in S.status.tweaks) if (S.status.tweaks[k]) n++;
    return n;
  }

  async function run(cmd, args, opts) {
    opts = opts || {};
    if (opts.busy) busy(true, opts.busyTitle, opts.busyDetail);
    try {
      return await invoke(cmd, args);
    } catch (e) {
      if (!opts.silent) toast('Something went wrong', String(e && e.message ? e.message : e), 'err');
      return null;
    } finally {
      if (opts.busy) busy(false);
    }
  }

  // ---------------------------------------------------------------------
  // Data loading
  // ---------------------------------------------------------------------
  async function loadStatus(silent) {
    try {
      S.status = await invoke('get_status');
    } catch (e) { if (!silent) toast('Status failed', String(e), 'err'); }
    updateChrome();
  }
  async function loadActivity() {
    try { S.activity = await invoke('get_activity'); } catch (e) { /* ignore */ }
  }
  async function loadLicense() {
    try {
      S.licenses = await invoke('license_status');
      S.boot.license = S.licenses;
    } catch (e) { /* ignore */ }
    updateTierPill();
  }
  async function loadSystem(silent) {
    try {
      S.boot.system = await invoke('get_system_info');
    } catch (e) { if (!silent) toast('Telemetry failed', String(e), 'err'); }
  }

  function updateChrome() {
    var n = activeCount();
    var total = S.status ? S.status.total_tweaks : 50;
    $('#ss-active').textContent = n;
    $('#ss-fill').style.width = Math.min(100, (n / Math.max(1, total)) * 100) + '%';
    $('#ss-note').textContent = total + ' reversible tweaks. ' + (S.status ? S.status.safe_count : 38) + ' safe.';
    updateTierPill();
  }

  // ---------------------------------------------------------------------
  // Shell: navigation, sidebar, titlebar
  // ---------------------------------------------------------------------
  var VIEWS = ['dashboard', 'tweaks', 'network', 'games', 'maintenance', 'activity'];

  function setView(view) {
    if (VIEWS.indexOf(view) < 0) view = 'dashboard';
    S.view = view;
    $all('.nav-item').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-view') === view); });
    var main = $('#main');
    if (main) main.scrollTop = 0;
    render();
    if (view === 'activity') refreshActivityView();
    if (view === 'dashboard') { loadSystem(true).then(function () { if (S.view === 'dashboard') render(); }); }
  }

  function render() {
    var root = $('#view-root');
    if (!root) return;
    var html = '';
    switch (S.view) {
      case 'dashboard': html = viewDashboard(); break;
      case 'tweaks': html = viewTweaks(); break;
      case 'network': html = viewNetwork(); break;
      case 'games': html = viewGames(); break;
      case 'maintenance': html = viewMaintenance(); break;
      case 'activity': html = viewActivity(); break;
    }
    root.innerHTML = html;
    afterRender();
  }

  function afterRender() {
    // focus search when entering tweaks view
    if (S.view === 'tweaks') {
      var input = $('#tweak-search');
      if (input && S._focusSearch) { input.focus(); S._focusSearch = false; }
      var list = $('#tweak-list');
      if (list) restoreTweakList();
    }
  }

  // ---------------------------------------------------------------------
  // Dashboard
  // ---------------------------------------------------------------------
  function viewDashboard() {
    var sys = S.boot && S.boot.system ? S.boot.system : {};
    var n = activeCount();
    var total = S.status ? S.status.total_tweaks : 50;
    var pct = Math.round((n / Math.max(1, total)) * 100);
    var admin = S.boot && S.boot.admin;
    var watcher = S.watcher || (S.boot && S.boot.watcher) || {};
    var lat = S.ping;

    var telemetry = '' +
      '<div class="telemetry">' +
        telemCell('CPU', sys.cpu ? shortCpu(sys.cpu) : '--', (sys.logical_cpus || '--') + ' threads', sys.cpu || '') +
        telemCell('RAM', fmtNum(sys.ram_used_percent, 0) + '%', fmtNum(sys.ram_available_gb, 1) + ' GB free of ' + fmtNum(sys.ram_total_gb, 1) + ' GB', '') +
        telemCell('Services', sys.services != null ? String(sys.services) : '--', (sys.processes != null ? sys.processes : '--') + ' processes running', '') +
        telemCell('Timer Res', fmtNum(S.boot.timer_ms, 2) + ' ms', 'min ' + fmtNum(sys.timer_min_ms, 2) + ' ms / max ' + fmtNum(sys.timer_max_ms, 2) + ' ms', '') +
      '</div>';

    var hero = '' +
      '<div class="hero">' +
        '<div class="hero-grid">' +
          '<div>' +
            '<div class="hero-kicker">Crimson Boost' + (watcher.boost_active ? ' \u00B7 ' + esc(watcher.active_games.join(', ')) : '') + '</div>' +
            '<h2 class="hero-title">' + (n > 0 ? 'Your PC is tuned.' : 'Ready to bleed every frame.') + '</h2>' +
            '<p class="hero-text">Apply the curated competitive profile, lock timer resolution, and switch to Ultimate Performance in one pass. Every change is journaled and reversible.</p>' +
            '<div class="hero-actions">' +
              '<button class="btn btn-primary" data-act="apply-boost">Apply Boost</button>' +
              '<button class="btn btn-ghost" data-act="goto-tweaks">Browse All Tweaks</button>' +
              '<button class="btn btn-ghost" data-act="revert-all">Revert Everything</button>' +
            '</div>' +
            '<div class="hero-progress"><div class="hero-progress-fill" style="width:' + pct + '%"></div></div>' +
          '</div>' +
          '<div class="hero-stats">' +
            '<div class="hero-stat"><div class="hs-label">Active tweaks</div><div class="hs-value">' + n + ' / ' + total + '</div><div class="hs-sub">' + pct + '% of catalog</div></div>' +
            '<div class="hero-stat"><div class="hs-label">Safe active</div><div class="hs-value">' + (S.status ? S.status.active_safe : 0) + ' / ' + (S.status ? S.status.safe_count : 38) + '</div><div class="hs-sub">' + (isPro() ? 'Pro tier unlocked' : 'Free tier') + '</div></div>' +
          '</div>' +
        '</div>' +
      '</div>';

    var safeBanner = '' +
      '<div class="banner-green">' +
        '<div class="banner-icon">OK</div>' +
        '<div class="banner-body">' +
          '<div class="banner-title">New here? Start with Safe Quick Boost</div>' +
          '<div class="banner-text">Applies the 38 low-risk tweaks with a System Restore point first. Reversible at any time from Activity Log &amp; Settings.</div>' +
        '</div>' +
        '<div class="banner-actions">' +
          '<button class="btn btn-green" data-act="safe-quick-boost">Safe Quick Boost</button>' +
          '<button class="btn btn-ghost" data-act="details-preset" data-preset="safe_balanced">Balanced Preset</button>' +
        '</div>' +
      '</div>';

    var gpuLine = (sys.gpus && sys.gpus.length) ? sys.gpus.map(function (g) { return g.name + (g.vram_gb ? ' (' + fmtNum(g.vram_gb, 0) + ' GB)' : ''); }).join(' / ') : '--';
    var pcCard = '' +
      '<div class="card">' +
        '<div class="card-head">' +
          '<div><h3 class="card-title">This PC</h3><p class="card-sub">Hardware and OS snapshot used to scale launch options and presets.</p></div>' +
          '<button class="btn btn-sm" data-act="copy-specs">Copy Specs</button>' +
        '</div>' +
        specRow('CPU', sys.cpu || '--') +
        specRow('GPU', gpuLine) +
        specRow('Memory', fmtNum(sys.ram_total_gb, 1) + ' GB (' + fmtNum(sys.ram_available_gb, 1) + ' GB free)') +
        specRow('OS', (sys.os_name || '--') + (sys.os_build ? ' \u00B7 build ' + sys.os_build : '')) +
        specRow('System Drive', 'C: ' + fmtNum(sys.disk_free_gb, 1) + ' GB free of ' + fmtNum(sys.disk_total_gb, 1) + ' GB') +
        specRow('Hostname', sys.hostname || '--') +
        specRow('Privileges', admin ? 'Administrator' : 'Standard user (some tweaks need admin)') +
      '</div>';

    var latRows = '';
    if (lat && lat.length) {
      latRows = lat.map(function (r) {
        var val = r.tcp_avg != null ? fmtNum(r.tcp_avg, 1) + ' ms avg \u00B7 ' + fmtNum(r.tcp_jitter, 1) + ' jitter' : (r.icmp_avg != null ? fmtNum(r.icmp_avg, 1) + ' ms icmp' : 'unreachable');
        return '<div class="lat-row"><span class="lat-region">' + esc(r.region) + '</span><span class="lat-val">' + esc(val) + '</span></div>';
      }).join('');
    } else {
      latRows = '<div class="empty">No latency test yet. Run the probe to measure the closest game regions.</div>';
    }
    var latCard = '' +
      '<div class="card">' +
        '<div class="card-head">' +
          '<div><h3 class="card-title">Latency &amp; Frame Pacing Lab</h3><p class="card-sub">TCP and ICMP probes to five game regions with jitter analysis.</p></div>' +
          '<div class="row"><button class="btn btn-sm" data-act="run-ping">Run Test</button><button class="btn btn-sm btn-ghost" data-act="copy-discord-result">Copy Discord Result</button></div>' +
        '</div>' +
        latRows +
      '</div>';

    return '' + safeBanner + hero + telemetry +
      '<div class="grid-2">' + pcCard + latCard + '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">Presets</h3><p class="card-sub">One-click profiles. Safe Quick Boost keeps 38 low-risk tweaks; Balanced and Competitive include higher-impact changes.</p></div></div>' +
        presetRow('safe_quick_boost') + presetRow('safe_balanced') + presetRow('competitive') +
      '</div>';
  }

  function shortCpu(name) {
    if (!name) return '--';
    return name.replace(/\(R\)|\(TM\)|CPU|Processor/gi, '').replace(/\s+/g, ' ').trim();
  }
  function telemCell(label, value, sub, title) {
    return '<div class="telem-cell" title="' + esc(title || '') + '"><div class="telem-label">' + esc(label) + '</div><div class="telem-value">' + esc(value) + '</div><div class="telem-sub">' + esc(sub) + '</div></div>';
  }
  function specRow(k, v) {
    return '<div class="spec-row"><span class="spec-key">' + esc(k) + '</span><span class="spec-val">' + esc(v) + '</span></div>';
  }
  function presetRow(key) {
    var p = S.catalog && S.catalog.presets ? S.catalog.presets.filter(function (x) { return x.name === key; })[0] : null;
    if (!p) return '';
    return '<div class="toggle-row">' +
      '<div class="toggle-info"><div class="toggle-title">' + esc(p.name.replace(/_/g, ' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); })) + ' <span class="badge badge-dim">' + p.ids.length + ' tweaks</span></div>' +
      '<div class="toggle-desc">' + esc(p.description || '') + '</div></div>' +
      '<div class="row"><button class="btn btn-sm" data-act="details-preset" data-preset="' + esc(key) + '">Details</button>' +
      '<button class="btn btn-sm btn-primary" data-act="apply-preset" data-preset="' + esc(key) + '">Apply</button></div></div>';
  }

  // ---------------------------------------------------------------------
  // All Tweaks
  // ---------------------------------------------------------------------
  function viewTweaks() {
    var filters = [
      ['all', 'All'],
      ['safe', 'Safe / Beginner'],
      ['impact', 'High Impact'],
      ['modified', 'Modified Only'],
      ['free', 'Free'],
      ['pro', 'Pro']
    ];
    var pills = filters.map(function (f) {
      return '<button class="pill' + (S.filter === f[0] ? ' active' : '') + '" data-act="filter" data-filter="' + f[0] + '">' + esc(f[1]) + '<span class="pill-count">' + filterCount(f[0]) + '</span></button>';
    }).join('');

    return '' +
      '<div class="view-head">' +
        '<div><h1 class="view-title">All Tweaks</h1><p class="view-sub">' + (S.catalog ? S.catalog.tweaks.length : 50) + ' reversible Windows tweaks across six categories. Every change records its original value in the transaction journal.</p></div>' +
        '<div class="head-actions">' +
          '<button class="btn btn-sm" data-act="export-profile">Export Profile</button>' +
          '<button class="btn btn-sm" data-act="import-profile">Import Profile</button>' +
          '<button class="btn btn-sm btn-danger" data-act="revert-all">Revert All</button>' +
        '</div>' +
      '</div>' +
      '<div class="search-row"><div class="search-wrap">' +
        '<input id="tweak-search" class="search-input" type="text" placeholder="Search tweaks by name, tag, or description..." value="' + esc(S.search) + '" autocomplete="off" spellcheck="false" />' +
        '<span class="kbd">Ctrl+K</span>' +
      '</div></div>' +
      '<div class="pill-row">' + pills + '</div>' +
      '<div id="tweak-list"></div>';
  }

  function matchesFilter(t) {
    var on = isOn(t.id);
    switch (S.filter) {
      case 'safe': return t.is_safe;
      case 'impact': return String(t.impact || '').toLowerCase().indexOf('high') >= 0;
      case 'modified': return on;
      case 'free': return !t.is_pro;
      case 'pro': return t.is_pro;
      default: return true;
    }
  }
  function matchesSearch(t, q) {
    if (!q) return true;
    var hay = [t.title, t.id, t.plain_description, t.benefit, t.category_name, (t.tags || []).join(' ')].join(' ').toLowerCase();
    return q.split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; });
  }
  function visibleTweaks() {
    var q = S.search.trim().toLowerCase();
    return (S.catalog ? S.catalog.tweaks : []).filter(function (t) { return matchesFilter(t) && matchesSearch(t, q); });
  }
  function filterCount(f) {
    var list = S.catalog ? S.catalog.tweaks : [];
    return list.filter(function (t) {
      var on = isOn(t.id);
      if (f === 'safe') return t.is_safe;
      if (f === 'impact') return String(t.impact || '').toLowerCase().indexOf('high') >= 0;
      if (f === 'modified') return on;
      if (f === 'free') return !t.is_pro;
      if (f === 'pro') return t.is_pro;
      return true;
    }).length;
  }

  function renderTweakList() {
    var host = $('#tweak-list');
    if (!host) return;
    var list = visibleTweaks();
    if (!list.length) {
      host.innerHTML = '<div class="empty">No tweaks match your search or filter.</div>';
      saveTweakList();
      return;
    }
    var cats = S.catalog.categories || [];
    var html = '';
    cats.forEach(function (c) {
      var items = list.filter(function (t) { return t.category === c.id; });
      if (!items.length) return;
      html += '<div class="cat-block">' +
        '<div class="cat-head"><span class="cat-dot" style="background:' + esc(c.color || '#E11D48') + '"></span>' +
        '<h3 class="cat-title">' + esc(c.name) + '</h3><span class="cat-blurb">' + esc(c.blurb || '') + '</span>' +
        '<span class="cat-count">' + items.length + '</span></div>' +
        '<div class="tweak-grid">' + items.map(tweakCard).join('') + '</div></div>';
    });
    // any category not in list
    var known = {};
    cats.forEach(function (c) { known[c.id] = true; });
    var others = list.filter(function (t) { return !known[t.category]; });
    if (others.length) html += '<div class="tweak-grid">' + others.map(tweakCard).join('') + '</div>';
    host.innerHTML = html;
    saveTweakList();
  }

  function tweakCard(t) {
    var on = isOn(t.id);
    var locked = t.is_pro && !isPro();
    var riskCls = t.risk === 'low' ? 'badge-green' : (t.risk === 'medium' ? 'badge-amber' : 'badge-red');
    var impact = String(t.impact || '');
    var impactCls = /high/i.test(impact) ? 'badge-red' : (/med/i.test(impact) ? 'badge-amber' : 'badge-blue');
    var badges = '<span class="badge ' + riskCls + '">' + esc((t.risk_tier || t.risk || 'low').toUpperCase()) + '</span>';
    if (t.is_pro) badges += '<span class="badge badge-amber">PRO</span>';
    if (impact) badges += '<span class="badge ' + impactCls + '">' + esc(impact) + '</span>';
    if (t.reboot) badges += '<span class="badge badge-dim">REBOOT</span>';
    if (t.one_shot) badges += '<span class="badge badge-dim">ACTION</span>';
    if (on) badges += '<span class="badge badge-crimson">ACTIVE</span>';
    var actionBtn = t.one_shot
      ? '<button class="btn btn-sm" data-act="run-oneshot" data-id="' + esc(t.id) + '">Run</button>'
      : '<button class="btn btn-sm' + (on ? '' : ' btn-ghost') + '" data-act="toggle-tweak" data-id="' + esc(t.id) + '"' + (locked ? ' disabled title="Activate a Pro key to use this tweak"' : '') + '>' + (on ? 'Revert' : 'Apply') + '</button>';
    return '<div class="tweak-card' + (on ? ' on' : '') + (locked ? ' locked' : '') + '" data-card="' + esc(t.id) + '">' +
      '<div class="tweak-top"><h4 class="tweak-title">' + esc(t.title) + '</h4>' +
      (t.one_shot ? '' : '<label class="switch" title="' + (locked ? 'Pro tweak' : 'Toggle tweak') + '"><input type="checkbox" data-act="switch-tweak" data-id="' + esc(t.id) + '"' + (on ? ' checked' : '') + (locked ? ' disabled' : '') + ' /><span></span></label>') +
      '</div>' +
      '<p class="tweak-desc">' + esc(t.plain_description || '') + '</p>' +
      '<div class="tweak-meta">' + badges + '</div>' +
      '<div class="tweak-actions">' + actionBtn +
      '<button class="btn btn-sm btn-ghost" data-act="details-tweak" data-id="' + esc(t.id) + '">Details</button>' +
      '<span class="spacer"></span><span class="small muted">' + esc(t.category_name || '') + '</span></div>' +
      '</div>';
  }

  function saveTweakList() {
    var host = $('#tweak-list');
    if (host) S._tweakHtml = host.innerHTML;
  }
  function restoreTweakList() {
    var host = $('#tweak-list');
    if (host && S._tweakHtml != null && !host.children.length) host.innerHTML = S._tweakHtml;
  }

  // ---------------------------------------------------------------------
  // Network Lab
  // ---------------------------------------------------------------------
  function viewNetwork() {
    var pingRows = '';
    if (S.ping && S.ping.length) {
      pingRows = S.ping.map(function (r) {
        var lat = r.tcp_avg != null ? fmtNum(r.tcp_avg, 1) : (r.icmp_avg != null ? fmtNum(r.icmp_avg, 1) : '--');
        var cls = /excellent|great|good/i.test(r.rating || '') ? 'badge-green' : (/fair|ok/i.test(r.rating || '') ? 'badge-amber' : 'badge-red');
        return '<tr><td class="name">' + esc(r.region) + '</td><td>' + esc(r.target || r.host) + '</td>' +
          '<td class="num">' + (r.tcp_min != null ? fmtNum(r.tcp_min, 1) : '--') + '</td>' +
          '<td class="num">' + (r.tcp_avg != null ? fmtNum(r.tcp_avg, 1) : '--') + '</td>' +
          '<td class="num">' + (r.tcp_jitter != null ? fmtNum(r.tcp_jitter, 1) : '--') + '</td>' +
          '<td class="num">' + (r.icmp_avg != null ? fmtNum(r.icmp_avg, 1) : '--') + '</td>' +
          '<td><span class="badge ' + cls + '">' + esc(r.rating || (r.ok ? 'OK' : 'FAIL')) + '</span></td></tr>';
      }).join('');
    } else {
      pingRows = '<tr><td colspan="7" class="muted">Run the matrix to probe EU Frankfurt, EU Paris, NA East, Middle East Bahrain and Asia Tokyo.</td></tr>';
    }
    var dnsRows = '';
    if (S.dns && S.dns.length) {
      dnsRows = S.dns.map(function (r) {
        var cls = /fast|excellent/i.test(r.rating || '') ? 'badge-green' : (/ok|fair/i.test(r.rating || '') ? 'badge-amber' : 'badge-red');
        return '<tr><td class="name">' + esc(r.name) + '</td><td class="mono">' + esc(r.server) + '</td>' +
          '<td class="num">' + (r.min_ms != null ? fmtNum(r.min_ms, 1) : '--') + '</td>' +
          '<td class="num">' + (r.avg_ms != null ? fmtNum(r.avg_ms, 1) : '--') + '</td>' +
          '<td><span class="badge ' + cls + '">' + esc(r.rating || (r.ok ? 'OK' : 'FAIL')) + '</span></td></tr>';
      }).join('');
    } else {
      dnsRows = '<tr><td colspan="5" class="muted">Benchmark the four public resolvers to see which answers fastest from your line.</td></tr>';
    }
    var adapters = '';
    if (S.adapters && S.adapters.length) {
      adapters = S.adapters.map(function (a) {
        var servers = a.is_dhcp ? 'Automatic (DHCP)' : (a.servers || []).join(', ');
        return '<div class="spec-row"><span class="spec-key">' + esc(a.name || a.description) + ' <span class="badge badge-dim">' + esc(a.status || '') + '</span></span>' +
          '<span class="spec-val mono">' + esc(servers || 'None') + '</span></div>';
      }).join('');
    } else {
      adapters = '<div class="empty">Adapter list not loaded yet.</div>';
    }
    var dnsPresets = [
      ['Cloudflare', ['1.1.1.1', '1.0.0.1']],
      ['Cloudflare Malware Blocking', ['1.1.1.2', '1.0.0.2']],
      ['Google Public DNS', ['8.8.8.8', '8.8.4.4']],
      ['Quad9', ['9.9.9.9', '149.112.112.112']],
      ['Control D Free', ['76.76.2.0', '76.76.10.0']]
    ];
    var presetBtns = dnsPresets.map(function (p) {
      return '<button class="btn btn-sm" data-act="set-dns" data-servers="' + esc(p[1].join(',')) + '" data-name="' + esc(p[0]) + '">' + esc(p[0]) + ' <span class="mono small muted">' + esc(p[1].join(' / ')) + '</span></button>';
    }).join('');

    return '' +
      '<div class="view-head">' +
        '<div><h1 class="view-title">Network Lab</h1><p class="view-sub">Measure real latency and jitter to game regions, benchmark DNS resolvers, and switch your adapter DNS in one click.</p></div>' +
        '<div class="head-actions">' +
          '<button class="btn btn-sm btn-primary" data-act="run-ping">Run Latency Matrix</button>' +
          '<button class="btn btn-sm" data-act="run-dns">Benchmark DNS</button>' +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">Region Latency Matrix</h3><p class="card-sub">TCP handshake averages with jitter plus ICMP averages, in milliseconds.</p></div></div>' +
        '<div class="table-wrap"><table class="data-table"><thead><tr><th>Region</th><th>Target</th><th class="num">TCP Min</th><th class="num">TCP Avg</th><th class="num">Jitter</th><th class="num">ICMP Avg</th><th>Rating</th></tr></thead>' +
        '<tbody>' + pingRows + '</tbody></table></div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="grid-2">' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">DNS Benchmark</h3><p class="card-sub">Resolver lookup times measured from this PC.</p></div><button class="btn btn-sm" data-act="run-dns">Run</button></div>' +
          '<div class="table-wrap"><table class="data-table" style="min-width:420px"><thead><tr><th>Resolver</th><th>Server</th><th class="num">Min</th><th class="num">Avg</th><th>Rating</th></tr></thead><tbody>' + dnsRows + '</tbody></table></div>' +
        '</div>' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Active Adapters</h3><p class="card-sub">Current DNS configuration per connected adapter.</p></div><button class="btn btn-sm" data-act="load-adapters">Refresh</button></div>' +
          adapters +
        '</div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">One-Click DNS</h3><p class="card-sub">Sets DNS on active adapters and captures the previous configuration so it can be restored.</p></div></div>' +
        '<div class="row">' + presetBtns + '</div>' +
        '<div class="section-gap"></div>' +
        '<div class="row"><button class="btn btn-sm btn-ghost" data-act="reset-dhcp">Restore DHCP DNS</button>' +
        '<button class="btn btn-sm btn-danger" data-act="flush-reset">Flush DNS &amp; Reset Winsock</button></div>' +
      '</div>';
  }

  async function runPing() {
    busy(true, 'Running latency matrix', 'Probing five regions with TCP and ICMP. This can take up to 20 seconds.');
    try {
      S.ping = await invoke('ping_regions');
    } catch (e) { toast('Latency test failed', String(e), 'err'); }
    busy(false);
    if (S.view === 'dashboard' || S.view === 'network') render();
  }
  async function runDns() {
    busy(true, 'Benchmarking DNS', 'Querying Cloudflare, Google, Quad9 and Control D.');
    try { S.dns = await invoke('dns_benchmark'); } catch (e) { toast('DNS benchmark failed', String(e), 'err'); }
    busy(false);
    if (S.view === 'network') render();
  }
  async function loadAdapters() {
    try { S.adapters = await invoke('adapter_dns_list'); } catch (e) { toast('Adapter list failed', String(e), 'err'); }
    if (S.view === 'network') render();
  }

  // ---------------------------------------------------------------------
  // Game Tools
  // ---------------------------------------------------------------------
  function viewGames() {
    var w = S.watcher || (S.boot && S.boot.watcher) || {};
    var games = S._games || [];
    var tabs = games.map(function (g) {
      return '<button class="tab' + (S.gameId === g.id ? ' active' : '') + '" data-act="game-select" data-id="' + esc(g.id) + '">' + esc(g.name) + '</button>';
    }).join('');
    var lo = S.launch;
    var launchHtml = '';
    if (lo) {
      var ex = (lo.explanations || []).map(function (e) {
        return '<div class="explain-item"><span class="explain-flag">' + esc(e.flag) + '</span><span>' + esc(e.explanation) + '</span></div>';
      }).join('');
      launchHtml = '<div class="code-block" id="launch-flags">' + esc(lo.flags) + '</div>' +
        '<div class="row" style="margin-top:10px"><button class="btn btn-sm btn-primary" data-act="copy-launch">Copy Launch Options</button>' +
        '<span class="small muted">Scaled for ' + lo.threads + ' threads and ' + lo.ram_gb + ' GB RAM</span></div>' +
        '<div class="explain-list">' + ex + '</div>';
    } else {
      launchHtml = '<div class="empty">Pick a game and generate hardware-scaled launch options.</div>';
    }
    var custom = ((S.settings && S.settings.custom_games) || []).join('\n');
    var boostCls = w.boost_active ? 'notice notice-ok' : 'notice';
    return '' +
      '<div class="view-head">' +
        '<div><h1 class="view-title">Game Tools</h1><p class="view-sub">Background watcher that boosts your game the moment it launches, then restores everything when it exits.</p></div>' +
      '</div>' +
      '<div class="grid-2">' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Game Boost Watcher</h3><p class="card-sub">Watches ' + esc((w.watch_list || []).join(', ') || 'cs2.exe, valorant.exe, FortniteClient-Win64-Shipping.exe, GTA5.exe, r5apex.exe') + '</p></div>' +
          '<label class="switch"><input type="checkbox" id="watcher-toggle" data-act="toggle-watcher"' + (w.watching ? ' checked' : '') + ' /><span></span></label></div>' +
          '<div class="' + boostCls + '">' + esc(w.status_text || 'Watcher idle.') + '</div>' +
          '<div style="margin-top:10px">' +
            specRow('Boost active', w.boost_active ? 'Yes' : 'No') +
            specRow('Active games', (w.active_games && w.active_games.length) ? w.active_games.join(', ') : 'None') +
            specRow('Boosted PIDs', (w.boosted_pids && w.boosted_pids.length) ? w.boosted_pids.join(', ') : 'None') +
            specRow('Previous power plan', w.previous_plan || 'Default') +
            specRow('Timer resolution', fmtNum(w.timer_ms, 2) + ' ms') +
            specRow('Last event', w.last_event || 'None yet') +
          '</div>' +
          '<div class="section-gap"></div>' +
          '<div class="card-sub" style="margin-bottom:6px">When enabled, bleed sets HIGH_PRIORITY_CLASS, locks a 0.5 ms timer resolution and switches to Ultimate Performance while a watched game runs.</div>' +
        '</div>' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Custom Games</h3><p class="card-sub">One full .exe path per line. Process name matching is case-insensitive.</p></div></div>' +
          '<textarea id="custom-games" class="input" rows="6" style="width:100%;resize:vertical;font-family:var(--mono);font-size:11.5px" placeholder="C:\\Games\\MyGame\\MyGame.exe">' + esc(custom) + '</textarea>' +
          '<div class="row" style="margin-top:10px"><button class="btn btn-sm btn-primary" data-act="save-custom-games">Save Custom Games</button>' +
          '<span class="small muted">Watching is ' + (w.watching ? 'on' : 'off') + '.</span></div>' +
        '</div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">Launch Option Generator</h3><p class="card-sub">Flags scaled to your CPU threads and installed RAM. Paste into the game launcher.</p></div></div>' +
        '<div class="tab-row">' + tabs + '</div>' +
        '<div class="row" style="margin-bottom:12px">' +
          '<label class="small muted">Threads <input id="lo-threads" class="input" type="number" min="1" max="128" style="width:82px;margin-left:6px" value="' + ((S.boot.system && S.boot.system.logical_cpus) || 8) + '" /></label>' +
          '<label class="small muted">RAM (GB) <input id="lo-ram" class="input" type="number" min="2" max="256" style="width:82px;margin-left:6px" value="' + Math.round((S.boot.system && S.boot.system.ram_total_gb) || 16) + '" /></label>' +
          '<button class="btn btn-sm btn-primary" data-act="generate-launch">Generate</button>' +
        '</div>' +
        launchHtml +
      '</div>';
  }

  async function refreshWatcher() {
    try { S.watcher = await invoke('watcher_status'); } catch (e) { /* ignore */ }
    if (S.view === 'games') render();
  }
  async function loadLaunch() {
    var th = parseInt(($('#lo-threads') || {}).value, 10) || null;
    var ram = parseInt(($('#lo-ram') || {}).value, 10) || null;
    try {
      S.launch = await invoke('launch_options', { gameId: S.gameId, threads: th, ramGb: ram });
    } catch (e) { toast('Launch options failed', String(e), 'err'); }
    if (S.view === 'games') render();
  }

  // ---------------------------------------------------------------------
  // Maintenance
  // ---------------------------------------------------------------------
  function viewMaintenance() {
    var caches = S.caches || [];
    var cacheRows = '';
    if (caches.length) {
      cacheRows = caches.map(function (c, i) {
        return '<tr><td><input type="checkbox" class="cache-check" data-path="' + esc(c.path) + '"' + (c.exists && c.bytes > 0 ? ' checked' : '') + (c.exists && c.bytes > 0 ? '' : ' disabled') + ' /></td>' +
          '<td class="name">' + esc(c.label) + '</td><td>' + esc(c.vendor) + '</td>' +
          '<td class="mono small wrap-any">' + esc(c.path) + '</td>' +
          '<td class="num">' + (c.exists ? fmtBytes(c.bytes) : 'not found') + '</td>' +
          '<td class="num">' + (c.exists ? String(c.files) : '--') + '</td></tr>';
      }).join('');
    } else {
      cacheRows = '<tr><td colspan="6" class="muted">Scan to find GPU shader caches (NVIDIA, AMD, Intel, DirectX) and Windows Temp contents.</td></tr>';
    }
    var startup = S.startup || [];
    var startupRows = '';
    if (startup.length) {
      startupRows = startup.map(function (e) {
        var cls = e.impact === 'High' ? 'badge-red' : (e.impact === 'Medium' ? 'badge-amber' : (e.impact === 'Low' ? 'badge-green' : 'badge-dim'));
        return '<tr class="' + (e.exists ? '' : '') + '"><td class="name">' + esc(e.name) + '</td><td><span class="badge ' + cls + '">' + esc(e.impact || 'Unknown') + '</span></td>' +
          '<td class="mono small wrap-any">' + esc(e.command) + '</td><td>' + esc(e.scope || e.hive) + '</td><td class="small muted">' + esc(e.reason || '') + '</td></tr>';
      }).join('');
    } else {
      startupRows = '<tr><td colspan="5" class="muted">Scan the registry Run keys to audit startup impact.</td></tr>';
    }
    return '' +
      '<div class="view-head">' +
        '<div><h1 class="view-title">Startup &amp; Shader Cleaner</h1><p class="view-sub">Reclaim disk space from GPU shader caches and Temp, trim background memory, and audit what starts with Windows.</p></div>' +
        '<div class="head-actions"><button class="btn btn-sm" data-act="scan-caches">Scan Caches</button><button class="btn btn-sm" data-act="scan-startup">Audit Startup</button></div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">GPU Shader Caches &amp; Temp Files</h3><p class="card-sub">Stale shader and temp files are safe to remove; games rebuild them on next launch.</p></div>' +
          '<div class="row"><button class="btn btn-sm" data-act="clean-caches">Clean Selected</button><button class="btn btn-sm btn-ghost" data-act="clean-temp">Clean Windows Temp</button></div></div>' +
        '<div class="table-wrap"><table class="data-table"><thead><tr><th style="width:32px"></th><th>Cache</th><th>Vendor</th><th>Path</th><th class="num">Size</th><th class="num">Files</th></tr></thead><tbody>' + cacheRows + '</tbody></table></div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="grid-3">' +
        '<div class="card"><div class="card-head"><div><h3 class="card-title">RAM Purge</h3><p class="card-sub">Trims working sets of background processes and reports the memory freed.</p></div></div>' +
          '<button class="btn btn-primary btn-wide" data-act="purge-ram">Purge Working Sets</button>' +
          '<div class="section-gap"></div><button class="btn btn-ghost btn-wide" data-act="purge-standby">Clear Standby List</button></div>' +
        '<div class="card"><div class="card-head"><div><h3 class="card-title">Explorer Restart</h3><p class="card-sub">Restarts explorer.exe to refresh the shell, taskbar and icon cache.</p></div></div>' +
          '<button class="btn btn-wide" data-act="restart-explorer">Restart Explorer.exe</button></div>' +
        '<div class="card"><div class="card-head"><div><h3 class="card-title">One-Shot Actions</h3><p class="card-sub">Catalog actions that run once and are recorded in history.</p></div></div>' +
          '<div class="row"><button class="btn btn-sm" data-act="run-oneshot" data-id="shader_cache_clean">Shader Cache Clean</button>' +
          '<button class="btn btn-sm" data-act="run-oneshot" data-id="standby_purge">Standby Purge</button>' +
          '<button class="btn btn-sm" data-act="run-oneshot" data-id="temp_clean">Temp Clean</button>' +
          '<button class="btn btn-sm" data-act="run-oneshot" data-id="ssd_trim">SSD TRIM</button>' +
          '<button class="btn btn-sm btn-danger" data-act="run-oneshot" data-id="network_reset">Network Reset</button></div></div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="card">' +
        '<div class="card-head"><div><h3 class="card-title">Startup Impact Auditor</h3><p class="card-sub">Entries in HKCU and HKLM Run keys, ranked by estimated startup impact.</p></div><button class="btn btn-sm" data-act="scan-startup">Rescan</button></div>' +
        '<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Impact</th><th>Command</th><th>Scope</th><th>Reason</th></tr></thead><tbody>' + startupRows + '</tbody></table></div>' +
      '</div>';
  }

  // ---------------------------------------------------------------------
  // Activity Log & Settings
  // ---------------------------------------------------------------------
  function viewActivity() {
    var act = S.activity || { log: [], history: [], journal_count: 0, log_path: '', data_dir: '' };
    var log = (act.log || []).slice().reverse().map(function (l) {
      return '<div class="log-line"><span class="log-time">' + esc(fmtTime(l.timestamp)) + '</span><span class="log-level ' + esc(l.level || 'info') + '">' + esc(l.level || 'info') + '</span><span class="log-text">' + esc(l.text) + '</span></div>';
    }).join('') || '<div class="empty" style="border:0">No log entries yet.</div>';
    var hist = (act.history || []).slice(0, 60).map(function (h, i) {
      return '<div class="hist-item"><div class="hist-body"><div class="hist-title">' + esc(h.title || h.action) + '</div><div class="hist-detail">' + esc(h.detail || '') + '</div></div><span class="log-time">' + esc(fmtTime(h.timestamp)) + '</span></div>';
    }).join('') || '<div class="empty">No actions recorded yet.</div>';
    var lic = S.licenses || {};
    var settings = S.settings || (S.boot && S.boot.settings) || { discord_rpc: true, auto_restore: true, free_tier: true };
    var pro = isPro();
    var licBox = pro
      ? '<div class="notice notice-ok">' + esc(lic.plan || 'Pro') + ' licence active' + (lic.key_masked ? ' (' + esc(lic.key_masked) + ')' : '') + '. ' + esc(tierLabel()) + '.</div>' +
        '<div class="row" style="margin-top:10px"><button class="btn btn-sm btn-danger" data-act="deactivate-key">Deactivate on this PC</button></div>'
      : '<div class="row"><input id="license-key" class="input input-grow mono" type="text" placeholder="BLEED-XXXX-XXXX-XXXX-XXXX" autocomplete="off" spellcheck="false" />' +
        '<button class="btn btn-primary" data-act="activate-key">Activate Key</button></div>' +
        '<div class="small muted" style="margin-top:8px">Keys are verified against the Cloudflare Worker and cached for 24 hours on this hardware ID. HWID: <span class="mono wrap-any">' + esc((S.boot && S.boot.hwid) || lic.hwid || '') + '</span></div>';
    return '' +
      '<div class="view-head">' +
        '<div><h1 class="view-title">Activity Log &amp; Settings</h1><p class="view-sub">Every change is journaled with its original registry value, service start type, power plan and DNS configuration.</p></div>' +
        '<div class="head-actions"><button class="btn btn-sm btn-danger" data-act="revert-all">Revert All Changes</button></div>' +
      '</div>' +
      '<div class="grid-2">' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Licence</h3><p class="card-sub">Pro unlocks the 10 higher-impact tweaks across the catalog.</p></div><span class="badge ' + (pro ? 'badge-amber' : 'badge-dim') + '">' + esc(tierLabel()) + '</span></div>' +
          licBox +
        '</div>' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Settings</h3><p class="card-sub">App behaviour and integrations.</p></div></div>' +
          toggleRow('Discord Rich Presence', 'Shows your active tweak count and boost state in Discord.', 'discord_rpc', !!settings.discord_rpc) +
          toggleRow('Snapshot before changes', 'Requests a System Restore point named bleed_v2_snapshot before the first tweak of a session.', 'auto_restore', !!settings.auto_restore) +
          '<div class="section-gap"></div>' +
          '<div class="row"><button class="btn btn-sm btn-ghost" data-act="open-link" data-url="https://getbleed.surge.sh/">Website</button>' +
          '<button class="btn btn-sm btn-ghost" data-act="open-link" data-url="https://github.com/NiriXD/bleed">GitHub</button>' +
          '<button class="btn btn-sm btn-ghost" data-act="open-link" data-url="https://github.com/NiriXD/bleed/releases/latest">Releases</button></div>' +
          '<div class="small muted wrap-any" style="margin-top:10px">Data folder: <span class="mono">' + esc(act.data_dir || '') + '</span><br />Journal entries: ' + esc(String(act.journal_count || 0)) + ' \u00B7 Log file: <span class="mono">' + esc(act.log_path || '') + '</span></div>' +
        '</div>' +
      '</div>' +
      '<div class="section-gap"></div>' +
      '<div class="grid-2">' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Activity Log</h3><p class="card-sub">Live session log.</p></div><button class="btn btn-sm btn-ghost" data-act="refresh-activity">Refresh</button></div>' +
          '<div class="log-list">' + log + '</div>' +
        '</div>' +
        '<div class="card">' +
          '<div class="card-head"><div><h3 class="card-title">Action History</h3><p class="card-sub">Applied, reverted and maintenance actions.</p></div><button class="btn btn-sm btn-ghost" data-act="clear-history">Clear</button></div>' +
          '<div style="max-height:420px;overflow-y:auto">' + hist + '</div>' +
        '</div>' +
      '</div>';
  }

  function toggleRow(title, desc, key, checked) {
    return '<div class="toggle-row"><div class="toggle-info"><div class="toggle-title">' + esc(title) + '</div><div class="toggle-desc">' + esc(desc) + '</div></div>' +
      '<label class="switch"><input type="checkbox" data-act="setting-toggle" data-key="' + esc(key) + '"' + (checked ? ' checked' : '') + ' /><span></span></label></div>';
  }

  async function refreshActivityView() {
    await loadActivity();
    if (S.view === 'activity') render();
  }

  // ---------------------------------------------------------------------
  // Modals
  // ---------------------------------------------------------------------
  function openModal(html) {
    var root = $('#modal-root');
    root.innerHTML = '<div class="modal-backdrop" data-act="modal-backdrop"><div class="modal' + (html.wide ? ' wide' : '') + '" role="dialog" aria-modal="true">' + html.body + '</div></div>';
  }
  function closeModal() { $('#modal-root').innerHTML = ''; }

  function tweakDetailsModal(t) {
    var on = isOn(t.id);
    var diff = (t.registry_diff || []).map(function (d) { return '<tr><td>' + esc(d) + '</td></tr>'; }).join('');
    var diffBlock = diff
      ? '<div class="table-wrap"><table class="diff-table"><tbody>' + diff + '</tbody></table></div>'
      : '<div class="empty">No registry diff recorded for this action.</div>';
    var body = '' +
      '<div class="modal-head"><div><h2 class="modal-title">' + esc(t.title) + '</h2><p class="modal-sub">' + esc(t.category_name || t.category) + ' \u00B7 <span class="mono">' + esc(t.id) + '</span></p></div><button class="close-x" data-act="modal-close" aria-label="Close">&times;</button></div>' +
      '<div class="modal-body">' +
        '<div class="row"><span class="badge ' + (t.risk === 'low' ? 'badge-green' : (t.risk === 'medium' ? 'badge-amber' : 'badge-red')) + '">' + esc((t.risk_tier || t.risk || 'low').toUpperCase()) + '</span>' +
        (t.is_pro ? '<span class="badge badge-amber">PRO</span>' : '<span class="badge badge-dim">FREE</span>') +
        (t.is_safe ? '<span class="badge badge-green">SAFE QUICK BOOST</span>' : '') +
        (t.reboot ? '<span class="badge badge-dim">REBOOT REQUIRED</span>' : '') +
        (on ? '<span class="badge badge-crimson">ACTIVE</span>' : '') + '</div>' +
        '<p style="margin:0;font-size:12.5px;color:var(--text-soft);line-height:1.6">' + esc(t.plain_description || '') + '</p>' +
        (t.benefit ? '<div class="notice notice-ok"><strong>Benefit:</strong> ' + esc(t.benefit) + '</div>' : '') +
        (t.note ? '<div class="notice notice-warn"><strong>Note:</strong> ' + esc(t.note) + '</div>' : '') +
        '<div><div class="small muted" style="margin-bottom:6px;text-transform:uppercase;letter-spacing:.08em;font-weight:650">Registry / System Diff</div>' + diffBlock + '</div>' +
      '</div>' +
      '<div class="modal-foot">' +
        (t.one_shot
          ? '<button class="btn btn-sm" data-act="run-oneshot" data-id="' + esc(t.id) + '">Run Action</button>'
          : '<button class="btn btn-sm ' + (on ? 'btn-danger' : 'btn-primary') + '" data-act="toggle-tweak" data-id="' + esc(t.id) + '" data-close-modal="1">' + (on ? 'Revert Tweak' : 'Apply Tweak') + '</button>') +
        '<button class="btn btn-sm btn-ghost" data-act="modal-close">Close</button>' +
      '</div>';
    openModal({ body: body });
  }

  function presetDetailsModal(key) {
    var p = (S.catalog.presets || []).filter(function (x) { return x.name === key; })[0];
    if (!p) return;
    var list = p.ids.map(function (id) {
      var t = tweakById(id);
      if (!t) return '';
      return '<tr><td class="name">' + esc(t.title) + '</td><td>' + esc(t.category_name) + '</td><td><span class="badge ' + (t.risk === 'low' ? 'badge-green' : 'badge-amber') + '">' + esc((t.risk_tier || t.risk || '').toUpperCase()) + '</span></td><td class="mono small">' + esc(id) + '</td></tr>';
    }).join('');
    var body = '' +
      '<div class="modal-head"><div><h2 class="modal-title">' + esc(p.name.replace(/_/g, ' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); })) + '</h2><p class="modal-sub">' + esc(p.description || '') + ' \u00B7 ' + p.ids.length + ' tweaks</p></div><button class="close-x" data-act="modal-close" aria-label="Close">&times;</button></div>' +
      '<div class="modal-body"><div class="table-wrap"><table class="data-table" style="min-width:0"><thead><tr><th>Tweak</th><th>Category</th><th>Risk</th><th>ID</th></tr></thead><tbody>' + list + '</tbody></table></div></div>' +
      '<div class="modal-foot"><button class="btn btn-sm btn-primary" data-act="apply-preset" data-preset="' + esc(key) + '" data-close-modal="1">Apply Preset</button><button class="btn btn-sm btn-ghost" data-act="modal-close">Close</button></div>';
    openModal({ body: body, wide: true });
  }

  function confirmModal(title, text, confirmLabel, onConfirm, danger) {
    S._confirm = onConfirm;
    var body = '' +
      '<div class="modal-head"><div><h2 class="modal-title">' + esc(title) + '</h2></div><button class="close-x" data-act="modal-close" aria-label="Close">&times;</button></div>' +
      '<div class="modal-body"><p style="margin:0;font-size:12.5px;color:var(--text-soft);line-height:1.6">' + esc(text) + '</p></div>' +
      '<div class="modal-foot"><button class="btn btn-sm ' + (danger ? 'btn-danger' : 'btn-primary') + '" data-act="modal-confirm">' + esc(confirmLabel) + '</button><button class="btn btn-sm btn-ghost" data-act="modal-close">Cancel</button></div>';
    openModal({ body: body });
  }

  // ---------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------
  function showResult(res, okTitle) {
    if (!res) return;
    if (res.ok) {
      var msg = res.message || '';
      if (res.warning) msg += (msg ? '\n' : '') + res.warning;
      if (res.needs_reboot) msg += (msg ? '\n' : '') + 'A reboot is required to finish.';
      toast(okTitle || 'Done', msg, res.warning ? 'info' : 'ok');
    } else {
      toast('Failed', (res.message || 'Unknown error') + (res.warning ? '\n' + res.warning : ''), 'err');
    }
  }

  async function toggleTweak(id) {
    var t = tweakById(id);
    if (!t) return;
    if (t.is_pro && !isPro()) {
      toast('Pro tweak', 'Activate a Pro key in Activity Log & Settings to use "' + t.title + '".', 'err');
      return;
    }
    var on = isOn(id);
    busy(true, on ? 'Reverting tweak' : 'Applying tweak', t.title);
    var res = null;
    try {
      res = await invoke(on ? 'reset_tweak' : 'apply_tweak', { id: id });
    } catch (e) { toast('Operation failed', String(e), 'err'); }
    busy(false);
    if (res) showResult(res, on ? 'Reverted' : 'Applied');
    await loadStatus(true);
    await loadActivity();
    if (S.view === 'tweaks') {
      S._tweakHtml = null;
      renderTweakList();
      updateChrome();
      var modalOpen = $('#modal-root').children.length > 0;
      if (modalOpen) closeModal();
    } else {
      render();
    }
  }

  async function runOneShot(id) {
    var t = tweakById(id);
    if (t && t.is_pro && !isPro()) {
      toast('Pro action', 'Activate a Pro key in Activity Log & Settings to use "' + t.title + '".', 'err');
      return;
    }
    busy(true, 'Running action', t ? t.title : id);
    var res = null;
    try { res = await invoke('apply_tweak', { id: id }); } catch (e) { toast('Operation failed', String(e), 'err'); }
    busy(false);
    if (res) showResult(res, 'Action complete');
    await loadStatus(true);
    await loadActivity();
    if ($('#modal-root').children.length) closeModal();
    if (S.view === 'tweaks') { S._tweakHtml = null; renderTweakList(); updateChrome(); }
    else if (S.view === 'maintenance') { await scanCaches(true); }
    else render();
  }

  async function applyPreset(key) {
    if (key !== 'safe_quick_boost' && !isPro()) {
      // presets that include Pro tweaks require a licence
      var p = (S.catalog.presets || []).filter(function (x) { return x.name === key; })[0];
      var needsPro = p && p.ids.some(function (id) { var t = tweakById(id); return t && t.is_pro; });
      if (needsPro) { toast('Pro preset', 'Activate a Pro key to apply the ' + key.replace(/_/g, ' ') + ' preset.', 'err'); return; }
    }
    closeModal();
    busy(true, 'Applying preset', key.replace(/_/g, ' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); }) + ' - a System Restore point is requested first.');
    var res = null;
    try { res = await invoke('apply_preset', { preset: key }); } catch (e) { toast('Preset failed', String(e), 'err'); }
    busy(false);
    if (res) showResult(res, 'Preset complete');
    await loadStatus(true);
    await loadActivity();
    S._tweakHtml = null;
    render();
  }

  async function revertAll() {
    busy(true, 'Reverting all changes', 'Replaying the transaction journal in reverse. This can take a moment.');
    var res = null;
    try { res = await invoke('revert_all'); } catch (e) { toast('Revert failed', String(e), 'err'); }
    busy(false);
    if (res) showResult(res, 'Reverted');
    await loadStatus(true);
    await loadActivity();
    S._tweakHtml = null;
    render();
  }

  async function activateKey() {
    var input = $('#license-key');
    var key = (input && input.value || '').trim();
    if (!key) { toast('Key required', 'Enter your BLEED- key first.', 'err'); return; }
    busy(true, 'Verifying key', 'Contacting the licence server.');
    var info = null;
    try { info = await invoke('activate_key', { key: key }); } catch (e) { toast('Activation failed', String(e), 'err'); }
    busy(false);
    if (info) {
      S.licenses = info;
      S.boot.license = info;
      toast('Pro activated', info.message || 'All 50 tweaks unlocked.', 'ok');
      updateTierPill();
      await loadActivity();
      render();
    }
  }

  async function deactivateKey() {
    var info = null;
    try { info = await invoke('deactivate_key'); } catch (e) { toast('Deactivate failed', String(e), 'err'); }
    if (info) { S.licenses = info; S.boot.license = info; toast('Pro deactivated', 'Back on the Free tier.', 'info'); updateTierPill(); await loadActivity(); render(); }
  }

  async function saveSetting(key, value) {
    var s = null;
    try { s = await invoke('set_setting', { key: key, value: value }); } catch (e) {
      toast('Setting failed', String(e), 'err');
      render();
      return;
    }
    if (s) { S.settings = s; S.boot.settings = s; }
  }

  async function exportProfile() {
    var prof = null;
    try { prof = await invoke('export_profile'); } catch (e) { toast('Export failed', String(e), 'err'); return; }
    var text = JSON.stringify(prof, null, 2);
    try {
      var blob = new Blob([text], { type: 'application/json' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url;
      a.download = 'bleed-profile-' + new Date().toISOString().slice(0, 10) + '.bleed';
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 800);
      toast('Profile exported', (prof.tweak_ids || []).length + ' active tweaks saved to your Downloads folder.', 'ok');
    } catch (e) { toast('Export failed', String(e), 'err'); }
  }

  function importProfile() {
    var input = document.createElement('input');
    input.type = 'file';
    input.accept = '.bleed,.json,application/json';
    input.style.display = 'none';
    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      if (!file) { input.remove(); return; }
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var text = String(reader.result || '');
          JSON.parse(text);
          confirmModal('Import .bleed profile', 'Apply the tweaks listed in "' + file.name + '"? Pro tweaks in the profile need an active Pro licence and will be skipped otherwise.', 'Import Profile', async function () {
            busy(true, 'Importing profile', file.name);
            var res = null;
            try { res = await invoke('import_profile', { json: text }); } catch (e) { toast('Import failed', String(e), 'err'); }
            busy(false);
            if (res) showResult(res, 'Profile imported');
            await loadStatus(true);
            await loadActivity();
            S._tweakHtml = null;
            render();
          }, false);
        } catch (e) { toast('Invalid profile', 'The selected file is not valid JSON.', 'err'); }
        input.remove();
      };
      reader.readAsText(file);
    });
    document.body.appendChild(input);
    input.click();
  }

  async function copyText(text, okTitle) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); }
      else {
        var ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
      }
      toast(okTitle || 'Copied', 'Copied to clipboard.', 'ok');
    } catch (e) { toast('Copy failed', String(e), 'err'); }
  }

  function discordResultText() {
    var sys = (S.boot && S.boot.system) || {};
    var lines = [];
    lines.push('bleed v' + (S.boot ? S.boot.version : '2.0.0') + ' - Latency & Frame Pacing');
    lines.push('CPU: ' + (sys.cpu || 'unknown') + ' (' + (sys.logical_cpus || '?') + ' threads)');
    lines.push('RAM: ' + fmtNum(sys.ram_total_gb, 1) + ' GB | Timer: ' + fmtNum(S.boot.timer_ms, 2) + ' ms');
    if (S.ping && S.ping.length) {
      S.ping.forEach(function (r) {
        if (r.tcp_avg != null) lines.push(r.region + ': ' + fmtNum(r.tcp_avg, 1) + ' ms avg, ' + fmtNum(r.tcp_jitter, 1) + ' ms jitter [' + (r.rating || '') + ']');
        else if (r.icmp_avg != null) lines.push(r.region + ': ' + fmtNum(r.icmp_avg, 1) + ' ms icmp [' + (r.rating || '') + ']');
        else lines.push(r.region + ': unreachable');
      });
    } else {
      lines.push('Latency: not tested yet');
    }
    if (S.dns && S.dns.length) {
      var best = S.dns.filter(function (d) { return d.avg_ms != null; }).sort(function (a, b) { return a.avg_ms - b.avg_ms; })[0];
      if (best) lines.push('Fastest DNS: ' + best.name + ' (' + best.server + ') ' + fmtNum(best.avg_ms, 1) + ' ms');
    }
    lines.push('Tweaks active: ' + activeCount() + '/' + (S.status ? S.status.total_tweaks : 50));
    return lines.join('\n');
  }

  // ---------------------------------------------------------------------
  // Event handling
  // ---------------------------------------------------------------------
  var ACTIONS = {
    'apply-boost': function () { applyPreset('competitive'); },
    'safe-quick-boost': function () { applyPreset('safe_quick_boost'); },
    'goto-tweaks': function () { setView('tweaks'); },
    'apply-preset': function (el) { applyPreset(el.getAttribute('data-preset')); },
    'details-preset': function (el) { presetDetailsModal(el.getAttribute('data-preset')); },
    'revert-all': function () {
      if (!S.status || !activeCount() && !(S.status.journal_count > 0)) { toast('Nothing to revert', 'No tweaks are active.', 'info'); return; }
      confirmModal('Revert all changes', 'Every tweak recorded in the transaction journal will be replayed in reverse, restoring original registry values, service start types, power plan and DNS. Continue?', 'Revert All', revertAll, true);
    },
    'toggle-tweak': function (el) {
      toggleTweak(el.getAttribute('data-id'));
    },
    'run-oneshot': function (el) {
      var id = el.getAttribute('data-id');
      var t = tweakById(id);
      confirmModal('Run ' + (t ? t.title : id), (t ? (t.plain_description || '') + '\n\n' : '') + 'This action runs immediately. Continue?', 'Run', function () { runOneShot(id); }, /reset/i.test(id));
    },
    'filter': function (el) { S.filter = el.getAttribute('data-filter') || 'all'; render(); },
    'details-tweak': function (el) { var t = tweakById(el.getAttribute('data-id')); if (t) tweakDetailsModal(t); },
    'modal-close': function () { closeModal(); },
    'modal-confirm': function () { var fn = S._confirm; S._confirm = null; closeModal(); if (fn) fn(); },
    'modal-backdrop': function (el, ev) { if (ev.target === el) closeModal(); },
    'copy-specs': function () {
      var sys = (S.boot && S.boot.system) || {};
      copyText(sys.specs_text || '', 'Specs copied');
    },
    'copy-discord-result': function () { copyText(discordResultText(), 'Result copied'); },
    'run-ping': function () { runPing(); },
    'run-dns': function () { runDns(); },
    'load-adapters': function () { loadAdapters(); },
    'set-dns': function (el) {
      var servers = (el.getAttribute('data-servers') || '').split(',').filter(Boolean);
      var name = el.getAttribute('data-name') || 'custom DNS';
      confirmModal('Set DNS to ' + name, 'Sets DNS servers ' + servers.join(', ') + ' on every active adapter. Your previous DNS settings are captured first and can be restored with "Restore DHCP DNS". Continue?', 'Set DNS', async function () {
        busy(true, 'Setting DNS', name);
        var res = null;
        try { res = await invoke('set_dns', { servers: servers }); } catch (e) { toast('DNS failed', String(e), 'err'); }
        busy(false);
        if (res != null) toast('DNS updated', String(res), 'ok');
        await loadAdapters();
        await loadActivity();
      }, false);
    },
    'reset-dhcp': function () {
      busy(true, 'Restoring DHCP DNS', 'Resetting active adapters to automatic DNS.');
      invoke('reset_dhcp_dns').then(function (m) { busy(false); toast('DNS restored', String(m), 'ok'); loadAdapters(); loadActivity(); })
        .catch(function (e) { busy(false); toast('DNS restore failed', String(e), 'err'); });
    },
    'flush-reset': function () {
      confirmModal('Flush DNS & Reset Winsock', 'Runs ipconfig /flushdns, netsh winsock reset and netsh int ip reset. A reboot is required afterwards. Continue?', 'Reset Network', async function () {
        busy(true, 'Resetting network stack', 'Flushing DNS and resetting Winsock.');
        var res = null;
        try { res = await invoke('flush_dns_reset'); } catch (e) { toast('Reset failed', String(e), 'err'); }
        busy(false);
        if (res != null) toast('Network stack reset', String(res), 'ok');
        await loadActivity();
      }, true);
    },
    'game-select': function (el) { S.gameId = el.getAttribute('data-id') || 'cs2'; loadLaunch(); },
    'generate-launch': function () { loadLaunch(); },
    'copy-launch': function () { if (S.launch) copyText(S.launch.flags, 'Launch options copied'); },
    'save-custom-games': function () {
      var ta = $('#custom-games');
      var lines = (ta && ta.value || '').split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
      var watching = (S.watcher && S.watcher.watching) || (S.boot && S.boot.watcher && S.boot.watcher.watching) || false;
      busy(true, 'Saving custom games', 'Updating the watcher list.');
      invoke('set_watcher', { enabled: watching, customGames: lines }).then(function (st) {
        busy(false); S.watcher = st; toast('Custom games saved', lines.length + ' custom path(s) registered.', 'ok'); render();
      }).catch(function (e) { busy(false); toast('Save failed', String(e), 'err'); });
    },
    'toggle-watcher': function (el) {
      var enabled = !!el.checked;
      var custom = ((S.settings && S.settings.custom_games) || []);
      busy(true, enabled ? 'Starting watcher' : 'Stopping watcher', 'Updating the background game monitor.');
      invoke('set_watcher', { enabled: enabled, customGames: null }).then(function (st) {
        busy(false); S.watcher = st; toast(enabled ? 'Watcher on' : 'Watcher off', st.status_text || '', 'ok'); render();
      }).catch(function (e) { busy(false); toast('Watcher failed', String(e), 'err'); render(); });
    },
    'scan-caches': function () { scanCaches(false); },
    'clean-caches': function () {
      var paths = $all('.cache-check').filter(function (c) { return c.checked && !c.disabled; }).map(function (c) { return c.getAttribute('data-path'); });
      if (!paths.length) { toast('Nothing selected', 'Scan and select at least one cache with files to clean.', 'info'); return; }
      confirmModal('Clean selected caches', 'Delete files inside ' + paths.length + ' selected cache location(s)? Games rebuild shader caches automatically.', 'Clean Selected', async function () {
        busy(true, 'Cleaning shader caches', 'Removing selected cache contents.');
        var res = null;
        try { res = await invoke('clean_shader_caches', { paths: paths }); } catch (e) { toast('Clean failed', String(e), 'err'); }
        busy(false);
        if (res) toast('Caches cleaned', res.message || (fmtBytes(res.freed_bytes) + ' freed'), 'ok');
        await scanCaches(true);
        await loadActivity();
      }, true);
    },
    'clean-temp': function () {
      confirmModal('Clean Windows Temp', 'Delete files in the Windows Temp folder that are not in use? Files currently open are skipped.', 'Clean Temp', async function () {
        busy(true, 'Cleaning Temp', 'Removing unused temporary files.');
        var res = null;
        try { res = await invoke('clean_temp_files'); } catch (e) { toast('Clean failed', String(e), 'err'); }
        busy(false);
        if (res) toast('Temp cleaned', res.message || (fmtBytes(res.freed_bytes) + ' freed'), 'ok');
        await scanCaches(true);
        await loadActivity();
      }, true);
    },
    'scan-startup': function () { scanStartup(); },
    'purge-ram': function () {
      busy(true, 'Purging working sets', 'Trimming background process memory.');
      invoke('purge_ram').then(function (r) {
        busy(false);
        if (r && r.ok) toast('RAM purged', r.message || (r.freed_mb.toFixed(0) + ' MB freed'), 'ok');
        else toast('Purge limited', (r && r.message) || 'Requires administrator privileges.', 'err');
        loadActivity();
      }).catch(function (e) { busy(false); toast('Purge failed', String(e), 'err'); });
    },
    'purge-standby': function () {
      busy(true, 'Clearing standby list', 'Requesting memory list purge.');
      invoke('purge_standby').then(function (m) { busy(false); toast('Standby list', String(m), 'ok'); loadActivity(); })
        .catch(function (e) { busy(false); toast('Standby purge failed', String(e), 'err'); });
    },
    'restart-explorer': function () {
      confirmModal('Restart Explorer.exe', 'The taskbar, desktop and open File Explorer windows will briefly disappear and come back. Continue?', 'Restart Explorer', async function () {
        busy(true, 'Restarting Explorer', 'Stopping and restarting explorer.exe.');
        var res = null;
        try { res = await invoke('restart_explorer'); } catch (e) { toast('Restart failed', String(e), 'err'); }
        busy(false);
        if (res != null) toast('Explorer restarted', String(res), 'ok');
        await loadActivity();
      }, false);
    },
    'export-profile': function () { exportProfile(); },
    'import-profile': function () { importProfile(); },
    'activate-key': function () { activateKey(); },
    'deactivate-key': function () { deactivateKey(); },
    'refresh-activity': function () { refreshActivityView(); },
    'clear-history': function () {
      invoke('clear_history').then(function () { toast('History cleared', '', 'ok'); refreshActivityView(); })
        .catch(function (e) { toast('Clear failed', String(e), 'err'); });
    },
    'open-link': function (el) {
      invoke('open_link', { url: el.getAttribute('data-url') }).catch(function (e) { toast('Link blocked', String(e), 'err'); });
    }
  };

  document.addEventListener('click', function (ev) {
    var el = ev.target.closest ? ev.target.closest('[data-act]') : null;
    if (!el) return;
    var act = el.getAttribute('data-act');
    if (act === 'modal-backdrop' && ev.target !== el) return;
    var fn = ACTIONS[act];
    if (!fn) return;
    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') return; // handled by change events
    ev.preventDefault();
    fn(el, ev);
  });

  document.addEventListener('change', function (ev) {
    var el = ev.target;
    if (!el || !el.getAttribute) return;
    var act = el.getAttribute('data-act');
    if (act === 'switch-tweak') { toggleTweak(el.getAttribute('data-id')); }
    else if (act === 'setting-toggle') { saveSetting(el.getAttribute('data-key'), !!el.checked); }
    else if (act === 'toggle-watcher') { ACTIONS['toggle-watcher'](el); }
  });

  document.addEventListener('input', function (ev) {
    var el = ev.target;
    if (el && el.id === 'tweak-search') {
      S.search = el.value || '';
      renderTweakList();
    }
  });

  document.addEventListener('keydown', function (ev) {
    var ctrl = ev.ctrlKey || ev.metaKey;
    if (ctrl && !ev.shiftKey && !ev.altKey) {
      var k = String(ev.key || '').toLowerCase();
      if (k === '1') { ev.preventDefault(); setView('dashboard'); return; }
      if (k === '2') { ev.preventDefault(); setView('tweaks'); return; }
      if (k === '3') { ev.preventDefault(); setView('network'); return; }
      if (k === '4') { ev.preventDefault(); setView('games'); return; }
      if (k === '5') { ev.preventDefault(); setView('maintenance'); return; }
      if (k === '6') { ev.preventDefault(); setView('activity'); return; }
      if (k === 'k' || k === 'f') {
        ev.preventDefault();
        if (S.view !== 'tweaks') { S._focusSearch = true; setView('tweaks'); }
        else { var inp = $('#tweak-search'); if (inp) { inp.focus(); inp.select(); } }
        return;
      }
    }
    if (ev.key === 'Escape') {
      if ($('#modal-root').children.length) closeModal();
      return;
    }
  });

  // ---------------------------------------------------------------------
  // Background pollers
  // ---------------------------------------------------------------------
  function startPollers() {
    setInterval(function () {
      updateTierPill();
      // refresh status quietly so watcher/boost state stays current
      loadStatus(true).then(function () {
        if (S.view === 'games') {
          invoke('watcher_status').then(function (w) {
            var changed = JSON.stringify(w) !== JSON.stringify(S.watcher);
            S.watcher = w;
            if (changed && S.view === 'games') render();
          }).catch(function () {});
        }
        if (S.view === 'dashboard') {
          // light telemetry refresh without full re-render flicker
          invoke('get_system_info').then(function (sys) {
            var prev = JSON.stringify(S.boot.system);
            S.boot.system = sys;
            if (prev !== JSON.stringify(sys) && S.view === 'dashboard' && S.busyCount === 0) render();
          }).catch(function () {});
        }
      });
    }, 5000);
    setInterval(function () {
      if (S.view === 'activity') refreshActivityView();
    }, 8000);
  }

  // ---------------------------------------------------------------------
  // Window chrome
  // ---------------------------------------------------------------------
  function bindTitlebar() {
    var minBtn = $('#tb-min'), maxBtn = $('#tb-max'), closeBtn = $('#tb-close');
    if (minBtn) minBtn.addEventListener('click', function () { invoke('minimize_to_tray').catch(function () {}); });
    if (maxBtn) maxBtn.addEventListener('click', function () { if (win) win.toggleMaximize().catch(function () {}); });
    if (closeBtn) closeBtn.addEventListener('click', function () { if (win) win.close().catch(function () {}); });
    var col = $('#collapse-btn');
    if (col) col.addEventListener('click', function () {
      S.collapsed = !S.collapsed;
      $('#sidebar').classList.toggle('collapsed', S.collapsed);
      col.setAttribute('title', S.collapsed ? 'Expand sidebar' : 'Collapse sidebar');
    });
    $all('.nav-item').forEach(function (b) {
      b.addEventListener('click', function () { setView(b.getAttribute('data-view')); });
    });
  }

  // ---------------------------------------------------------------------
  // Update banner
  // ---------------------------------------------------------------------
  function showUpdateBanner(info) {
    var el = $('#update-banner');
    if (!el) return;
    if (!info || !info.available) { el.classList.add('hidden'); return; }
    el.innerHTML = '<div class="ub-text"><strong>bleed v' + esc(info.latest) + ' is available.</strong> You are running v' + esc(info.current) + '. ' + esc((info.notes || '').split('\n')[0].slice(0, 160)) + '</div>' +
      '<button class="btn btn-sm" data-act="open-link" data-url="' + esc(info.url || 'https://github.com/NiriXD/bleed/releases/latest') + '">View Release</button>' +
      '<button class="btn btn-sm btn-ghost" data-act="dismiss-update">Dismiss</button>';
    el.classList.remove('hidden');
    ACTIONS['dismiss-update'] = function () { el.classList.add('hidden'); };
  }

  // ---------------------------------------------------------------------
  // Boot
  // ---------------------------------------------------------------------
  async function boot() {
    bindTitlebar();
    try {
      S.catalog = await invoke('get_catalog');
      S.boot = await invoke('get_bootstrap');
      S.status = await invoke('get_status');
      S.licenses = S.boot.license || null;
      S.settings = S.boot.settings || null;
      S.watcher = S.boot.watcher || null;
      try { S._games = await invoke('game_list'); } catch (e) { S._games = []; }
    } catch (e) {
      toast('Startup failed', String(e), 'err');
      $('#view-root').innerHTML = '<div class="empty">bleed could not load its backend: ' + esc(String(e)) + '</div>';
      return;
    }
    updateChrome();
    setView('dashboard');
    startPollers();

    // non-blocking background tasks
    invoke('check_update').then(function (info) { S.update = info; showUpdateBanner(info); }).catch(function () {});
    loadAdapters();
    loadLaunch();
    invoke('get_activity').then(function (a) { S.activity = a; }).catch(function () {});
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
