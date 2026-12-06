/**
 * SHOPEE AFFILIATE → GOOGLE SHEET (làm hàng loạt cho Muse)
 * --------------------------------------------------------
 * Dán link Shopee vào cột A (hoặc gõ từ khóa ở trang "TimKiem"),
 * script tự điền: tên, giá, đã bán, đánh giá, ảnh, hoa hồng,
 * LINK AFFILIATE và một ô "Mô tả cho Muse" để dán thẳng vào Muse.
 *
 * Dùng Shopee Affiliate Open API (chính thức). Cần AppID + Secret
 * lấy tại affiliate.shopee.vn → Open API.
 */

var API_URL = 'https://open-api.affiliate.shopee.vn/graphql';
var SHEET_LINK = 'SanPham';
var SHEET_SEARCH = 'TimKiem';
var HEADERS = ['Link Shopee (dán vào đây)', 'Tên sản phẩm', 'Giá (đ)', 'Giảm giá (%)', 'Đã bán',
  'Đánh giá', 'Shop', '% Hoa hồng', 'Hoa hồng (đ)', 'Link ảnh', 'LINK AFFILIATE', 'Mô tả cho Muse', 'Trạng thái'];

function onOpen() {
  SpreadsheetApp.getUi().createMenu('🛒 Shopee Affiliate')
    .addItem('1. Cài đặt AppID / Secret', 'caiDat')
    .addItem('2. Lấy thông tin từ link (trang SanPham)', 'layTuLink')
    .addItem('3. Tìm sản phẩm theo từ khóa (trang TimKiem)', 'timTheoTuKhoa')
    .addItem('4. Ghép ảnh/video từ file CSV (trang AnhVideo)', 'ghepAnhVideo')
    .addSeparator()
    .addItem('Tạo lại các trang mẫu', 'taoTrangMau')
    .addToUi();
}

function caiDat() {
  var ui = SpreadsheetApp.getUi();
  var a = ui.prompt('AppID Shopee Affiliate', 'Lấy ở affiliate.shopee.vn → Open API', ui.ButtonSet.OK_CANCEL);
  if (a.getSelectedButton() !== ui.Button.OK) return;
  var s = ui.prompt('Secret (mật khẩu API)', 'Chỉ lưu trong tài khoản Google của bạn', ui.ButtonSet.OK_CANCEL);
  if (s.getSelectedButton() !== ui.Button.OK) return;
  PropertiesService.getUserProperties().setProperties({
    SHOPEE_APP_ID: a.getResponseText().trim(),
    SHOPEE_SECRET: s.getResponseText().trim()
  });
  taoTrangMau();
  ui.alert('Đã lưu. Giờ dán link Shopee vào cột A trang "SanPham" rồi chọn menu số 2.');
}

function taoTrangMau() {
  var ss = SpreadsheetApp.getActive();
  [SHEET_LINK, SHEET_SEARCH].forEach(function (name) {
    var sh = ss.getSheetByName(name) || ss.insertSheet(name);
    if (name === SHEET_SEARCH) {
      sh.getRange('A1:D1').setValues([['Từ khóa:', 'quạt mini', 'Số sản phẩm:', 20]]);
      sh.getRange(2, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold');
      sh.setFrozenRows(2);
    } else {
      sh.getRange(1, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold');
      sh.setFrozenRows(1);
    }
  });
}

/* ---------- Gọi API có chữ ký ---------- */
function goiApi(query, variables) {
  var p = PropertiesService.getUserProperties();
  var appId = p.getProperty('SHOPEE_APP_ID'), secret = p.getProperty('SHOPEE_SECRET');
  if (!appId || !secret) throw new Error('Chưa cài AppID/Secret (menu số 1).');
  var payload = JSON.stringify({ query: query, variables: variables || {} });
  var ts = Math.floor(Date.now() / 1000);
  var sig = sha256Hex(appId + ts + payload + secret);
  var res = UrlFetchApp.fetch(API_URL, {
    method: 'post',
    contentType: 'application/json',
    payload: payload,
    headers: { Authorization: 'SHA256 Credential=' + appId + ', Timestamp=' + ts + ', Signature=' + sig },
    muteHttpExceptions: true
  });
  var json = JSON.parse(res.getContentText());
  if (json.errors && json.errors.length) throw new Error(json.errors[0].message);
  return json.data;
}

function sha256Hex(s) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, s, Utilities.Charset.UTF_8)
    .map(function (b) { return ('0' + (b & 0xff).toString(16)).slice(-2); }).join('');
}

