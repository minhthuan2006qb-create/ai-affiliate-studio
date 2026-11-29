# Xưởng video haphoido.vn: công cụ edit

Các script này nằm ở nhánh `videos` của kho `minhthuan2006qb-create/ai-affiliate-studio`.
Video đã edit cũng nằm ở nhánh này, trong thư mục `videos/`. Link công khai để Buffer tải về có dạng:
`https://raw.githubusercontent.com/minhthuan2006qb-create/ai-affiliate-studio/videos/videos/<tên file>`

## Bắt đầu ở một chat mới
1. Gắn kho bằng add_repo (quyền push), rồi clone nhánh videos:
   `git clone --depth 1 -b videos https://github.com/minhthuan2006qb-create/ai-affiliate-studio`
2. Cần ffmpeg, numpy, scipy và Pillow (máy làm việc đã có sẵn). Font chữ: Montserrat và Lora Italic (đã có sẵn).
3. Video Muse gửi tới là 1 file mp4 dài 60 giây, gồm 6 clip × 10 giây nối thẳng.
   Ranh giới giữa các clip nằm ở giây 10/20/30/40/50 (lệch khoảng +0,04 giây).
   Luôn tạo contact sheet để xem trước: `ffmpeg -i f.mp4 -vf "fps=2,scale=90:-1,tile=20x6" -frames:v 1 sheet.jpg`.
   Mỗi hàng là 1 clip, mỗi ô cách nhau 0,5 giây.

## Kiểu 1: AESTHETIC (kiểu chính, user khen màu đẹp, edit tốt)
`aesthetic_episode.py`, hàm `episode(src, starts[6], title, sub, outfit1, outfit2, end_text, music_wav, out, fadewhite_at)`
- Lấy 6 đoạn, mỗi đoạn 3,2 giây ở nguồn, quay chậm thành 3,7 giây, chuyển cảnh mờ dần (xfade) 0,6 giây. Tổng khoảng 19,2 giây.
- Màu phim ấm, có hạt nhiễu và viền tối. Chữ Lora nghiêng: tiêu đề "một ngày ở X" kèm dòng nhỏ "TẬP n · OUTFIT ...", tên outfit ở giữa, lời nhắn ở cuối.
- Nhạc: `music_soft_piano.py` ghi ra soft.wav (piano lo-fi 70–72 bpm, có tiếng rè đĩa than).
  Mỗi tập đổi chords, mel hoặc seed để giai điệu không trùng. Âm lượng đặt volume=0.8.
- Chọn đoạn: bỏ phần lỗi (Muse hay mở đầu clip 2 trong một căn phòng trắng, hoặc đổi quần áo ở cuối clip).

## Kiểu 2: VELOCITY (thay đồ, đăng xen kẽ)
`velocity_build.py`, hàm `build(src, hook, looks[5], trans[5], tips[5], hooktxt, grid_t[5], freeze_t, music, out)`
- Mở đầu 2 giây, 5 look × 2 giây (tua nhanh 2 lần lúc xoay người, quay chậm 0,6 lần lúc tạo dáng), cảnh polaroid 0,7 giây, bảng 5 outfit 2,3 giây. Tổng 15 giây.
- Hiệu ứng chuyển cảnh, mỗi chỗ một kiểu khác nhau: glow, whip, zoom, glitch, spin.
- `looks[i]` là thời điểm người mẫu bắt đầu xoay lại phía camera. Xem trên contact sheet để chọn.
- Nhạc: `music_pop120.py`, hàm `make(bars=7, prog, roots, melody, out)`, 120 bpm, mỗi 2 giây một nhịp. Đổi prog/melody cho mỗi video.

## Kiểu 3: ẢNH LƯỚT (carousel)
`carousel_example.py`: ảnh bìa kèm nhãn hồng, mỗi ảnh một ngày hoặc một outfit kèm tên, ảnh cuối là bảng chọn. Ảnh 1080×1920 jpg.
Buffer không bật được nhãn AI cho ảnh, nên ghi "(Hình ảnh được tạo bằng AI)" và #AIgenerated vào chú thích.

## Buffer
- organizationId: 6b08c0c4f1923e1b9d3d95ed (múi giờ Asia/Ho_Chi_Minh). Gói miễn phí chỉ giữ tối đa 10 bài chờ đăng.
- Kênh haphoido.vn (thời trang, đăng tự động): channelId 6b0b79b88541f09ecbdcd1f3
- Kênh thoitrangnu187 (ăn vặt/gia dụng, user tự đăng tay để gắn giỏ hàng): 6b08c2cc8541f09ecbb87f3a
- create_post: mode customScheduled, schedulingType automatic, metadata.tiktok.isAiGenerated=true (chỉ dùng được cho video).
- Chú thích: câu mở đầu + kêu gọi bình luận hoặc lưu lại + hashtag (#OOTD #phoidoxinh … #xuhuong #fyp). Không chèn link.
