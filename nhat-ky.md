# Nhật ký lỗi

Ghi lại lỗi đã gặp để không lặp lại. **Đọc file này trước khi sửa agent, chạy thử hoặc nộp bài.**

## Cách ghi

- Gặp lỗi mới thì thêm một mục vào đúng nhóm, kể cả khi chưa tìm ra nguyên nhân.
- Mỗi mục có bốn dòng: chuyện gì xảy ra, nguyên nhân, đã sửa thế nào, lần sau tránh ra sao.
- Trạng thái là một trong ba: **Đã sửa**, **Đang theo dõi** (đã giảm nhưng có thể gặp lại), **Chưa sửa**.
- Repo công khai: không ghi khóa API, nội dung bộ kit, đề bài hay đáp án của bài thi.

## Xem nhanh trước khi làm

1. Trước khi chạy 100 bài: `git pull`, chạy lại một bài mẫu, giữ `-n 2`, không ai dùng chung khóa.
2. Trước khi đẩy code: chạy `python -m pytest`, chạy thật ít nhất một bài mẫu, soát không lẫn khóa hay bộ kit.
3. Đang chạy 100 bài thì không đẩy code mới và không `git pull`.
4. Agent báo "xong" chưa chắc là đúng. Xem điểm chấm, hoặc xem dữ liệu thật đã đổi trên phần mềm.
5. Số liệu trong README phải lấy từ `scripts/summary.py`, không ghi theo trí nhớ.

## Cổng VNPT

### 1. Lỗi 429 làm hỏng cả bài (24/12/2026) · Đã sửa

- **Chuyện gì:** hết lượt gọi thì agent báo lỗi Python `UnboundLocalError` thay vì chờ rồi gọi lại.
- **Nguyên nhân:** nhánh xử lý 429 trong `llm.py` thiếu lệnh `continue`, nên code đọc một câu trả lời chưa có.
- **Đã sửa:** thêm `continue`. Kiểm thử tự động là thứ phát hiện ra lỗi này.
- **Lần sau:** mỗi nhánh xử lý lỗi mới phải có một bài kiểm thử cho đúng nhánh đó.

### 2. Gọi quá nhanh nên bị chặn (24/12/2026) · Đang theo dõi

- **Chuyện gì:** nhiều lượt gọi cùng lúc trả về 429.
- **Nguyên nhân:** cổng chỉ nhận khoảng 20 lượt mỗi phút cho một khóa, tính chung cả 3 mô hình, và không báo phải chờ bao lâu.
- **Đã sửa:** sau một lần 429, mọi bài đang chạy cùng chờ sang phút kế tiếp.
- **Lần sau:** giữ `-n 2`. Không chạy hai việc bằng cùng một khóa.

### 3. Mô hình Pro treo (24/12/2026) · Đang theo dõi

- **Chuyện gì:** có lượt gọi im lặng tới 2 phút, hay gặp ở bài có ảnh màn hình.
- **Nguyên nhân:** chưa rõ. Gửi lại đúng yêu cầu đó thì có lúc chạy, có lúc treo, nên nhiều khả năng do cổng.
- **Đã sửa:** nhận câu trả lời theo từng đoạn, im lặng 25 giây thì bỏ và gọi lại.
- **Lần sau:** bài nào chậm bất thường thì tìm chữ `APITimeoutError` trong `trial.log` trước khi sửa code.

### 4. Mô hình dự phòng làm sai thao tác không hoàn tác được (24/12/2026) · Đang theo dõi

- **Chuyện gì:** Pro treo, agent chuyển ngay sang Swift. Swift điền sai mã lý do rồi bấm lưu, và không khai báo đó là thao tác quan trọng nên bước rà soát bị bỏ qua.
- **Nguyên nhân:** đổi mô hình quá sớm, và bước rà soát chỉ dựa vào việc mô hình tự khai `commits`.
- **Đã sửa:** gọi lại Pro một lần nữa rồi mới đổi. Lời hướng dẫn yêu cầu luôn khai `commits` và chép đúng mã từ quy chế.
- **Lần sau:** phần tự khai vẫn là lỗ hổng. Nếu lặp lại thì phải chặn bằng code.

## Màn hình

### 5. Bấm lệch nút, chữ dồn vào một ô (24/12/2026) · Đã sửa

