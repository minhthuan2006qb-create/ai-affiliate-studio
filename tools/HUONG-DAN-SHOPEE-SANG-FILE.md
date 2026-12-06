# Lấy hàng loạt sản phẩm Shopee vào file cho Muse

Muse không tự mở được link Shopee, nên ta làm thêm một bước: **Google Sheet tự lấy thông tin và link affiliate**.
Sau đó bạn chỉ việc copy ô "Mô tả cho Muse" (hoặc tải file CSV) đưa cho Muse.

## Bước 0: Xin quyền Open API (làm 1 lần)
1. Vào **affiliate.shopee.vn** → đăng nhập tài khoản affiliate.
2. Tìm mục **Open API** → đăng ký và lấy **AppID** và **Secret**.
   (Nếu chưa thấy mục này, tài khoản có thể cần được Shopee duyệt, hãy gửi yêu cầu trong trang affiliate.)

## Bước 1: Cài script vào Google Sheet (làm 1 lần, khoảng 3 phút)
1. Tạo Google Sheet mới → menu **Tiện ích mở rộng → Apps Script**.
2. Xóa hết code có sẵn, dán toàn bộ nội dung file `shopee-sang-file.gs` vào → bấm **Lưu**.
3. Quay lại Sheet, tải lại trang (F5). Trên thanh menu sẽ có **🛒 Shopee Affiliate**.
4. Chọn **1. Cài đặt AppID / Secret** → Google hỏi cấp quyền → bấm *Cho phép* → nhập AppID, Secret.

## Bước 2: Dùng hằng ngày
**Cách A: đã có sẵn link sản phẩm**
- Dán bao nhiêu link cũng được vào **cột A trang `SanPham`**, mỗi dòng một link (link dài hay link rút gọn `s.shopee.vn` đều được).
- Menu → **2. Lấy thông tin từ link**. Các cột tên, giá, đã bán, sao, ảnh, % hoa hồng, **LINK AFFILIATE** và **Mô tả cho Muse** sẽ tự điền.
- Nếu nhiều link quá mà chưa chạy xong, chạy lại menu số 2: script bỏ qua các dòng đã "OK".

**Cách B: chưa có link, muốn tìm sản phẩm bán chạy**
- Trang `TimKiem`: gõ từ khóa ở ô **B1** (ví dụ `quạt mini`), số sản phẩm ở ô **D1** (ví dụ 30).
- Menu → **3. Tìm sản phẩm theo từ khóa** → script ra danh sách sắp theo bán chạy, có link affiliate sẵn.

## Bước 3: Đưa cho Muse
- Từng video: copy ô **Mô tả cho Muse** dán vào Muse (đã có tên, giá, đã bán, link ảnh, link mua).
- Hàng loạt: **Tệp → Tải xuống → CSV** rồi tải file đó lên Muse (nếu Muse nhận file), hoặc dán cả cột.
- Link ở cột **LINK AFFILIATE** là link đã gắn mã của bạn: dán vào bài đăng hoặc bình luận ghim.

## Lỗi thường gặp
| Trạng thái | Cách xử lý |
|---|---|
| `Chưa cài AppID/Secret` | Chạy menu số 1 |
| `Invalid Signature` / lỗi xác thực | Kiểm tra lại AppID/Secret, nhập lại ở menu số 1 |
| `Sản phẩm không có trong chương trình affiliate` | Sản phẩm này không trả hoa hồng, nên chọn sản phẩm khác |
| `Không đọc được link` | Mở link trên trình duyệt, copy link đầy đủ trên thanh địa chỉ rồi dán lại |

## Lấy TẤT CẢ ảnh và video sản phẩm
API chỉ trả về 1 ảnh chính. Muốn lấy toàn bộ ảnh và video, dùng nút **📥 Lưu Shopee**:
1. Mở `cai-nut-luu-shopee.html` bằng Chrome, kéo nút lên thanh dấu trang.
2. Mở trang sản phẩm Shopee → bấm nút → bấm **Xuất file CSV** khi đã lưu đủ sản phẩm.
3. Trong Google Sheet: Tệp → Nhập → chèn trang mới, đặt tên `AnhVideo` → menu **4. Ghép ảnh/video**.

Sửa mã nút trong `shopee-anh-video.js`, sau đó chạy `node tools/build-nut.js` để tạo lại trang cài đặt.
