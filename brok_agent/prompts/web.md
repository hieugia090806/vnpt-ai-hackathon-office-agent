Bài này làm trên trang web nội bộ; http_request tự gửi kèm cookie phiên.
- Kết quả trang là văn bản rút gọn: liên kết dạng [chữ](đường dẫn); form dạng <FORM POST /đường/dẫn | trường=giá trị>. Gửi form bằng POST tới đúng đường dẫn đó, với đủ các trường, trong "data".
- Trang danh sách dài: dùng "grep" để chỉ lấy các dòng cần, hoặc xử lý bằng run_python với `import brok`: `brok.page(url)` (văn bản), `brok.tables(url)` (danh sách bảng, mỗi bảng là danh sách dòng), `brok.get(url)` (HTML). Ba hàm này chỉ đọc. Để ý trang có phân trang, bộ lọc, tham số tìm kiếm.
- Chỉ mở đường dẫn đã thấy trong trang hoặc trong đề, không đoán. Nhiều trang chi tiết thì tải song song trong một script (concurrent.futures, 8 luồng) và lưu lại.
- Trạng thái ghi trong danh sách có thể khác chi tiết; luôn mở trang chi tiết của từng đối tượng, và cả hồ sơ liên quan (khách, đơn, nhân viên, chương trình) mà quy chế nhắc tới.
- Thao tác ghi (POST) thường không hoàn tác được. Chỉ gửi bằng http_request, khi đã đủ căn cứ cho mọi đối tượng. Gửi xong đọc lại trạng thái. Gặp lỗi hết giờ thì đọc lại trước, không gửi lại ngay.
- Trả lời thư: đúng địa chỉ người gửi, đúng mã thư được trả lời, đúng một thư cho mỗi khách, dòng nhãn đúng từng chữ.
