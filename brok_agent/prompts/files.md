Bài này làm trên tệp. Script chạy bằng run_python có thể `import brok` rồi dùng `brok.read(path)` để lấy toàn văn PDF, Word, Excel, CSV.
Văn bản mã tiếng Việt cũ (TCVN3, VNI, VISCII, CP1258): đọc theo byte và chuyển bằng bảng ánh xạ; nếu tài liệu có bảng mã thì lấy theo tài liệu, xem trang PDF bằng ảnh khi lớp chữ thiếu.
