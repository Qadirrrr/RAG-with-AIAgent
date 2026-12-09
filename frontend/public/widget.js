/* RAG Agent embeddable chat widget. No dependencies.
   Usage: <script src="https://YOUR_API/widget.js" data-agent-key="KEY" data-api-url="https://YOUR_API"></script>
   Calls POST {apiUrl}/api/public/chat with header X-Agent-Key.
   Appearance (title, welcome message, color, position, icon) is loaded from
   GET {apiUrl}/api/public/widget-config; if that fails, built-in defaults
   are used so existing embeds never break. */
(function () {
  var script = document.currentScript;
  var agentKey = script && script.getAttribute('data-agent-key');
  var apiUrl = (script && script.getAttribute('data-api-url')) || '';
  if (!agentKey) { console.error('[RAG Agent] data-agent-key is required.'); return; }
  apiUrl = apiUrl.replace(/\/$/, '');

  var config = {
    title: 'AI Assistant',
    welcomeMessage: 'Hello! How can I help you?',
    color: '#0F766E',
    position: 'right',
    icon: 'chat',
    iconUrl: ''
  };

  var CHAT_ICON = '<svg viewBox="0 0 24 24" width="26" height="26" fill="currentColor" aria-hidden="true"><path d="M20 2H4a2 2 0 0 0-2 2v18l4-4h14a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2z"/></svg>';
  var ROBOT_ICON = '<svg viewBox="0 0 24 24" width="26" height="26" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M20 10V8a3 3 0 0 0-3-3h-2.6A2.4 2.4 0 0 0 12 3a2.4 2.4 0 0 0-2.4 2H7a3 3 0 0 0-3 3v2a3 3 0 0 0-2 3v4a3 3 0 0 0 3 3h14a3 3 0 0 0 3-3v-4a3 3 0 0 0-2-3zM7.35 14.2a1.45 1.45 0 1 0 2.9 0 1.45 1.45 0 1 0-2.9 0zM13.75 14.2a1.45 1.45 0 1 0 2.9 0 1.45 1.45 0 1 0-2.9 0z"/></svg>';
  var SEND_ICON = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>';

  var open = false;
  var messages = [{ role: 'assistant', content: config.welcomeMessage }];

  // Conversation + message history survive a page reload. Keys are per
  // agent key (hashed, the key itself is never stored) so embeds of
  // different chatbots never share a thread.
  function keyHash(s) {
    var h = 5381;
    for (var i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) & 0xffffffff;
    return (h >>> 0).toString(36);
  }
  var storeSuffix = keyHash(agentKey);
  var CONV_KEY = 'rag_widget_conv_' + storeSuffix;
  var MSGS_KEY = 'rag_widget_msgs_' + storeSuffix;

  function storeGet(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } }
  function storeSet(k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* storage unavailable */ } }
  function storeDel(k) { try { window.localStorage.removeItem(k); } catch (e) { /* storage unavailable */ } }

  var conversationId = storeGet(CONV_KEY) || null;

  function saveMessages() {
    storeSet(MSGS_KEY, JSON.stringify(messages.slice(-50)));
  }

  function restoreMessages() {
    var raw = storeGet(MSGS_KEY);
    if (!raw) return;
    try {
      var saved = JSON.parse(raw);
      if (Array.isArray(saved)) {
        var clean = saved.filter(function (m) {
          return m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string';
        }).slice(-50);
        // Drop a stale "Thinking..." placeholder left by a closed page.
        if (clean.length > 0 && clean[clean.length - 1].content === 'Thinking...') clean.pop();
        if (clean.length > 0) messages = clean;
      }
    } catch (e) { /* corrupt saved history: start fresh */ }
  }
  restoreMessages();

  var css = [
    '#rag-widget-btn{position:fixed;bottom:20px;right:20px;width:56px;height:56px;border-radius:50%;background:#0F766E;color:#fff;border:none;cursor:pointer;font-size:24px;z-index:9999;box-shadow:0 8px 24px rgba(15,118,110,.4);padding:0;overflow:hidden;display:flex;align-items:center;justify-content:center;transition:transform 200ms ease,box-shadow 200ms ease}',
    '#rag-widget-btn img{width:100%;height:100%;object-fit:cover;display:block}',
    '#rag-widget-btn:not(.rag-pulse):hover{transform:scale(1.06)}',
    '#rag-widget-btn svg,#rag-widget-btn img{transition:transform 200ms ease}',
    '#rag-widget-btn.rag-pulse:hover svg,#rag-widget-btn.rag-pulse:hover img{transform:scale(1.12)}',
    '@keyframes rag-btn-pulse{0%,100%{transform:scale(1);box-shadow:0 8px 24px rgba(15,118,110,.4),0 0 0 0 rgba(15,118,110,.35)}50%{transform:scale(1.08);box-shadow:0 8px 28px rgba(15,118,110,.45),0 0 0 14px rgba(15,118,110,0)}}',
    '#rag-widget-btn.rag-pulse{animation:rag-btn-pulse 2s ease-in-out infinite}',
    '#rag-widget-panel{position:fixed;bottom:88px;right:20px;width:400px;max-width:calc(100vw - 40px);height:560px;max-height:calc(100vh - 120px);background:#fff;border:1px solid #e2e8f0;border-radius:16px;display:flex;flex-direction:column;overflow:hidden;z-index:9999;box-shadow:0 16px 40px rgba(15,23,42,.2);font-family:Inter,system-ui,sans-serif;visibility:hidden;opacity:0;transform:translateY(12px);transition:opacity 200ms ease,transform 200ms ease,visibility 0s linear 200ms}',
    '#rag-widget-panel.open{visibility:visible;opacity:1;transform:translateY(0);transition:opacity 200ms ease,transform 200ms ease}',
    '#rag-widget-head{background:#0F766E;color:#fff;padding:14px 16px;font-weight:600;font-size:14px}',
    '#rag-widget-body{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:8px}',
    '.rag-msg{max-width:85%;padding:10px 13px;border-radius:12px;font-size:14px;line-height:1.6;white-space:pre-wrap;word-break:break-word;text-align:left}',
    '.rag-msg p{margin:0 0 8px;padding:0;white-space:pre-wrap;text-align:left}',
    '.rag-msg p:last-child{margin-bottom:0}',
    '.rag-msg ul,.rag-msg ol{margin:4px 0 8px;padding:0 0 0 18px;list-style-position:outside;text-align:left}',
    '.rag-msg ul:last-child,.rag-msg ol:last-child{margin-bottom:0}',
    '.rag-msg li{margin:0 0 5px;padding:0;line-height:1.55;text-align:left}',
    '.rag-msg li:last-child{margin-bottom:0}',
    '.rag-msg.user{align-self:flex-end;background:#0F766E;color:#fff}',
    '.rag-msg.assistant{align-self:flex-start;background:#f1f5f9;color:#1e293b}',
    '.rag-msg code{font-family:ui-monospace,Menlo,Consolas,monospace;background:#1e293b;color:#f8fafc;border-radius:6px;padding:1px 6px;font-size:12.5px}',
    '.rag-msg a{color:#0f766e;text-decoration:underline;word-break:break-all}',
    '#rag-widget-form{display:flex;gap:8px;padding:10px;border-top:1px solid #e2e8f0}',
    '#rag-widget-input{flex:1;border:1px solid #cbd5e1;border-radius:10px;padding:9px 12px;font-size:14px;outline:none}',
    '#rag-widget-send{background:#0F766E;color:#fff;border:none;border-radius:10px;padding:0 14px;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:filter 150ms ease,transform 150ms ease}',
    '#rag-widget-send svg{display:block}',
    '#rag-widget-send:hover{filter:brightness(1.1)}',
    '#rag-widget-send:active{transform:scale(.96)}',
    '#rag-widget-suggestions{display:flex;flex-wrap:wrap;gap:6px;padding:0 14px 10px}',
    '.rag-sugg{border:1px solid #ccfbf1;background:#f0fdfa;color:#0f766e;border-radius:9999px;padding:5px 10px;font-size:12px;cursor:pointer;font-family:inherit;text-align:left;animation:rag-fade-in 200ms ease}',
    '.rag-sugg:hover{background:#ccfbf1}',
    '#rag-widget-lead{padding:14px;border-bottom:1px solid #e2e8f0;display:flex;flex-direction:column;gap:8px}',
    '.rag-lead-title{font-size:13px;font-weight:600;color:#1e293b}',
    '#rag-lead-name,#rag-lead-email{border:1px solid #cbd5e1;border-radius:10px;padding:9px 12px;font-size:14px;outline:none;width:100%;box-sizing:border-box;font-family:inherit}',
    '#rag-lead-submit{background:#0F766E;color:#fff;border:none;border-radius:10px;padding:9px 12px;cursor:pointer;font-weight:600;font-size:14px}',
    '#rag-lead-skip{background:none;border:none;color:#64748b;cursor:pointer;font-size:12px;text-decoration:underline;padding:2px}',
    '#rag-lead-error{color:#dc2626;font-size:12px}',
    '@keyframes rag-typing-bounce{0%,60%,100%{transform:translateY(0);opacity:.5}30%{transform:translateY(-4px);opacity:1}}',
    '.rag-typing{display:flex;gap:4px;align-items:center;align-self:flex-start;background:#f1f5f9;border-radius:12px;padding:11px 12px}',
    '.rag-typing span{width:6px;height:6px;border-radius:50%;background:#64748b;display:inline-block;animation:rag-typing-bounce 1.2s infinite ease-in-out}',
    '.rag-typing span:nth-child(2){animation-delay:.15s}',
    '.rag-typing span:nth-child(3){animation-delay:.3s}',
    '@keyframes rag-msg-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}',
    '#rag-widget-body > .rag-msg:last-child{animation:rag-msg-in 200ms ease}',
    '@keyframes rag-fade-in{from{opacity:0}to{opacity:1}}',
    '@keyframes rag-btn-pop{0%{transform:scale(1)}40%{transform:scale(1.12)}100%{transform:scale(1)}}'
  ].join('\n');
  var style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  var btn = document.createElement('button');
  btn.id = 'rag-widget-btn';
  btn.setAttribute('aria-label', 'Open chat');
  btn.classList.add('rag-pulse');
  document.body.appendChild(btn);

  var panel = document.createElement('div');
  panel.id = 'rag-widget-panel';
  panel.innerHTML = '<div id="rag-widget-head">AI Assistant</div>' +
    '<div id="rag-widget-lead" style="display:none">' +
    '<div class="rag-lead-title">Before we start, tell us who you are</div>' +
    '<input id="rag-lead-name" placeholder="Your name" autocomplete="name"/>' +
    '<input id="rag-lead-email" placeholder="Your email" type="email" autocomplete="email"/>' +
    '<div id="rag-lead-error"></div>' +
    '<button id="rag-lead-submit" type="button">Start chatting</button>' +
    '<button id="rag-lead-skip" type="button">Skip for now</button></div>' +
    '<div id="rag-widget-body"></div>' +
    '<div id="rag-widget-suggestions"></div>' +
    '<form id="rag-widget-form"><input id="rag-widget-input" placeholder="Type your message..." autocomplete="off"/><button id="rag-widget-send" type="submit" aria-label="Send">' + SEND_ICON + '</button></form>';
  document.body.appendChild(panel);

  var head = panel.querySelector('#rag-widget-head');
  var sendBtn = panel.querySelector('#rag-widget-send');
  var body = panel.querySelector('#rag-widget-body');

  function hexToRgba(hex, alpha) {
    var n = parseInt(hex.slice(1), 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }

  function setLauncherIcon() {
    if (open) {
      btn.textContent = '✕';
      btn.style.fontSize = '20px';
      return;
    }
    btn.style.fontSize = '24px';
    if (config.icon === 'custom' && config.iconUrl) {
      btn.innerHTML = '';
      var img = document.createElement('img');
      img.src = config.iconUrl;
      img.alt = '';
      btn.appendChild(img);
    } else if (config.icon === 'robot') {
      btn.innerHTML = ROBOT_ICON;
    } else {
      btn.innerHTML = CHAT_ICON;
    }
  }

  // Commands in backticks render as styled <code> pills so they stand
  // out from their description, and bare URLs render as real clickable
  // links. Built with text nodes + elements only (no innerHTML on
  // message content), so streamed or saved text can never inject markup.
  // Unmatched backticks stay literal text. Trailing sentence punctuation
  // (.,;:!?) is kept outside the link.
  var URL_RE = /((?:https?:\/\/|www\.)[^\s<>()\[\]{}"']+)/g;
  function appendTextWithLinks(el, text) {
    var parts = String(text).split(URL_RE);
    parts.forEach(function (part) {
      if (!part) return;
      if (part.indexOf('http://') === 0 || part.indexOf('https://') === 0 || part.indexOf('www.') === 0) {
        var url = part;
        var trailing = '';
        while (url.length && '.,;:!?'.indexOf(url.charAt(url.length - 1)) !== -1) {
          trailing = url.charAt(url.length - 1) + trailing;
          url = url.slice(0, -1);
        }
        if (url) {
          var a = document.createElement('a');
          a.textContent = url;
          a.href = url.indexOf('www.') === 0 ? 'https://' + url : url;
          a.target = '_blank';
          a.rel = 'noopener';
          el.appendChild(a);
        }
        if (trailing) el.appendChild(document.createTextNode(trailing));
      } else {
        el.appendChild(document.createTextNode(part));
      }
    });
  }
  function appendRichInline(el, text) {
    var parts = String(text || '').split(/(`[^`]*`)/g);
    parts.forEach(function (part) {
      if (part.length >= 2 && part.charAt(0) === '`' && part.charAt(part.length - 1) === '`') {
        var c = document.createElement('code');
        c.textContent = part.slice(1, -1);
        el.appendChild(c);
      } else if (part) {
        appendTextWithLinks(el, part);
      }
    });
  }
  // Block structure: consecutive "- " / "• " lines become a real <ul> and
  // consecutive "1. " lines a real <ol>, so wrapped lines hang under the
  // item text (not under the bullet/number) with spacing between items.
  // Other lines become paragraphs. Safe DOM nodes only, no innerHTML.
  function normalizeAnswerPoints(text) {
    var value = String(text || '')
      .replace(/\r\n?/g, '\n')
      .replace(/\s+([\u2022]\s+)/g, '\n$1')
      .replace(/\s+(\d+[.)]\s+)/g, '\n$1')
      .trim();
    if (/^\s*(?:[-*\u2022]|\d+[.)])\s+/m.test(value)) return value;

    // Some model answers arrive as separate indented paragraphs instead
    // of markdown points. Convert those blocks into real bullet points
    // so the widget alignment is always clean and consistent.
    var blocks = value.split(/\n\s*\n/).map(function (block) {
      return block.split('\n').map(function (line) {
        return line.trim();
      }).filter(Boolean).join(' ');
    }).filter(Boolean);
    if (blocks.length < 3) return value;

    var first = blocks[0];
    var hasIntro = first.length <= 70 &&
      (/:$/.test(first) || first.split(/\s+/).length <= 5);
    var intro = hasIntro ? first : '';
    var points = hasIntro ? blocks.slice(1) : blocks;
    if (points.length < 2) return value;
    return (intro ? intro + '\n' : '') + points.map(function (point) {
      return '- ' + point;
    }).join('\n');
  }
  function renderRichText(el, text) {
    el.textContent = '';
    var normalized = normalizeAnswerPoints(text);
    var lines = normalized.split('\n');
    var list = null;      // current <ul>/<ol> being filled
    var listType = null;  // 'ul' | 'ol'
    var lastItem = null;
    var para = [];
    function flushPara() {
      if (!para.length) return;
      var p = document.createElement('p');
      appendRichInline(p, para.join(' '));
      el.appendChild(p);
      para = [];
    }
    function closeList() { list = null; listType = null; lastItem = null; }
    lines.forEach(function (line) {
      var bullet = line.match(/^\s*[-*\u2022]\s+(.*)$/);
      var numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
      var type = bullet ? 'ul' : (numbered ? 'ol' : null);
      if (type) {
        flushPara();
        if (!list || listType !== type) {
          list = document.createElement(type);
          listType = type;
          el.appendChild(list);
        }
        lastItem = document.createElement('li');
        appendRichInline(lastItem, (bullet || numbered)[1]);
        list.appendChild(lastItem);
      } else if (!line.trim()) {
        flushPara();
        closeList();
      } else if (list && lastItem && /^\s{2,}\S/.test(line)) {
        // Indented continuation of the previous item.
        appendRichInline(lastItem, ' ' + line.trim());
      } else {
        closeList();
        para.push(line.trim());
      }
    });
    flushPara();
  }

  function render() {
    body.innerHTML = '';
    messages.forEach(function (m) {
      var d = document.createElement('div');
      d.className = 'rag-msg ' + m.role;
      // Assistant messages get backtick -> <code> pills; user messages
      // stay plain text. During streaming, tokens still append as raw
      // text and this re-render on stream end applies the pills.
      if (m.role === 'assistant') renderRichText(d, m.content);
      else d.textContent = m.content;
      if (m.role === 'user') d.style.background = config.color;
      body.appendChild(d);
    });
    body.scrollTop = body.scrollHeight;
    // Once the visitor has asked something, the suggestion chips go away.
    var hasUserMsg = messages.some(function (m) { return m.role === 'user'; });
    if (hasUserMsg) {
      var suggBox = panel.querySelector('#rag-widget-suggestions');
      if (suggBox) suggBox.innerHTML = '';
    }
    saveMessages();
  }

  // Suggested questions, built from this chatbot's own documents. Shown
  // only while the visitor has not asked anything yet; failures hide
  // silently so the chat always keeps working.
  var suggestionsLoaded = false;
  function renderSuggestions(qs) {
    var box = panel.querySelector('#rag-widget-suggestions');
    if (!box) return;
    box.innerHTML = '';
    (qs || []).slice(0, 4).forEach(function (q) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'rag-sugg';
      b.textContent = q;
      b.addEventListener('click', function () { sendText(q); });
      box.appendChild(b);
    });
  }
  function loadSuggestions() {
    if (suggestionsLoaded) return;
    if (messages.some(function (m) { return m.role === 'user'; })) return;
    suggestionsLoaded = true;
    fetch(apiUrl + '/api/public/agents/' + encodeURIComponent(agentKey) + '/suggested-questions')
      .then(function (r) {
        if (!r.ok) throw new Error('suggestions ' + r.status);
        return r.json();
      })
      .then(function (data) { renderSuggestions((data && data.questions) || []); })
      .catch(function () { /* hide silently */ });
  }

  function applyConfig(data) {
    if (!data) return;
    if (data.title) config.title = data.title;
    if (data.welcome_message) config.welcomeMessage = data.welcome_message;
    if (/^#[0-9a-fA-F]{6}$/.test(data.color || '')) config.color = data.color;
    if (data.position === 'left' || data.position === 'right') config.position = data.position;
    if (data.icon === 'chat' || data.icon === 'robot' || data.icon === 'custom') config.icon = data.icon;
    config.iconUrl = data.icon_url || '';
    if (config.icon === 'custom' && !config.iconUrl) config.icon = 'chat';

    head.textContent = config.title;
    head.style.background = config.color;
    sendBtn.style.background = config.color;
    btn.style.background = config.color;
    btn.style.boxShadow = '0 8px 24px ' + hexToRgba(config.color, 0.4);
    if (config.position === 'left') {
      btn.style.left = '20px';
      btn.style.right = 'auto';
      panel.style.left = '20px';
      panel.style.right = 'auto';
    }
    // Replace the welcome message only while the session is untouched.
    if (messages.length === 1 && messages[0].role === 'assistant') {
      messages[0].content = config.welcomeMessage;
    }
    setLauncherIcon();
    render();
  }

  setLauncherIcon();
  render();

  fetch(apiUrl + '/api/public/widget-config', {
    headers: { 'X-Agent-Key': agentKey }
  })
    .then(function (r) {
      if (!r.ok) throw new Error('widget-config ' + r.status);
      return r.json();
    })
    .then(applyConfig)
    .catch(function () { /* Keep the built-in defaults. */ });

  btn.addEventListener('click', function () {
    open = !open;
    panel.classList.toggle('open', open);
    btn.classList.toggle('rag-pulse', !open);
    setLauncherIcon();
    if (open) {
      btn.style.animation = 'none';
      void btn.offsetWidth;
      btn.style.animation = 'rag-btn-pop 250ms ease';
      loadSuggestions();
      showLeadFormIfNeeded();
    } else {
      // Clear the one-shot pop so the CSS pulse class can take over.
      btn.style.animation = '';
    }
  });

  // Lead capture: ask once for name + email at the top of the panel.
  // Never asked again once submitted or skipped (per agent key).
  var LEAD_KEY = 'rag_widget_lead_' + storeSuffix;
  var LEAD_SKIP_KEY = 'rag_widget_lead_skip_' + storeSuffix;
  function leadDone() { return !!storeGet(LEAD_KEY) || !!storeGet(LEAD_SKIP_KEY); }
  function showLeadFormIfNeeded() {
    var form = panel.querySelector('#rag-widget-lead');
    if (!form) return;
    form.style.display = leadDone() ? 'none' : 'flex';
  }
  panel.querySelector('#rag-lead-submit').addEventListener('click', function () {
    var name = panel.querySelector('#rag-lead-name').value.trim();
    var email = panel.querySelector('#rag-lead-email').value.trim();
    var err = panel.querySelector('#rag-lead-error');
    if (!name) { err.textContent = 'Please enter your name.'; return; }
    var at = email.indexOf('@');
    if (at <= 0 || email.indexOf('.', at) < 0) { err.textContent = 'Please enter a valid email address.'; return; }
    err.textContent = '';
    fetch(apiUrl + '/api/public/leads', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Agent-Key': agentKey },
      body: JSON.stringify({ name: name, email: email })
    })
      .then(function (r) {
        if (!r.ok) throw new Error('lead ' + r.status);
        return r.json();
      })
      .then(function () {
        storeSet(LEAD_KEY, JSON.stringify({ name: name, email: email }));
        showLeadFormIfNeeded();
      })
      .catch(function () { err.textContent = 'Could not save. Please try again.'; });
  });
  panel.querySelector('#rag-lead-skip').addEventListener('click', function () {
    storeSet(LEAD_SKIP_KEY, '1');
    showLeadFormIfNeeded();
  });
  showLeadFormIfNeeded();

  // Streaming chat: tokens arrive as SSE `data: {"token": "..."}` events
  // and a final `data: {"done": true, "conversation_id": ...}` event.
  // onToken fires per token; onDone fires once at the end (or on error).
  function streamChat(text, convId, retried, onToken, onDone) {
    fetch(apiUrl + '/api/public/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Agent-Key': agentKey },
      body: JSON.stringify({ message: text, conversation_id: convId || undefined })
    })
      .then(function (r) {
        if (r.status === 404 && convId && !retried) {
          // Stored conversation is gone server-side: forget it and start fresh.
          conversationId = null;
          storeDel(CONV_KEY);
          streamChat(text, null, true, onToken, onDone);
          return null;
        }
        if (!r.ok) { onDone({ status: r.status, conversation_id: null }); return null; }
        if (!r.body) { onDone({ status: 0, conversation_id: null }); return null; }
        var reader = r.body.getReader();
        var decoder = new TextDecoder();
        var buffer = '';
        var donePayload = null;
        function pump() {
          return reader.read().then(function (res) {
            if (res.done) {
              onDone({ status: 200, conversation_id: donePayload && donePayload.conversation_id });
              return;
            }
            buffer += decoder.decode(res.value, { stream: true });
            var idx;
            while ((idx = buffer.indexOf('\n\n')) !== -1) {
              var rawEvent = buffer.slice(0, idx);
              buffer = buffer.slice(idx + 2);
              var line = rawEvent.split('\n').filter(function (l) { return l.indexOf('data:') === 0; })[0];
              if (!line) continue;
              var data;
              try { data = JSON.parse(line.slice(5).trim()); } catch (e) { continue; }
              if (data.done) donePayload = data;
              else if (typeof data.token === 'string') onToken(data.token);
            }
            return pump();
          });
        }
        return pump();
      })
      .catch(function () {
        onDone({ status: 0, conversation_id: null });
      });
  }

  // Animated typing indicator (three bouncing dots). It is a DOM
  // element only — never part of messages, so it is never saved and
  // never survives a reload. Shown on send, removed on answer or error.
  var typingEl = null;
  function showTyping() {
    hideTyping();
    typingEl = document.createElement('div');
    typingEl.className = 'rag-typing';
    typingEl.setAttribute('aria-label', 'Assistant is typing');
    typingEl.innerHTML = '<span></span><span></span><span></span>';
    body.appendChild(typingEl);
    body.scrollTop = body.scrollHeight;
  }
  function hideTyping() {
    if (typingEl) {
      if (typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
      typingEl = null;
    }
  }

  function sendText(text) {
    text = (text || '').trim();
    if (!text) return;
    messages.push({ role: 'user', content: text });
    render();
    showTyping();
    var gotToken = false;
    var streamMsg = null;
    var streamEl = null;
    streamChat(text, conversationId, false, function (token) {
      if (!gotToken) {
        // First token: typing indicator goes away, the growing answer
        // takes its place.
        gotToken = true;
        hideTyping();
        streamMsg = { role: 'assistant', content: token };
        messages.push(streamMsg);
        render();
        streamEl = body.lastChild;
        return;
      }
      // Append live: update the message and its DOM node directly, so
      // the fade-in animation is not replayed on every token. The
      // streamMsg identity check keeps a newer send from stealing tokens.
      if (messages[messages.length - 1] === streamMsg) {
        streamMsg.content += token;
        if (streamEl && streamEl.parentNode) {
          streamEl.textContent += token;
          body.scrollTop = body.scrollHeight;
        }
      }
    }, function (res) {
      hideTyping();
      if (res.status === 200 && res.conversation_id) {
        conversationId = res.conversation_id;
        storeSet(CONV_KEY, conversationId);
      }
      if (!gotToken) {
        messages.push({ role: 'assistant', content: 'Sorry, the agent is unavailable right now. Please try again later.' });
      }
      render();
    });
  }

  panel.querySelector('#rag-widget-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var input = panel.querySelector('#rag-widget-input');
    var text = input.value.trim();
    if (!text) return;
    input.value = '';
    sendText(text);
  });
})();



