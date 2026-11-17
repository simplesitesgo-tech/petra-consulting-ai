/* Petra Consulting AI dashboard. Plain JavaScript, no build step. */
(function () {
  'use strict';

  var state = { overview: null, client: null, slug: null, logSince: -1, poll: null, lastDecisionAt: Date.now(), editing: null, report: null };
  var main = document.getElementById('main');
  var REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------- small helpers ----------
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }
  function money(cents) {
    var neg = cents < 0, a = Math.abs(Math.round(cents));
    var s = '$' + Math.floor(a / 100).toLocaleString('en-US') + '.' + String(a % 100).padStart(2, '0');
    return neg ? '(' + s + ')' : s;
  }
  function amountToCents(text) { return Math.round(parseFloat(String(text).replace(/[$,]/g, '')) * 100); }
  function niceDate(iso) { var d = new Date(iso + 'T12:00:00'); return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }); }
  function time(iso) { return (iso || '').slice(11, 16); }
  function api(path, body) {
    var opts = body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Petra-Request': '1' }, body: JSON.stringify(body) } : {};
    return fetch(path, opts).then(function (r) {
      return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || 'Something went wrong.'); return data; });
    });
  }
  function toast(msg, bad) {
    var t = document.getElementById('toast');
    t.textContent = msg; t.className = 'toast' + (bad ? ' bad' : ''); t.hidden = false;
    clearTimeout(toast.timer); toast.timer = setTimeout(function () { t.hidden = true; }, 4200);
  }

  // ---------- modal ----------
  function modal(title, bodyHtml, okLabel, onOk, cancelLabel) {
    var m = document.getElementById('modal');
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = bodyHtml;
    var ok = document.getElementById('modal-ok'), cancel = document.getElementById('modal-cancel');
    ok.textContent = okLabel || 'OK'; cancel.textContent = cancelLabel || 'Cancel';
    m.hidden = false;
    var input = m.querySelector('input'); (input || ok).focus();
    function close() { m.hidden = true; ok.onclick = null; cancel.onclick = null; document.removeEventListener('keydown', key); }
    function key(e) { if (e.key === 'Escape') close(); if (e.key === 'Enter' && input) ok.click(); }
    document.addEventListener('keydown', key);
    cancel.onclick = close;
    ok.onclick = function () { if (onOk(m) !== false) close(); };
  }

  // ---------- reviewer name ----------
  function reviewer() { return store('petra-reviewer') || ''; }
  function showReviewer() { document.getElementById('reviewer-name').textContent = reviewer() || 'Your name'; }
  function askName(then) {
    modal('Who is reviewing?', '<p>Your name goes in the audit trail next to every decision.</p><input type="text" id="name-input" autocomplete="name" value="' + esc(reviewer()) + '">',
      'Save name', function (m) {
        var v = m.querySelector('#name-input').value.trim();
        if (!v) { toast('Please type your name.', true); return false; }
        store('petra-reviewer', v); showReviewer(); if (then) then(); return true;
      });
  }
  function needName(then) { if (reviewer()) then(); else askName(then); }

  // ---------- page changes ----------
  function enter() {
    // Sections rise in one after another; the page itself cross-fades from the last one.
    main.classList.remove('leaving');
    var kids = main.querySelectorAll('.page > *');
    kids.forEach(function (k, i) { k.style.setProperty('--i', i); k.classList.add('rise'); });
  }

  // ---------- count up ----------
  function countUp(root) {
    root.querySelectorAll('[data-count]').forEach(function (el) {
      var end = parseFloat(el.dataset.count), kind = el.dataset.kind;
      var fmt = function (v) {
        if (kind === 'money') return money(v);
        if (kind === 'pct') return v.toFixed(1) + '%';
        if (kind === 'hours') return v.toFixed(1);
        if (kind === 'sec') return v.toFixed(1) + 's';
        return Math.round(v).toLocaleString('en-US');
      };
      if (REDUCED || !isFinite(end)) { el.textContent = fmt(end); return; }
      var t0 = performance.now(), dur = 1200;
      (function step(t) {
        var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
        el.textContent = fmt(end * e);
        if (p < 1) requestAnimationFrame(step);
      })(t0);
    });
    requestAnimationFrame(function () {
      root.querySelectorAll('.bar-fill[data-w]').forEach(function (b) { b.style.width = b.dataset.w + '%'; });
    });
  }

  // ---------- orbs ----------
  function eyes(status) {
    if (status === 'complete') return '<path class="eye" d="M28 50 q8 -9 16 0"/><path class="eye" d="M56 50 q8 -9 16 0"/>';
    if (status === 'running') return '<circle class="eye-dot" cx="38" cy="47" r="5"/><circle class="eye-dot" cx="62" cy="47" r="5"/><path class="eye" d="M30 37 l14 3"/><path class="eye" d="M70 37 l-14 3"/>';
    if (status === 'review') return '<circle class="eye-dot" cx="40" cy="52" r="5.5"/><circle class="eye-dot" cx="64" cy="52" r="5.5"/>';
    if (status === 'problem') return '<circle class="eye-dot" cx="38" cy="50" r="5"/><circle class="eye-dot" cx="62" cy="50" r="5"/><path class="eye" d="M28 36 l14 -5"/><path class="eye" d="M72 36 l-14 -5"/><path class="eye" d="M42 68 q8 -6 16 0"/>';
    if (status === 'soon') return '';
    return '<path class="eye" d="M29 50 q7 5 14 0"/><path class="eye" d="M57 50 q7 5 14 0"/>';
  }
  function orb(status, extra, key) {
    var changed = '';
    if (key) {  // a quick pulse ring when this orb's status just changed
      state.prevStatus = state.prevStatus || {};
      if (state.prevStatus[key] && state.prevStatus[key] !== status) changed = ' changed';
      state.prevStatus[key] = status;
    }
    return '<div class="orb s-' + status + (extra ? ' ' + extra : '') + changed + '" role="img" aria-label="' + statusWord(status) + '"><div class="swirl"></div><svg viewBox="0 0 100 100" aria-hidden="true"><g class="eyes">' + eyes(status) + '</g></svg></div>';
  }
  // Eyes glance toward the mouse (a few pixels at most).
  var lookAt = null, lookPending = false;
  document.addEventListener('mousemove', function (e) {
    if (REDUCED) return;
    lookAt = [e.clientX, e.clientY];
    if (lookPending) return;
    lookPending = true;
    requestAnimationFrame(function () {
      lookPending = false;
      document.querySelectorAll('.orb:not(.dot):not(.mini):not(.s-soon) .eyes').forEach(function (g) {
        var r = g.ownerSVGElement.getBoundingClientRect();
        if (r.bottom < 0 || r.top > innerHeight) return;
        var dx = lookAt[0] - (r.left + r.width / 2), dy = lookAt[1] - (r.top + r.height / 2);
        var d = Math.max(1, Math.hypot(dx, dy)), k = Math.min(1, d / 400) * 5;
        g.setAttribute('transform', 'translate(' + (dx / d * k).toFixed(2) + ' ' + (dy / d * k).toFixed(2) + ')');
      });
    });
  });
  function statusWord(s) { return { complete: 'Complete', running: 'Running', review: 'Needs review', problem: 'Problem', idle: 'Not run yet', soon: 'Coming soon' }[s] || s; }
  function statusTag(s) {
    var cls = { complete: 'tag-teal', running: 'tag-blue', review: 'tag-gold', problem: 'tag-red' }[s] || '';
    return '<span class="tag ' + cls + '">' + statusWord(s) + '</span>';
  }

  // ---------- voice: speak to the agents, hear the answers ----------
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var MIC_SVG = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v1a7 7 0 0 0 14 0v-1"/><line x1="12" y1="18" x2="12" y2="22"/></svg>';
  var listening = null;
  function micHtml() {
    return '<button type="button" class="mic-btn" data-mic aria-label="Speak your question (shortcut: M)" title="Click and talk (shortcut: M)">' + MIC_SVG + '</button>';
  }
  // "Hey Master Agent, what's on the agenda?" becomes "What's on the agenda?"
  function stripWake(text) {
    var t = String(text || '').replace(/^\s*(hey|hi|hello|ok|okay)?\s*,?\s*(petra|master|lead)(\s+agent)?\s*[,.!:]?\s*/i, '');
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : t;
  }
  function voiceRepliesOn() { return store('petra-voice') !== 'off'; }
  // Click once to talk; your words appear as you speak; it sends when you stop. Click again to cancel.
  function listen(btn, textarea, onFinal, onPhase, keepWords) {
    if (listening) { listening.abort(); return; }
    if (!SR) { toast('This browser cannot turn speech into text. Use Chrome, or type instead.', true); return; }
    stopSpeaking();
    var rec = new SR(), finalText = '';
    rec.lang = 'en-US'; rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
    rec.onresult = function (e) {
      var interim = '';
      for (var i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) finalText += e.results[i][0].transcript; else interim += e.results[i][0].transcript;
      }
      textarea.value = (finalText + interim).trim();
    };
    rec.onerror = function (e) {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') toast('Chrome blocked the microphone. Click the icon at the right of the address bar and allow the microphone.', true);
      else if (e.error === 'no-speech') toast('I did not hear anything. Click the microphone and try again.', true);
      else if (e.error !== 'aborted') toast('Speech stopped: ' + e.error + '. You can type instead.', true);
    };
    rec.onend = function () {
      listening = null; btn.classList.remove('listening'); btn.setAttribute('aria-pressed', 'false');
      onPhase && onPhase('done-listening');
      var text = keepWords ? finalText.trim() : stripWake(finalText.trim());
      if (text) { textarea.value = text; onFinal(text); }
    };
    listening = rec;
    btn.classList.add('listening'); btn.setAttribute('aria-pressed', 'true');
    onPhase && onPhase('listening');
    try { rec.start(); } catch (err) { listening = null; btn.classList.remove('listening'); toast('Could not start the microphone.', true); }
  }
  // Read an answer aloud with the Mac's own voice (free, on this computer).
  function speakable(text) {
    return String(text || '')
      .replace(/\*\*|`/g, '')
      .replace(/\((\$[\d,]+\.\d\d)\)/g, '$1 out')
      .replace(/\b(card|checking)-\d{4}-\d{2}-\d{3}\b/g, '')
      .replace(/^\s*[-*]\s+/gm, '')
      .replace(/\b(ID|DES):\S+/g, '')
      .replace(/\(AI is off[^)]*\)/g, '')
      .replace(/\s{2,}/g, ' ')
      .trim();
  }
  function speak(text) {
    if (!voiceRepliesOn() || !window.speechSynthesis) return;
    var t = speakable(text);
    if (t.length > 1400) t = t.slice(0, 1400).replace(/[^.!?]*$/, '') + ' The rest is on the screen.';
    stopSpeaking();
    var u = new SpeechSynthesisUtterance(t);
    // A calm British male voice: Daniel (built into the Mac) first, then Chrome's UK male, then any UK voice
    u.lang = 'en-GB'; u.rate = 0.94; u.pitch = 0.92;
    var voices = window.speechSynthesis.getVoices();
    var prefer = [/^Daniel \((Premium|Enhanced)/i, /^Daniel\b/i, /Google UK English Male/i, /^(Arthur|Oliver|Reed)\b/i];
    var pick = null;
    prefer.some(function (re) { pick = voices.find(function (v) { return re.test(v.name); }); return !!pick; });
    pick = pick || voices.find(function (v) { return /en[-_]GB/i.test(v.lang); });
    if (pick) u.voice = pick;
    var stop = document.getElementById('stop-speaking');
    u.onend = u.onerror = function () { stop.hidden = true; };
    stop.hidden = false;
    window.speechSynthesis.speak(u);
  }
  function stopSpeaking() {
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    var stop = document.getElementById('stop-speaking'); if (stop) stop.hidden = true;
  }

  // ---------- Lead and Master ----------
  function bossStatus(stageNumber, tieOut) {
    if (tieOut === false) return 'problem';
    if (stageNumber === 8 || stageNumber === 1) return 'complete';
    return 'review';
  }
  function ringed(status, kind) {
    return '<div class="ringed ' + kind + (status === 'running' ? ' thinking' : '') + '">' + orb(status, '', kind + ':' + (state.slug || 'firm')) + '</div>';
  }
  function md(text) {
    // Plain text from the agent, made safe first, then light formatting: **bold**, "- " lists, paragraphs.
    var lines = esc(text || '').split('\n'), out = [], list = null;
    lines.forEach(function (l) {
      var t = l.trim(), m = t.match(/^(?:[-*]|\d+\.)\s+(.*)$/);
      if (m) { if (!list) { list = []; } list.push('<li>' + m[1] + '</li>'); return; }
      if (list) { out.push('<ul>' + list.join('') + '</ul>'); list = null; }
      if (t) out.push('<p>' + t + '</p>');
    });
    if (list) out.push('<ul>' + list.join('') + '</ul>');
    return out.join('').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<b>$1</b>');
  }
  state.chats = {};
  function chatHtml(key, placeholder, intro) {
    return '<div class="chat" data-chat="' + esc(key) + '"><div class="chat-tools"><span class="muted small">' + esc(intro) + '</span>' +
      '<button type="button" class="link-btn" data-newchat>New conversation</button></div>' +
      '<div class="chat-log" aria-live="polite"></div>' +
      '<form class="chat-form"><label class="sr" for="in-' + esc(key) + '" hidden>Message</label>' +
      '<textarea id="in-' + esc(key) + '" rows="1" placeholder="' + esc(placeholder) + '"></textarea>' +
      micHtml() + '<button type="submit" class="btn-primary btn-small">Send</button></form></div>';
  }
  function chatLog(key) { return main.querySelector('[data-chat="' + key + '"] .chat-log'); }
  function drawChat(key, empty) {
    var log = chatLog(key); if (!log) return;
    var items = state.chats[key] || [];
    if (!items.length) { log.innerHTML = '<p class="chat-empty">' + esc(empty) + '</p>'; return; }
    log.innerHTML = items.map(function (m, i) {
      if (m.kind === 'me') return '<div class="msg me">' + esc(m.text) + '</div>';
      if (m.kind === 'thinking') return '<div class="msg bot thinking"><span class="pulse"></span>' + esc(m.text) + '</div>';
      if (m.kind === 'change') return '<div class="chat-card"><span><b>Suggested playbook change:</b> ' + esc(m.text) + '</span>' +
        (m.done ? '<span class="muted">' + esc(m.done) + '</span>' : '<div class="row"><button type="button" class="btn-primary btn-small" data-pb="1" data-i="' + i + '">Approve</button><button type="button" class="btn-outline btn-small" data-pb="0" data-i="' + i + '">Reject</button></div>') + '</div>';
      if (m.kind === 'run') return '<div class="chat-card"><span>The Lead would like to run the <b>' + esc(m.label) + '</b>.</span>' +
        (m.done ? '<span class="muted">' + esc(m.done) + '</span>' : '<div class="row"><button type="button" class="btn-primary btn-small" data-runreq="' + esc(m.agent) + '" data-slug="' + esc(m.slug) + '" data-i="' + i + '">Review and run</button></div>') + '</div>';
      return '<div class="msg bot"><span class="from">' + esc(m.from) + '</span>' + md(m.text) + (m.warning ? '<div class="warn">' + esc(m.warning) + '</div>' : '') + '</div>';
    }).join('');
    log.scrollTop = log.scrollHeight;
    log.querySelectorAll('[data-pb]').forEach(function (b) {
      b.onclick = function () {
        var m = state.chats[key][+b.dataset.i];
        needName(function () {
          api('/api/clients/' + m.slug + '/playbook-decision', { id: m.id, approve: b.dataset.pb === '1', reviewer: reviewer() })
            .then(function (r) { m.done = r.status === 'approved' ? 'Approved. Playbook is now version ' + r.version + '.' : 'Rejected.'; drawChat(key, empty); toast(m.done); if (state.slug) refreshClient(); })
            .catch(function (e) { toast(e.message, true); });
        });
      };
    });
    log.querySelectorAll('[data-runreq]').forEach(function (b) {
      b.onclick = function () {
        var m = state.chats[key][+b.dataset.i];
        if (state.slug !== m.slug) { location.hash = '#client-' + m.slug; return; }
        confirmRun(m.agent, function () { m.done = 'Started from the confirm window.'; drawChat(key, empty); });
      };
    });
  }
  function wireChat(key, url, newUrl, empty, onDone) {
    var box = main.querySelector('[data-chat="' + key + '"]'); if (!box) return;
    var form = box.querySelector('form'), ta = box.querySelector('textarea');
    drawChat(key, empty);
    ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
    box.querySelector('[data-newchat]').onclick = function () {
      needName(function () {
        api(newUrl, { reviewer: reviewer() }).then(function () { state.chats[key] = []; drawChat(key, empty); toast('Started a new conversation.'); })
          .catch(function (e) { toast(e.message, true); });
      });
    };
    var spoken = false;  // answers to spoken questions are read aloud
    box.querySelector('[data-mic]').onclick = function () {
      listen(this, ta, function () { spoken = true; form.requestSubmit(); }, onDone);
    };
    form.onsubmit = function (e) {
      e.preventDefault();
      var text = ta.value.trim(); if (!text) return;
      var readAloud = spoken; spoken = false;
      needName(function () {
        var items = state.chats[key] = state.chats[key] || [];
        items.push({ kind: 'me', text: text });
        items.push({ kind: 'thinking', text: 'Thinking...' });
        ta.value = ''; ta.disabled = true; drawChat(key, empty); onDone && onDone('running');
        api(url, { message: text, reviewer: reviewer() }).then(function (r) {
          items.pop();
          var who = (key === 'master' ? 'Master Agent' : 'Lead Agent') + (r.ai_off ? ' (AI off, answered by code)' : '');
          (r.handoffs || []).forEach(function (h) {
            items.push({ kind: 'agent', from: h.client + ' Lead', text: h.answer, warning: h.warning });
            (h.suggested || []).forEach(function (s) { items.push({ kind: 'change', text: s.text, id: s.change_id, slug: h.client_folder }); });
            (h.run_requests || []).forEach(function (a) { items.push({ kind: 'run', agent: a, label: runLabel(a), slug: h.client_folder }); });
          });
          items.push({ kind: 'agent', from: who, text: r.answer, warning: r.warning });
          if (readAloud) speak([].concat((r.handoffs || []).map(function (h) { return h.client + ' Lead says: ' + h.answer; }), [r.answer]).join(' '));
          (r.suggested || []).forEach(function (s) { items.push({ kind: 'change', text: s.text, id: s.change_id, slug: state.slug }); });
          (r.run_requests || []).forEach(function (a) { items.push({ kind: 'run', agent: a, label: runLabel(a), slug: state.slug }); });
        }).catch(function (err) {
          items.pop(); items.push({ kind: 'agent', from: 'Petra', text: 'Stopped: ' + err.message });
        }).then(function () { ta.disabled = false; ta.focus(); drawChat(key, empty); onDone && onDone('done'); });
      });
    };
  }
  function runLabel(a) { return { sort: 'Sorter', report: 'Report Writer', import: 'Importer', export: 'Exporter' }[a] || a; }

  // ---------- sidebar ----------
  function renderSidebar() {
    var o = state.overview; if (!o) return;
    document.getElementById('client-list').innerHTML = o.clients.map(function (c) {
      var st = bossStatus(c.stage_number, c.tie_out_passed);
      return '<a class="client-link' + (state.slug === c.slug ? ' active' : '') + '" href="#client-' + esc(c.slug) + '" title="' + esc(c.name + ': ' + c.stage) + '">' +
        orb(st, 'dot') + '<span class="client-name">' + esc(c.name) + '<small>' + esc(c.stage) + '</small></span></a>';
    }).join('');
    var worst = o.clients.some(function (c) { return c.tie_out_passed === false; }) ? 'problem'
      : o.clients.every(function (c) { return [1, 8].indexOf(c.stage_number) >= 0; }) ? 'complete' : 'review';
    document.getElementById('nav-overview').innerHTML = orb(worst, 'dot master-dot') + '<span>Firm overview</span>';
    document.getElementById('nav-overview').classList.toggle('active', !state.slug);
  }

  // ---------- firm overview ----------
  function renderOverview() {
    var o = state.overview, t = o.totals;
    var ran = o.clients.filter(function (c) { return c.has_run; });
    var a = t.assumptions || {};
    var assume = 'Estimate: ' + (a.minutes_per_transaction_by_hand || '?') + ' min per transaction and ' + (a.minutes_per_statement_tie_out_by_hand || '?') + ' min per statement tie-out by hand, minus time to review flagged items. Switches to measured once real review times exist.';
    var maxHours = Math.max.apply(null, ran.map(function (c) { return c.hours_saved || 0; }).concat([1]));
    var hoursBars = ran.map(function (c) {
      return '<div class="bar-row"><span class="bar-name">' + esc(c.name) + '</span><div class="bar-track"><div class="bar-fill" style="--fill: var(--status-complete)" data-w="' + (100 * (c.hours_saved || 0) / maxHours).toFixed(1) + '"></div></div><span class="bar-val">' + (c.hours_saved || 0).toFixed(1) + ' h</span></div>';
    }).join('');
    var accBars = ran.map(function (c) {
      var v = c.accuracy ? c.accuracy.accuracy : null;
      return '<div class="bar-row"><span class="bar-name">' + esc(c.name) + '</span><div class="bar-track"><div class="bar-fill" style="--fill: var(--gold)" data-w="' + (v == null ? 0 : v) + '"></div></div><span class="bar-val">' + (v == null ? 'not tested' : v.toFixed(1) + '%') + '</span></div>';
    }).join('');
    var p = t.problems || {};
    var pc = function (k) { return p[k] || { count: 0, cents: 0 }; };
    main.innerHTML =
      '<div class="page fade-in">' +
      '<section><div class="section-label">Firm overview</div><h1 class="page-title">Petra Consulting AI</h1>' +
      '<p class="lede">Bookkeeping agents with a human review step. Every statement ties out to the cent, code does all the math, and anything uncertain comes to a person.</p>' +
      '<div class="tags"><span class="tag">All clients shown are fake test clients</span></div></section>' +
      '<section class="stats" aria-label="Firm results">' +
        '<div class="stat hero"><span class="stat-number" data-count="' + t.hours_saved + '" data-kind="hours">0</span><span class="stat-label">Hours saved <span class="tag tag-gold badge" title="' + esc(assume) + '">' + t.hours_basis + '</span></span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" ' + (t.accuracy == null ? '>not tested' : 'data-count="' + t.accuracy + '" data-kind="pct">0') + '</span><span class="stat-label">Categories correct (' + (t.graded_transactions || 0).toLocaleString() + ' graded), ' + t.dangerous + ' dangerous misses</span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" data-count="' + t.problems_cents + '" data-kind="money">0</span><span class="stat-label">Problems caught: ' + pc('duplicates').count + ' duplicates, ' + pc('personal').count + ' personal, ' + pc('refunds').count + ' refunds</span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" ' + (t.seconds_per_month == null ? '>none yet' : 'data-count="' + t.seconds_per_month + '" data-kind="sec">0') + '</span><span class="stat-label">To sort one month of books</span></div>' +
      '</section>' +
      '<section><div class="section-label">Master Agent</div><div class="card gold boss">' +
        '<div class="boss-side" id="master-side"></div>' +
        chatHtml('master', 'Ask about the whole firm, or about one client...', 'Sees status only. Client details go to that client\'s Lead.') +
      '</div></section>' +
      '<section class="grid-2">' +
        '<div class="card teal"><div class="chart-title">Hours saved by client <span class="tag tag-gold badge" title="' + esc(assume) + '">' + t.hours_basis + '</span></div><div class="bars">' + (hoursBars || '<p class="muted">No sorter runs yet.</p>') + '</div><p class="chart-note">By hand: about ' + t.manual_hours.toFixed(1) + ' hours. With Petra AI: the review list only.</p></div>' +
        '<div class="card gold"><div class="chart-title">Accuracy by client</div><div class="bars">' + (accBars || '<p class="muted">No graded runs yet.</p>') + '</div><p class="chart-note">Graded against answer keys for fake test clients. Every wrong answer so far was sent to a person.</p></div>' +
      '</section>' +
      '<section><div class="section-label">Clients</div><div class="grid-3">' + o.clients.map(clientCard).join('') + '</div></section>' +
      '</div>';
    enter();
    renderMasterSide();
    wireChat('master', '/api/master', '/api/master-new',
      'Try: "Give me a firm briefing" or click the microphone and say "Hey Master Agent, what is on the agenda today?"',
      function (phase) { renderMasterSide(phase === 'running' || phase === 'listening' ? phase : false); });
    countUp(main);
  }
  function renderMasterSide(thinking) {  // thinking: false, 'running', or 'listening' 
    var el = document.getElementById('master-side'), o = state.overview; if (!el || !o) return;
    var worst = o.clients.some(function (c) { return c.tie_out_passed === false; }) ? 'problem'
      : o.clients.every(function (c) { return [1, 8].indexOf(c.stage_number) >= 0; }) ? 'complete' : 'review';
    el.innerHTML = ringed(thinking ? 'running' : worst, 'master' + (thinking === 'listening' ? ' listening' : '')) +
      '<div class="boss-name">Master Agent</div><div class="boss-role">Oversees every client</div>' +
      '<div class="bubble">' + esc(thinking === 'listening' ? 'Listening...' : thinking ? 'Thinking...' : o.master_says) + '</div>' +
      '<ul class="stage-list">' + o.stages.map(function (s) {
        return '<li><a href="#client-' + esc(s.slug) + '">' + esc(s.name) + '</a>' + statusTag(bossStatus(s.stage_number)).replace(/>[^<]+</, '>' + esc(s.stage) + '<') + '</li>';
      }).join('') + '</ul>';
  }
  function clientCard(c) {
    var orbs = c.agents.filter(function (a) { return a.status !== 'soon'; }).map(function (a) { return '<span title="' + esc(a.name + ': ' + statusWord(a.status)) + '">' + orb(a.status, 'mini') + '</span>'; }).join('');
    return '<a class="card navy lift client-card" href="#client-' + esc(c.slug) + '"><h3>' + esc(c.name) + '</h3><div class="meta">' + esc(c.business_type) + ', ' + esc(c.location) + '</div>' +
      '<div class="orb-row">' + orbs + '</div><div class="kv">' +
      '<span>Hours saved</span><b>' + (c.hours_saved == null ? 'none yet' : c.hours_saved.toFixed(1)) + '</b>' +
      '<span>Transactions</span><b>' + (c.transactions || 0).toLocaleString() + '</b>' +
      '<span>Waiting for review</span><b>' + c.open_review + '</b>' +
      '<span>Accuracy</span><b>' + (c.accuracy ? c.accuracy.accuracy.toFixed(1) + '%' : 'not tested') + '</b></div>' +
      '<span class="arrow-link">Open client <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg></span></a>';
  }

  // ---------- client page ----------
  function renderClient() {
    var c = state.client;
    var a = c.assumptions || {};
    var assume = 'Estimate: ' + (a.minutes_per_transaction_by_hand || '?') + ' min per transaction, ' + (a.minutes_per_statement_tie_out_by_hand || '?') + ' min per statement tie-out by hand, and ' + (c.review_minutes_per_item || '?') + ' min per review item.';
    main.innerHTML =
      '<div class="page fade-in">' +
      '<section><div class="section-label">Client</div><h1 class="page-title">' + esc(c.name) + '</h1>' +
      '<div class="tags">' + (c.fake ? '<span class="tag">Fake test client</span>' : '') + '<span class="tag">' + esc(c.business_type) + '</span><span class="tag">' + esc(c.location) + '</span></div></section>' +
      (c.blocked && c.blocked.length ? '<div class="banner"><b>The last sorter run stopped.</b> ' + esc(c.blocked.join(' ')) + '</div>' : '') +
      '<section class="stats" aria-label="Client results">' +
        '<div class="stat hero"><span class="stat-number" ' + (c.hours_saved == null ? '>none yet' : 'data-count="' + c.hours_saved + '" data-kind="hours">0') + '</span><span class="stat-label">Hours saved <span class="tag tag-gold badge" title="' + esc(assume) + '">' + c.hours_basis + '</span></span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" data-count="' + (c.transactions || 0) + '" data-kind="int">0</span><span class="stat-label">Transactions sorted</span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" data-count="' + c.open_review + '" data-kind="int">0</span><span class="stat-label">Waiting for review' + (c.asked_client ? ' (' + c.asked_client + ' on the client)' : '') + '</span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number">' + (c.tie_out_passed === true ? 'Passed' : c.tie_out_passed === false ? 'Failed' : 'Not run') + '</span><span class="stat-label">Tie-out to the cent</span></div><div class="stat-divider"></div>' +
        '<div class="stat"><span class="stat-number" ' + (c.accuracy ? 'data-count="' + c.accuracy.accuracy + '" data-kind="pct">0' : '>not tested') + '</span><span class="stat-label">Accuracy on test data' + (c.accuracy && !c.accuracy.is_latest_run ? ' (earlier run)' : '') + '</span></div>' +
      '</section>' +
      '<section><div class="section-label">Lead Agent</div><div class="card gold boss">' +
        '<div class="boss-side" id="lead-side"></div>' +
        chatHtml('lead-' + c.slug, 'Ask this client\'s Lead anything...', 'Knows this client\'s playbook. Every number is checked by code.') +
      '</div></section>' +
      '<section><div class="head-row"><div><div class="section-label">Agents</div><h2 class="section-title">The team on this client</h2></div></div>' +
        '<div class="card navy" id="agents"></div></section>' +
      '<section id="review-section"></section>' +
      '<section><div class="section-label">Client playbook</div><div class="card teal" id="playbook"></div></section>' +
      '<section><div class="section-label">Excel and QuickBooks</div><div class="card navy" id="exports"></div></section>' +
      '<section class="grid-2">' +
        '<div><div class="section-label">Monthly reports</div><div class="card gold" id="reports"></div></div>' +
        '<div><div class="section-label">Activity log</div><div class="card teal"><ul class="log" id="log"></ul></div></div>' +
      '</section></div>';
    enter();
    renderAgents(); renderReview(); renderReports(); renderExports(); renderLog(c.log, false); renderLeadSide(); renderPlaybook();
    wireChat('lead-' + c.slug, '/api/clients/' + c.slug + '/lead', '/api/clients/' + c.slug + '/lead-new',
      'Try: "What needs my attention first?" or "How much did we spend at Costco?"',
      function (phase) { renderLeadSide(phase === 'running' || phase === 'listening' ? phase : false); if (phase === 'done') refreshClient(); });
    countUp(main);
  }

  function renderLeadSide(thinking) {
    var c = state.client, el = document.getElementById('lead-side'); if (!el || !c) return;
    var status = thinking ? 'running' : bossStatus(c.stage_number, c.tie_out_passed);
    var says = thinking === 'listening' ? 'Listening...' : thinking ? 'Thinking...' : ('Stage: ' + c.stage + '.' + (c.blockers && c.blockers.length ? ' ' + c.blockers[0] + '.' : ' Nothing is blocking us.'));
    el.innerHTML = ringed(status, 'lead' + (thinking === 'listening' ? ' listening' : '')) + '<div class="boss-name">Lead Agent</div><div class="boss-role">' + esc(c.name) + '</div>' +
      '<div class="bubble">' + esc(says) + '</div>' + statusTag(status).replace(/>[^<]+</, '>' + esc(c.stage) + '<') +
      (c.changes_waiting ? '<a class="arrow-link" href="#playbook">' + c.changes_waiting + ' playbook change' + (c.changes_waiting === 1 ? '' : 's') + ' waiting</a>' : '');
  }

  function renderPlaybook() {
    var c = state.client, el = document.getElementById('playbook'); if (!el || !c.playbook) return;
    var pb = c.playbook;
    var changes = c.changes.length ? c.changes.map(function (x) {
      return '<div class="change"><div><div class="what">' + esc(x.text) + '</div><div class="why">' + esc(x.reason || '') + ' (suggested by ' + esc(x.by) + ')</div></div>' +
        '<div class="actions"><button type="button" class="btn-primary btn-small" data-change="' + esc(x.id) + '" data-approve="1">Approve</button>' +
        '<button type="button" class="btn-outline btn-small" data-change="' + esc(x.id) + '" data-approve="0">Reject</button></div></div>';
    }).join('') : '<p class="muted small">No suggested changes waiting.</p>';
    var filled = [];
    Object.keys(pb.filled).forEach(function (sec) { Object.keys(pb.filled[sec]).forEach(function (k) { filled.push('<li><b>' + esc(k.replace(/_/g, ' ')) + ':</b> ' + esc(pb.filled[sec][k]) + '</li>'); }); });
    var t = pb.thresholds;
    el.innerHTML = '<div class="head-row"><h2 class="section-title">' + (pb.version ? 'Version ' + pb.version : 'No playbook yet') + '</h2>' +
      '<span class="muted small">' + (pb.approved_by ? 'Last change approved by ' + esc(pb.approved_by) + ' on ' + esc((pb.approved_at || '').slice(0, 10)) : 'Run the onboarding interview: ./petra onboard ' + esc(c.slug)) + '</span></div>' +
      (pb.version ? '' : '<div class="mark-row" style="margin-bottom:18px"><a class="btn-primary btn-small" href="#onboard-' + esc(c.slug) + '">Start onboarding interview</a><span class="muted small">The Lead asks 22 questions and drafts this playbook for your approval.</span></div>') +
      '<div class="pb-block" style="margin-bottom:20px"><h4>Waiting for a person</h4>' + changes + '</div>' +
      '<div class="pb-grid">' +
        '<div class="pb-block"><h4>Vendor rules</h4>' + (pb.vendor_rules.length ? '<ul>' + pb.vendor_rules.map(function (r) { return '<li>' + esc(r.vendor) + ' is always <b>' + esc(r.category) + '</b></li>'; }).join('') + '</ul>' : '<p>None yet.</p>') + '</div>' +
        '<div class="pb-block"><h4>Thresholds</h4><ul><li>Large purchase: ' + money((t.large_purchase_amount || 5000) * 100) + (t.large_purchase_amount ? '' : ' (firm default)') + '</li><li>New vendor: ' + money((t.large_new_vendor_amount || Math.min(2500, t.large_purchase_amount || 5000)) * 100) + (t.large_new_vendor_amount ? '' : ' (firm default)') + '</li></ul></div>' +
        '<div class="pb-block"><h4>Team</h4><ul>' + Object.keys(pb.team).map(function (k) { return '<li>' + esc(runLabel({ importer: 'import', sorter: 'sort', report_writer: 'report' }[k])) + ': ' + (pb.team[k] ? 'on' : 'off') + '</li>'; }).join('') + '</ul></div>' +
        '<div class="pb-block"><h4>How this client runs its money</h4>' + (filled.length ? '<ul>' + filled.join('') + '</ul>' : '<p>Not filled in yet.</p>') + '</div>' +
        '<div class="pb-block"><h4>Open questions</h4>' + (pb.open_questions.length ? '<ul>' + pb.open_questions.map(function (q) { return '<li>' + esc(q) + '</li>'; }).join('') + '</ul>' : '<p>None.</p>') + '</div>' +
      '</div>';
    el.querySelectorAll('[data-change]').forEach(function (b) {
      b.onclick = function () {
        needName(function () {
          api('/api/clients/' + c.slug + '/playbook-decision', { id: b.dataset.change, approve: b.dataset.approve === '1', reviewer: reviewer() })
            .then(function (r) { toast(r.status === 'approved' ? 'Approved. Playbook is now version ' + r.version + '.' : 'Rejected.'); refreshClient(); })
            .catch(function (e) { toast(e.message, true); });
        });
      };
    });
  }

  function renderAgents() {
    var c = state.client, el = document.getElementById('agents'); if (!el) return;
    var core = c.agents.filter(function (a) { return a.status !== 'soon'; });
    var soon = c.agents.filter(function (a) { return a.status === 'soon'; });
    var busy = c.agents.some(function (a) { return a.status === 'running'; });
    el.innerHTML = '<div class="pipeline">' + core.map(function (a) {
      var btn = a.action ? '<button type="button" class="btn-outline btn-small" data-run="' + a.action + '"' + (busy ? ' disabled' : '') + '>' + esc(a.action_label) + '</button>' : (a.key === 'review' && c.open_review ? '<a class="btn-outline btn-small" href="#review-section">Review now</a>' : '');
      return '<div class="agent' + (a.status === 'running' ? ' flow-in' : '') + '">' + orb(a.status, '', c.slug + ':' + a.key) +
        '<div class="agent-name">' + esc(a.name) + '</div><div class="agent-role">' + esc(a.role) + '</div>' +
        '<div class="bubble">' + esc(a.says) + '</div>' +
        (a.status === 'running' ? '<div class="step"><span class="pulse"></span>' + esc(a.step || 'Working') + '</div>' : statusTag(a.status)) +
        (a.detail ? '<div class="detail">' + esc(a.detail) + '</div>' : '') + btn + '</div>';
    }).join('') + '</div>' +
    '<div class="soon-row">' + soon.map(function (a) { return '<div class="soon">' + orb('soon', 'mini') + '<span><b>' + esc(a.name) + '</b>' + esc(a.role) + '. Coming soon.</span></div>'; }).join('') + '</div>';
    el.querySelectorAll('[data-run]').forEach(function (b) { b.onclick = function () { confirmRun(b.dataset.run); }; });
  }

  function confirmRun(agent, onStarted) {
    var words = {
      sort: ['Run the Sorter?', 'The Sorter ties out every statement, then categorizes every transaction. ' + (aiOn() ? 'New vendors are sent to the AI, which costs a few cents (capped).' : 'AI is off, so this is free: new vendors go to review for you to categorize once.'), 'Run sorter'],
      report: ['Write the monthly report?', 'The Report Writer ties out the latest month and calculates every number. ' + (aiOn() ? 'The AI writes the sentences, which costs a few cents (capped).' : 'AI is off, so code writes the sentences. Free.') + ' The report is a draft for review.', 'Write report'],
      export: ['Make the Excel and QuickBooks files?', 'The Exporter ties out the latest month and makes an Excel workbook to review. If nothing is waiting for review, it also makes a QuickBooks import file for a person to import. It never touches QuickBooks. No AI is used, so this is free.', 'Make files'],
      import: ['Import bank downloads?', 'The Importer reads the bank downloads and ties every statement out to the PDF balances. If anything is off, it stops and imports nothing. No AI is used.', 'Import'],
    }[agent];
    modal(words[0], '<p>' + esc(words[1]) + '</p>', words[2], function () {
      api('/api/clients/' + state.slug + '/run', { agent: agent }).then(function () { toast('Started. Watch the agent work.'); if (onStarted) onStarted(); refreshClient(); }).catch(function (e) { toast(e.message, true); });
    });
  }

  // ---------- review table ----------
  function renderReview() {
    var c = state.client, el = document.getElementById('review-section'); if (!el) return;
    var items = c.review || [];
    var safe = items.filter(function (r) { return r.safe; });
    var head = '<div class="head-row"><div><div class="section-label">Needs review</div><h2 class="section-title">' +
      (items.length ? items.length + ' item' + (items.length === 1 ? '' : 's') + ' need a person' : 'All caught up') + '</h2></div>' +
      (safe.length ? '<button type="button" class="btn-primary btn-small" id="safe-btn">Approve all safe ones (' + safe.length + ')</button>' : '') + '</div>';
    if (!items.length) {
      el.innerHTML = head + '<div class="card teal empty">Nothing is waiting. Run the Sorter again after new statements arrive.</div>';
      return;
    }
    var seen = state.seenReview && state.seenReview.slug === c.slug ? state.seenReview.ids : null;
    state.seenReview = { slug: c.slug, ids: items.map(function (r) { return r.id; }) };
    el.innerHTML = head + '<div class="table-wrap"><table><thead><tr><th>Date</th><th>Description</th><th class="amt">Amount</th><th>Suggested</th><th></th></tr></thead><tbody>' +
      items.map(function (r) {
        var cents = amountToCents(r.amount);
        var editing = state.editing === r.id;
        var row = '<tr class="item' + (seen && seen.indexOf(r.id) < 0 ? ' fresh' : '') + '" data-id="' + esc(r.id) + '"><td class="muted small">' + esc(niceDate(r.date)) + '<br>' + esc(r.account === 'card' ? 'Card' : 'Checking') + '</td>' +
          '<td><div class="desc">' + esc(r.description) + '</div><div class="why">' + esc(r.why) + '</div>' +
          (r.asked ? '<span class="tag tag-blue" style="margin-top:6px">Waiting on client' + (r.asked_note ? ': ' + esc(r.asked_note) : '') + '</span>' : '') + '</td>' +
          '<td class="amt">' + money(cents) + '</td>' +
          '<td>' + esc(r.suggested) + '<div class="muted small">' + esc(r.confidence) + ' confidence</div></td>' +
          '<td><div class="actions">' +
            '<button type="button" class="btn-primary btn-small" data-act="approve"' + (r.suggested === 'Uncategorized' ? ' disabled title="Pick a category with Edit"' : '') + '>Approve</button>' +
            '<button type="button" class="btn-outline btn-small" data-act="edit">' + (editing ? 'Close' : 'Edit') + '</button>' +
            (r.asked ? '' : '<button type="button" class="btn-outline btn-small" data-act="ask">Ask client</button>') +
          '</div></td></tr>';
        if (editing) {
          row += '<tr class="edit-row"><td colspan="5"><div class="edit-form">' +
            '<label for="cat-' + esc(r.id) + '">Category<select id="cat-' + esc(r.id) + '">' + c.categories.map(function (k) { return '<option' + (k === r.suggested ? ' selected' : '') + '>' + esc(k) + '</option>'; }).join('') + '</select></label>' +
            '<label for="note-' + esc(r.id) + '">Note (optional)<input type="text" id="note-' + esc(r.id) + '" maxlength="300" placeholder="For example: walk-in cooler repair, per the owner"></label>' +
            '<div class="full"><label class="check"><input type="checkbox" id="rem-' + esc(r.id) + '"> Use this category for this vendor from now on (only if the vendor is always this category)</label>' +
            '<button type="button" class="btn-primary btn-small" data-act="save">Save category</button></div></div></td></tr>';
        }
        return row;
      }).join('') + '</tbody></table></div>';
    el.querySelectorAll('tr.item').forEach(function (tr) {
      var id = tr.dataset.id;
      tr.querySelectorAll('[data-act]').forEach(function (b) {
        b.onclick = function () {
          var act = b.dataset.act;
          if (act === 'edit') { state.editing = state.editing === id ? null : id; renderReview(); return; }
          if (act === 'approve') return decide(id, { action: 'approve' });
          if (act === 'ask') return askClient(id);
        };
      });
    });
    var save = el.querySelector('[data-act="save"]');
    if (save) save.onclick = function () {
      var id = state.editing;
      decide(id, { action: 'edit', category: document.getElementById('cat-' + id).value,
        note: document.getElementById('note-' + id).value, remember: document.getElementById('rem-' + id).checked });
    };
    var sb = document.getElementById('safe-btn');
    if (sb) sb.onclick = function () { approveSafe(safe); };
  }

  function decide(id, body) {
    needName(function () {
      var seconds = (Date.now() - state.lastDecisionAt) / 1000;
      body.id = id; body.reviewer = reviewer(); body.seconds = Math.min(seconds, 600);
      api('/api/clients/' + state.slug + '/review', body).then(function (r) {
        state.lastDecisionAt = Date.now(); state.editing = null;
        toast(r.decision === 'asked client' ? 'Saved as a question for the client.' : 'Saved: ' + r.category + (r.remembered === 'yes' ? ', remembered for this vendor.' : '.'));
        var tr = main.querySelector('tr.item[data-id="' + id + '"]');
        if (tr && !REDUCED) { tr.classList.add('fade-out'); setTimeout(refreshClient, 350); } else refreshClient();
      }).catch(function (e) { toast(e.message, true); });
    });
  }

  function askClient(id) {
    var r = state.client.review.find(function (x) { return x.id === id; });
    needName(function () {
      modal('Ask the client', '<p>What should we ask about the ' + esc(money(Math.abs(amountToCents(r.amount)))) + ' on ' + esc(niceDate(r.date)) + ' at ' + esc(r.description) + '? It stays on the list, marked as waiting on the client, and goes first in the monthly report.</p><input type="text" id="ask-input" maxlength="300" placeholder="For example: What was this purchase for?">',
        'Save question', function (m) { decide(id, { action: 'ask', note: m.querySelector('#ask-input').value }); return true; });
    });
  }

  function approveSafe(safe) {
    needName(function () {
      var list = '<ul class="modal-list">' + safe.map(function (r) { return '<li><span>' + esc(r.description) + '<br><span class="muted small">' + esc(r.suggested) + '</span></span><b>' + money(amountToCents(r.amount)) + '</b></li>'; }).join('') + '</ul>';
      modal('Approve ' + safe.length + ' safe item' + (safe.length === 1 ? '' : 's') + '?',
        '<p>Each of these was flagged only for low confidence on a real category. None is a possible duplicate, refund, personal purchase, payment app, or large purchase. Check the list before approving.</p>' + list,
        'Approve these ' + safe.length, function () {
          var seconds = Math.min((Date.now() - state.lastDecisionAt) / 1000, 600);
          api('/api/clients/' + state.slug + '/safe-approve', { ids: safe.map(function (r) { return r.id; }), reviewer: reviewer(), seconds: seconds })
            .then(function (r) { state.lastDecisionAt = Date.now(); toast('Approved ' + r.approved + ' items.'); refreshClient(); })
            .catch(function (e) { toast(e.message, true); });
        });
    });
  }

  // ---------- reports ----------
  function renderReports() {
    var c = state.client, el = document.getElementById('reports'); if (!el) return;
    if (!c.reports.length) { el.innerHTML = '<p class="muted">No monthly report yet. Use Write report on the Report Writer.</p>'; return; }
    if (!state.report || !c.reports.some(function (r) { return r.file === state.report; })) state.report = c.reports[0].file;
    var cur = c.reports.find(function (r) { return r.file === state.report; });
    var src = '/api/clients/' + encodeURIComponent(c.slug) + '/reports/' + encodeURIComponent(cur.file);
    var seen = {};
    el.innerHTML = '<div class="head-row" style="margin-bottom:10px"><div class="report-tabs">' + c.reports.filter(function (r) { if (seen[r.month]) return false; seen[r.month] = 1; return true; }).map(function (r) {
      var d = new Date(r.month + '-01T12:00:00').toLocaleDateString('en-US', { month: 'short', year: 'numeric' });
      return '<button type="button" class="report-tab' + (r.file === cur.file ? ' on' : '') + '" data-file="' + esc(r.file) + '">' + esc(d) + '</button>';
    }).join('') + '</div><a class="btn-outline btn-small" href="' + src + '" target="_blank" rel="noopener">Open in new tab</a></div>' +
      markRow(cur.month) +
      '<iframe class="report-frame" title="Monthly report" src="' + src + '"></iframe>';
    el.querySelectorAll('.report-tab').forEach(function (b) { b.onclick = function () { state.report = b.dataset.file; renderReports(); }; });
    el.querySelectorAll('[data-mark]').forEach(function (b) {
      b.onclick = function () {
        var status = b.dataset.mark, month = b.dataset.month;
        needName(function () {
          modal(status === 'approved' ? 'Mark this report approved?' : 'Mark this report sent?',
            '<p>' + (status === 'approved' ? 'This records that you, a Petra accountant, reviewed and approved the ' + esc(month) + ' report.'
              : 'This records that you sent the ' + esc(month) + ' report to the client yourself. Petra AI never sends anything.') + '</p>',
            status === 'approved' ? 'Mark approved' : 'Mark sent', function () {
              api('/api/clients/' + c.slug + '/report-mark', { month: month, status: status, reviewer: reviewer() })
                .then(function () { toast('Marked ' + status + '.'); refreshClient(); }).catch(function (e) { toast(e.message, true); });
            });
        });
      };
    });
  }
  // ---------- Excel and QuickBooks ----------
  function renderExports() {
    var c = state.client, el = document.getElementById('exports'); if (!el) return;
    var list = (c.exports || []).filter(function (e) { return e.workbook || e.imported; });
    var intro = '<p class="muted" style="margin-bottom:12px">The Exporter makes an Excel workbook to review and, when the month is ready, a QuickBooks import file. ' +
      'A person imports the file in QuickBooks (Settings, Import data, Journal entries). Petra never touches QuickBooks.</p>';
    if (!list.length) { el.innerHTML = intro + '<p class="muted">No files yet. Use Make files on the Exporter.</p>'; return; }
    var base = '/api/clients/' + encodeURIComponent(c.slug) + '/exports/';
    el.innerHTML = intro + '<ul class="export-list">' + list.map(function (e) {
      var month = new Date(e.month + '-01T12:00:00').toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
      var tag = e.imported ? '<span class="tag tag-teal">Imported by ' + esc(e.imported.by) + ' on ' + esc(e.imported.at.slice(0, 10)) + '</span>'
        : e.import_file ? '<span class="tag tag-gold">Ready to import</span>' : '<span class="tag tag-red">Not ready to import</span>';
      var links = (e.workbook ? '<a class="btn-outline btn-small" href="' + base + encodeURIComponent(e.workbook) + '" download>Excel workbook</a>' : '') +
        (e.import_file ? '<a class="btn-outline btn-small" href="' + base + encodeURIComponent(e.import_file) + '" download>QuickBooks file</a>' : '');
      var mark = (e.import_file && !e.imported) ? '<button type="button" class="btn-primary btn-small" data-imported="' + esc(e.month) + '">Mark imported into QuickBooks</button>' : '';
      var why = (!e.import_file && e.blockers && e.blockers.length) ? '<p class="muted small">' + esc(e.blockers.join(' ')) + '</p>' : '';
      var warn = (e.warning && !e.imported) ? '<p class="small" style="color:var(--status-problem)">' + esc(e.warning) + '</p>' : '';
      var count = e.import_file ? '<span class="muted small">' + e.entries + ' journal entries, debits ' + money(amountToCents(e.total_debits)) + '</span>' : '';
      return '<li><div class="mark-row"><strong>' + esc(month) + '</strong>' + tag + count + '</div>' +
        '<div class="mark-row">' + links + mark + '</div>' + why + warn + '</li>';
    }).join('') + '</ul>';
    el.querySelectorAll('[data-imported]').forEach(function (b) {
      b.onclick = function () {
        var month = b.dataset.imported;
        needName(function () {
          modal('Mark ' + month + ' imported into QuickBooks?',
            '<p>Only do this after you imported the QuickBooks file yourself. It records your name, and the Exporter will warn anyone who tries to import this month again, so it is not counted twice.</p>',
            'Mark imported', function () {
              api('/api/clients/' + c.slug + '/export-mark', { month: month, reviewer: reviewer() })
                .then(function () { toast('Marked imported into QuickBooks.'); refreshClient(); }).catch(function (e) { toast(e.message, true); });
            });
        });
      };
    });
  }
  function markRow(month) {
    var mark = (state.client.report_marks || {})[month];
    var tag = mark === 'sent' ? '<span class="tag tag-teal">Sent to client</span>' : mark === 'approved' ? '<span class="tag tag-teal">Approved by accountant</span>' : '<span class="tag tag-gold">Draft for review</span>';
    var btn = mark === 'sent' ? '' : mark === 'approved'
      ? '<button type="button" class="btn-outline btn-small" data-mark="sent" data-month="' + esc(month) + '">Mark sent</button>'
      : '<button type="button" class="btn-primary btn-small" data-mark="approved" data-month="' + esc(month) + '">Mark approved</button>';
    return '<div class="mark-row">' + tag + btn + '</div>';
  }

  // ---------- activity log ----------
  function renderLog(rows, append) {
    var el = document.getElementById('log'); if (!el) return;
    if (!append) el.innerHTML = '';
    rows.forEach(function (r) {
      state.logSince = Math.max(state.logSince, r.n);
      var li = document.createElement('li');
      if (r.action === 'STOPPED' || r.action === 'TIE-OUT FAILED') li.className = 'stop';
      if (append) li.classList.add('new');
      li.innerHTML = '<span class="t">' + esc(time(r.time)) + '<br>' + esc(r.time.slice(5, 10)) + '</span><span><span class="who">' + esc(r.agent) + '</span><span class="a">' + esc(r.action) + '</span><div class="d">' + esc(r.details) + '</div></span>';
      el.insertBefore(li, el.firstChild);
    });
    if (!el.children.length) el.innerHTML = '<li><span></span><span class="muted">No activity yet.</span></li>';
  }

  // ---------- data loading ----------
  function loadOverview() {
    return api('/api/overview').then(function (o) {
      if (!o.stages || !o.ai) {
        throw new Error('This dashboard engine is an older copy that is still running. Close the Terminal window that started it (or press Control and C there), then type ./petra dashboard again.');
      }
      state.overview = o; state.ai = o.ai; renderSidebar(); renderAi(); return o; });
  }
  // ---------- AI switch and spending ----------
  function aiOn() { return state.ai && state.ai.mode !== 'off'; }
  function renderAi() {
    var a = state.ai, b = document.getElementById('ai-pill'); if (!a || !b) return;
    b.className = 'ai-pill ' + (a.mode === 'off' ? 'off' : 'on');
    b.innerHTML = '<span class="dot"></span>AI: ' + (a.mode === 'off' ? 'off (free)' : a.mode) +
      '<small>$' + a.spent_this_month_usd.toFixed(2) + ' of $' + a.monthly_cap_usd.toFixed(2) + ' this month</small>';
  }
  document.getElementById('ai-pill').onclick = function () {
    var a = state.ai || { mode: 'off', monthly_cap_usd: 0, spent_this_month_usd: 0 };
    modal('AI switch and spending',
      '<p>AI spent this month: <b>$' + a.spent_this_month_usd.toFixed(2) + '</b> of a <b>$' + a.monthly_cap_usd.toFixed(2) + '</b> cap.</p>' +
      '<p class="muted small">Off is free: everything runs on code, and new vendors go to review. Economy uses Claude Haiku 5.5 (about 40 times cheaper than Best). Best uses Claude Opus 5.5. AI stops for the month at the cap.</p>' +
      '<div class="form-grid"><label for="ai-mode">Mode<select id="ai-mode">' + ['off', 'economy', 'best'].map(function (m) { return '<option' + (m === a.mode ? ' selected' : '') + '>' + m + '</option>'; }).join('') + '</select></label>' +
      '<label for="ai-cap">Monthly cap in dollars<input type="text" id="ai-cap" inputmode="decimal" value="' + a.monthly_cap_usd.toFixed(2) + '"></label></div>',
      'Save', function (m) {
        needName(function () {
          api('/api/ai', { mode: m.querySelector('#ai-mode').value, cap: m.querySelector('#ai-cap').value, reviewer: reviewer() })
            .then(function (s) { state.ai = s; renderAi(); toast(s.mode === 'off' ? 'AI is off. Everything is free.' : 'AI is on (' + s.mode + '), capped at $' + s.monthly_cap_usd.toFixed(2) + ' this month.'); })
            .catch(function (e) { toast(e.message, true); });
        });
      });
  };
  function refreshClient() {
    var slug = state.slug;
    return api('/api/clients/' + slug).then(function (c) {
      if (state.slug !== slug) return;
      var first = !state.client || state.client.slug !== slug;
      state.client = c;
      if (first) { state.logSince = -1; renderClient(); }
      else { patchClient(c); }
      loadOverview();
    }).catch(function (e) { main.innerHTML = '<div class="page"><div class="banner">' + esc(e.message) + '</div></div>'; });
  }
  function patchClient() {
    renderAgents(); renderReview(); renderReports(); renderExports(); renderLeadSide(); renderPlaybook();
    var nums = main.querySelectorAll('.stats .stat-number');
    var c = state.client;
    rollTo(nums[2], c.open_review, 'int');
    rollTo(nums[1], c.transactions || 0, 'int');
    if (c.hours_saved != null) rollTo(nums[0], c.hours_saved, 'hours');
  }
  // A number rolls from its old value to the new one, and glows briefly when it changed.
  function rollTo(el, to, kind) {
    if (!el) return;
    var from = parseFloat(String(el.textContent).replace(/[^0-9.\-]/g, ''));
    var fmt = function (v) { return kind === 'hours' ? v.toFixed(1) : Math.round(v).toLocaleString('en-US'); };
    if (!isFinite(from) || from === to) { el.textContent = fmt(to); return; }
    flash(el);
    if (REDUCED) { el.textContent = fmt(to); return; }
    var t0 = performance.now();
    (function step(t) {
      var p = Math.min(1, (t - t0) / 700), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(from + (to - from) * e);
      if (p < 1) requestAnimationFrame(step);
    })(t0);
  }
  function flash(el) { el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); }
  function pollClient() {
    if (!state.slug) return;
    var wasRunning = state.client && state.client.agents.some(function (a) { return a.status === 'running'; });
    api('/api/clients/' + state.slug + '/log?since=' + state.logSince).then(function (r) {
      if (r.log.length) renderLog(r.log, true);
      var running = r.running && r.running.status === 'running';
      if (running && state.client) {
        var a = state.client.agents.find(function (x) { return x.action === r.running.agent || x.key === r.running.agent; });
        if (a) {
          var changed = a.status !== 'running' || a.step !== r.running.step;
          a.status = 'running'; a.step = r.running.step; a.says = 'Working on it...';
          if (changed) renderAgents();
        }
      } else if (wasRunning) {
        refreshClient().then(function () {
          var out = r.running && r.running.output || '';
          if (r.running && r.running.exit) toast('Stopped safely: ' + (out.split('STOPPED:')[1] || 'see the activity log').split('\n')[0].trim(), true);
          else toast('Finished.');
        });
      }
    }).catch(function () {});
  }

  // ---------- onboarding a new client ----------
  function renderNewClient() {
    main.innerHTML = '<div class="page">' +
      '<section><div class="section-label">New client</div><h1 class="page-title">Add a client</h1>' +
      '<p class="lede">Create the client, then the Lead Agent interviews you about how they run their money and drafts their playbook. For now every new client is a fake test client.</p></section>' +
      steps(1) +
      '<section><form class="card navy form-grid" id="new-form">' +
        '<label for="nc-name">Client name<input type="text" id="nc-name" maxlength="60" required placeholder="For example: Sunrise Bakery"></label>' +
        '<label for="nc-type">Business type<select id="nc-type"><option value="restaurant">Restaurant</option><option value="contractor">Contractor</option></select></label>' +
        '<label for="nc-loc">Location<input type="text" id="nc-loc" maxlength="80" placeholder="City, State"></label>' +
        '<label for="nc-emp">Employees<input type="text" id="nc-emp" inputmode="numeric" maxlength="5" placeholder="6"></label>' +
        '<div class="full"><span class="tag">Fake test client</span><button type="submit" class="btn-primary btn-small">Create and start the interview</button></div>' +
      '</form></section></div>';
    enter();
    document.getElementById('new-form').onsubmit = function (e) {
      e.preventDefault();
      needName(function () {
        api('/api/clients-new', { name: val('nc-name'), business_type: val('nc-type'), location: val('nc-loc'), employees: val('nc-emp'), reviewer: reviewer() })
          .then(function (r) { toast('Created ' + r.name + '.'); loadOverview(); location.hash = '#onboard-' + r.slug; })
          .catch(function (err) { toast(err.message, true); });
      });
    };
  }
  function val(id) { return document.getElementById(id).value; }
  function steps(n) {
    var names = ['Create the client', 'Interview', 'Approve the playbook', 'Statements'];
    return '<ol class="steps">' + names.map(function (s, i) {
      return '<li class="' + (i + 1 < n ? 'done' : i + 1 === n ? 'now' : '') + '"><span>' + (i + 1) + '</span>' + s + '</li>';
    }).join('') + '</ol>';
  }

  function renderOnboard(slug) {
    main.innerHTML = '<div class="loading">Opening the interview...</div>';
    api('/api/clients/' + slug + '/onboarding').then(function (o) { drawOnboard(slug, o, true); })
      .catch(function (e) { main.innerHTML = '<div class="page"><div class="banner">' + esc(e.message) + '</div></div>'; });
  }
  function onboardStep(slug, body, busyText) {
    needName(function () {
      body.reviewer = reviewer();
      var side = document.getElementById('ob-side');
      if (side) side.innerHTML = ringed('running', 'lead') + '<div class="boss-name">Lead Agent</div><div class="bubble">' + esc(busyText || 'Thinking...') + '</div>';
      main.querySelectorAll('#ob-panel button, #ob-panel textarea').forEach(function (b) { b.disabled = true; });
      api('/api/clients/' + slug + '/onboarding', body).then(function (o) { drawOnboard(slug, o, false); })
        .catch(function (e) { toast(e.message, true); renderOnboard(slug); });
    });
  }
  function drawOnboard(slug, o, first) {
    var stage = !o.started ? 2 : !o.done ? 2 : (o.changes.length || !o.drafted) ? 3 : 4;
    var says = !o.started ? 'I will ask 22 questions, one at a time. Answer in plain English. Skip anything you do not know yet.'
      : !o.done ? (o.current.kind === 'follow_up' ? 'One quick follow-up on your last answer.' : o.current.topic + ': question ' + o.current.n + ' of ' + o.total + '.')
      : !o.drafted ? 'Interview done. I can draft the playbook now.'
      : o.changes.length ? 'Here is the draft. Approve or reject each change.' : 'Playbook approved. Next, statements.';
    var panel = '';
    if (!o.started) {
      panel = '<p>The interview covers money flow, owner habits, special rules, and reporting needs. Every answer is saved as you go, so you can stop and come back.</p>' +
        '<p class="muted small">Never type account numbers, tax IDs, or passwords. Answers with them are refused and never sent anywhere.</p>' +
        '<button type="button" class="btn-primary" id="ob-start">Start the interview</button>';
    } else if (!o.done) {
      var recent = (o.recent || []).map(function (a) {
        return '<div class="msg bot"><span class="from">Lead</span>' + esc(a.question) + '</div><div class="msg me">' + esc(a.answer) + '</div>' +
          (a.follow_up && a.follow_up_answer ? '<div class="msg bot"><span class="from">Lead</span>' + esc(a.follow_up) + '</div><div class="msg me">' + esc(a.follow_up_answer) + '</div>' : '');
      }).join('');
      panel = '<div class="ob-progress"><div class="bar-track"><div class="bar-fill" style="--fill: var(--gold)" data-w="' + Math.round(100 * o.answered / o.total) + '"></div></div>' +
        '<span class="muted small">' + o.answered + ' of ' + o.total + ' answered</span></div>' +
        '<div class="chat-log ob-log">' + recent + (o.current.kind === 'question' ? '' : '') + '<div class="msg bot ob-q"><span class="from">' + esc(o.current.kind === 'follow_up' ? 'Lead, follow-up' : o.current.topic) + '</span>' + esc(o.current.text) + '</div></div>' +
        '<form class="chat-form" id="ob-form"><textarea id="ob-answer" rows="2" placeholder="Your answer..."></textarea>' +
        '<div class="ob-buttons">' + micHtml() + '<button type="submit" class="btn-primary btn-small">Next</button><button type="button" class="btn-outline btn-small" id="ob-skip">Skip</button></div></form>';
    } else if (!o.drafted) {
      panel = '<p>All ' + o.total + ' questions are answered. The Lead will turn your answers into suggested playbook changes. Nothing takes effect until you approve it.</p>' +
        '<button type="button" class="btn-primary" id="ob-draft">Draft the playbook</button>';
    } else {
      var refused = (o.refused || []).map(function (r) { return '<li>' + esc(r.why) + '</li>'; }).join('');
      panel = (o.changes.length ? '<div class="head-row" style="margin-bottom:6px"><span class="muted small">' + o.changes.length + ' change' + (o.changes.length === 1 ? '' : 's') + ' waiting for you</span>' +
          '<button type="button" class="btn-primary btn-small" id="ob-all">Approve all remaining</button></div>' +
          o.changes.map(function (c) {
            return '<div class="change"><div><div class="what">' + esc(c.text) + '</div><div class="why">' + esc(c.reason) + '</div></div>' +
              '<div class="actions"><button type="button" class="btn-primary btn-small" data-ch="' + esc(c.id) + '" data-ok="1">Approve</button><button type="button" class="btn-outline btn-small" data-ch="' + esc(c.id) + '" data-ok="0">Reject</button></div></div>';
          }).join('') : '<p>Every suggested change has a decision. The playbook is version ' + o.playbook_version + '.</p>') +
        (refused ? '<div class="pb-block" style="margin-top:16px"><h4>Refused by code (safety floor)</h4><ul>' + refused + '</ul></div>' : '');
    }
    var stmts = '';
    if (o.drafted && !o.changes.length) {
      stmts = o.has_statements
        ? '<p>Statements are ready.</p><a class="btn-primary btn-small" href="#client-' + esc(slug) + '">Open the client and run the Sorter</a>'
        : '<p>For this fake test client, create fake bank and card statements so the team can start working. (Real clients will import bank downloads here.)</p>' +
          '<div class="form-grid inline"><label for="ob-months">Months<input type="text" id="ob-months" inputmode="numeric" value="3"></label>' +
          '<label for="ob-txns">About how many transactions<input type="text" id="ob-txns" inputmode="numeric" value="240"></label>' +
          '<div class="full"><button type="button" class="btn-primary btn-small" id="ob-fake">Create fake statements</button></div></div>';
    }
    main.innerHTML = '<div class="page">' +
      '<section><div class="section-label">Onboarding</div><h1 class="page-title">' + esc(o.name) + '</h1><div class="tags"><span class="tag">Fake test client</span><span class="tag">' + esc(o.business_type) + '</span></div></section>' +
      steps(stage) +
      '<section><div class="card gold boss"><div class="boss-side" id="ob-side">' + ringed(o.drafted && !o.changes.length ? 'complete' : 'review', 'lead') +
        '<div class="boss-name">Lead Agent</div><div class="boss-role">' + esc(o.name) + '</div><div class="bubble">' + esc(says) + '</div></div>' +
        '<div id="ob-panel" class="ob-panel">' + panel + '</div></div></section>' +
      (stmts ? '<section><div class="section-label">Statements</div><div class="card teal">' + stmts + '</div></section>' : '') +
      '</div>';
    if (first) enter(); else main.classList.remove('leaving');
    countUp(main);
    var log = main.querySelector('.ob-log'); if (log) log.scrollTop = log.scrollHeight;
    var ta = document.getElementById('ob-answer');
    if (ta) {
      ta.focus();
      ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); document.getElementById('ob-form').requestSubmit(); } });
      document.getElementById('ob-form').onsubmit = function (e) { e.preventDefault(); if (ta.value.trim()) onboardStep(slug, { action: 'answer', text: ta.value }, 'Reading your answer...'); };
      main.querySelector('#ob-form [data-mic]').onclick = function () {
        // In the interview, spoken answers fill the box for a quick check before you press Next.
        listen(this, ta, function () { ta.focus(); }, null, true);
      };
      document.getElementById('ob-skip').onclick = function () { onboardStep(slug, { action: 'skip' }, 'Saving that as an open question...'); };
    }
    var b;
    if ((b = document.getElementById('ob-start'))) b.onclick = function () { onboardStep(slug, { action: 'start' }, 'Getting ready...'); };
    if ((b = document.getElementById('ob-draft'))) b.onclick = function () { onboardStep(slug, { action: 'draft' }, 'Drafting the playbook from your answers. This can take a minute or two.'); };
    if ((b = document.getElementById('ob-all'))) b.onclick = function () { onboardStep(slug, { action: 'approve_all' }, 'Approving...'); };
    main.querySelectorAll('[data-ch]').forEach(function (btn) {
      btn.onclick = function () {
        needName(function () {
          api('/api/clients/' + slug + '/playbook-decision', { id: btn.dataset.ch, approve: btn.dataset.ok === '1', reviewer: reviewer() })
            .then(function () { renderOnboardQuiet(slug); }).catch(function (e) { toast(e.message, true); });
        });
      };
    });
    if ((b = document.getElementById('ob-fake'))) b.onclick = function () {
      b.disabled = true; b.textContent = 'Creating...';
      api('/api/clients/' + slug + '/fake-data', { months: val('ob-months'), transactions: val('ob-txns') })
        .then(function () { toast('Fake statements created.'); loadOverview(); renderOnboardQuiet(slug); })
        .catch(function (e) { toast(e.message, true); b.disabled = false; b.textContent = 'Create fake statements'; });
    };
  }
  function renderOnboardQuiet(slug) { api('/api/clients/' + slug + '/onboarding').then(function (o) { drawOnboard(slug, o, false); }); }

  // ---------- routing ----------
  function route() {
    var h = location.hash.replace('#', '');
    document.getElementById('sidebar').classList.remove('open');
    if (!REDUCED && main.firstElementChild && !main.querySelector('.loading')) {
      main.classList.add('leaving');
      clearTimeout(route.t);
      route.t = setTimeout(go, 140);
    } else go();
  }
  function go() {
    var h = location.hash.replace('#', '');
    if (h === 'new-client') {
      state.slug = null; state.client = null;
      loadOverview();  // keeps the client list in the sidebar filled
      renderNewClient();
    } else if (h.indexOf('onboard-') === 0) {
      state.slug = null; state.client = null;
      loadOverview();
      renderOnboard(h.slice(8));
    } else if (h.indexOf('client-') === 0) {
      state.slug = h.slice(7); state.client = null; state.editing = null; state.report = null; state.lastDecisionAt = Date.now();
      main.innerHTML = '<div class="loading">Opening the client...</div>';
      refreshClient();
    } else {
      state.slug = null; state.client = null;
      loadOverview().then(renderOverview).catch(function (e) { main.innerHTML = '<div class="page"><div class="banner">' + esc(e.message) + '</div></div>'; });
    }
    renderSidebar();
    main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  // ---------- name, menu ----------
  document.getElementById('change-name').onclick = function () { askName(); };
  // Voice replies on or off (remembered in this browser), Stop speaking, and the M shortcut
  function renderVoiceToggle() {
    var b = document.getElementById('voice-toggle');
    b.textContent = 'Voice replies: ' + (voiceRepliesOn() ? 'on' : 'off');
    b.setAttribute('aria-pressed', voiceRepliesOn() ? 'true' : 'false');
  }
  document.getElementById('voice-toggle').onclick = function () {
    store('petra-voice', voiceRepliesOn() ? 'off' : 'on'); if (!voiceRepliesOn()) stopSpeaking(); renderVoiceToggle();
  };
  renderVoiceToggle();
  document.getElementById('stop-speaking').onclick = stopSpeaking;
  document.addEventListener('keydown', function (e) {
    var tag = (e.target.tagName || '').toLowerCase();
    if (e.key === 'Escape') stopSpeaking();
    if ((e.key === 'm' || e.key === 'M') && !e.metaKey && !e.ctrlKey && !e.altKey && tag !== 'input' && tag !== 'textarea' && tag !== 'select'
        && document.getElementById('modal').hidden) {
      var mic = main.querySelector('[data-mic]');
      if (mic) { e.preventDefault(); mic.scrollIntoView({ block: 'center', behavior: REDUCED ? 'auto' : 'smooth' }); mic.click(); }
    }
  });
  document.getElementById('menu-btn').onclick = function () {
    var s = document.getElementById('sidebar'); s.classList.toggle('open');
    this.setAttribute('aria-expanded', s.classList.contains('open'));
  };
  showReviewer();
  window.addEventListener('hashchange', route);
  route();
  state.poll = setInterval(pollClient, 2500);
})();
