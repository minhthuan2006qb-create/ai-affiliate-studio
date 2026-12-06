/* Nút "Lưu Shopee": chạy trên trang sản phẩm shopee.vn, lưu link tất cả ảnh + video vào danh sách, xuất CSV. */
(function () {
  var KEY = 'aasShopeeMedia', ID = 'aas-panel';
  if (!/shopee\.vn$/.test(location.hostname)) { alert('Hãy mở một trang sản phẩm trên shopee.vn rồi bấm nút này.'); return; }

  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } }
  function save(d) { localStorage.setItem(KEY, JSON.stringify(d)); }
  function uniq(a) { return a.filter(function (x, i) { return x && a.indexOf(x) === i; }); }

  function ids() {
    var u = decodeURIComponent(location.href);
    var m = u.match(/-i\.(\d+)\.(\d+)/) || u.match(/\/product\/(\d+)\/(\d+)/);
    return m ? { shopId: m[1], itemId: m[2] } : null;
  }

  function name() {
    var og = document.querySelector('meta[property="og:title"]');
    var t = (og && og.content) || document.title || '';
    return t.replace(/\s*\|\s*Shopee.*$/i, '').trim();
  }

  /* Ảnh: chỉ lấy ảnh ở phần đầu trang (bộ ảnh + phân loại), bỏ ảnh đánh giá/gợi ý bên dưới */
  var IMG_RE = /(?:susercontent\.com|cf\.shopee\.vn)\/file\/([^@?"'\s)\/,]+)/g;
  function hashOf(s) {
    var out = [], m; IMG_RE.lastIndex = 0;
    while ((m = IMG_RE.exec(s))) out.push(m[1].replace(/\.(webp|jpe?g|png)$/i, '').replace(/_tn$/, ''));
    return out;
  }
  function images() {
    var limit = Math.max(1100, innerWidth * 1.6), hashes = [];
    document.querySelectorAll('img, picture source, [style*="susercontent"], [style*="cf.shopee"]').forEach(function (el) {
      var r = el.getBoundingClientRect(), top = r.top + scrollY;
      if (top > limit || top < 0) return;
      if (el.tagName === 'IMG' && r.width && r.width < 30) return;          // bỏ icon nhỏ
      var s = [el.getAttribute('src'), el.getAttribute('srcset'), el.getAttribute('style')].join(' ');
      hashes = hashes.concat(hashOf(s));
    });
    return uniq(hashes).map(function (h) { return 'https://down-vn.img.susercontent.com/file/' + h; });
  }

  /* Video: thẻ <video>, các file đã tải (khi video đã phát), và link mp4 trong trang */
  function videos() {
    var v = [];
    document.querySelectorAll('video, video source').forEach(function (el) { v.push(el.currentSrc || el.src); });
    (performance.getEntriesByType('resource') || []).forEach(function (e) { v.push(e.name); });
    var html = document.documentElement.innerHTML.replace(/\\u002F/g, '/').replace(/\\\//g, '/');
    var m, re = /https?:\/\/[^"'\s<>]+?\.mp4\b[^"'\s<>]*/g;
    while ((m = re.exec(html))) v.push(m[0]);
    return uniq(v.filter(function (u) {
      return u && !/^blob:/.test(u) && (/\.mp4(\b|$)/i.test(u) || /vod\.susercontent\.com|cvf\.shopee\.vn/i.test(u));
    }).map(function (u) { return u.replace(/&amp;/g, '&'); }));
  }

  function csv(d) {
    var rows = Object.keys(d).map(function (k) { return d[k]; });
    var maxImg = rows.reduce(function (n, r) { return Math.max(n, r.images.length); }, 0);
    var head = ['itemId', 'shopId', 'Tên sản phẩm', 'Link sản phẩm', 'Video', 'Số ảnh'];
    for (var i = 1; i <= maxImg; i++) head.push('Ảnh ' + i);
    var q = function (s) { return '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"'; };
    var lines = [head.map(q).join(',')].concat(rows.map(function (r) {
      var c = [r.itemId, r.shopId, r.name, r.url, r.videos.join('\n'), r.images.length];
      for (var i = 0; i < maxImg; i++) c.push(r.images[i] || '');
      return c.map(q).join(',');
    }));
    return '﻿' + lines.join('\r\n');
  }

  function download(blob, file) {
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = file;
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
  }

  function capture() {
    var id = ids(), d = load();
    if (!id) return { error: 'Trang này không phải trang sản phẩm Shopee.' };
    var old = d[id.itemId] || { images: [], videos: [] };
    var rec = {
      itemId: id.itemId, shopId: id.shopId, name: name(),
      url: 'https://shopee.vn/product/' + id.shopId + '/' + id.itemId,
      images: uniq(old.images.concat(images())), videos: uniq(old.videos.concat(videos())),
      savedAt: new Date().toISOString()
    };
    d[id.itemId] = rec; save(d);
    return rec;
  }

  function render(msg) {
    var p = document.getElementById(ID);
    if (!p) {
      p = document.createElement('div'); p.id = ID;
      p.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;width:300px;max-width:92vw;background:#0b1220;color:#eef4ff;' +
        'font:13px/1.45 system-ui,sans-serif;border-radius:14px;padding:14px;box-shadow:0 10px 30px #0008;border:1px solid #293950';
      document.body.appendChild(p);
    }
    var n = Object.keys(load()).length;
    var b = 'border:0;border-radius:9px;padding:8px 10px;margin:4px 4px 0 0;font:inherit;font-weight:700;cursor:pointer;';
    p.innerHTML = '<div style="font-weight:800;font-size:14px;margin-bottom:6px">📥 Lưu ảnh/video Shopee</div>' +
      '<div style="margin-bottom:8px">' + msg + '</div>' +
      '<div style="color:#9fb0c7;margin-bottom:6px">Danh sách đang có: <b style="color:#70e1b5">' + n + '</b> sản phẩm</div>' +
      '<button data-a="again" style="' + b + 'background:#70e1b5;color:#08151a">Lưu lại trang này</button>' +
      '<button data-a="csv" style="' + b + 'background:#9bb7ff;color:#08151a">Xuất file CSV</button>' +
      '<button data-a="dl" style="' + b + 'background:#18263a;color:#eef4ff">Tải ảnh SP này</button>' +
      '<button data-a="clear" style="' + b + 'background:#18263a;color:#ff9c9c">Xóa danh sách</button>' +
      '<button data-a="close" style="' + b + 'background:#18263a;color:#eef4ff">Đóng</button>';
    p.onclick = function (e) {
      var a = e.target.getAttribute('data-a'); if (!a) return;
      if (a === 'close') p.remove();
      if (a === 'again') run();
      if (a === 'csv') {
        if (!n) return alert('Danh sách đang trống.');
        download(new Blob([csv(load())], { type: 'text/csv;charset=utf-8' }), 'shopee-anh-video-' + new Date().toISOString().slice(0, 10) + '.csv');
      }
      if (a === 'clear' && confirm('Xóa toàn bộ ' + n + ' sản phẩm đã lưu?')) { save({}); render('Đã xóa danh sách.'); }
      if (a === 'dl') dlImages();
    };
  }

  function dlImages() {
    var id = ids(), r = id && load()[id.itemId];
    if (!r || !r.images.length) return alert('Chưa có ảnh cho sản phẩm này.');
    var ok = 0, fail = 0;
    r.images.forEach(function (u, i) {
      setTimeout(function () {
        fetch(u).then(function (res) { if (!res.ok) throw 0; return res.blob(); })
          .then(function (bl) { ok++; download(bl, r.itemId + '_anh' + (i + 1) + '.jpg'); })
          .catch(function () { fail++; if (fail === 1) alert('Trình duyệt chặn tải tự động. Hãy dùng file CSV (có link ảnh) thay thế.'); });
      }, i * 400);
    });
  }

  function run() {
    var r = capture();
    if (r.error) return render('<span style="color:#ff9c9c">' + r.error + '</span>');
    var tip = r.videos.length ? '' :
      '<div style="color:#e9c46a;margin-top:6px">Chưa thấy video. Nếu sản phẩm có video: bấm cho video <b>phát 2 giây</b> rồi bấm "Lưu lại trang này".</div>';
    render('✅ <b>' + r.name.slice(0, 60) + '</b><br>🖼️ ' + r.images.length + ' ảnh · 🎬 ' + r.videos.length + ' video' + tip +
      '<div style="color:#9fb0c7;margin-top:6px">Thiếu ảnh? Bấm mũi tên ở dải ảnh nhỏ cho hiện hết rồi lưu lại.</div>');
  }

  run();
})();