- **Chuyện gì:** cú bấm rơi vào khe giữa hai ô, nên ba câu trả lời cùng nằm trong ô đầu.
- **Nguyên nhân:** ảnh gốc nhỏ, Pro chỉ sai tới 24 điểm ảnh.
- **Đã sửa:** phóng ảnh mới nhất gấp đôi (còn lệch khoảng 2 điểm ảnh trong lần đo) và vẽ vòng đỏ ở chỗ vừa bấm.
- **Lần sau:** điền form thì dùng phím Tab để sang ô kế, rồi đọc lại từng ô trước khi lưu.

### 6. Lẫn tọa độ điểm ảnh với thang 0-1000 (24/12/2026) · Đã sửa

- **Chuyện gì:** cùng một nút mà mô hình lúc trả tọa độ điểm ảnh, lúc trả thang 0-1000.
- **Nguyên nhân:** ba mô hình quen thang 0-1000, còn `xdotool` dùng điểm ảnh. Hai đường cùng mở nên bị lẫn.
- **Đã sửa:** chỉ dùng `point: [x, y]` thang 0-1000 qua công cụ `gui`, và chặn `xdotool` trong lệnh thường.
- **Lần sau:** một việc chỉ để một đường làm và một đơn vị đo.

### 7. Ctrl+A không xóa được chữ cũ (24/12/2026) · Đã sửa

- **Chuyện gì:** chữ cũ còn sót lại, chữ mới nối thêm vào sau.
- **Nguyên nhân:** trong phần mềm viết bằng Tk, Ctrl+A không chọn hết chữ như trong trình duyệt.
- **Đã sửa:** thao tác `fill` dùng End, Shift+Home rồi xóa, chạy được ở cả hai nơi.
- **Lần sau:** phím tắt phải thử trên cả hai loại màn hình.

### 8. Ghi báo cáo nhưng quên bấm trên phần mềm (24/12/2026) · Đã sửa

- **Chuyện gì:** gần hết giờ, agent ghi tệp "đã duyệt, đã từ chối" rồi báo xong, trong khi chưa bấm nút nào.
- **Nguyên nhân:** lời nhắc sắp hết giờ chỉ bảo ghi tệp, và không có gì kiểm tra đã bấm hay chưa.
- **Đã sửa:** lời nhắc yêu cầu bấm trước rồi mới ghi. Agent bị giữ lại một lần nếu chưa khai báo lần bấm nào.
- **Lần sau:** kiểm bài màn hình bằng dữ liệu thật trên phần mềm, không tin báo cáo.

### 9. Bài desktop quá chậm (24/12/2026) · Chưa sửa

- **Chuyện gì:** bài chỉ có 2 đơn mất 485 giây trên giới hạn 600 giây.
- **Nguyên nhân:** mỗi lượt gọi mất 10 đến 20 giây, agent thường chỉ làm một thao tác mỗi lượt và hay mở lại tài liệu đã đọc.
- **Đã làm:** hướng dẫn gộp nhiều thao tác vào một lượt, nhưng agent chưa gộp đều.
- **Lần sau:** đây là việc nên cải tiến đầu tiên.

## Cách làm bài

### 10. Bỏ sót một chiều của quy định (24/12/2026) · Đã sửa

- **Chuyện gì:** một bài tính số liệu theo kỳ chỉ được 0.375, người kiểm tra độc lập cũng cho qua.
- **Nguyên nhân:** agent chỉ loại khoản bị đẩy sang kỳ khác, không cộng khoản từ kỳ khác dồn vào.
- **Đã sửa:** lời hướng dẫn chung yêu cầu viết từng điều khoản thành chú thích trong script và tính cả hai chiều. Bước kiểm tra cũng đi qua từng câu. Chạy lại được 1.0.
- **Lần sau:** bài sai thì sửa bằng quy tắc chung. Không viết cách làm riêng cho một bài, vì như vậy bị loại.

### 11. Kiểm đi kiểm lại, tốn giờ và token (24/12/2026) · Đang theo dõi

- **Chuyện gì:** một bảng tính nhỏ mất 310 giây và 365 nghìn token. Kết quả có từ bước 11 nhưng agent kiểm lại tới bước 20.
- **Nguyên nhân:** lời hướng dẫn bảo kiểm tra trước khi kết thúc mà không nói kiểm mấy lần.
- **Đã sửa:** ghi rõ chỉ đọc lại một lần. Chưa đo lại bài đó nên chưa biết giảm được bao nhiêu.
- **Lần sau:** xem cột token của `scripts/summary.py` sau mỗi lần chạy.

### 12. Agent có sẵn `terminus-2` tốn token (24/12/2026) · Tránh dùng