var FIELDS = 'itemId shopId productName shopName price priceMin priceMax priceDiscountRate sales ratingStar ' +
  'imageUrl commissionRate commission productLink offerLink';

function timSanPham(vars) {
  var q = 'query($keyword:String,$shopId:Int64,$itemId:Int64,$sortType:Int,$page:Int,$limit:Int){' +
    'productOfferV2(keyword:$keyword,shopId:$shopId,itemId:$itemId,sortType:$sortType,page:$page,limit:$limit){' +
    'nodes{' + FIELDS + '} pageInfo{hasNextPage}}}';
  return goiApi(q, vars).productOfferV2;
}

/* ---------- Đọc itemId/shopId từ mọi kiểu link ---------- */
function tachId(url) {
  url = String(url).trim();
  if (/^https?:\/\/(s\.shopee\.vn|shp\.ee|vn\.shp\.ee)\//i.test(url)) url = moRongLinkNgan(url);
  var m = url.match(/-i\.(\d+)\.(\d+)/) || url.match(/\/product\/(\d+)\/(\d+)/) || url.match(/\/(\d{5,})\/(\d{5,})(?:[/?#]|$)/);
  return m ? { shopId: m[1], itemId: m[2] } : null;
}

function moRongLinkNgan(url) {
  for (var i = 0; i < 5; i++) {
    var r = UrlFetchApp.fetch(url, { followRedirects: false, muteHttpExceptions: true });
    var loc = r.getHeaders()['Location'] || r.getHeaders()['location'];
    if (!loc) break;
    url = loc;
    if (/shopee\.vn\/.*(-i\.\d+\.\d+|\/product\/)/.test(url)) break;
  }
  return decodeURIComponent(url);
}

/* ---------- Xuất 1 dòng ---------- */
function dongDuLieu(n) {
  var gia = Number(n.priceMin || n.price || 0);
  var giaText = gia.toLocaleString('vi-VN') + 'đ';
  var hh = n.commissionRate ? (Number(n.commissionRate) * 100).toFixed(1) : '';
  var sao = n.ratingStar ? Number(n.ratingStar).toFixed(1) : '';
  var muse = 'Sản phẩm: ' + n.productName + '\n' +
    'Giá: ' + giaText + (n.priceDiscountRate ? ' (đang giảm ' + n.priceDiscountRate + '%)' : '') + '\n' +
    'Đã bán: ' + (n.sales || 0) + (sao ? ' · Đánh giá ' + sao + '/5' : '') + '\n' +
    'Shop: ' + (n.shopName || '') + '\n' +
    'Ảnh sản phẩm: ' + (n.imageUrl || '') + '\n' +
    'Link mua (gắn vào bài đăng/comment): ' + n.offerLink;
  return [n.productName, gia, n.priceDiscountRate || '', n.sales || 0, sao, n.shopName || '', hh,
    n.commission || '', n.imageUrl || '', n.offerLink || '', muse];
}

/* ---------- Menu 2: từ link ---------- */
function layTuLink() {
  var sh = SpreadsheetApp.getActive().getSheetByName(SHEET_LINK);
  if (!sh) { taoTrangMau(); sh = SpreadsheetApp.getActive().getSheetByName(SHEET_LINK); }
  var last = sh.getLastRow();
  if (last < 2) { SpreadsheetApp.getUi().alert('Dán link Shopee vào cột A, từ dòng 2.'); return; }
  var rows = sh.getRange(2, 1, last - 1, HEADERS.length).getValues();
  var start = Date.now(), done = 0;
  for (var i = 0; i < rows.length; i++) {
    var link = rows[i][0], status = rows[i][HEADERS.length - 1];
    if (!link || status === 'OK') continue;                 // bỏ qua dòng trống / đã xong
    if (Date.now() - start > 5 * 60 * 1000) break;          // giới hạn 6 phút của Google
    var out;
    try {
      var id = tachId(link);
      if (!id) throw new Error('Không đọc được link');
      var nodes = timSanPham({ shopId: id.shopId, itemId: id.itemId, limit: 1 }).nodes;
      if (!nodes || !nodes.length) throw new Error('Sản phẩm không có trong chương trình affiliate');
      out = dongDuLieu(nodes[0]).concat(['OK']);
    } catch (e) {
      out = rows[i].slice(1, HEADERS.length - 1).concat(['Lỗi: ' + e.message]);
    }
    sh.getRange(i + 2, 2, 1, HEADERS.length - 1).setValues([out]);
    done++;
    Utilities.sleep(300);
  }
  SpreadsheetApp.getActive().toast('Xong ' + done + ' dòng. Còn dòng chưa xong thì chạy lại menu số 2.');
}

/* ---------- Menu 3: theo từ khóa ---------- */
function timTheoTuKhoa() {
  var sh = SpreadsheetApp.getActive().getSheetByName(SHEET_SEARCH);
  if (!sh) { taoTrangMau(); sh = SpreadsheetApp.getActive().getSheetByName(SHEET_SEARCH); }
  var kw = String(sh.getRange('B1').getValue()).trim();
  var want = Math.min(Number(sh.getRange('D1').getValue()) || 20, 500);
  if (!kw) { SpreadsheetApp.getUi().alert('Gõ từ khóa vào ô B1.'); return; }
  var out = [], page = 1;
  while (out.length < want) {
    var r = timSanPham({ keyword: kw, sortType: 2, page: page, limit: 50 }); // 2 = bán chạy nhất
    (r.nodes || []).forEach(function (n) {
      if (out.length < want) out.push([n.productLink].concat(dongDuLieu(n), ['OK']));
    });
    if (!r.pageInfo || !r.pageInfo.hasNextPage) break;
    page++;
    Utilities.sleep(300);
  }
  if (sh.getLastRow() > 2) sh.getRange(3, 1, sh.getLastRow() - 2, HEADERS.length).clearContent();
  if (out.length) sh.getRange(3, 1, out.length, HEADERS.length).setValues(out);
  SpreadsheetApp.getActive().toast('Đã lấy ' + out.length + ' sản phẩm cho "' + kw + '".');
}

/* ---------- Menu 4: ghép ảnh/video từ nút "Lưu Shopee" ----------
 * Tệp → Nhập → tải file CSV lên → "Chèn trang tính mới", đổi tên trang thành AnhVideo.
 * Script thêm cột "Video" và "Tất cả ảnh" vào trang SanPham, khớp theo mã sản phẩm. */
function ghepAnhVideo() {
  var ss = SpreadsheetApp.getActive();
  var src = ss.getSheetByName('AnhVideo'), sh = ss.getSheetByName(SHEET_LINK);
  if (!src) { SpreadsheetApp.getUi().alert('Chưa có trang "AnhVideo". Tệp → Nhập → tải file CSV lên → Chèn trang tính mới, rồi đổi tên trang thành AnhVideo.'); return; }
  var data = src.getDataRange().getValues(), head = data[0], map = {};
  var cVideo = head.indexOf('Video'), cFirst = head.indexOf('Ảnh 1');
  for (var r = 1; r < data.length; r++) {
    map[String(data[r][0])] = {
      video: data[r][cVideo] || '',
      imgs: data[r].slice(cFirst).filter(String).join('\n')
    };
  }
  var colV = HEADERS.length + 1, colI = HEADERS.length + 2;
  sh.getRange(1, colV, 1, 2).setValues([['Video', 'Tất cả ảnh']]).setFontWeight('bold');
  var last = sh.getLastRow(), hit = 0;
  if (last < 2) return;
  var links = sh.getRange(2, 1, last - 1, 1).getValues();
  var out = links.map(function (row) {
    var id = row[0] ? tachId(row[0]) : null, m = id && map[id.itemId];
    if (m) hit++;
    return m ? [m.video, m.imgs] : ['', ''];
  });
  sh.getRange(2, colV, out.length, 2).setValues(out);
  ss.toast('Đã ghép ảnh/video cho ' + hit + ' sản phẩm.');
}
