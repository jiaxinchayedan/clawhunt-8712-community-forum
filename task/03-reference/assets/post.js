/* 苔檐羽讯 · 四页共用的行为脚本（手写，无第三方库）。
   数据来自 assets/threads.js（由 tools/gen_threads.py 依 02-inputs/threads.csv 生成）。
   「我的帖子」用 localStorage 持久化，键名 taiyan.myPosts.v1；楼层引用回复只在当前页面内追加，不写盘。 */
(function () {
  'use strict';

  var DATA = window.THREADS_DATA || { threads: [], boards: [], tags: [] };
  var STORE_KEY = 'taiyan.myPosts.v1';
  var MAX_TAGS = 3;

  function el(tag, attrs, kids) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        var value = attrs[key];
        if (value === null || value === undefined || value === false) { return; }
        if (key === 'class') { node.className = value; }
        else if (key === 'text') { node.textContent = value; }
        else if (key === 'hidden') { node.hidden = !!value; }
        else { node.setAttribute(key, value === true ? '' : String(value)); }
      });
    }
    (kids || []).forEach(function (kid) {
      if (kid === null || kid === undefined) { return; }
      node.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
    });
    return node;
  }

  function byId(id) { return document.getElementById(id); }

  function findThread(id) {
    for (var i = 0; i < DATA.threads.length; i++) {
      if (DATA.threads[i].thread_id === id) { return DATA.threads[i]; }
    }
    return null;
  }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function nowText() {
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) +
      ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
  }

  function excerpt(text, size) {
    return text.length > size ? text.slice(0, size) + '…' : text;
  }

  function tagList(tags, cls) {
    return el('ul', { 'class': cls || 'tag-list' }, (tags || []).map(function (tag) {
      return el('li', { 'class': 'tag', text: tag });
    }));
  }

  function readPosts() {
    try {
      var raw = window.localStorage.getItem(STORE_KEY);
      if (!raw) { return []; }
      var list = JSON.parse(raw);
      if (!Array.isArray(list)) { return []; }
      return list.filter(function (item) {
        return item && typeof item.title === 'string' && typeof item.body === 'string';
      });
    } catch (err) {
      return [];
    }
  }

  function writePosts(list) {
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify(list));
      return true;
    } catch (err) {
      return false;
    }
  }

  function showError(node, text) {
    node.textContent = text;
    node.hidden = false;
  }

  function clearError(node) {
    node.textContent = '';
    node.hidden = true;
  }

  /* ------------------------------------------------------------ 版块列表 */
  function initIndex() {
    var boardList = byId('board-list');
    var tagFilter = byId('tag-filter');
    var listEl = byId('thread-list');
    var countEl = byId('list-count');
    var state = { board: '', tag: '' };

    function readState() {
      try {
        var params = new URLSearchParams(window.location.search);
        var board = params.get('board') || '';
        var tag = params.get('tag') || '';
        if (board && DATA.boards.indexOf(board) === -1) { board = ''; }
        if (tag && DATA.tags.indexOf(tag) === -1) { tag = ''; }
        state.board = board;
        state.tag = tag;
      } catch (err) {
        state.board = '';
        state.tag = '';
      }
    }

    function writeState() {
      try {
        var params = new URLSearchParams();
        if (state.board) { params.set('board', state.board); }
        if (state.tag) { params.set('tag', state.tag); }
        var query = params.toString();
        window.history.replaceState(null, '', query ? '?' + query : window.location.pathname);
      } catch (err) {
        /* file:// 下个别环境不允许改地址栏，筛选本身不受影响 */
      }
    }

    var boardButtons = [];
    var tagButtons = [];

    function buildBoardButtons() {
      var items = [{ board: '', label: '全部', count: DATA.threads.length }];
      DATA.boards.forEach(function (board) {
        items.push({
          board: board,
          label: board,
          count: DATA.threads.filter(function (t) { return t.board === board; }).length
        });
      });
      items.forEach(function (item) {
        var button = el('button', {
          type: 'button',
          'class': 'board-item',
          'data-board': item.board,
          'aria-pressed': 'false'
        }, [
          el('span', { 'class': 'board-name', text: item.label }),
          el('span', { 'class': 'board-count', text: String(item.count) })
        ]);
        button.addEventListener('click', function () {
          state.board = item.board;
          render();
        });
        boardButtons.push({ button: button, board: item.board });
        boardList.appendChild(el('li', null, [button]));
      });
    }

    function buildTagButtons() {
      var items = [{ tag: '', label: '全部标签' }];
      DATA.tags.forEach(function (tag) { items.push({ tag: tag, label: tag }); });
      items.forEach(function (item) {
        var button = el('button', {
          type: 'button',
          'class': 'tag-chip',
          'data-tag': item.tag,
          'aria-pressed': 'false'
        }, [el('span', { text: item.label })]);
        button.addEventListener('click', function () {
          state.tag = item.tag;
          render();
        });
        tagButtons.push({ button: button, tag: item.tag });
        tagFilter.appendChild(el('li', null, [button]));
      });
    }

    function card(thread) {
      var meta = el('p', { 'class': 'meta card-meta' }, [
        el('span', { 'class': 'card-board', text: thread.board }),
        ' · ',
        el('span', { 'class': 'card-author', text: thread.author }),
        ' · ',
        el('span', { 'class': 'card-time', text: thread.posted_at }),
        ' · ',
        el('span', { 'class': 'card-floors', text: thread.floor_count + ' 层' })
      ]);
      var body = el('div', { 'class': 'card-body' }, [
        el('h2', { 'class': 'card-title', text: thread.title }),
        meta,
        tagList(thread.tags, 'tag-list card-tags')
      ]);
      var link = el('a', {
        'class': 'card-link',
        href: 'thread.html?id=' + encodeURIComponent(thread.thread_id)
      }, [
        el('img', {
          'class': 'card-image',
          src: thread.image,
          alt: thread.thread_id + ' ' + thread.board + ' 主题配图',
          width: '320',
          height: '200'
        }),
        body
      ]);
      return el('li', { 'class': 'thread-card', 'data-thread-id': thread.thread_id }, [link]);
    }

    function render() {
      boardButtons.forEach(function (item) {
        item.button.setAttribute('aria-pressed', String(item.board === state.board));
      });
      tagButtons.forEach(function (item) {
        item.button.setAttribute('aria-pressed', String(item.tag === state.tag));
      });
      var rows = DATA.threads.filter(function (thread) {
        var boardOk = !state.board || thread.board === state.board;
        var tagOk = !state.tag || thread.tags.indexOf(state.tag) !== -1;
        return boardOk && tagOk;
      });
      listEl.textContent = '';
      rows.forEach(function (thread) { listEl.appendChild(card(thread)); });
      var text = '共 ' + rows.length + ' 个主题';
      if (state.board) { text += ' · 版块：' + state.board; }
      if (state.tag) { text += ' · 标签：' + state.tag; }
      countEl.textContent = text;
      writeState();
    }

    buildBoardButtons();
    buildTagButtons();
    readState();
    render();
  }

  /* ------------------------------------------------------------ 帖子详情 */
  function initThread() {
    var params;
    try { params = new URLSearchParams(window.location.search); } catch (err) { params = null; }
    var wanted = params ? params.get('id') : null;
    var thread = wanted ? findThread(wanted) : null;
    var notice = byId('thread-notice');
    if (!thread) {
      thread = DATA.threads[0];
      notice.hidden = false;
      notice.textContent = wanted
        ? '未找到主题 ' + wanted + '，已显示第一个主题。'
        : '未指定主题编号，已显示第一个主题。';
    }

    byId('crumb-board').textContent = thread.board;
    byId('crumb-id').textContent = thread.thread_id;
    byId('thread-title').textContent = thread.title;
    byId('thread-board').textContent = thread.board;
    byId('thread-author').textContent = thread.author;
    byId('thread-time').textContent = thread.posted_at;
    var tagsEl = byId('thread-tags');
    tagsEl.textContent = '';
    thread.tags.forEach(function (tag) {
      tagsEl.appendChild(el('li', { 'class': 'tag', text: tag }));
    });
    var floorsEl = byId('floor-list');
    var floorsCount = byId('thread-floors');
    var quoteBox = byId('quote-box');
    var quoteText = byId('quote-text');
    var replyForm = byId('reply-form');
    var replyError = byId('reply-error');
    var quoteState = null;

    function quoteLine(floor) {
      return '引用 ' + floor.floor + ' 楼 · ' + floor.author + '：' + excerpt(floor.body, 40);
    }

    function floorNode(floor, withQuoteButton) {
      var head = el('div', { 'class': 'floor-head' }, [
        el('span', { 'class': 'floor-no', text: floor.floor + ' 楼' }),
        el('span', { 'class': 'floor-author', text: floor.author }),
        el('span', { 'class': 'floor-time', text: floor.posted_at })
      ]);
      if (withQuoteButton) {
        head.appendChild(el('button', {
          type: 'button',
          'class': 'btn-quote',
          'data-floor': String(floor.floor),
          text: '引用'
        }));
      }
      var kids = [head];
      if (floor.quote) {
        kids.push(el('blockquote', { 'class': 'floor-quote', text: floor.quote }));
      }
      kids.push(el('p', { 'class': 'floor-body', text: floor.body }));
      return el('li', { 'class': 'floor', 'data-floor': String(floor.floor) }, kids);
    }

    function renderFloors() {
      floorsEl.textContent = '';
      thread.floors.forEach(function (floor) { floorsEl.appendChild(floorNode(floor, true)); });
      floorsCount.textContent = thread.floors.length + ' 层';
    }

    function setQuote(floor) {
      quoteState = floor;
      quoteText.textContent = quoteLine(floor);
      quoteBox.hidden = false;
      byId('reply-body').focus();
    }

    function clearQuote() {
      quoteState = null;
      quoteText.textContent = '';
      quoteBox.hidden = true;
    }

    floorsEl.addEventListener('click', function (event) {
      var target = event.target;
      var button = target && target.closest ? target.closest('.btn-quote') : null;
      if (!button) { return; }
      var number = parseInt(button.getAttribute('data-floor'), 10);
      var floor = null;
      for (var i = 0; i < thread.floors.length; i++) {
        if (thread.floors[i].floor === number) { floor = thread.floors[i]; }
      }
      if (floor) { setQuote(floor); }
    });

    byId('quote-cancel').addEventListener('click', function () { clearQuote(); });

    replyForm.addEventListener('submit', function (event) {
      event.preventDefault();
      var body = byId('reply-body').value.trim();
      if (!body) {
        showError(replyError, '请先填写回复正文。');
        return;
      }
      clearError(replyError);
      var floor = {
        floor: thread.floors.length + 1,
        author: '我',
        posted_at: nowText(),
        body: body,
        quote: quoteState ? quoteLine(quoteState) : ''
      };
      thread.floors.push(floor);
      floorsEl.appendChild(floorNode(floor, true));
      floorsCount.textContent = thread.floors.length + ' 层';
      byId('reply-body').value = '';
      clearQuote();
    });

    renderFloors();
  }

  /* ------------------------------------------------------------ 发帖表单 */
  function initCompose() {
    var form = byId('compose-form');
    var boardSelect = byId('post-board');
    var tagBox = byId('post-tags');
    var tagCount = byId('tag-count');
    var errorEl = byId('compose-error');

    DATA.boards.forEach(function (board) {
      boardSelect.appendChild(el('option', { value: board, text: board }));
    });

    DATA.tags.forEach(function (tag, index) {
      var input = el('input', { type: 'checkbox', name: 'tags', value: tag, id: 'post-tag-' + index });
      var label = el('label', { 'class': 'tag-chip', 'for': 'post-tag-' + index }, [
        input,
        el('span', { text: tag })
      ]);
      tagBox.appendChild(el('li', null, [label]));
    });

    function selectedTags() {
      var boxes = tagBox.querySelectorAll('input[type="checkbox"]');
      var picked = [];
      for (var i = 0; i < boxes.length; i++) {
        if (boxes[i].checked) { picked.push(boxes[i].value); }
      }
      return picked;
    }

    function refreshCount() {
      var count = selectedTags().length;
      tagCount.textContent = '已选 ' + count + ' / ' + MAX_TAGS;
      if (count > MAX_TAGS) { tagCount.classList.add('over'); } else { tagCount.classList.remove('over'); }
    }

    tagBox.addEventListener('change', refreshCount);

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var title = byId('post-title').value.trim();
      var body = byId('post-body').value.trim();
      var board = boardSelect.value;
      var tags = selectedTags();
      var problems = [];
      if (!title) { problems.push('请填写标题'); }
      if (!body) { problems.push('请填写正文'); }
      if (!board) { problems.push('请选择版块'); }
      if (tags.length === 0) {
        problems.push('请至少选择 1 个标签');
      } else if (tags.length > MAX_TAGS) {
        problems.push('标签最多 ' + MAX_TAGS + ' 个，当前已选 ' + tags.length + ' 个');
      }
      if (problems.length) {
        showError(errorEl, problems.join('；') + '。');
        return;
      }
      clearError(errorEl);
      var posts = readPosts();
      posts.unshift({
        id: 'p' + (posts.length + 1) + '-' + new Date().getTime(),
        title: title,
        board: board,
        tags: tags,
        body: body,
        created_at: nowText()
      });
      if (!writePosts(posts)) {
        showError(errorEl, '本地存储不可用，帖子没有保存。');
        return;
      }
      window.location.href = 'mine.html';
    });

    refreshCount();
  }

  /* ------------------------------------------------------------ 我的帖子 */
  function initMine() {
    var listEl = byId('mine-list');
    var countEl = byId('mine-count');
    var emptyEl = byId('mine-empty');
    var posts = readPosts();
    countEl.textContent = '共 ' + posts.length + ' 篇';
    if (!posts.length) {
      emptyEl.hidden = false;
      return;
    }
    posts.forEach(function (post) {
      listEl.appendChild(el('li', { 'class': 'mine-item', 'data-post-id': String(post.id || '') }, [
        el('h2', { 'class': 'card-title', text: post.title }),
        el('p', { 'class': 'meta mine-meta' }, [
          el('span', { 'class': 'mine-board', text: post.board || '' }),
          ' · ',
          el('span', { 'class': 'mine-time', text: post.created_at || '' })
        ]),
        tagList(post.tags, 'tag-list mine-tags'),
        el('p', { 'class': 'mine-body', text: post.body })
      ]));
    });
  }

  var page = document.body.getAttribute('data-page');
  if (page === 'index') { initIndex(); }
  else if (page === 'thread') { initThread(); }
  else if (page === 'compose') { initCompose(); }
  else if (page === 'mine') { initMine(); }
})();
