(function () {
  'use strict';

  var PALETTE = {
    cpu: '#1c9878',
    mem: '#3f7fc4',
    disk: '#d69831',
    green: '#188d6d',
    blue: '#3f7fc4',
    amber: '#c9861d',
    red: '#d24f41',
    pink: '#d76558',
    violet: '#7f79c9'
  };
  var RANGE_OPTIONS = [['1h', '1 小时'], ['6h', '6 小时'], ['24h', '24 小时'], ['7d', '7 天']];
  var RANGE_LABELS = { '1h': '近 1 小时', '6h': '近 6 小时', '24h': '近 24 小时', '7d': '近 7 天' };
  var ROUTE_TITLES = { overview: '总览', nodes: '节点', mapping: '接入映射', alerts: '告警', detail: '节点详情', settings: '设置' };
  var STATUS_META = {
    online: '在线',
    warning: '需关注',
    critical: '严重',
    offline: '离线'
  };
  var SOURCE_LABELS = { push: '主动上报', ssh: 'SSH 拉取', demo: '演示数据' };
  var MODE_LABELS = { demo: '演示模式', push: '主动上报', ssh: 'SSH 拉取' };
  var NODE_FILTERS = [['all', '全部'], ['online', '在线'], ['warning', '需关注'], ['critical', '严重'], ['offline', '离线']];
  var ALERT_TABS = [['active', '活跃'], ['resolved', '已恢复'], ['all', '全部']];

  var ICONS = {
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2.2" stroke="currentColor" stroke-width="1.8"/><rect x="9.5" y="9.5" width="5" height="5" rx="1" stroke="currentColor" stroke-width="1.6"/><path d="M9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    memory: '<rect x="3" y="7" width="18" height="10" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M7 10v4M11 10v4M15 10v4M6 4v3M10 4v3M14 4v3M18 4v3M6 17v3M10 17v3M14 17v3M18 17v3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    disk: '<rect x="4" y="4" width="16" height="16" rx="3" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="12" r="3.2" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="12" r=".8" fill="currentColor"/>',
    network: '<circle cx="12" cy="12" r="2.6" stroke="currentColor" stroke-width="1.8"/><path d="M12 3v5M12 16v5M3 12h5M16 12h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="m5.6 5.6 2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".5"/>',
    bell: '<path d="M18 8.5a6 6 0 0 0-12 0c0 6-2.5 6.5-2.5 8h17c0-1.5-2.5-2-2.5-8Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M9.6 20a2.6 2.6 0 0 0 4.8 0" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    activity: '<path d="M3 12h4l2.5-6 5 12 2.5-6h4" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    clock: '<circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8"/><path d="M12 7v5l3.2 2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    server: '<rect x="3.5" y="4.5" width="17" height="6" rx="2" stroke="currentColor" stroke-width="1.8"/><rect x="3.5" y="13.5" width="17" height="6" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M7 7.5h.01M7 16.5h.01M11 7.5h5M11 16.5h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    shield: '<path d="M12 3 5 6v5c0 4.5 2.9 7.5 7 10 4.1-2.5 7-5.5 7-10V6l-7-3Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="m9 12 2.1 2.1L15 10.4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    alertTriangle: '<path d="M10.3 4.2 2.8 17a2 2 0 0 0 1.7 3h15a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M12 9v4.5M12 17h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    alertCircle: '<circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8"/><path d="M12 8v4.5M12 16h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    wifiOff: '<path d="m3 3 18 18M8.6 8.8A11 11 0 0 1 21 10M3 10a11 11 0 0 1 2.4-1.7M6.4 14a7 7 0 0 1 4.4-1.9M10.4 17.2a2.5 2.5 0 0 1 3.5.3M12 20h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    arrowLeft: '<path d="M19 12H5M11 18l-6-6 6-6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    chevronRight: '<path d="m9 5 7 7-7 7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    arrowDown: '<path d="M12 5v14M6 13l6 6 6-6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    arrowUp: '<path d="M12 19V5M6 11l6-6 6 6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    info: '<circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8"/><path d="M12 11v5M12 8h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    terminal: '<rect x="3" y="4" width="18" height="16" rx="3" stroke="currentColor" stroke-width="1.8"/><path d="m7 9 3 3-3 3M13 15h4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 6.1" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/><path d="M20 5v6h-6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    route: '<circle cx="5" cy="6" r="2.3" stroke="currentColor" stroke-width="1.8"/><circle cx="19" cy="18" r="2.3" stroke="currentColor" stroke-width="1.8"/><circle cx="19" cy="6" r="2.3" stroke="currentColor" stroke-width="1.8"/><path d="M7.3 6h9.4M5 8.3V12a3 3 0 0 0 3 3h6.2a3 3 0 0 1 3 3v-1" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
  };

  function icon(name) {
    return '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true">' + (ICONS[name] || ICONS.info) + '</svg>';
  }
  function byId(id) { return document.getElementById(id); }
  function $all(selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); }
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }
  function clamp(value, min, max) {
    var n = Number(value);
    if (!isFinite(n)) return min;
    return Math.max(min, Math.min(max, n));
  }
  function fmtNum(value, digits) {
    if (digits == null) digits = 1;
    var n = Number(value);
    if (!isFinite(n)) n = 0;
    return n.toFixed(digits);
  }
  function fmtPct(value, digits) {
    if (digits == null) digits = 1;
    return fmtNum(value, digits) + '%';
  }
  function fmtBytes(bytes) {
    var n = Number(bytes);
    if (!isFinite(n) || n < 0) n = 0;
    var units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var index = 0;
    while (n >= 1024 && index < units.length - 1) {
      n = n / 1024;
      index += 1;
    }
    var digits = index === 0 ? 0 : (n >= 100 ? 0 : (n >= 10 ? 1 : 2));
    return n.toFixed(digits) + ' ' + units[index];
  }
  function fmtRate(bytesPerSec) { return fmtBytes(bytesPerSec) + '/s'; }
  function fmtDuration(seconds) {
    var s = Math.max(0, Math.floor(Number(seconds) || 0));
    if (s < 60) return s + ' 秒';
    if (s < 3600) return Math.floor(s / 60) + ' 分钟';
    if (s < 86400) {
      var hours = Math.floor(s / 3600);
      var minutes = Math.floor((s % 3600) / 60);
      return hours + ' 小时' + (minutes > 0 ? ' ' + minutes + ' 分' : '');
    }
    var days = Math.floor(s / 86400);
    var restHours = Math.floor((s % 86400) / 3600);
    return days + ' 天' + (restHours > 0 ? ' ' + restHours + ' 小时' : '');
  }
  function timeAgo(ts, nowSeconds) {
    if (!ts) return '从未';
    var now = nowSeconds == null ? Date.now() / 1000 : nowSeconds;
    var diff = Math.max(0, now - Number(ts));
    if (diff < 5) return '刚刚';
    if (diff < 60) return Math.floor(diff) + ' 秒前';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
    return Math.floor(diff / 86400) + ' 天前';
  }
  function pad2(value) { return value < 10 ? '0' + value : String(value); }
  function formatClock(ts, withSeconds) {
    if (!ts) return '—';
    var d = ts instanceof Date ? ts : new Date(Number(ts) * 1000);
    var text = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    if (withSeconds !== false) text += ':' + pad2(d.getSeconds());
    return text;
  }
  function formatFullTime(ts) {
    if (!ts) return '—';
    var d = new Date(Number(ts) * 1000);
    return pad2(d.getMonth() + 1) + '/' + pad2(d.getDate()) + ' ' + formatClock(d, true);
  }
  function formatMonthDay(ts) {
    if (!ts) return '—';
    var d = new Date(Number(ts) * 1000);
    return (d.getMonth() + 1) + ' 月 ' + d.getDate() + ' 日';
  }
  function formatAxisTime(ts, rangeKey) {
    var d = new Date(Number(ts) * 1000);
    if (rangeKey === '7d') return pad2(d.getMonth() + 1) + '/' + pad2(d.getDate());
    return pad2(d.getHours()) + ':' + pad2(d.getMinutes());
  }
  function levelFor(value, warn, crit) {
    var n = Number(value) || 0;
    if (n >= Number(crit)) return 'crit';
    if (n >= Number(warn)) return 'warn';
    return 'ok';
  }
  function meterClass(level) {
    if (level === 'crit') return ' is-crit';
    if (level === 'warn') return ' is-warn';
    return '';
  }
  function meterHtml(value, warn, crit) {
    var level = levelFor(value, warn, crit);
    return '<div class="meter' + meterClass(level) + '"><span style="width:' + clamp(value, 0, 100).toFixed(1) + '%"></span></div>';
  }
  function statusPill(status) {
    var label = STATUS_META[status] || status || '未知';
    return '<span class="status-pill status-' + esc(status) + '"><i></i>' + esc(label) + '</span>';
  }
  function sourceLabel(source) { return SOURCE_LABELS[source] || source || '未知来源'; }
  function nodeHref(nodeOrId) {
    var id = typeof nodeOrId === 'string' ? nodeOrId : nodeOrId.id;
    return '#/node/' + encodeURIComponent(id);
  }
  function nodeDigits(node) {
    var digits = String(node.id).replace(/[^0-9]/g, '');
    return digits.slice(-2) || String(node.id).slice(0, 2).toUpperCase();
  }
  function alertTone(alert) {
    if (alert.rule === 'offline') return 'offline';
    return alert.severity === 'critical' ? 'critical' : 'warning';
  }
  function alertBadgeLabel(alert) {
    var tone = alertTone(alert);
    return tone === 'critical' ? '严重' : (tone === 'warning' ? '警告' : '离线');
  }
  function alertIconName(alert) {
    var tone = alertTone(alert);
    if (tone === 'offline') return 'wifiOff';
    return tone === 'critical' ? 'alertTriangle' : 'alertCircle';
  }
  function alertRuleLabel(alert) {
    if (alert.rule_label) return alert.rule_label;
    return { cpu: 'CPU', memory: '内存', disk: '磁盘', load: '负载', offline: '离线' }[alert.rule] || alert.rule;
  }
  function alertValueText(alert) {
    if (alert.rule === 'offline') {
      if (!Number(alert.value)) {
        return alert.message === '等待首次上报' ? '尚未收到首次上报' : '当前没有可用上报';
      }
      return '已失联 ' + fmtDuration(alert.value) + ' · 离线阈值 ' + fmtNum(alert.threshold, 0) + ' 秒';
    }
    var unit = alert.unit === 'x/核' ? ' x/核' : '%';
    return '当前 ' + fmtNum(alert.value, 1) + unit + ' · 触发阈值 ' + fmtNum(alert.threshold, 1) + unit;
  }
  function alertDescription(alert, nowSeconds) {
    var tail;
    if (alert.resolved_at) {
      tail = '持续 ' + fmtDuration(Math.max(0, Number(alert.resolved_at) - Number(alert.started_at)));
    } else {
      tail = '已持续 ' + fmtDuration(Math.max(0, Number(nowSeconds) - Number(alert.started_at)));
    }
    return alertValueText(alert) + ' · ' + tail;
  }
  function uptimeParts(seconds) {
    var s = Math.max(0, Math.floor(Number(seconds) || 0));
    if (s <= 0) return { value: '—', unit: '' };
    if (s >= 86400) return { value: String(Math.floor(s / 86400)), unit: '天' };
    if (s >= 3600) return { value: String(Math.floor(s / 3600)), unit: '小时' };
    return { value: String(Math.max(1, Math.floor(s / 60))), unit: '分钟' };
  }
  function rangeLabel(key) { return RANGE_LABELS[key] || '近 1 小时'; }
  function modeLabel(mode) { return MODE_LABELS[mode] || mode || '已连接'; }

  var state = {
    route: { name: 'overview' },
    range: '1h',
    alertFilter: 'active',
    nodesFilter: 'all',
    data: null,
    error: null,
    loading: false,
    requestSeq: 0,
    refreshPending: false,
    refreshTimer: null,
    lastSync: null,
    chart: null,
    spinTimer: null,
    me: null
  };
  try {
    var savedRange = sessionStorage.getItem('qx-range');
    if (savedRange && RANGE_LABELS[savedRange]) state.range = savedRange;
  } catch (e) {}
  var loaderHtml = '';

  async function api(path) {
    var response;
    try {
      response = await fetch(path, {
        method: 'GET',
        cache: 'no-store',
        credentials: 'same-origin',
        headers: { 'Accept': 'application/json' }
      });
    } catch (error) {
      throw new Error('无法连接中心端，请确认服务正在运行且地址可达');
    }
    var payload = null;
    try { payload = await response.json(); } catch (error) {}
    if (!response.ok) {
      var message = (payload && payload.error) ? payload.error : ('请求失败（HTTP ' + response.status + '）');
      if (response.status === 401) {
        message = '需要管理员认证。请刷新页面，在浏览器弹窗中输入用户名 admin 和管理员密码。';
      }
      var apiError = new Error(message);
      apiError.status = response.status;
      throw apiError;
    }
    return payload;
  }

  async function mutateApi(path, method, body) {
    var response;
    var options = { method: method, credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-Requested-With': 'qingxun-probe' } };
    if (body !== undefined) { options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
    try { response = await fetch(path, options); } catch (error) { throw new Error('无法连接中心端，请确认服务仍在运行'); }
    var payload = null;
    try { payload = await response.json(); } catch (error) {}
    if (!response.ok) {
      var message = (payload && payload.error) ? payload.error : ('请求失败（HTTP ' + response.status + '）');
      if (response.status === 401) message = '需要管理员认证，请刷新页面后重新输入 admin 密码。';
      throw new Error(message);
    }
    return payload;
  }

  function parseRoute() {
    var raw = (location.hash || '').replace(/^#\/?/, '');
    var parts;
    try { parts = raw.split('/').filter(Boolean).map(decodeURIComponent); } catch (error) { parts = []; }
    var name = parts[0] || 'overview';
    if (name === 'node' && parts[1]) return { name: 'detail', id: parts[1] };
    if (['overview', 'nodes', 'mapping', 'alerts', 'settings'].indexOf(name) === -1) return { name: 'overview' };
    return { name: name };
  }
  function viewApiPath() {
    var route = state.route;
    if (route.name === 'alerts') return '/api/alerts?status=' + encodeURIComponent(state.alertFilter);
    if (route.name === 'settings') return '/api/settings';
    if (route.name === 'detail') return '/api/nodes/' + encodeURIComponent(route.id) + '?range=' + encodeURIComponent(state.range);
    return '/api/overview?range=' + encodeURIComponent(state.range);
  }
  function syncNav() {
    var route = state.route;
    var active = route.name === 'detail' ? 'nodes' : route.name;
    $all('[data-nav]').forEach(function (link) {
      var on = link.getAttribute('data-nav') === active;
      link.classList.toggle('is-active', on);
      if (on) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    var title = ROUTE_TITLES[route.name] || '总览';
    var crumb = byId('crumb-current');
    if (crumb) crumb.textContent = title;
    document.title = title + ' · 轻巡内网探针';
  }
  function closeNav() {
    document.body.classList.remove('nav-open');
    var btn = byId('menu-btn');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
  function toggleNav() {
    var open = !document.body.classList.contains('nav-open');
    document.body.classList.toggle('nav-open', open);
    var btn = byId('menu-btn');
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function setSync(kind) {
    var box = byId('sync-state');
    var label = byId('sync-label');
    var time = byId('sync-time');
    if (!box || !label) return;
    box.classList.toggle('is-error', kind === 'error');
    if (kind === 'loading') label.textContent = '正在同步';
    else if (kind === 'error') label.textContent = '同步异常';
    else label.textContent = '实时同步';
    if (time) time.textContent = state.lastSync ? formatClock(state.lastSync, true) : '';
  }
  function showToast(message, isError) {
    var region = byId('toast-region');
    if (!region) return;
    var toast = document.createElement('div');
    toast.className = 'toast' + (isError ? ' is-error' : '');
    toast.textContent = message;
    region.appendChild(toast);
    window.setTimeout(function () {
      if (toast && toast.parentNode) toast.parentNode.removeChild(toast);
    }, 2800);
  }
  function applyUserShell() {
    var user = state.me && state.me.user ? state.me.user : null;
    var isAdmin = !user || user.role === 'admin';
    $all('[data-nav="settings"]').forEach(function (link) { link.style.display = isAdmin ? '' : 'none'; });
    var chip = byId('user-chip');
    if (chip) {
      if (user) {
        chip.hidden = false;
        chip.textContent = user.username + ' · ' + (isAdmin ? '管理员' : '普通用户');
        chip.title = user.anonymous ? '未启用用户认证（本机开放模式）' : '当前登录账号';
      } else { chip.hidden = true; }
    }
  }
  function updateShellData(data) {
    if (!data) return;
    var modeBox = byId('sidebar-mode');
    var metaBox = byId('sidebar-meta');
    if (modeBox && data.mode) {
      modeBox.textContent = modeLabel(data.mode) + (data.version ? ' · v' + data.version : '');
    }
    if (metaBox && data.mode) {
      var meta = '等待探针上报';
      if (data.mode === 'demo') meta = '演示数据 · 自动刷新';
      else if (data.mode === 'ssh') meta = 'SSH 定时采集';
      metaBox.textContent = meta;
    }
    var navTotal = null;
    var navActive = null;
    if (data.summary) {
      navTotal = data.summary.total;
      navActive = data.summary.active_alerts;
    } else if (data.nav) {
      navTotal = data.nav.total;
      navActive = data.nav.active_alerts;
    } else if (data.counts) {
      navActive = data.counts.active;
    }
    if (navTotal != null) {
      var nodeCount = byId('nav-node-count');
      if (nodeCount) nodeCount.textContent = String(navTotal);
    }
    if (navActive != null) {
      var alertCount = byId('nav-alert-count');
      if (alertCount) {
        alertCount.textContent = String(navActive);
        alertCount.classList.toggle('is-zero', Number(navActive) === 0);
      }
    }
  }

  async function loadView(options) {
    options = options || {};
    var silent = !!options.silent && !!state.data;
    var seq = ++state.requestSeq;
    if (!silent) {
      state.loading = true;
      state.error = null;
      var app = byId('app');
      if (app) app.innerHTML = loaderHtml;
    }
    if (options.manual) {
      var btn = byId('refresh-btn');
      if (btn) { btn.classList.add('is-spinning'); btn.disabled = true; }
    }
    setSync('loading');
    try {
      var data = await api(viewApiPath());
      if (!state.me || state.route.name === 'settings') {
        try { state.me = await api('/api/me'); } catch (meError) { state.me = state.me || null; }
      }
      if (state.route.name === 'settings') {
        data.users = [];
        if (state.me && state.me.user && state.me.user.role === 'admin') {
          try { data.users = (await api('/api/users')).users || []; } catch (usersError) { data.users = []; }
        }
      }
      if (seq !== state.requestSeq) return;
      state.loading = false;
      state.data = data;
      state.error = null;
      state.lastSync = new Date();
      applyUserShell();
      updateShellData(data);
      renderState(options);
      setSync('ok');
    } catch (error) {
      if (seq !== state.requestSeq) return;
      state.loading = false;
      state.error = error && error.message ? error.message : '加载失败';
      if (silent) {
        setSync('error');
        showToast('刷新失败：' + state.error, true);
      } else {
        renderErrorState();
        setSync('error');
      }
    } finally {
      if (seq === state.requestSeq) {
        if (options.manual) {
          var btn2 = byId('refresh-btn');
          if (btn2) { btn2.classList.remove('is-spinning'); btn2.disabled = false; }
        }
        if (state.refreshPending) {
          state.refreshPending = false;
          window.setTimeout(function () { loadView({ silent: true }); }, 0);
        }
      }
    }
  }
  function refreshNow() {
    if (state.loading) { state.refreshPending = true; return; }
    loadView({ silent: !!state.data, manual: true });
  }
  function renderErrorState() {
    var app = byId('app');
    if (!app) return;
    app.innerHTML = '<section class="view"><div class="error-state">' +
      '<span class="state-icon">' + icon('alertCircle') + '</span>' +
      '<strong>暂时无法读取监控数据</strong>' +
      '<p>' + esc(state.error || '未知错误') + '</p>' +
      '<button class="retry-btn" type="button" data-action="retry">重新加载</button>' +
      '</div></section>';
  }
  function renderState(options) {
    var app = byId('app');
    if (!app || !state.data) return;
    var name = state.route.name;
    if (name === 'overview') app.innerHTML = renderOverview(state.data);
    else if (name === 'nodes') app.innerHTML = renderNodes(state.data);
    else if (name === 'mapping') app.innerHTML = renderMapping(state.data);
    else if (name === 'alerts') app.innerHTML = renderAlerts(state.data);
    else if (name === 'detail') app.innerHTML = renderDetail(state.data);
    else if (name === 'settings') app.innerHTML = renderSettings(state.data);
    if (options && options.silent) {
      var view = app.querySelector('.view');
      if (view) view.classList.add('is-refresh');
    }
    afterRender();
  }
  function onHashChange() {
    state.route = parseRoute();
    state.data = null;
    state.error = null;
    state.chart = null;
    state.nodesFilter = 'all';
    syncNav();
    closeNav();
    window.scrollTo(0, 0);
    loadView({ silent: false });
  }

  /* ---------- shared fragments ---------- */
  function rangeSwitchHtml() {
    return '<div class="segmented" role="group" aria-label="趋势时间范围">' + RANGE_OPTIONS.map(function (option) {
      var active = option[0] === state.range;
      return '<button type="button" data-range="' + option[0] + '" class="' + (active ? 'is-active' : '') + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + option[1] + '</button>';
    }).join('') + '</div>';
  }
  function sparkline(points, key, color) {
    var vals = (points || []).map(function (p) { return clamp(p[key], 0, 100); });
    if (!vals.length) return '<svg viewBox="0 0 108 38" preserveAspectRatio="none" aria-hidden="true"></svg>';
    if (vals.length === 1) vals = [vals[0], vals[0]];
    var low = Math.min.apply(null, vals);
    var high = Math.max.apply(null, vals);
    if (high - low < 12) {
      var mid = (low + high) / 2;
      low = Math.max(0, mid - 6);
      high = Math.min(100, mid + 6);
    } else {
      low = Math.max(0, low - 2);
      high = Math.min(100, high + 2);
    }
    var span = Math.max(1, high - low);
    var coords = vals.map(function (v, i) {
      var x = 2 + (i / (vals.length - 1)) * 104;
      var y = 34 - ((v - low) / span) * 27;
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    var line = 'M' + coords.join(' L');
    var area = line + ' L106,36 L2,36 Z';
    return '<svg viewBox="0 0 108 38" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="' + area + '" fill="' + color + '" fill-opacity=".10"/>' +
      '<path d="' + line + '" fill="none" stroke="' + color + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>' +
      '</svg>';
  }
  function onboardingHtml() {
    return '<div class="empty-state">' +
      '<span class="state-icon">' + icon('terminal') + '</span>' +
      '<strong>还没有探针上报</strong>' +
      '<p>中心端已经就绪。接入节点并开始采集后，服务器会自动出现在这里。</p>' +
      '<div class="code-hint">python3 probe.py agent --id dcn1 --hub http://&lt;中心端地址&gt;:8787</div>' +
      '</div>';
  }
  function emptyStateHtml(iconName, title, text) {
    return '<div class="empty-state">' +
      '<span class="state-icon">' + icon(iconName) + '</span>' +
      '<strong>' + esc(title) + '</strong>' +
      '<p>' + esc(text) + '</p>' +
      '</div>';
  }
  function alertFeedItemHtml(alert, now) {
    var tone = alertTone(alert);
    return '<a class="alert-feed-item" href="' + nodeHref(alert.node_id) + '">' +
      '<span class="alert-feed-icon tone-' + tone + '">' + icon(alertIconName(alert)) + '</span>' +
      '<span class="alert-feed-body">' +
        '<span class="alert-feed-line"><span class="alert-feed-title">' + esc(alert.message) + '</span><span class="alert-feed-time">' + timeAgo(alert.started_at, now) + '</span></span>' +
        '<span class="alert-feed-node">' + esc(alert.node_name || alert.node_id) + ' <span class="foot-sep">·</span> ' + esc(alertRuleLabel(alert)) + '</span>' +
        '<span class="alert-feed-value" style="display:block">' + esc(alertValueText(alert)) + '</span>' +
      '</span>' +
      '</a>';
  }
  function nodeRowHtml(node, thresholds, now) {
    var t = thresholds || {};
    var latest = node.latest;
    var cpu = latest ? latest.cpu_pct : 0;
    var mem = latest ? latest.mem_pct : 0;
    var disk = latest ? latest.disk_pct : 0;
    var network = latest
      ? '<div class="net-rates"><span class="net-down">↓ ' + fmtRate(latest.net_rx_bps) + '</span><span class="net-up">↑ ' + fmtRate(latest.net_tx_bps) + '</span></div>'
      : '<span style="color:#a1aca6">—</span>';
    var metric = function (value, warn, crit) {
      return '<td><div class="metric-cell"><div class="metric-line"><span class="metric-value">' + (latest ? fmtPct(value) : '—') + '</span></div>' + meterHtml(latest ? value : 0, warn, crit) + '</div></td>';
    };
    return '<tr class="node-row is-clickable is-' + esc(node.status) + (node.status === 'offline' ? ' is-offline' : '') + '" data-open-node="' + esc(node.id) + '" tabindex="0" role="link" aria-label="查看 ' + esc(node.name) + ' 详情">' +
      '<td><div class="node-cell"><span class="node-avatar is-' + esc(node.status) + '">' + esc(nodeDigits(node)) + '</span><div>' +
        '<div class="node-name">' + esc(node.name) + '</div>' +
        '<div class="node-sub">' + statusPill(node.status) + '<span class="node-id">' + esc(node.group || '未分组') + '</span></div>' +
      '</div></div></td>' +
      '<td><div class="route-cell"><span class="route-entry">' + esc(node.campus_endpoint) + '</span><span class="route-inner">' + icon('arrowRight') + esc(node.intranet_ip || '未配置内网地址') + '</span></div></td>' +
      metric(cpu, t.cpu_warn, t.cpu_crit) +
      metric(mem, t.mem_warn, t.mem_crit) +
      metric(disk, t.disk_warn, t.disk_crit) +
      '<td class="net-cell">' + network + '</td>' +
      '<td><span class="row-action">' + icon('chevronRight') + '</span></td>' +
      '</tr>';
  }
  function countSources(nodes) {
    return (nodes || []).reduce(function (acc, node) {
      acc[node.source] = (acc[node.source] || 0) + 1;
      return acc;
    }, {});
  }
  function metricValueToneClass(level, prefix) {
    if (level === 'crit') return prefix + '-critical';
    if (level === 'warn') return prefix + '-warning';
    return '';
  }

  /* ---------- overview ---------- */
  function overviewDescription(data) {
    var total = data.summary.total;
    if (data.mode === 'demo') {
      return total + ' 台服务器 · 当前为演示数据，展示监控、告警与历史趋势。';
    }
    if (!total) return '还没有服务器接入。启动中心端并在各节点运行轻量 agent 后，指标会自动汇总到这里。';
    return total + ' 台服务器 · 跨校园网入口与机房内网集中观测。';
  }
  function renderOverview(data) {
    var summary = data.summary;
    var t = data.thresholds || {};
    var nodes = data.nodes || [];
    var alerts = data.alerts || [];
    var points = (data.series && data.series.points) || [];
    var now = data.generated_at;
    var pulses = nodes.map(function (node) {
      var h = node.status === 'offline' ? 8 : Math.round(8 + clamp(node.latest ? node.latest.cpu_pct : 0, 0, 100) * 0.17);
      return '<span class="pulse-bar status-' + esc(node.status) + '" style="height:' + h + 'px" title="' + esc(node.name + ' · ' + (STATUS_META[node.status] || node.status)) + '"></span>';
    }).join('');
    var trendHead =
      '<div class="card-head">' +
        '<div><h2 class="card-title">资源趋势</h2><p class="card-sub">集群在线节点均值 · ' + rangeLabel(data.range) + '</p></div>' +
        '<div class="chart-legend is-inline">' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.cpu + '"></i>CPU <b>' + fmtPct(summary.avg_cpu) + '</b></span>' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.mem + '"></i>内存 <b>' + fmtPct(summary.avg_mem) + '</b></span>' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.disk + '"></i>磁盘 <b>' + fmtPct(summary.avg_disk) + '</b></span>' +
        '</div>' +
      '</div>' +
      '<div class="chart-host" id="fleet-chart" role="img" aria-label="近一段时间的集群 CPU、内存与磁盘平均使用率趋势"></div>';
    var feedBody;
    if (alerts.length) {
      feedBody = '<div class="alert-feed">' + alerts.slice(0, 4).map(function (a) { return alertFeedItemHtml(a, now); }).join('') + '</div>';
    } else {
      feedBody = '<div class="alerts-empty"><span class="empty-icon">' + icon('shield') + '</span><strong>当前没有活跃告警</strong><span>所有节点都在阈值内运行</span></div>';
    }
    var alertsHeadSub = summary.active_alerts > 0
      ? '当前活跃 ' + summary.active_alerts + ' 条 · 同规则自动去重'
      : '当前活跃 0 条 · 所有规则正常';
    var tableBody;
    if (nodes.length) {
      tableBody = '<div class="table-wrap"><table class="data-table">' +
        '<thead><tr><th>节点</th><th>接入路径</th><th>CPU</th><th>内存</th><th>磁盘</th><th>网络吞吐</th><th><span class="sr-only">操作</span></th></tr></thead>' +
        '<tbody>' + nodes.map(function (node) { return nodeRowHtml(node, t, now); }).join('') + '</tbody>' +
        '</table></div>';
    } else {
      tableBody = onboardingHtml();
    }
    var alertIconTone = (summary.metric_critical > 0 || summary.offline > 0) ? 'is-red' : (summary.active_alerts > 0 ? 'is-amber' : 'is-green');
    var alertFoot = summary.active_alerts > 0
      ? '<span><i class="inline-dot is-crit"></i>' + summary.metric_critical + ' 严重</span><span><i class="inline-dot is-warn"></i>' + summary.metric_warning + ' 警告</span><span><i class="inline-dot is-off"></i>' + summary.offline + ' 离线</span>'
      : '<span><i class="inline-dot"></i>所有指标均在阈值内</span>';
    return '<section class="view">' +
      '<header class="page-head page-head--overview">' +
        '<div class="page-head-copy"><p class="eyebrow">FLEET OVERVIEW</p><h1>集群总览</h1><p class="page-desc">' + esc(overviewDescription(data)) + '</p></div>' +
        '<div class="head-actions">' + rangeSwitchHtml() + '</div>' +
      '</header>' +
      '<div class="kpi-grid">' +
        '<article class="kpi-card">' +
          '<div class="kpi-top"><span class="kpi-label">在线节点</span><span class="kpi-icon is-green">' + icon('server') + '</span></div>' +
          '<div class="kpi-main"><div class="kpi-value">' + summary.online + '<span class="kpi-denom">/ ' + summary.total + '</span></div><div class="kpi-pulses" aria-hidden="true">' + pulses + '</div></div>' +
          '<div class="kpi-foot"><span><i class="inline-dot"></i>' + summary.healthy + ' 正常</span><span><i class="inline-dot ' + (summary.critical > 0 ? 'is-crit' : 'is-warn') + '"></i>' + (summary.warning + summary.critical) + ' 需关注</span><span><i class="inline-dot is-off"></i>' + summary.offline + ' 离线</span></div>' +
        '</article>' +
        '<article class="kpi-card">' +
          '<div class="kpi-top"><span class="kpi-label">平均 CPU</span><span class="kpi-icon is-green">' + icon('cpu') + '</span></div>' +
          '<div class="kpi-main"><div class="kpi-value">' + fmtNum(summary.avg_cpu, 1) + '<span class="kpi-unit">%</span></div><div class="kpi-spark">' + sparkline(points, 'cpu', PALETTE.cpu) + '</div></div>' +
          '<div class="kpi-foot"><span>在线节点均值</span><span class="foot-sep">·</span><span>警戒线 ' + fmtNum(t.cpu_warn, 0) + '%</span></div>' +
        '</article>' +
        '<article class="kpi-card">' +
          '<div class="kpi-top"><span class="kpi-label">平均内存</span><span class="kpi-icon is-blue">' + icon('memory') + '</span></div>' +
          '<div class="kpi-main"><div class="kpi-value">' + fmtNum(summary.avg_mem, 1) + '<span class="kpi-unit">%</span></div><div class="kpi-spark">' + sparkline(points, 'mem', PALETTE.mem) + '</div></div>' +
          '<div class="kpi-foot"><span>在线节点均值</span><span class="foot-sep">·</span><span>按 MemAvailable 计算</span></div>' +
        '</article>' +
        '<article class="kpi-card">' +
          '<div class="kpi-top"><span class="kpi-label">活跃告警</span><span class="kpi-icon ' + alertIconTone + '">' + icon(summary.active_alerts > 0 ? 'bell' : 'shield') + '</span></div>' +
          '<div class="kpi-main"><div class="kpi-value' + (summary.active_alerts > 0 ? ' is-alert' : '') + '">' + summary.active_alerts + '</div></div>' +
          '<div class="kpi-foot">' + alertFoot + '</div>' +
        '</article>' +
      '</div>' +
      '<div class="overview-grid">' +
        '<article class="card trend-card">' + trendHead + '</article>' +
        '<article class="card alerts-card">' +
          '<div class="card-head"><div><h2 class="card-title">实时告警</h2><p class="card-sub">' + esc(alertsHeadSub) + '</p></div><a class="link-more" href="#/alerts">全部告警 ' + icon('arrowRight') + '</a></div>' +
          feedBody +
        '</article>' +
      '</div>' +
      '<article class="card table-card">' +
        '<div class="card-head"><div><h2 class="card-title">节点矩阵</h2><p class="card-sub">最近一次采样 · 点击任意节点查看 CPU 核心、文件系统与进程明细</p></div><a class="link-more" href="#/mapping">接入映射 ' + icon('arrowRight') + '</a></div>' +
        tableBody +
      '</article>' +
      '</section>';
  }

  /* ---------- nodes ---------- */
  function nodeMeterRow(label, value, warn, crit) {
    var level = levelFor(value, warn, crit);
    return '<div class="node-meter-row"><span class="label-short">' + label + '</span>' +
      '<div class="meter' + meterClass(level) + '"><span style="width:' + clamp(value, 0, 100).toFixed(1) + '%"></span></div>' +
      '<b>' + fmtPct(value) + '</b></div>';
  }
  function nodeCardHtml(node, thresholds) {
    var t = thresholds || {};
    var latest = node.latest || {};
    var net = node.latest
      ? '<span class="down">↓ ' + fmtRate(latest.net_rx_bps) + '</span><span class="up">↑ ' + fmtRate(latest.net_tx_bps) + '</span>'
      : '<span>尚无采样</span>';
    return '<a class="node-card status-' + esc(node.status) + '" href="' + nodeHref(node) + '" aria-label="查看 ' + esc(node.name) + ' 详情">' +
      '<div class="node-card-head">' +
        '<div class="node-card-title"><h3>' + esc(node.name) + '</h3><span class="node-card-id">' + esc(node.id === node.name ? (node.group || '') : (node.id + ' · ' + node.group)) + '</span></div>' +
        statusPill(node.status) +
      '</div>' +
      '<div class="node-card-route">' +
        '<span class="route-part">' + icon('network') + esc(node.campus_endpoint) + '</span>' +
        '<span class="path-arrow">' + icon('arrowRight') + '</span>' +
        '<span class="route-part">' + esc(node.intranet_ip || '未配置内网') + '</span>' +
      '</div>' +
      '<div class="node-meters">' +
        nodeMeterRow('CPU', latest.cpu_pct || 0, t.cpu_warn, t.cpu_crit) +
        nodeMeterRow('内存', latest.mem_pct || 0, t.mem_warn, t.mem_crit) +
        nodeMeterRow('磁盘', latest.disk_pct || 0, t.disk_warn, t.disk_crit) +
      '</div>' +
      '<div class="node-card-foot"><div class="node-card-net">' + net + '</div><span class="node-card-link">查看详情 ' + icon('arrowRight') + '</span></div>' +
      '</a>';
  }
  function renderNodes(data) {
    var nodes = data.nodes || [];
    var t = data.thresholds || {};
    var counts = { all: nodes.length, online: 0, warning: 0, critical: 0, offline: 0 };
    nodes.forEach(function (node) { if (counts[node.status] != null) counts[node.status] += 1; });
    if (NODE_FILTERS.every(function (item) { return item[0] !== state.nodesFilter; })) state.nodesFilter = 'all';
    var filtered = state.nodesFilter === 'all' ? nodes : nodes.filter(function (node) { return node.status === state.nodesFilter; });
    var pills = NODE_FILTERS.map(function (item) {
      var active = state.nodesFilter === item[0];
      return '<button type="button" class="filter-pill' + (active ? ' is-active' : '') + '" data-action="filter-nodes" data-filter="' + item[0] + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + item[1] + '<span class="count">' + counts[item[0]] + '</span></button>';
    }).join('');
    var desc = data.mode === 'demo'
      ? '内置 11 台模拟节点 · 点击卡片查看 CPU、内存、磁盘与进程明细。' + (nodes.length > 11 ? '外部节点同样会出现在这里。' : '')
      : '共 ' + nodes.length + ' 台服务器 · 点击卡片查看资源水位与明细。';
    var grid;
    if (!nodes.length) grid = onboardingHtml();
    else if (!filtered.length) grid = emptyStateHtml('server', '该状态下没有节点', '切换上方筛选条件，查看其他运行状态的服务器。');
    else grid = '<div class="node-grid">' + filtered.map(function (node) { return nodeCardHtml(node, t); }).join('') + '</div>';
    return '<section class="view">' +
      '<header class="page-head"><div class="page-head-copy"><p class="eyebrow">NODES / 资产清单</p><h1>节点</h1><p class="page-desc">' + esc(desc) + '</p></div></header>' +
      '<div class="filters-bar"><div class="filter-pills" role="group" aria-label="按状态筛选节点">' + pills + '</div>' +
        '<span class="filter-note">' + icon('info') + '当前显示 ' + filtered.length + ' / ' + nodes.length + ' 台</span></div>' +
      grid +
      '</section>';
  }

  /* ---------- mapping ---------- */
  function endpointCopyHtml(value, label) {
    var copyValue = value || '';
    return '<div class="endpoint-cell"><span class="endpoint-code">' + esc(copyValue || '—') + '</span>' +
      (copyValue ? '<button type="button" class="copy-btn" data-action="copy" data-copy="' + esc(copyValue) + '" aria-label="复制' + esc(label) + ' ' + esc(copyValue) + '" title="复制">' + icon('copy') + '</button>' : '') +
      '</div>';
  }
  function renderMapping(data) {
    var nodes = data.nodes || [];
    var rows = nodes.map(function (node) {
      return '<tr class="is-clickable" data-open-node="' + esc(node.id) + '" tabindex="0" role="link" aria-label="查看 ' + esc(node.name) + ' 详情">' +
        '<td><div class="node-cell"><span class="node-avatar is-' + esc(node.status) + '">' + esc(nodeDigits(node)) + '</span><div><div class="node-name">' + esc(node.name) + '</div><div class="node-sub">' + statusPill(node.status) + '</div></div></div></td>' +
        '<td>' + endpointCopyHtml(node.campus_endpoint, '校园网入口') + '</td>' +
        '<td><span class="direction-icon">' + icon('arrowRight') + '地址映射</span></td>' +
        '<td>' + endpointCopyHtml(node.intranet_ip || '', '机房内网地址') + '</td>' +
        '<td><span class="source-tag is-' + esc(node.source) + '"><i></i>' + esc(sourceLabel(node.source)) + '</span></td>' +
        '<td><span class="row-action">' + icon('chevronRight') + '</span></td>' +
        '</tr>';
    }).join('');
    var table = nodes.length
      ? '<div class="table-wrap"><table class="data-table">' +
          '<thead><tr><th>节点</th><th>校园网入口</th><th></th><th>机房内网</th><th>采集来源</th><th><span class="sr-only">操作</span></th></tr></thead>' +
          '<tbody>' + rows + '</tbody>' +
        '</table></div>'
      : onboardingHtml();
    return '<section class="view">' +
      '<header class="page-head"><div class="page-head-copy"><p class="eyebrow">NETWORK / 接入映射</p><h1>接入映射</h1><p class="page-desc">查看各节点入口与机房内网的对应关系，点击任一行进入节点详情。</p></div></header>' +
      '<article class="card table-card mapping-card">' +
        '<div class="card-head"><div><h2 class="card-title">地址映射</h2><p class="card-sub">共 ' + nodes.length + ' 条接入记录 · 点击任一行查看节点详情</p></div><a class="link-more" href="#/nodes">查看节点 ' + icon('arrowRight') + '</a></div>' +
        table +
      '</article>' +
      '</section>';
  }

  /* ---------- alerts ---------- */
  function alertListItemHtml(alert, now) {
    var tone = alertTone(alert);
    var resolved = !!alert.resolved_at;
    return '<article class="alert-item' + (resolved ? ' is-resolved' : '') + '">' +
      '<span class="alert-item-icon tone-' + tone + '">' + icon(alertIconName(alert)) + '</span>' +
      '<div class="alert-item-body">' +
        '<div class="alert-item-head"><span class="alert-item-title">' + esc(alert.message) + '</span><span class="alert-rule-tag">' + esc(alertRuleLabel(alert)) + '</span></div>' +
        '<a class="alert-node-link" href="' + nodeHref(alert.node_id) + '">' + esc(alert.node_name || alert.node_id) + icon('chevronRight') + '</a>' +
        '<p class="alert-item-desc">' + esc(alertDescription(alert, now)) + '</p>' +
      '</div>' +
      '<div class="alert-item-side"><span class="alert-badge tone-' + tone + '">' + alertBadgeLabel(alert) + '</span><span class="alert-time">' +
        (resolved ? '恢复于 ' + timeAgo(alert.resolved_at, now) : '始于 ' + timeAgo(alert.started_at, now)) +
      '</span></div>' +
      '</article>';
  }
  function thresholdNumber(value) {
    var n = Number(value);
    if (!isFinite(n)) n = 0;
    return (Math.round(n * 10) / 10).toString();
  }
  function thresholdsCardHtml(t) {
    var rows = [
      ['CPU 使用率', 'cpu_warn', 'cpu_crit', '%', '实时整体利用率'],
      ['内存使用率', 'mem_warn', 'mem_crit', '%', '按 MemAvailable 计算'],
      ['磁盘使用率', 'disk_warn', 'disk_crit', '%', '取水位最高的文件系统'],
      ['系统负载', 'load_warn', 'load_crit', ' x/核', '1 分钟 Load ÷ 逻辑核数']
    ];
    var body = rows.map(function (row) {
      return '<div class="threshold-row">' +
        '<div class="threshold-name">' + row[0] + '<small>' + row[4] + '</small></div>' +
        '<div class="threshold-values">' +
          '<span class="th-chip">警告 ' + thresholdNumber(t[row[1]]) + row[3] + '</span>' +
          '<span class="th-chip is-crit">严重 ' + thresholdNumber(t[row[2]]) + row[3] + '</span>' +
        '</div>' +
      '</div>';
    }).join('');
    body += '<div class="threshold-row"><div class="threshold-name">节点离线<small>超过容忍窗口未收到上报</small></div><div class="threshold-values"><span class="th-chip is-crit">超过 ' + thresholdNumber(t.offline_after) + ' 秒</span></div></div>';
    return '<aside class="card thresholds-card">' +
      '<div class="card-head"><div><h2 class="card-title">当前阈值</h2><p class="card-sub">集中判定 · 无需在各节点配置规则</p></div></div>' +
      '<div class="threshold-list">' + body + '</div>' +
      '<div class="th-foot">' + icon('shield') + '<span>同一节点、同一规则只保留一条活跃告警；指标回落后自动标记恢复并归档，避免重复刷屏。</span></div>' +
      '</aside>';
  }
  function renderAlerts(data) {
    var alerts = data.alerts || [];
    var counts = data.counts || {};
    var t = data.thresholds || {};
    var now = data.generated_at;
    if (ALERT_TABS.every(function (item) { return item[0] !== state.alertFilter; })) state.alertFilter = 'active';
    var tabCounts = { active: counts.active || 0, resolved: counts.resolved || 0, all: (counts.active || 0) + (counts.resolved || 0) };
    var tabs = ALERT_TABS.map(function (item) {
      var active = state.alertFilter === item[0];
      return '<button type="button" role="tab" aria-selected="' + (active ? 'true' : 'false') + '" class="alert-tab' + (active ? ' is-active' : '') + '" data-action="alert-tab" data-status="' + item[0] + '">' + item[1] + '<span class="count">' + tabCounts[item[0]] + '</span></button>';
    }).join('');
    var listBody;
    if (alerts.length) {
      listBody = '<div class="alerts-list" id="alerts-list" role="tabpanel">' + alerts.map(function (alert) { return alertListItemHtml(alert, now); }).join('') + '</div>';
    } else {
      var emptyText = state.alertFilter === 'active'
        ? '所有节点都在阈值内运行。新的越线或失联事件会实时出现在这里。'
        : (state.alertFilter === 'resolved' ? '还没有已恢复的告警记录。触发过的告警恢复后会自动归档到这里。' : '暂时没有任何告警记录。');
      var emptyTitle = state.alertFilter === 'active' ? '当前没有活跃告警' : '没有告警记录';
      listBody = '<div class="alerts-empty" style="min-height:250px"><span class="empty-icon">' + icon(state.alertFilter === 'active' ? 'shield' : 'bell') + '</span><strong>' + emptyTitle + '</strong><span>' + emptyText + '</span></div>';
    }
    return '<section class="view">' +
      '<header class="page-head"><div class="page-head-copy"><p class="eyebrow">ALERTS / 阈值与状态</p><h1>告警</h1><p class="page-desc">资源指标越线或节点失联时自动告警，恢复后自动归档。</p></div></header>' +
      '<div class="alerts-layout">' +
        '<article class="card alerts-card">' +
          '<div class="card-head"><div><h2 class="card-title">告警记录</h2><p class="card-sub">活跃 ' + (counts.active || 0) + ' 条 · 已恢复 ' + (counts.resolved || 0) + ' 条</p></div><div class="alert-tabs" role="tablist" aria-label="告警状态筛选">' + tabs + '</div></div>' +
          listBody +
        '</article>' +
        thresholdsCardHtml(t) +
      '</div>' +
      '</section>';
  }

  /* ---------- node detail ---------- */
  function detailSourceTag(source) {
    var cls = source === 'demo' ? ' is-demo' : (source === 'ssh' ? ' is-ssh' : '');
    return '<span class="tag' + cls + '">' + icon(source === 'ssh' ? 'terminal' : 'activity') + sourceLabel(source) + '</span>';
  }
  function detailMetricsHtml(node, detail, latest, thresholds) {
    var t = thresholds || {};
    var cores = Number(node.cores) || Number((detail.cpu || {}).cores) || 1;
    var mem = detail.memory || {};
    var fsList = detail.filesystems || [];
    var peak = null;
    var peakMount = detail.disk_mount || '';
    fsList.forEach(function (item) { if (!peak || item.mount === peakMount) peak = item; });
    if (!peak) peak = fsList[0] || null;
    var cpuLevel = levelFor(latest.cpu_pct, t.cpu_warn, t.cpu_crit);
    var memLevel = levelFor(latest.mem_pct, t.mem_warn, t.mem_crit);
    var diskLevel = levelFor(latest.disk_pct, t.disk_warn, t.disk_crit);
    var perCoreLoad = cores > 0 ? latest.load1 / cores : 0;
    var up = uptimeParts(latest.uptime_sec);
    var memSub = mem.total_bytes ? fmtBytes(mem.used_bytes) + ' / ' + fmtBytes(mem.total_bytes) : '暂无内存明细';
    var diskSub = peak ? (peak.mount === '/' ? '根分区' : peak.mount) + ' · ' + fmtBytes(peak.used_bytes) + ' / ' + fmtBytes(peak.total_bytes) : '暂无文件系统明细';
    var network = (detail.network || []).filter(function (item) { return item && item.name; });
    var netSub = network.length ? '网卡 ' + network.map(function (item) { return item.name; }).join(', ') : '全部物理网卡合计';
    var uptimeSub = '进程 ' + (latest.proc_count || 0) + (node.boot_time ? ' · 启动于 ' + formatMonthDay(node.boot_time) : '');
    return '<div class="detail-metrics">' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">CPU 使用率</span><span class="dm-icon is-green">' + icon('cpu') + '</span></div>' +
        '<div class="dm-value' + (cpuLevel === 'crit' ? ' is-critical' : (cpuLevel === 'warn' ? ' is-warning' : '')) + '">' + fmtNum(latest.cpu_pct, 1) + '<span class="dm-unit">%</span></div>' +
        '<div class="dm-sub" title="' + esc(cores + ' 个逻辑核心') + '">' + cores + ' 核 · Load ' + fmtNum(latest.load1, 2) + '</div>' +
        '<div class="dm-meter' + meterClass(cpuLevel) + '"><span style="width:' + clamp(latest.cpu_pct, 0, 100).toFixed(1) + '%"></span></div>' +
      '</article>' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">内存使用率</span><span class="dm-icon is-blue">' + icon('memory') + '</span></div>' +
        '<div class="dm-value' + (memLevel === 'crit' ? ' is-critical' : (memLevel === 'warn' ? ' is-warning' : '')) + '">' + fmtNum(latest.mem_pct, 1) + '<span class="dm-unit">%</span></div>' +
        '<div class="dm-sub" title="' + esc(memSub) + '">' + esc(memSub) + '</div>' +
        '<div class="dm-meter' + meterClass(memLevel) + '"><span style="width:' + clamp(latest.mem_pct, 0, 100).toFixed(1) + '%"></span></div>' +
      '</article>' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">磁盘使用率</span><span class="dm-icon is-amber">' + icon('disk') + '</span></div>' +
        '<div class="dm-value' + (diskLevel === 'crit' ? ' is-critical' : (diskLevel === 'warn' ? ' is-warning' : '')) + '">' + fmtNum(latest.disk_pct, 1) + '<span class="dm-unit">%</span></div>' +
        '<div class="dm-sub" title="' + esc(diskSub) + '">' + esc(diskSub) + '</div>' +
        '<div class="dm-meter' + meterClass(diskLevel) + '"><span style="width:' + clamp(latest.disk_pct, 0, 100).toFixed(1) + '%"></span></div>' +
      '</article>' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">实时网络</span><span class="dm-icon is-blue">' + icon('network') + '</span></div>' +
        '<div class="dm-net">' +
          '<div class="dm-net-row"><span class="net-arrow is-down">' + icon('arrowDown') + '</span>' + fmtBytes(latest.net_rx_bps) + '<span class="net-size">/s</span></div>' +
          '<div class="dm-net-row"><span class="net-arrow is-up">' + icon('arrowUp') + '</span>' + fmtBytes(latest.net_tx_bps) + '<span class="net-size">/s</span></div>' +
        '</div>' +
        '<div class="dm-sub" title="' + esc(netSub) + '">' + esc(netSub) + '</div>' +
      '</article>' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">系统负载</span><span class="dm-icon is-amber">' + icon('activity') + '</span></div>' +
        '<div class="dm-value">' + fmtNum(latest.load1, 2) + '</div>' +
        '<div class="dm-sub" title="每核 ' + fmtNum(perCoreLoad, 2) + ' x/核">5m ' + fmtNum(latest.load5, 2) + ' · 15m ' + fmtNum(latest.load15, 2) + '</div>' +
      '</article>' +
      '<article class="dm-card">' +
        '<div class="dm-top"><span class="dm-label">运行时间</span><span class="dm-icon">' + icon('clock') + '</span></div>' +
        '<div class="dm-value">' + up.value + '<span class="dm-unit">' + (up.unit ? ' ' + up.unit : '') + '</span></div>' +
        '<div class="dm-sub">' + esc(uptimeSub) + '</div>' +
      '</article>' +
      '</div>';
  }
  function detailInfoHtml(node, detail, now) {
    var kernel = (node.kernel || '—') + ' / ' + (node.arch || '—');
    var infoRows = [
      { key: '主机名', value: node.hostname || '—', mono: true },
      { key: '操作系统', value: node.os || '—' },
      { key: '内核 / 架构', value: kernel, mono: true },
      { key: 'CPU 型号', value: node.cpu_model || '—' },
      { key: '采集来源', value: sourceLabel(node.source) },
      { key: 'Agent 版本', value: node.agent_version ? 'v' + node.agent_version : '—', mono: true },
      { key: '首次接入', value: formatFullTime(node.first_seen) },
      { key: '最近上报', value: node.last_seen ? timeAgo(node.last_seen, now) : '从未', title: node.last_seen ? formatFullTime(node.last_seen) : '' }
    ];
    var rows = infoRows.map(function (row) {
      return '<div class="info-row"><span class="info-key">' + row.key + '</span><span class="info-val' + (row.mono ? ' is-mono' : '') + '"' + (row.title ? ' title="' + esc(row.title) + '"' : '') + '>' + esc(row.value) + '</span></div>';
    }).join('');
    var network = (detail.network || []).slice(0, 4);
    var netfaces = '';
    if (network.length) {
      netfaces = '<div class="netface-list">' + network.map(function (iface) {
        return '<div class="netface-row"><span class="netface-name">' + icon('network') + esc(iface.name) + '</span><span class="netface-counters"><span>累计 ↓ ' + fmtBytes(iface.rx_bytes) + '</span><span>↑ ' + fmtBytes(iface.tx_bytes) + '</span></span></div>';
      }).join('') + '</div>';
    }
    return '<article class="card detail-card detail-info">' +
      '<div class="card-head"><div><h2 class="card-title">系统信息</h2><p class="card-sub">节点元数据与最近连接状态</p></div></div>' +
      '<div class="info-list">' + rows + '</div>' + netfaces +
      '</article>';
  }
  function detailFilesystemsHtml(fsList, thresholds) {
    var t = thresholds || {};
    if (!fsList || !fsList.length) {
      return '<article class="card detail-card detail-fs"><div class="card-head"><div><h2 class="card-title">文件系统</h2><p class="card-sub">容量水位与可用空间</p></div></div><div class="chart-empty" style="min-height:100px">' + icon('disk') + '<span>暂时没有可读取的文件系统信息</span></div></article>';
    }
    var items = fsList.map(function (fs) {
      var level = levelFor(fs.pct, t.disk_warn, t.disk_crit);
      var pctClass = level === 'crit' ? ' is-critical' : (level === 'warn' ? ' is-warning' : '');
      return '<div class="fs-item">' +
        '<div class="fs-top"><div class="fs-ident"><div><div class="fs-mount">' + esc(fs.mount) + ' <span class="fs-fstype">' + esc(fs.fstype || 'fs') + '</span></div><div class="fs-device" title="' + esc(fs.device || '') + '">' + esc(fs.device || '—') + '</div></div></div>' +
          '<span class="fs-pct' + pctClass + '">' + fmtPct(fs.pct) + '</span></div>' +
        '<div class="fs-bottom"><div class="meter' + meterClass(level) + '"><span style="width:' + clamp(fs.pct, 0, 100).toFixed(1) + '%"></span></div><span class="fs-size" title="可用 ' + esc(fmtBytes(fs.available_bytes)) + '">已用 ' + fmtBytes(fs.used_bytes) + ' / ' + fmtBytes(fs.total_bytes) + '</span></div>' +
      '</div>';
    }).join('');
    return '<article class="card detail-card detail-fs">' +
      '<div class="card-head"><div><h2 class="card-title">文件系统</h2><p class="card-sub">容量水位与可用空间 · 按使用率取最高分区</p></div></div>' +
      '<div class="fs-list">' + items + '</div>' +
      '</article>';
  }
  function detailCoresHtml(perCore, thresholds) {
    var t = thresholds || {};
    if (!perCore || !perCore.length) {
      return '<article class="card detail-card detail-cores"><div class="card-head"><div><h2 class="card-title">核心负载</h2><p class="card-sub">各逻辑核心当前利用率</p></div></div><div class="chart-empty" style="min-height:100px">' + icon('cpu') + '<span>没有逐核心采样数据</span></div></article>';
    }
    var cells = perCore.map(function (value, index) {
      var level = levelFor(value, t.cpu_warn, t.cpu_crit);
      var cls = level === 'crit' ? ' is-crit' : (level === 'warn' ? ' is-warn' : '');
      return '<div class="core-item' + cls + '"><div class="core-label">C' + index + '</div><div class="core-val">' + fmtPct(value, 0) + '</div><div class="core-bar"><span style="width:' + clamp(value, 0, 100).toFixed(0) + '%"></span></div></div>';
    }).join('');
    return '<article class="card detail-card detail-cores">' +
      '<div class="card-head"><div><h2 class="card-title">核心负载</h2><p class="card-sub">' + perCore.length + ' 个逻辑核心当前利用率</p></div></div>' +
      '<div class="cores-grid">' + cells + '</div>' +
      '</article>';
  }
  function detailProcessesHtml(processes) {
    var top = (processes && processes.top) || [];
    if (!top.length) {
      return '<article class="card detail-card detail-procs"><div class="card-head"><div><h2 class="card-title">进程 Top</h2><p class="card-sub">按常驻内存（RSS）排序</p></div></div><div class="chart-empty" style="min-height:100px">' + icon('terminal') + '<span>没有读取到进程明细</span></div></article>';
    }
    var rows = top.map(function (proc) {
      var hot = Number(proc.cpu_pct) >= 50;
      return '<tr>' +
        '<td><div class="proc-cell"><span class="proc-indicator"></span><div><span class="proc-name" title="' + esc(proc.name) + '">' + esc(proc.name) + '</span><span class="proc-pid">PID ' + esc(proc.pid) + '</span></div></div></td>' +
        '<td class="num"><span class="proc-num">' + fmtBytes(proc.rss_bytes) + '</span></td>' +
        '<td class="num"><span class="proc-num' + (hot ? ' is-hot' : '') + '">' + fmtPct(proc.cpu_pct, 1) + '</span></td>' +
      '</tr>';
    }).join('');
    return '<article class="card detail-card detail-procs">' +
      '<div class="card-head"><div><h2 class="card-title">进程 Top</h2><p class="card-sub">按常驻内存（RSS）排序 · 共 ' + (processes.total || 0) + ' 个进程</p></div></div>' +
      '<div class="table-scroll"><table class="proc-table"><thead><tr><th>进程</th><th class="num">内存</th><th class="num">CPU</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '</article>';
  }
  function renderDetail(data) {
    var node = data.node || {};
    var latest = node.latest || null;
    var detail = (latest && latest.detail) || {};
    var t = data.thresholds || {};
    var now = data.generated_at;
    var range = data.range || state.range;
    var routeBits = '';
    var activeAlerts = node.active_alerts || [];
    if (node.status === 'offline') {
      var offlineText = node.last_seen ? '最后上报 ' + timeAgo(node.last_seen, now) : '尚未收到首次上报';
      if (node.last_error) offlineText += ' · ' + esc(node.last_error);
      routeBits += '<div class="banner-item is-offline">' + icon('wifiOff') + '<span><strong>节点离线</strong> · ' + offlineText + '</span><a class="banner-action" href="#/alerts">查看告警 ' + icon('arrowRight') + '</a></div>';
    }
    activeAlerts.forEach(function (alert) {
      if (alert.rule === 'offline') return;
      var tone = alertTone(alert);
      routeBits += '<div class="banner-item is-' + (tone === 'critical' ? 'critical' : 'warning') + '">' + icon(alertIconName(alert)) + '<span><strong>' + esc(alert.message) + '</strong> · ' + esc(alertValueText(alert)) + '</span><a class="banner-action" href="#/alerts">告警中心 ' + icon('arrowRight') + '</a></div>';
    });
    var banners = routeBits ? '<div class="detail-banners">' + routeBits + '</div>' : '';
    var bodyHtml;
    if (!latest) {
      bodyHtml = emptyStateHtml('activity', '等待首次采样', '该节点已经登记，但还没有收到任何监控数据。请检查节点上的 agent 进程，或中心端的 SSH 采集日志。');
    } else {
      var points = (data.series && data.series.points) || [];
      var chartHead = '<div class="card-head"><div><h2 class="card-title">资源趋势</h2><p class="card-sub">单节点采样均值 · ' + rangeLabel(range) + '</p></div>' +
        '<div class="chart-legend is-inline">' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.cpu + '"></i>CPU <b>' + fmtPct(latest.cpu_pct) + '</b></span>' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.mem + '"></i>内存 <b>' + fmtPct(latest.mem_pct) + '</b></span>' +
          '<span class="legend-item"><i class="legend-dot" style="background:' + PALETTE.disk + '"></i>磁盘 <b>' + fmtPct(latest.disk_pct) + '</b></span>' +
        '</div></div>';
      var chartHost = '<div class="chart-host" id="node-chart" role="img" aria-label="该节点 CPU、内存与磁盘使用率趋势"></div>';
      var fsList = detail.filesystems || [];
      var perCore = (detail.cpu && detail.cpu.per_core) || [];
      var processes = detail.processes || {};
      bodyHtml = detailMetricsHtml(node, detail, latest, t) +
        '<div class="detail-layout">' +
          '<div class="detail-main">' +
            '<article class="card trend-card detail-trend">' + chartHead + chartHost + '</article>' +
            detailFilesystemsHtml(fsList, t) +
            detailProcessesHtml(processes) +
          '</div>' +
          '<aside class="detail-aside">' +
            detailInfoHtml(node, detail, now) +
            detailCoresHtml(perCore, t) +
          '</aside>' +
        '</div>';
    }
    return '<section class="view detail-view">' +
      '<div class="detail-topline">' +
        '<a class="back-link" href="#/nodes">' + icon('arrowLeft') + '返回节点列表</a>' +
        '<div class="head-actions">' + rangeSwitchHtml() + '</div>' +
      '</div>' +
      '<header class="detail-head"><div class="detail-hero">' +
        '<div class="detail-hero-copy">' +
          '<div class="detail-title-row">' + statusPill(node.status) + '<h1>' + esc(node.name) + '</h1>' + (node.id !== node.name ? '<span class="id-chip">' + esc(node.id) + '</span>' : '') + '</div>' +
          '<div class="detail-route"><span class="route-label">校园网入口</span><span class="route-value">' + icon('network') + esc(node.campus_endpoint || '未配置入口') + '</span><span class="route-arrow-lg">' + icon('arrowRight') + '</span><span class="route-label">机房内网</span><span class="route-value">' + esc(node.intranet_ip || '未配置') + '</span></div>' +
          '<div class="detail-tags"><span class="tag">' + icon('server') + esc(node.group || '未分组') + '</span>' + detailSourceTag(node.source) + (node.os ? '<span class="tag">' + esc(node.os) + '</span>' : '') + '</div>' +
        '</div>' +
      '</div></header>' +
      banners + bodyHtml +
      '</section>';
  }

  /* ---------- settings ---------- */
  function settingsInput(label, name, value, type, step, placeholder, required) {
    return '<label class="field"><span>' + esc(label) + '</span><input name="' + esc(name) + '" type="' + esc(type || 'text') + '" value="' + esc(value == null ? '' : value) + '"' + (step ? ' step="' + esc(step) + '"' : '') + ' placeholder="' + esc(placeholder || '') + '"' + (required ? ' required' : '') + ' autocomplete="off"></label>';
  }
  function settingsSelect(label, name, options, selected) {
    var selectedValue = selected == null ? '' : String(selected);
    var selectedLabel = '';
    var optionHtml = options.map(function (item) {
      var on = String(item[0]) === selectedValue;
      if (on) selectedLabel = item[1];
      return '<button type="button" class="select-option' + (on ? ' is-selected' : '') + '" role="option" data-value="' + esc(item[0]) + '" aria-selected="' + (on ? 'true' : 'false') + '">' + esc(item[1]) + '</button>';
    }).join('');
    return '<label class="field"><span>' + esc(label) + '</span>' +
      '<span class="select-control" data-select-control>' +
        '<input type="hidden" name="' + esc(name) + '" value="' + esc(selectedValue) + '">' +
        '<button type="button" class="select-trigger" aria-haspopup="listbox" aria-expanded="false"><span class="select-label">' + esc(selectedLabel) + '</span><i class="select-arrow" aria-hidden="true"></i></button>' +
        '<span class="select-menu" role="listbox" hidden>' + optionHtml + '</span>' +
      '</span></label>';
  }
  function closeAllSelects(except) {
    Array.prototype.slice.call(document.querySelectorAll('.select-control.is-open')).forEach(function (control) {
      if (control === except) return;
      control.classList.remove('is-open');
      var trigger = control.querySelector('.select-trigger');
      var menu = control.querySelector('.select-menu');
      if (trigger) trigger.setAttribute('aria-expanded', 'false');
      if (menu) menu.hidden = true;
    });
  }
  function toggleSelect(control) {
    if (!control) return;
    var wasOpen = control.classList.contains('is-open');
    closeAllSelects();
    if (wasOpen) return;
    control.classList.add('is-open');
    var trigger = control.querySelector('.select-trigger');
    var menu = control.querySelector('.select-menu');
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    if (menu) menu.hidden = false;
  }
  function chooseSelectOption(option) {
    var control = option.closest('[data-select-control]');
    if (!control) return;
    var value = option.getAttribute('data-value') || '';
    selectControlSetValue(control, value, true);
    control.classList.remove('is-open');
    var trigger = control.querySelector('.select-trigger');
    var menu = control.querySelector('.select-menu');
    if (trigger) { trigger.setAttribute('aria-expanded', 'false'); trigger.focus(); }
    if (menu) menu.hidden = true;
  }
  function selectControlSetValue(control, value, notify) {
    var input = control.querySelector('input[type="hidden"]');
    var label = control.querySelector('.select-label');
    var matched = null;
    Array.prototype.slice.call(control.querySelectorAll('.select-option')).forEach(function (item) {
      var on = item.getAttribute('data-value') === String(value);
      item.classList.toggle('is-selected', on);
      item.setAttribute('aria-selected', on ? 'true' : 'false');
      if (on) matched = item;
    });
    if (!matched) return;
    if (input) input.value = String(value);
    if (label) label.textContent = matched.textContent;
    if (notify && input) input.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function setSelectValue(form, name, value) {
    var input = formField(form, name);
    if (!input) return;
    var control = input.closest('[data-select-control]');
    if (control) selectControlSetValue(control, value, false);
    else input.value = value;
  }
  function renderSettings(data) {
    var p = data.feishu || {};
    var t = data.thresholds || {};
    var currentUser = state.me && state.me.user ? state.me.user : null;
    var isAdmin = !currentUser || currentUser.role === 'admin';
    var usersCard = '';
    if (isAdmin) {
      var userRows = (data.users || []).map(function (u) {
        var self = currentUser && u.username === currentUser.username;
        return '<tr>' +
          '<td><div class="node-name">' + esc(u.username) + (self ? ' <span class="self-tag">当前</span>' : '') + '</div></td>' +
          '<td><span class="tag ' + (u.role === 'admin' ? 'is-ssh' : '') + '">' + (u.role === 'admin' ? '管理员' : '普通用户') + '</span></td>' +
          '<td>' + (u.enabled ? '<span class="status-pill status-online"><i></i>启用</span>' : '<span class="status-pill status-offline"><i></i>停用</span>') + '</td>' +
          '<td><span class="proc-num">' + (u.last_login ? formatFullTime(u.last_login) : '从未') + '</span></td>' +
          '<td class="user-actions">' +
            '<button type="button" class="btn btn-mini" data-action="edit-user" data-user-id="' + u.id + '" data-username="' + esc(u.username) + '" data-role="' + esc(u.role) + '" data-enabled="' + (u.enabled ? '1' : '0') + '">修改</button>' +
            '<button type="button" class="btn btn-mini is-danger" data-action="delete-user" data-user-id="' + u.id + '" data-username="' + esc(u.username) + '"' + (self ? ' disabled' : '') + '>删除</button>' +
          '</td>' +
        '</tr>';
      }).join('');
      usersCard = '<article class="card settings-card">' +
        '<div class="card-head"><div><h2 class="card-title">用户与权限</h2><p class="card-sub">管理员可管理面板账号；普通用户只能查看监控数据，不能修改设置、节点或用户。</p></div><span class="tag">仅管理员可见</span></div>' +
        '<div class="table-wrap"><table class="data-table settings-node-table user-table"><thead><tr><th>账号</th><th>角色</th><th>状态</th><th>最近登录</th><th>操作</th></tr></thead><tbody>' + (userRows || '<tr><td colspan="5">暂无用户</td></tr>') + '</tbody></table></div>' +
        '<details class="add-node"><summary>＋ 添加用户</summary>' +
          '<form id="user-add-form" class="settings-form" autocomplete="off">' +
            '<div class="form-grid">' +
              settingsInput('用户名', 'username', '', 'text', '', '2–32 位字母/数字/._-', true) +
              settingsInput('初始密码', 'password', '', 'password', '', '至少 8 位', true) +
              settingsSelect('角色', 'role', [['viewer', '普通用户（只读）'], ['admin', '管理员']], 'viewer') +
            '</div>' +
            '<div class="form-actions"><button type="submit" class="btn btn-primary">创建用户</button><span class="form-note">密码加密存储；管理员可随时重置。</span></div>' +
          '</form></details>' +
        '<details class="add-node" id="user-edit-panel" hidden><summary>修改用户</summary>' +
          '<form id="user-edit-form" class="settings-form" autocomplete="off">' +
            '<input type="hidden" name="user_id" value="">' +
            '<p class="form-note" id="user-edit-target"></p>' +
            '<div class="form-grid">' +
              settingsSelect('角色', 'role', [['viewer', '普通用户（只读）'], ['admin', '管理员']], 'viewer') +
              settingsSelect('状态', 'enabled', [['1', '启用'], ['0', '停用']], '1') +
              settingsInput('重置密码（可选）', 'password', '', 'password', '', '留空表示不修改') +
            '</div>' +
            '<div class="form-actions"><button type="submit" class="btn btn-primary">保存修改</button><button type="button" class="btn" data-action="cancel-edit-user">取消</button></div>' +
          '</form></details>' +
      '</article>';
    }
    if (!isAdmin) {
      return '<section class="view settings-view">' +
        '<header class="page-head"><div class="page-head-copy"><p class="eyebrow">SETTINGS / 只读</p><h1>设置</h1><p class="page-desc">当前账号为普通用户，仅可查看监控数据；节点、飞书通知、阈值与用户管理仅管理员可操作。</p></div></header>' +
        '<article class="card settings-card"><div class="empty-state">' +
          '<span class="state-icon">' + icon('shield') + '</span>' +
          '<strong>当前账号：' + esc(currentUser && currentUser.username || '普通用户') + '（只读）</strong>' +
          '<p>如需修改设置，请联系管理员或使用管理员账号重新登录。</p>' +
        '</div></article>' +
      '</section>';
    }
    var nodes = data.nodes || [];
    var rows = nodes.map(function (node) {
      return '<tr>' +
        '<td><div class="node-name">' + esc(node.name) + '</div><div class="node-sub"><span class="node-id">' + esc(node.id) + '</span></div></td>' +
        '<td>' + esc(node.group || '未分组') + '</td>' +
        '<td><span class="route-entry">' + esc(node.campus_endpoint || node.campus_host) + '</span></td>' +
        '<td><span class="route-value">' + esc(node.intranet_ip || '—') + '</span></td>' +
        '<td><span class="proc-num">' + esc(node.ssh_user || '—') + '</span></td>' +
        '<td><button type="button" class="btn btn-mini is-danger" data-action="delete-node" data-node-id="' + esc(node.id) + '" data-node-name="' + esc(node.name) + '">移除</button></td>' +
      '</tr>';
    }).join('');
    var nodeForm = '<details class="add-node"><summary>＋ 添加服务器</summary>' +
      '<form id="node-add-form" class="settings-form" autocomplete="off">' +
        '<div class="form-grid">' +
          settingsInput('节点 ID', 'id', '', 'text', '', '例如 serv01', true) +
          settingsInput('显示名', 'name', '', 'text', '', '默认同节点 ID') +
          settingsInput('分组', 'group', '', 'text', '', '例如 外部服务器') +
          settingsInput('入口主机 / IP', 'campus_host', '', 'text', '', '例如 node.example.com', true) +
          settingsInput('SSH 端口', 'campus_port', 22, 'number', '1', '22', true) +
          settingsInput('内网地址 / 标签', 'intranet_ip', '', 'text', '', '可与入口相同') +
          settingsInput('SSH 用户', 'ssh_user', '', 'text', '', '例如 probe') +
        '</div>' +
        '<div class="form-actions"><button type="submit" class="btn btn-primary">添加节点</button><span class="form-note">保存后立即生效，下一轮采集开始监控该节点。</span></div>' +
      '</form></details>';
    var provider = p.provider === 'app' ? 'app' : 'webhook';
    var canTest = provider === 'app' ? !!(p.app_id && p.app_secret_set && p.open_ids) : !!p.webhook_set;
    var feishuCard = '<article class="card settings-card">' +
      '<div class="card-head"><div><h2 class="card-title">飞书告警通知</h2><p class="card-sub">支持群自定义机器人与企业自建应用机器人（单聊），后台异步发送，不阻塞监控。</p></div><span class="tag ' + (p.active ? 'is-ssh' : '') + '">' + (p.active ? '已生效' : (p.enabled ? '已启用 · 待配置' : '未启用')) + '</span></div>' +
      '<form id="feishu-form" class="settings-form" autocomplete="off">' +
        '<label class="check-field"><input type="checkbox" name="enabled"' + (p.enabled ? ' checked' : '') + '><span>启用飞书通知</span></label>' +
        settingsSelect('通知通道', 'provider', [['webhook', '群自定义机器人（Webhook）'], ['app', '自建应用机器人（推荐 · 可单聊）']], provider) +
        '<div data-feishu-fields="webhook"' + (provider === 'webhook' ? '' : ' hidden') + '>' +
          '<label class="field"><span>Webhook URL ' + (p.webhook_set ? '<em class="field-state">已配置</em>' : '<em class="field-state is-empty">未配置</em>') + '</span><input name="webhook" type="url" value="" placeholder="' + esc(p.webhook_set ? '已配置（' + (p.webhook_hint || '') + '）；留空保持不变' : 'https://open.feishu.cn/open-apis/bot/v2/hook/…') + '" autocomplete="off"></label>' +
          '<label class="field"><span>签名校验密钥 ' + (p.secret_set ? '<em class="field-state">已配置</em>' : '<em class="field-state is-empty">未设置</em>') + '</span><input name="secret" type="password" value="" placeholder="' + (p.secret_set ? '已配置；留空保持不变' : '如机器人启用了签名校验，在此填写密钥') + '" autocomplete="new-password"></label>' +
        '</div>' +
        '<div data-feishu-fields="app" class="app-fields"' + (provider === 'app' ? '' : ' hidden') + '>' +
          '<div class="form-grid">' +
            settingsInput('App ID', 'app_id', p.app_id || '', 'text', '', '以 cli_ 开头的应用标识') +
            '<label class="field"><span>App Secret ' + (p.app_secret_set ? '<em class="field-state">已配置</em>' : '<em class="field-state is-empty">未设置</em>') + '</span><input name="app_secret" type="password" value="" placeholder="' + (p.app_secret_set ? '已配置；留空保持不变' : '应用凭证页面中的 App Secret') + '" autocomplete="new-password"></label>' +
          '</div>' +
          '<label class="field"><span>接收人 open_id（可多个，逗号分隔）' + (p.open_ids ? '<em class="field-state">已配置</em>' : '<em class="field-state is-empty">未配置</em>') + '</span><input name="open_ids" type="text" value="' + esc(p.open_ids || '') + '" placeholder="ou_xxxxxxxx, ou_yyyyyyyy" autocomplete="off"></label>' +
          '<p class="form-note">在飞书开放平台创建企业自建应用并开启机器人，申请以应用身份发消息的权限后发布；填写目标用户的 open_id 即可发送单聊。</p>' +
        '</div>' +
        '<div class="form-grid">' +
          settingsInput('自定义关键词（可选）', 'keyword', p.keyword || '', 'text', '', '机器人启用关键词校验时填写，如 轻巡') +
          settingsSelect('推送最低级别', 'min_severity', [['warning', '警告 + 严重（推荐）'], ['critical', '仅严重']], p.min_severity) +
        '</div>' +
        '<label class="check-field"><input type="checkbox" name="notify_resolved"' + (p.notify_resolved ? ' checked' : '') + '><span>告警恢复时也发送通知</span></label>' +
        '<div class="form-actions"><button type="submit" class="btn btn-primary">保存飞书设置</button><button type="button" class="btn" data-action="test-feishu"' + (canTest ? '' : ' disabled') + '>发送测试消息</button><button type="button" class="btn btn-danger" data-action="clear-feishu">清除飞书配置</button></div>' +
        '<p class="form-note">留空表示保持原有凭据；敏感信息不会在页面明文显示。</p>' +
      '</form>' +
    '</article>';
    var fields = [['cpu_warn', 'CPU 警告阈值 (%)', '0.1'], ['cpu_crit', 'CPU 严重阈值 (%)', '0.1'], ['mem_warn', '内存警告阈值 (%)', '0.1'], ['mem_crit', '内存严重阈值 (%)', '0.1'], ['disk_warn', '磁盘警告阈值 (%)', '0.1'], ['disk_crit', '磁盘严重阈值 (%)', '0.1'], ['load_warn', 'Load 警告 (x/核)', '0.1'], ['load_crit', 'Load 严重 (x/核)', '0.1'], ['offline_after', '离线判定 (秒)', '1']];
    var thresholdInputs = fields.map(function (item) {
      return settingsInput(item[1], item[0], t[item[0]], 'number', item[2], '', true);
    }).join('');
    var engineCard = '<article class="card settings-card">' +
      '<div class="card-head"><div><h2 class="card-title">采集与告警阈值</h2><p class="card-sub">保存后立即生效，重启后保持。</p></div></div>' +
      '<form id="engine-settings-form" class="settings-form" autocomplete="off">' +
        '<div class="form-grid">' + settingsInput('SSH 轮询间隔 (秒)', 'ssh_interval', data.ssh_interval, 'number', '1', '5–86400', true) + '</div>' +
        '<p class="form-note">轮询间隔下一轮生效；离线判定建议不低于轮询间隔的 3 倍。</p>' +
        '<div class="threshold-grid">' + thresholdInputs + '</div>' +
        '<div class="form-actions"><button type="submit" class="btn btn-primary">保存并立即生效</button></div>' +
      '</form>' +
    '</article>';
    return '<section class="view settings-view">' +
      '<header class="page-head"><div class="page-head-copy"><p class="eyebrow">SETTINGS / 管理与通知</p><h1>设置</h1><p class="page-desc">管理监控节点、飞书通知、告警阈值和面板账号。</p></div></header>' +
      '<article class="card settings-card nodes-settings">' +
        '<div class="card-head"><div><h2 class="card-title">节点管理</h2><p class="card-sub">当前共 ' + nodes.length + ' 个节点 · 保存后自动生效，重启后继续保留</p></div></div>' +
        '<div class="table-wrap"><table class="data-table settings-node-table"><thead><tr><th>节点</th><th>分组</th><th>入口</th><th>内网 / 标签</th><th>SSH 用户</th><th>操作</th></tr></thead><tbody>' + (rows || '<tr><td colspan="6">暂无节点</td></tr>') + '</tbody></table></div>' +
        nodeForm +
      '</article>' +
      '<div class="settings-columns">' + feishuCard + '<div class="settings-side">' + engineCard + '</div></div>' +
      usersCard +
    '</section>';
  }

  /* ---------- charts ---------- */
  var chartUid = 0;
  function mountLineChart(config) {
    var host = byId(config.hostId);
    if (!host) return;
    var series = config.series || {};
    var points = series.points || [];
    if (!points.length) {
      host.innerHTML = '<div class="chart-empty">' + icon('activity') + '<span>所选时间范围内暂无采样数据</span></div>';
      return;
    }
    var width = Math.max(260, Math.round(host.clientWidth || 680));
    var mobile = width < 520;
    var height = mobile ? 208 : (config.height || 226);
    host.style.minHeight = height + 'px';
    var pad = { left: mobile ? 35 : 42, right: mobile ? 9 : 16, top: 13, bottom: 29 };
    var plotW = Math.max(20, width - pad.left - pad.right);
    var plotH = Math.max(20, height - pad.top - pad.bottom);
    var xMin = Number(series.from || points[0].ts);
    var xMax = Number(series.to || points[points.length - 1].ts);
    if (!(xMax > xMin)) xMax = xMin + 1;
    var x = function (ts) { return pad.left + ((Number(ts) - xMin) / (xMax - xMin)) * plotW; };
    var y = function (value) { return pad.top + (1 - clamp(value, 0, 100) / 100) * plotH; };
    var lines = config.lines || [{ key: 'cpu', label: 'CPU', color: PALETTE.cpu }];
    var uid = ++chartUid;
    var firstColor = lines[0].color;
    var svg = '<svg class="chart-svg" width="' + width + '" height="' + height + '" viewBox="0 0 ' + width + ' ' + height + '" role="presentation">';
    svg += '<defs><linearGradient id="chart-fill-' + uid + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="' + firstColor + '" stop-opacity=".18"/><stop offset="100%" stop-color="' + firstColor + '" stop-opacity=".015"/></linearGradient></defs>';
    [0, 25, 50, 75, 100].forEach(function (value) {
      var gy = y(value).toFixed(1);
      svg += '<line x1="' + pad.left + '" x2="' + (width - pad.right) + '" y1="' + gy + '" y2="' + gy + '" stroke="' + (value === 0 ? '#dce3d8' : '#e7ece4') + '" stroke-width="1"' + (value === 25 || value === 75 ? ' stroke-dasharray="2 4"' : '') + '/>';
      svg += '<text x="' + (pad.left - 8) + '" y="' + (Number(gy) + 3.2).toFixed(1) + '" text-anchor="end" fill="#96a39c" font-size="' + (mobile ? 9 : 9.5) + '" font-family="SFMono-Regular, Consolas, monospace">' + value + (value === 100 ? '%' : '') + '</text>';
    });
    var tickCount = mobile ? 4 : 6;
    for (var i = 0; i < tickCount; i += 1) {
      var ratio = tickCount === 1 ? 0 : i / (tickCount - 1);
      var tickTs = xMin + (xMax - xMin) * ratio;
      var tx = pad.left + ratio * plotW;
      var anchor = 'middle';
      if (i === 0) anchor = 'start';
      if (i === tickCount - 1) anchor = 'end';
      svg += '<text x="' + tx.toFixed(1) + '" y="' + (height - 8) + '" text-anchor="' + anchor + '" fill="#96a39c" font-size="' + (mobile ? 9 : 9.5) + '" font-family="SFMono-Regular, Consolas, monospace">' + formatAxisTime(tickTs, config.rangeKey || '1h') + '</text>';
    }
    var baseY = pad.top + plotH;
    var firstCoords = points.map(function (p) { return [x(p.ts), y(p[lines[0].key])]; });
    var areaPath = 'M' + firstCoords.map(function (c) { return c[0].toFixed(1) + ',' + c[1].toFixed(1); }).join(' L') + ' L' + firstCoords[firstCoords.length - 1][0].toFixed(1) + ',' + baseY.toFixed(1) + ' L' + firstCoords[0][0].toFixed(1) + ',' + baseY.toFixed(1) + ' Z';
    svg += '<path d="' + areaPath + '" fill="url(#chart-fill-' + uid + ')"/>';
    var linePaths = {};
    lines.forEach(function (line) {
      var pathData = 'M' + points.map(function (p) { return x(p.ts).toFixed(1) + ',' + y(p[line.key]).toFixed(1); }).join(' L');
      linePaths[line.key] = pathData;
    });
    lines.forEach(function (line) {
      if (line.key === lines[0].key) {
        svg += '<path d="' + linePaths[line.key] + '" fill="none" stroke="#ffffff" stroke-opacity=".72" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>';
      }
      svg += '<path d="' + linePaths[line.key] + '" fill="none" stroke="' + line.color + '" stroke-width="' + (line.key === lines[0].key ? 2.3 : 2) + '" stroke-linecap="round" stroke-linejoin="round"' + (line.dash ? ' stroke-dasharray="' + line.dash + '"' : '') + '/>';
    });
    svg += '<line class="chart-cross" x1="0" x2="0" y1="' + pad.top + '" y2="' + baseY + '" stroke="#7f9187" stroke-width="1" stroke-dasharray="3 3" opacity="0"/>';
    lines.forEach(function (line) {
      svg += '<circle class="chart-dot" data-key="' + line.key + '" cx="0" cy="0" r="' + (mobile ? 3.5 : 4.2) + '" fill="#ffffff" stroke="' + line.color + '" stroke-width="2" opacity="0"/>';
    });
    svg += '<rect class="chart-hit" x="' + pad.left + '" y="' + pad.top + '" width="' + plotW + '" height="' + plotH + '" fill="transparent"/>';
    svg += '</svg><div class="chart-tip" role="status"></div>';
    host.innerHTML = svg;
    var svgEl = host.querySelector('svg');
    var tip = host.querySelector('.chart-tip');
    var cross = host.querySelector('.chart-cross');
    var hit = host.querySelector('.chart-hit');
    var dotMap = {};
    Array.prototype.slice.call(host.querySelectorAll('.chart-dot')).forEach(function (dot) {
      dotMap[dot.getAttribute('data-key')] = dot;
    });
    function hideTip() {
      if (tip) tip.classList.remove('is-visible');
      if (cross) cross.setAttribute('opacity', '0');
      Object.keys(dotMap).forEach(function (key) { dotMap[key].setAttribute('opacity', '0'); });
    }
    function showTip(clientX) {
      if (!svgEl || !tip || !hit) return;
      var svgRect = svgEl.getBoundingClientRect();
      var hostRect = host.getBoundingClientRect();
      if (!svgRect.width) return;
      var localXInSvg = (clientX - svgRect.left) * (width / svgRect.width);
      var ratio = clamp((localXInSvg - pad.left) / plotW, 0, 1);
      var targetTs = xMin + ratio * (xMax - xMin);
      var nearest = points[0];
      var best = Infinity;
      points.forEach(function (p) {
        var distance = Math.abs(Number(p.ts) - targetTs);
        if (distance < best) { best = distance; nearest = p; }
      });
      var cx = x(nearest.ts);
      if (cross) {
        cross.setAttribute('x1', cx.toFixed(1));
        cross.setAttribute('x2', cx.toFixed(1));
        cross.setAttribute('opacity', '1');
      }
      var tipRows = '';
      lines.forEach(function (line) {
        var value = nearest[line.key];
        if (dotMap[line.key]) {
          dotMap[line.key].setAttribute('cx', cx.toFixed(1));
          dotMap[line.key].setAttribute('cy', y(value).toFixed(1));
          dotMap[line.key].setAttribute('opacity', '1');
        }
        tipRows += '<div class="tip-row"><span class="tip-label"><i class="tip-dot" style="background:' + line.color + '"></i>' + line.label + '</span><b>' + fmtPct(value, 2) + '</b></div>';
      });
      tip.innerHTML = '<span class="tip-time">' + formatFullTime(nearest.ts) + '</span>' + tipRows;
      tip.classList.add('is-visible');
      var scale = svgRect.width / width;
      var localX = (svgRect.left - hostRect.left) + cx * scale;
      var tipWidth = tip.offsetWidth || 150;
      var tipHeight = tip.offsetHeight || 80;
      var left = localX + 14;
      if (left + tipWidth > host.clientWidth - 2) left = localX - tipWidth - 14;
      if (left < 2) left = 2;
      var top = Math.max(2, Math.min(host.clientHeight - tipHeight - 4, 8));
      tip.style.left = left + 'px';
      tip.style.top = top + 'px';
    }
    hit.addEventListener('pointermove', function (event) { showTip(event.clientX); });
    hit.addEventListener('pointerdown', function (event) { showTip(event.clientX); });
    hit.addEventListener('pointerleave', hideTip);
    hit.addEventListener('pointercancel', hideTip);
    hit.addEventListener('pointerup', function (event) {
      if (event.pointerType === 'touch') window.setTimeout(hideTip, 1600);
    });
  }

  function afterRender() {
    state.chart = null;
    var data = state.data;
    if (!data) return;
    var lines = [
      { key: 'cpu', label: 'CPU', color: PALETTE.cpu },
      { key: 'mem', label: '内存', color: PALETTE.mem },
      { key: 'disk', label: '磁盘', color: PALETTE.disk, dash: '4 5' }
    ];
    if (state.route.name === 'overview' && data.series) {
      state.chart = { hostId: 'fleet-chart', series: data.series, rangeKey: data.range || state.range, height: 226, lines: lines };
    } else if (state.route.name === 'detail' && data.node && data.node.latest && data.series) {
      state.chart = { hostId: 'node-chart', series: data.series, rangeKey: data.range || state.range, height: 210, lines: lines };
    }
    if (state.chart) mountLineChart(state.chart);
  }

  /* ---------- interactions ---------- */
  function navigateNode(nodeId) {
    location.hash = '#/node/' + encodeURIComponent(nodeId);
  }
  function legacyCopy(text) {
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.top = '-1000px';
    area.style.left = '-1000px';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    var copied = false;
    try { copied = document.execCommand('copy'); } catch (error) { copied = false; }
    document.body.removeChild(area);
    return copied;
  }
  function copyText(text) {
    if (!text) return;
    var done = function () { showToast('已复制 ' + text); };
    var fallback = function () {
      if (legacyCopy(text)) done(); else showToast('复制失败，请手动选择文本复制', true);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, fallback);
    } else {
      fallback();
    }
  }
  function formField(form, name) { return form.querySelector('[name="' + name + '"]'); }
  function reloadAfterSettings() {
    if (state.route.name !== 'settings') return Promise.resolve();
    return loadView({ silent: !!state.data });
  }
  async function runSettingsForm(form, action, successMessage) {
    var btn = form.querySelector('button[type="submit"]');
    if (btn) btn.disabled = true;
    try {
      await action();
      showToast(successMessage || '已保存并生效');
      await reloadAfterSettings();
    } catch (error) {
      showToast((error && error.message) || '操作失败', true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }
  function handleAppChange(event) {
    var target = event.target;
    if (!target || target.name !== 'provider' || target.closest('#feishu-form') === null) return;
    var form = target.closest('form');
    Array.prototype.slice.call(form.querySelectorAll('[data-feishu-fields]')).forEach(function (box) {
      box.hidden = box.getAttribute('data-feishu-fields') !== target.value;
    });
  }
  function handleAppSubmit(event) {
    var form = event.target;
    if (!form || !form.id) return;
    if (form.id === 'feishu-form') {
      event.preventDefault();
      var provider = formField(form, 'provider').value;
      var feishu = {
        enabled: formField(form, 'enabled').checked,
        provider: provider,
        min_severity: formField(form, 'min_severity').value,
        notify_resolved: formField(form, 'notify_resolved').checked,
        keyword: formField(form, 'keyword').value.trim()
      };
      if (provider === 'app') {
        feishu.app_id = formField(form, 'app_id').value.trim();
        feishu.open_ids = formField(form, 'open_ids').value.trim();
        var appSecret = formField(form, 'app_secret').value.trim();
        if (appSecret) feishu.app_secret = appSecret;
      } else {
        var webhook = formField(form, 'webhook').value.trim();
        var secret = formField(form, 'secret').value.trim();
        if (webhook) feishu.webhook = webhook;
        if (secret) feishu.secret = secret;
      }
      runSettingsForm(form, function () { return mutateApi('/api/settings', 'PUT', { feishu: feishu }); }, '飞书设置已保存并生效');
    } else if (form.id === 'engine-settings-form') {
      event.preventDefault();
      var thresholds = {};
      Array.prototype.slice.call(form.querySelectorAll('.threshold-grid input')).forEach(function (input) {
        thresholds[input.name] = Number(input.value);
      });
      var payload = { ssh_interval: Number(formField(form, 'ssh_interval').value), thresholds: thresholds };
      runSettingsForm(form, function () { return mutateApi('/api/settings', 'PUT', payload); }, '采集与阈值设置已保存并生效');
    } else if (form.id === 'user-add-form') {
      event.preventDefault();
      var newUser = {
        username: formField(form, 'username').value.trim(),
        password: formField(form, 'password').value,
        role: formField(form, 'role').value
      };
      runSettingsForm(form, function () { return mutateApi('/api/users', 'POST', newUser); }, '用户已创建');
    } else if (form.id === 'user-edit-form') {
      event.preventDefault();
      var userId = formField(form, 'user_id').value;
      var patch = {
        role: formField(form, 'role').value,
        enabled: formField(form, 'enabled').value === '1'
      };
      var newPassword = formField(form, 'password').value;
      if (newPassword) patch.password = newPassword;
      runSettingsForm(form, function () { return mutateApi('/api/users/' + encodeURIComponent(userId), 'PUT', patch); }, '用户已更新');
    } else if (form.id === 'node-add-form') {
      event.preventDefault();
      var node = {
        id: formField(form, 'id').value.trim(),
        name: formField(form, 'name').value.trim(),
        group: formField(form, 'group').value.trim(),
        campus_host: formField(form, 'campus_host').value.trim(),
        campus_port: Number(formField(form, 'campus_port').value),
        intranet: formField(form, 'intranet_ip').value.trim(),
        ssh_user: formField(form, 'ssh_user').value.trim()
      };
      runSettingsForm(form, function () { return mutateApi('/api/nodes', 'POST', node); }, '节点已添加，下一轮轮询开始采集');
    }
  }
  async function testFeishuButton(btn) {
    btn.disabled = true;
    try {
      var result = await mutateApi('/api/settings/test', 'POST', {});
      showToast((result && result.message) || '测试消息已发送');
    } catch (error) {
      showToast((error && error.message) || '发送失败', true);
    } finally {
      btn.disabled = false;
    }
  }
  async function clearFeishuConfig() {
    if (!window.confirm('确定清除飞书 Webhook、签名密钥和关键词，并停用飞书通知吗？')) return;
    try {
      await mutateApi('/api/settings', 'PUT', { feishu: { clear: true } });
      showToast('已清除飞书配置');
      await reloadAfterSettings();
    } catch (error) {
      showToast((error && error.message) || '清除失败', true);
    }
  }
  async function deleteUser(btn) {
    var userId = btn.getAttribute('data-user-id');
    var username = btn.getAttribute('data-username') || ('#' + userId);
    if (!userId) return;
    if (!window.confirm('确定删除用户 ' + username + ' 吗？该账号将立即无法登录。')) return;
    btn.disabled = true;
    try {
      await mutateApi('/api/users/' + encodeURIComponent(userId), 'DELETE');
      showToast('已删除用户 ' + username);
      await reloadAfterSettings();
    } catch (error) {
      showToast((error && error.message) || '删除失败', true);
      btn.disabled = false;
    }
  }
  function openUserEditor(btn) {
    var panel = byId('user-edit-panel');
    var form = byId('user-edit-form');
    if (!panel || !form) return;
    panel.hidden = false;
    panel.open = true;
    formField(form, 'user_id').value = btn.getAttribute('data-user-id') || '';
    setSelectValue(form, 'role', btn.getAttribute('data-role') || 'viewer');
    setSelectValue(form, 'enabled', btn.getAttribute('data-enabled') === '1' ? '1' : '0');
    formField(form, 'password').value = '';
    byId('user-edit-target').textContent = '正在修改：' + (btn.getAttribute('data-username') || '');
    panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  function closeUserEditor() {
    var panel = byId('user-edit-panel');
    if (panel) { panel.hidden = true; panel.open = false; }
  }

  async function deleteManagedNode(btn) {
    var nodeId = btn.getAttribute('data-node-id') || '';
    var nodeName = btn.getAttribute('data-node-name') || nodeId;
    if (!nodeId) return;
    if (!window.confirm('确定移除节点 ' + nodeName + ' 吗？该节点的历史样本和告警会一并删除，不可恢复。')) return;
    btn.disabled = true;
    try {
      await mutateApi('/api/nodes/' + encodeURIComponent(nodeId), 'DELETE');
      showToast('已移除节点 ' + nodeName);
      await reloadAfterSettings();
    } catch (error) {
      showToast((error && error.message) || '移除失败', true);
      btn.disabled = false;
    }
  }

  function handleAppClick(event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var selectTrigger = target.closest('.select-trigger');
    if (selectTrigger) { event.preventDefault(); event.stopPropagation(); toggleSelect(selectTrigger.closest('[data-select-control]')); return; }
    var selectOption = target.closest('.select-option');
    if (selectOption) { event.preventDefault(); event.stopPropagation(); chooseSelectOption(selectOption); return; }
    var copyBtn = target.closest('[data-action="copy"]');
    if (copyBtn) {
      event.preventDefault();
      event.stopPropagation();
      copyText(copyBtn.getAttribute('data-copy') || '');
      return;
    }
    var testBtn = target.closest('[data-action="test-feishu"]');
    if (testBtn) { event.preventDefault(); testFeishuButton(testBtn); return; }
    var clearBtn = target.closest('[data-action="clear-feishu"]');
    if (clearBtn) { event.preventDefault(); clearFeishuConfig(); return; }
    var deleteNodeBtn = target.closest('[data-action="delete-node"]');
    if (deleteNodeBtn) { event.preventDefault(); deleteManagedNode(deleteNodeBtn); return; }
    var editUserBtn = target.closest('[data-action="edit-user"]');
    if (editUserBtn) { event.preventDefault(); openUserEditor(editUserBtn); return; }
    var deleteUserBtn = target.closest('[data-action="delete-user"]');
    if (deleteUserBtn) { event.preventDefault(); deleteUser(deleteUserBtn); return; }
    var cancelUserBtn = target.closest('[data-action="cancel-edit-user"]');
    if (cancelUserBtn) { event.preventDefault(); closeUserEditor(); return; }
    var retry = target.closest('[data-action="retry"]');
    if (retry) {
      loadView({ silent: false });
      return;
    }
    var filterBtn = target.closest('[data-action="filter-nodes"]');
    if (filterBtn) {
      if (state.route.name !== 'nodes' || !state.data) return;
      state.nodesFilter = filterBtn.getAttribute('data-filter') || 'all';
      renderState({});
      return;
    }
    var alertTab = target.closest('[data-action="alert-tab"]');
    if (alertTab) {
      var nextStatus = alertTab.getAttribute('data-status') || 'active';
      if (nextStatus === state.alertFilter) return;
      state.alertFilter = nextStatus;
      $all('.alert-tab').forEach(function (tab) {
        var on = tab.getAttribute('data-status') === nextStatus;
        tab.classList.toggle('is-active', on);
        tab.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      loadView({ silent: !!state.data });
      return;
    }
    var rangeBtn = target.closest('[data-range]');
    if (rangeBtn) {
      var nextRange = rangeBtn.getAttribute('data-range');
      if (!nextRange || nextRange === state.range) return;
      state.range = nextRange;
      try { sessionStorage.setItem('qx-range', nextRange); } catch (error) {}
      $all('[data-range]').forEach(function (btn) {
        var on = btn.getAttribute('data-range') === nextRange;
        btn.classList.toggle('is-active', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      loadView({ silent: !!state.data });
      return;
    }
    var row = target.closest('[data-open-node]');
    if (row && !target.closest('a, button')) {
      var nodeId = row.getAttribute('data-open-node');
      if (nodeId) navigateNode(nodeId);
    }
  }
  function handleAppKeydown(event) {
    if (event.key === 'Escape') { closeAllSelects(); return; }
    if (event.key !== 'Enter' && event.key !== ' ') return;
    var target = event.target;
    if (!target || !target.closest) return;
    if (target.closest('a, button')) return;
    var row = target.closest('[data-open-node]');
    if (row) {
      event.preventDefault();
      var nodeId = row.getAttribute('data-open-node');
      if (nodeId) navigateNode(nodeId);
    }
  }

  function bindShell() {
    var app = byId('app');
    loaderHtml = app.innerHTML;
    byId('menu-btn').addEventListener('click', toggleNav);
    byId('scrim').addEventListener('click', closeNav);
    byId('refresh-btn').addEventListener('click', refreshNow);
    app.addEventListener('click', handleAppClick);
    app.addEventListener('keydown', handleAppKeydown);
    app.addEventListener('submit', handleAppSubmit);
    app.addEventListener('change', handleAppChange);
    $all('.sidebar a').forEach(function (link) { link.addEventListener('click', closeNav); });
    document.addEventListener('keydown', function (event) { if (event.key === 'Escape') { closeNav(); closeAllSelects(); } });
    document.addEventListener('click', function (event) { if (!event.target || !event.target.closest || !event.target.closest('.select-control')) closeAllSelects(); });
    window.addEventListener('hashchange', onHashChange);
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(function () {
        if (state.chart) mountLineChart(state.chart);
      }, 160);
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && state.data && !state.loading && state.route.name !== 'settings') loadView({ silent: true });
    });
    state.refreshTimer = window.setInterval(function () {
      if (document.hidden) return;
      // Never auto-reload the settings page: it would wipe unsaved form input.
      if (state.route.name === 'settings') return;
      if (state.loading) { state.refreshPending = true; return; }
      loadView({ silent: true });
    }, 60000);
  }

  function init() {
    if (!location.hash) {
      try { history.replaceState(null, '', location.pathname + location.search + '#/overview'); }
      catch (error) { location.hash = '#/overview'; }
    }
    bindShell();
    state.route = parseRoute();
    syncNav();
    loadView({ silent: false });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
