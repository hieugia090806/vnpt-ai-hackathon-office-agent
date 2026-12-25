Bài này làm trên tệp. Script chạy bằng run_python có thể `import brok` rồi dùng `brok.read(path)` để lấy toàn văn PDF, Word, Excel, CSV.
Văn bản mã tiếng Việt cũ (TCVN3, VNI, VISCII, CP1258): đọc theo byte và chuyển bằng bảng ánh xạ; nếu tài liệu có bảng mã thì lấy theo tài liệu, xem trang PDF bằng ảnh khi lớp chữ thiếu.
Khôi phục từ bản sao lưu: bản TOÀN PHẦN là ảnh chụp trọn vẹn, thay thế mọi trạng thái trước nó. Trạng thái tại một mốc = bản toàn phần hợp lệ mới nhất trước mốc + các bản tăng dần hợp lệ nối tiếp chính nó; không trộn tệp của chuỗi cũ.
