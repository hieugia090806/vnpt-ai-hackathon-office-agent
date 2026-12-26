# Brok Assistant
Một tác nhân xử lý công việc văn phòng trong Docker

## Mục tiêu
Brok nhận đề bằng tiếng Việt hoặc tiếng Anh, đọc dữ liệu trong môi trường được cấp và thực hiện công việc trên tệp, ứng dụng web hoặc giao diện màn hình. Kết quả cần kiểm tra là tệp đã lưu hoặc trạng thái ứng dụng. Lời báo hoàn thành của mô hình chỉ là một nhận định.

## Chu trình thực hiện
1. Quan sát. Mã Python nhận diện môi trường, liệt kê tài liệu và đọc trước nội dung. Tác vụ màn hình bắt đầu bằng ảnh chụp. Trang quét được đánh số trực tiếp trên ảnh để giữ đúng thứ tự.
2. Lập kế hoạch. V Pro tách yêu cầu, điều cấm, ngoại lệ và các bước. Hệ thống gán mã R cho yêu cầu và mã F cho đường dẫn bắt buộc. Đề gốc luôn nằm ở đầu hội thoại.
3. Thực hiện. Mô hình chọn công cụ. Python tính toán, đọc bảng và tạo tệp. Các thao tác ghi cần được rà soát trước khi thực hiện. Hệ thống lưu riêng quan sát của công cụ và nhận định của mô hình.
4. Kiểm tra. Mã mở lại tệp và so với yêu cầu có thể kiểm chứng. Khi còn đủ giờ, V Pro đối chiếu thêm về nội dung. Mỗi đề xuất sửa cần chỉ rõ nguồn, kết quả quan sát và cách tái hiện.
5. Kết thúc. Mỗi phản hồi mô hình được ghi vào trajectory.json. Hệ thống phân biệt tệp đạt kiểm tra cấu trúc, thao tác đã thử, trạng thái đã đối chiếu và phần còn thiếu bằng chứng.

## Phân công mô hình
V Pro lập kế hoạch, quyết định và xử lý tình huống khó. V Flash chép trang quét, đọc trang dài và rút gọn lịch sử. V Swift nhận diện vị trí bấm và hỗ trợ khi kết nối bị gián đoạn. Sau khi chuyển sang mô hình dự phòng, thao tác ghi đã khai báo phải chờ V Pro rà lại.

---

# Kiểm tra trước và sau khi ghi
Ba cách kiểm tra tương ứng với ba môi trường thực thi

## Tệp và bảng tính
Phép tính tiền dùng Decimal. Cột có giá trị 1.500 cần quy ước ngôn ngữ hoặc các dòng khác để xác định phần thập phân. Khi thiếu căn cứ, hàm báo lỗi. Khóa ghép được chuẩn hóa Unicode NFC để phát hiện trùng, vẫn giữ tên gốc trong kết quả.
Tác nhân có thể kiểm tra tên cột, số dòng, tổng, khóa duy nhất và ô công thức sau khi lưu. Khi thiếu LibreOffice, phép tính lại được ghi là chưa kiểm được. Trước khi sửa theo nhận xét có căn cứ, tác nhân lưu bản sao các tệp đủ điều kiện để phục hồi nếu lần kiểm tra tiếp theo phát hiện lỗi cấu trúc.

## Ứng dụng web
Lần ghi đầu tiên được giữ để đối chiếu điều kiện và ngoại lệ. Công cụ ghi nhớ yêu cầu theo địa chỉ và nội dung, kể cả khi kết nối đứt giữa chừng. Biểu mẫu chờ xác nhận được tách khỏi thao tác đã gửi.
Để đối chiếu, tác nhân yêu cầu đọc lại danh sách bằng GET. Công cụ chỉ xác nhận khi đúng một dòng chứa cả mã đối tượng và giá trị dự kiến ở các ô riêng. Cần xem xét thêm nếu cùng một giá trị xuất hiện ở nhiều cột hoặc ứng dụng không cung cấp bảng phù hợp.

## Giao diện màn hình
Công cụ so ảnh hiện tại với ảnh trước khi sử dụng tọa độ. Nếu bố cục đổi, tác nhân nhận ảnh mới. Lần ghi chỉ gồm một cú bấm và phần quan sát. Ảnh không đổi qua nhiều lần cuộn khiến tác nhân xem lại tiêu điểm, hộp thoại và vùng cuộn. Thay đổi hình ảnh chưa chứng minh giao dịch đã lưu.

## Thời gian và hạn mức
Vòng lặp dừng ở giây 545 để dành thời gian ghi nhật ký và đóng kết nối trong giới hạn 600 giây. Tác nhân ước lượng thời gian còn cần dựa trên độ trễ, tệp và giao dịch đang chờ. Các lượt gọi trong một tiến trình chia sẻ bộ đếm yêu cầu và token. Lỗi 429 có thể buộc hệ thống chờ lâu hơn dự kiến.

---

# Đánh giá và tái lập
Bản thử nghiệm 1.3.0rc1  /  Mã nguồn f9d0827  /  Nền 1.2 cd23948

## Bằng chứng hiện có
Theo README của đội, bản 1.0 đạt 80,3 điểm ở b0001 và bản 1.1 đạt 85,5 điểm ở b0002. Đội ghi nhận b0002 mất khoảng 8 giờ 50 phút và 36,6 triệu token. Bản 1.2 và bản thử nghiệm này chưa có điểm 100 bài được xác minh trong tài liệu đã kiểm tra.
Bộ kiểm thử cục bộ có 123 phép thử đạt. Cùng 15 tình huống được chọn để tái hiện lỗi cho kết quả 0/15 trên bản nền và 15/15 trên bản mới ở cả ba lượt. Sáu tình huống liên quan đường dẫn, ba tình huống liên quan gửi trùng. Các tình huống còn lại kiểm tra điều kiện ghi, ý kiến soát lỗi và màn hình.

## Đo chi phí
Trong một hội thoại giả lập, ước lượng độ dài ngữ cảnh giảm từ 3.035 xuống 1.567 token sau khi bỏ ảnh đầu đã cũ. Với yêu cầu ngắn có độ trễ mô phỏng 150 ms, gửi dự phòng giảm thời gian trung vị từ 188 xuống 156 ms nhưng tăng từ ba lên sáu lượt gọi cho ba lần thử. Chưa đo được mức tiết kiệm token trên tác vụ thật.

## Cách tái lập
Dùng Python 3.12, cài requirements-dev.txt có Harbor 0.27.0 và chạy python -m pytest, python scripts/probes.py, python scripts/replay.py. Mô phỏng dùng phản hồi có sẵn. Khi chạy với bộ công cụ chính thức, đưa brok_agent vào đường dẫn nhập mô-đun và chọn brok_agent.agent:BrokAgent. Khóa và cấu hình cổng VNPT nằm ngoài mã nguồn.
Chạy từng bài mẫu với một tiến trình, kiểm tra điểm và nhật ký. Chạy lại ba lần các tình huống khó trước khi dùng hạn mức cho cả bộ đề. Giữ nguyên thư mục kết quả, dùng công cụ chính thức để đóng gói và đối chiếu hướng dẫn nộp báo cáo trên cổng thi.

## Giới hạn
Môi trường kiểm thử chưa có Docker, bộ kit chính thức, nhật ký gốc hoặc kết nối mô hình thật. Các phép đo cục bộ chỉ mô tả hành vi trong kịch bản kiểm thử. Cần bổ sung mã ảnh Docker, mã đợt chạy và số liệu thực tế trước khi nộp.