- **Chuyện gì:** sau khoảng 6,5 phút chưa xong một bài mẫu mà đã dùng 1,1 triệu token.
- **Nguyên nhân:** nó không rút gọn hội thoại, và lặp lại cách đọc PDF đã hỏng thay vì xem trang bằng ảnh.
- **Lần sau:** không chạy 100 bài bằng `terminus-2`. Agent của đội đã rút gọn hội thoại và xem được PDF bằng ảnh.

## Môi trường và quy trình

### 13. Container của bài không cài được thư viện trên máy thử đám mây (24/12/2026) · Đã sửa, xem mục 17

- **Chuyện gì:** `pip install` trong container của bài báo lỗi chứng chỉ.
- **Nguyên nhân:** mạng của máy thử đi qua proxy có chứng chỉ riêng mà container không tin.
- **Sai lầm:** máy thử dùng ảnh có sẵn thư viện, nên lỗi này bị che và chỉ lộ ra khi đội chạy thật.
- **Lần sau:** luôn chạy thử bằng đúng ảnh gốc của đề, không thêm thư viện vào ảnh.

### 14. Sửa cấu hình kit làm tắt màn hình ảo (24/12/2026) · Đã sửa

- **Chuyện gì:** bài màn hình không có màn hình để chụp.
- **Nguyên nhân:** khi dựng máy thử, tôi ghi đè lệnh khởi động của container, mà lệnh đó mở màn hình ảo.
- **Đã sửa:** bỏ phần ghi đè.
- **Lần sau:** không đổi `command` trong compose. Bộ kit gốc không được sửa, sửa đề là 0 điểm.

### 15. Ghi số liệu chưa đo vào README (24/12/2026) · Đã sửa

- **Chuyện gì:** thời gian và token của một bài được điền trước khi có kết quả, và số token sai (372 nghìn, thật là 469 nghìn).
- **Nguyên nhân:** viết README trong lúc bài còn đang chạy.
- **Đã sửa:** đối chiếu với `scripts/summary.py` và sửa trước khi đẩy lên GitHub.
- **Lần sau:** chạy xong, đo xong rồi mới ghi.

### 16. Không đẩy được tag `v1.0` (24/12/2026) · Chưa sửa

- **Chuyện gì:** GitHub nhận code trên `main` nhưng lệnh đẩy tag bị ngắt.
- **Nguyên nhân:** chưa xác nhận, có thể máy đám mây chỉ được phép đẩy nhánh.
- **Lần sau:** cần tag thì tạo trên GitHub ở mục Releases, hoặc đẩy từ máy của đội.

### 17. Bài mẫu Excel được 0 điểm trên Codespaces vì thiếu `openpyxl` (24/12/2026) · Đã sửa

- **Chuyện gì:** lần chạy thật đầu tiên của đội được 0 điểm. Container của bài không phân giải được tên miền, nên không tải được `openpyxl`.
- **Nguyên nhân:** agent dựa vào mạng của container để cài thư viện. Dựng lại tình huống thì 1 trong 3 lần được 0 điểm: agent xuất Excel ra CSV rồi dựng lại file mới, còn bộ kiểm tra cũng cần `openpyxl` nên không phát hiện. Chưa xem được tệp của chính lần chạy trên Codespaces, nên đây là nguyên nhân khả năng cao nhất, chưa phải chắc chắn.
- **Đã sửa:** `openpyxl` và `et_xmlfile` nằm sẵn trong `brok_agent/container/libs` và được cài không cần mạng. Các thư viện còn lại chỉ thử tải khi có mạng. Mô hình được báo rõ thư viện nào có, thư viện nào không. Danh sách sheet bị đổi thì bộ kiểm tra trả bài về.
- **Lần sau:** thứ gì bài bắt buộc phải có thì mang theo, không tải lúc chạy.

### 18. Mô hình Swift lặp một đoạn đến khi bị cắt (24/12/2026) · Đã sửa

- **Chuyện gì:** gặp dữ liệu mã tiếng Việt cũ, mô hình liệt kê byte liên tục đến 4.096 token, lượt sau lại lặp tiếp.
- **Nguyên nhân:** câu trả lời bị cắt vẫn nằm trong hội thoại và kéo mô hình lặp theo.
- **Đã sửa:** bỏ câu bị cắt khỏi hội thoại (vẫn còn trong `trajectory.json`) và hỏi lại bằng mô hình Pro.
- **Lần sau:** xem `finish_reason`; giá trị `length` nghĩa là câu trả lời hỏng.

