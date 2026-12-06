// Tạo cai-nut-luu-shopee.html từ shopee-anh-video.js. Chạy: node tools/build-nut.js
const fs = require('fs'), path = require('path'), d = __dirname;
const src = fs.readFileSync(path.join(d, 'shopee-anh-video.js'), 'utf8').split('\n').map(s => s.trim()).join('');
const bm = 'javascript:' + src.replace(/%/g, '%25').replace(/#/g, '%23');
const html = fs.readFileSync(path.join(d, 'cai-nut-template.html'), 'utf8')
  .replace('__BOOKMARKLET__', JSON.stringify(bm).replace(/</g, '\\u003c'));
fs.writeFileSync(path.join(d, 'cai-nut-luu-shopee.html'), html);
console.log('OK, độ dài mã nút:', bm.length);
