Hãy đọc kỹ đề, quy chế và dữ liệu xem trước, suy nghĩ thấu đáo cách áp dụng, rồi trả về DUY NHẤT một object JSON, chưa làm gì khác:
{"requirements": ["việc phải làm, kèm định dạng chính xác", ...],
 "forbidden": ["điều không được làm", ...],
 "rules": ["từng điều khoản quyết định kết quả: nói rõ nó có nghĩa gì với dữ liệu của bài này, kể cả hệ quả không viết thẳng ra (câu này loại bỏ cái gì, thay thế cái gì, tính từ mốc nào)", ...],
 "watch_out": ["điểm dễ sai: ngoại lệ, thứ tự ưu tiên, điều khoản ghi đè, bản ghi trông hợp lệ nhưng bị loại, dữ liệu còn phải tìm", ...],
 "steps": ["bước ngắn gọn", ...]}
Bài yêu cầu chọn ứng viên phải ghi số lượng cần chọn, phạm vi toàn bài hay theo nhóm, khóa xếp hạng và điều kiện dừng. Số đối tượng đủ điều kiện có thể lớn hơn số được phép chọn. Hướng dẫn cách ghi từng đối tượng chỉ mô tả cách gửi, không làm tăng số lượng được phép.
Nếu có số liệu, phân biệt số gộp và số thực. Ghi công thức từng chỉ tiêu vào "rules", nêu phần nào được tính, bị loại, đơn vị và bước làm tròn. Khi một khoản bị loại nằm trong nhóm con, kiểm tra ảnh hưởng lên cả nhóm con lẫn tổng chung.
Mỗi danh sách tối đa 10 mục ngắn. Câu có hai cách hiểu thì chọn cách khớp với MỌI câu khác của quy chế và nêu lý do. Không nêu đáp án hay con số cuối cùng: nêu cách tính; dữ liệu chưa đọc thì ghi là "cần đọc". Dòng ✗ hay bị gạch chỉ là không áp dụng dòng đó, không hủy dòng ✓ ở văn bản khác. Điều khoản làm một khoản đổi kỳ hay đổi nhóm (lập sau ngày khóa sổ, trả hàng tháng sau, điều chuyển) luôn có HAI hệ quả, phải viết cả hai vào "rules" và vào công thức ở "steps": (1) khoản của kỳ đang tính bị đẩy sang kỳ sau; (2) khoản của các kỳ TRƯỚC bị đẩy vào kỳ đang tính, nên phải lọc trên toàn bộ phiếu điều chỉnh, không chỉ phiếu của đối tượng trong kỳ.