### 19. Dùng công thức Excel phức tạp trong khi chỉ cần giá trị (24/12/2026) · Đã sửa

- **Chuyện gì:** một lần chạy mẫu chỉ được 0.21 điểm và tốn 555 nghìn token, vì agent thử các hàm mà LibreOffice trong container không có.
- **Nguyên nhân:** đề cho phép dùng công thức, mô hình hiểu thành phải dùng. Agent cũng không có lúc nào dừng lại xem hướng đi có đúng không.
- **Đã sửa:** lời dặn chung là tính bằng Python rồi ghi giá trị, trừ khi đề bắt buộc công thức. Bài tệp quá 12 bước thì gọi mô hình Pro xem lại cách làm.
- **Lần sau:** chạy một bài nhiều lần rồi mới kết luận, vì một lần 1.0 chưa nói lên độ ổn định.

### 20. Thiếu thư viện phụ có làm hỏng bài PDF, ảnh, Word không (24/12/2026) · Đã kiểm tra, không hỏng

- **Chuyện gì:** `trial.log` trên Codespaces báo không tải được pandas, python-docx, pdfplumber, pillow, lxml.
- **Kiểm tra:** trong ảnh gốc của đề, không có mạng, PDF có chữ, PDF quét, ảnh chụp, Word và Excel đều đọc được bằng công cụ có sẵn (poppler, ImageMagick, LibreOffice). Không cần mang thêm thư viện.
- **Lỗi tìm ra khi kiểm tra, đã sửa:** tệp .doc, .odt, .rtf, .pptx không đọc được; ảnh TIFF nhiều trang chỉ xem được trang đầu; tên tệp có dấu `#` bị hiểu nhầm thành số trang; không xoay được ảnh nằm ngang.
- **Lần sau:** LibreOffice trong container chỉ có phần Word và Excel, không có phần trình chiếu. ImageMagick ở đó không ghi được PDF. Cần PDF thì xuất từ LibreOffice.

### 21. Bài màn hình `d2.duyet-chi-quy` hết giờ khi còn 1 trên 5 phiếu (24/12/2026) · Chưa sửa

- **Chuyện gì:** chạy thử trên máy đám mây, agent dừng ở giây 540 với lỗi `APITimeoutError`, còn một phiếu chưa xử lý, tốn 397 nghìn token. Trước đó cùng ngày, bài này làm xong trong 406 giây.
- **Nguyên nhân:** mô hình Pro trả lời chậm, thường 10 đến 30 giây mỗi lượt, và treo 5 lần. Khoảng 6 lượt bị mất vào việc cuộn ngang khung phiếu, vì bấm chưa trúng thanh cuộn.
- **Cần sửa:** giảm số lượt cho mỗi phiếu và có cách cuộn ngang chắc chắn hơn.
- **Lần sau:** đo thời gian bài màn hình nhiều lần, vì tốc độ của Pro thay đổi trong ngày.

### 22. Batch `b0001`: 4 lượt kết thúc bằng lỗi (24-25/12/2026) · Chưa sửa, chưa rõ nguyên nhân

- **Chuyện gì:** batch chạy đủ 100/100 trên Codespaces. Bảng tổng kết ghi 2 `APITimeoutError` và 2 `AgentTimeoutError`. Chưa biết là những bài nào, và con số này tính cho cả batch hay chỉ phần chạy tiếp.
- **Nguyên nhân có thể, chưa xác nhận:** `APITimeoutError` là cổng VNPT không trả lời kịp, giống mục 21. `AgentTimeoutError` là vượt giới hạn thời gian của bộ kit, dù agent được đặt để tự dừng ở giây 580; chưa biết vì sao nó không dừng kịp.
- **Ảnh hưởng:** bộ kit không chạy lại hai loại lỗi này, kể cả khi dùng `track2 batch resume`.
- **Lần sau:** xem `scripts/summary.py jobs/b0001` để biết bài nào lỗi, rồi đọc `trial.log` của bài đó trước khi sửa.

### 23. Môi trường của `d1.duyet-phieu-chi-gui.s0104` không khởi động được (24-25/12/2026) · Đã chạy lại, chưa rõ nguyên nhân

- **Chuyện gì:** container của bài không lên được, nên agent chưa bắt đầu. `track2 batch resume` tự chạy lại bài này.
- **Nguyên nhân:** chưa xác nhận. Chưa đọc được log của lần hỏng.
- **Lần sau:** sau mỗi batch, chạy `track2 batch resume` một lần trước khi đóng gói, để các bài hỏng do môi trường được chạy lại.
