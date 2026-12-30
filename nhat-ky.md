# Nhật ký lỗi

Ghi lại lỗi đã gặp để không lặp lại. **Đọc file này trước khi sửa agent, chạy thử hoặc nộp bài.**

## Cách ghi

- Gặp lỗi mới thì thêm một mục vào đúng nhóm, kể cả khi chưa tìm ra nguyên nhân.
- Mỗi mục có bốn dòng: chuyện gì xảy ra, nguyên nhân, đã sửa thế nào, lần sau tránh ra sao.
- Trạng thái là một trong ba: **Đã sửa**, **Đang theo dõi** (đã giảm nhưng có thể gặp lại), **Chưa sửa**.
- Repo công khai: không ghi khóa API, nội dung bộ kit, đề bài hay đáp án của bài thi.

## Xem nhanh trước khi làm

1. Trước khi chạy 100 bài: `git pull`, chạy lại một bài mẫu, giữ `-n 1`, không ai dùng chung khóa.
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
- **Lần sau:** giữ `-n 1`. Không chạy hai việc bằng cùng một khóa.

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

### 21. Bài màn hình `d2.duyet-chi-quy` hết giờ khi còn 1 trên 5 phiếu (24/12/2026) · Đã sửa trong bản sau `b0001`

- **Chuyện gì:** chạy thử trên máy đám mây, agent dừng ở giây 540 với lỗi `APITimeoutError`, còn một phiếu chưa xử lý, tốn 397 nghìn token.
- **Nguyên nhân:** mô hình Pro bật suy luận nên mỗi lượt mất 10 đến 30 giây, có lúc 80 giây. Khoảng 6 lượt bị mất vào việc cuộn ngang khung phiếu.
- **Đã sửa:** tắt suy luận ở các bước thao tác, chỉ bật khi lập kế hoạch, khi quyết định và khi soát lại; dặn cách cuộn ngang.
- **Lần sau:** đo thời gian từng lượt, vì suy luận là phần tốn giờ nhất.

### 22. Batch `b0001`: 9 bài không làm xong (24-25/12/2026) · Đã tìm ra nguyên nhân

- **Chuyện gì:** bảng tổng kết có 9 bài lỗi hoặc hết giờ, phần lớn là bài d5 và bài web.
- **Nguyên nhân:** 2 lỗi `AgentTimeoutError` là do máy Codespace đứng khoảng 12 phút giữa chừng, không phải do agent. Các bài còn lại hết giờ vì suy luận chậm (mục 21) và vì bài có 58 đến 133 trang quét (mục 25).
- **Lần sau:** khi chạy batch, đừng để máy ngủ hay đóng tab Codespace. Bộ kit không chạy lại hai loại lỗi hết giờ.

### 23. Môi trường của `d1.duyet-phieu-chi-gui.s0104` không khởi động được (24-25/12/2026) · Đã chạy lại, chưa rõ nguyên nhân

- **Chuyện gì:** container của bài không lên được, nên agent chưa bắt đầu. `track2 batch resume` tự chạy lại bài này.
- **Nguyên nhân:** chưa xác nhận. Chưa đọc được log của lần hỏng.
- **Lần sau:** sau mỗi batch, chạy `track2 batch resume` một lần trước khi đóng gói, để các bài hỏng do môi trường được chạy lại.

### 24. Trần token quá thấp làm khoảng 30 bài phải kết thúc vội (25/12/2026) · Đã sửa

- **Chuyện gì:** nhiều bài trong `b0001` nhận câu "sắp hết giờ" dù mới chạy vài phút.
- **Nguyên nhân:** trần token cho mỗi bài đặt quá thấp. Chạm trần thì agent bị bắt chốt kết quả ngay.
- **Đã sửa:** nâng trần lên 1,5 triệu token. Trần này chỉ còn để chặn vòng lặp, không để tiết kiệm.
- **Lần sau:** độ chính xác chiếm 70% điểm vòng 2, token chỉ 10%.

### 25. Bài có nhiều trang quét bị hết giờ (25/12/2026) · Đã sửa

- **Chuyện gì:** 10 bài công khai có 58 đến 133 trang quét. Agent mở từng ảnh, mỗi lượt vài trang, nên hết giờ khi chưa đọc xong.
- **Đã sửa:** trước khi lập kế hoạch, Flash chép chữ của mọi trang quét, chạy song song và lưu thành một tệp. Đo thử trên 10 trang thì Flash, Swift và Pro chép giống nhau, Flash nhanh nhất.
- **Lần sau:** đếm trang quét trước, đừng để mô hình mở từng trang.

### 26. Bài web mất nhiều lượt chỉ để dò trang (25/12/2026) · Đã sửa

- **Chuyện gì:** agent mở từng trang danh sách, trang chi tiết, rồi mới bắt đầu tính. Bản dò trang đầu tiên còn bỏ sót thư vì chặn theo đường dẫn.
- **Đã sửa:** công cụ tự đọc hết các trang bằng GET trong tối đa 20 giây rồi đưa bản tóm tắt cho mô hình. Trang nào không kịp đọc thì ghi rõ.
- **Lần sau:** số trang giới hạn theo dạng đường dẫn có tham số, không theo phần đường dẫn chung.

### 27. Mô hình nhẹ hiểu sai quy chế trong bài bảng tính và bài tệp (25/12/2026) · Đã sửa

- **Chuyện gì:** đối chiếu với bản tự tính, vài bài bảng tính và bài khôi phục sao lưu của `b0001` bị sai dù agent báo xong. Có bài bỏ qua một câu ghi đè nằm trong ghi chú, có bài trộn tệp của các chuỗi sao lưu cũ.
- **Nguyên nhân:** Swift không suy luận khi lập kế hoạch và khi làm.
- **Đã sửa:** bài tệp dùng Pro. Kế hoạch do Pro lập có suy luận, và phải ghi cách hiểu từng điều của quy chế cùng hệ quả.
- **Lần sau:** agent báo "xong" không có nghĩa là đúng. Phải tự tính lại vài bài để đối chiếu.

### 28. Người soát lỗi tự nghĩ ra quy định (25/12/2026) · Đã sửa

- **Chuyện gì:** quy chế là bản quét nên bước soát không có toàn văn. Nó đoán ra quy định và đẩy agent sửa kết quả đúng thành sai.
- **Đã sửa:** mỗi góp ý phải kèm trích dẫn. Mã chương trình kiểm tra trích dẫn có thật trong tài liệu, không có thì bỏ góp ý đó.
- **Lần sau:** không tin góp ý của mô hình khi không có câu gốc làm căn cứ.

### 29. Bấm nhầm nút vì danh sách thả xuống che hoặc lệch (25/12/2026) · Đã sửa

- **Chuyện gì:** agent định chọn lý do trong danh sách nhưng lại bấm trúng nút từ chối, nên lý do lưu sai.
- **Đã sửa:** trước mỗi lần bấm, công cụ cắt vùng ảnh quanh điểm bấm và hỏi Swift dưới đó là gì. Nếu là nút ghi mà mô hình chưa khai là thao tác ghi thì chặn lại.
- **Lần sau:** thao tác không hoàn tác được phải kiểm trước khi bấm, không phải sau.

### 30. Bài phần mềm báo xong khi chưa làm gì trên phần mềm (25/12/2026) · Đã sửa

- **Chuyện gì:** có bài đã ghi báo cáo nhưng chưa bấm duyệt hay gửi. Khi cổng VNPT lỗi ở phút cuối, agent coi như đã xong nên bộ kit không chạy lại.
- **Đã sửa:** với bài phần mềm, lỗi cổng chỉ được bỏ qua khi đã có ít nhất một thao tác ghi. Nếu chưa có thì báo đúng tên lỗi để bộ kit chạy lại.

### 31. Gõ tay từng thư khi phải gửi hàng chục thư (25/12/2026) · Đã sửa

- **Chuyện gì:** một bài cần 25 thư. Mô hình viết đủ 25 thư, bị giữ lại để rà soát, viết lại từ đầu thì câu trả lời quá dài và bị cắt.
- **Đã sửa:** agent ghép thư bằng script, lưu thành tệp rồi gửi một lần. Lô bị giữ lại thì gửi tiếp bằng một tham số, không phải viết lại.
- **Lần sau:** việc lặp nhiều thì để mã làm, mô hình chỉ quyết định.

### 32. Đọc trang quét song song nhưng bị sót 56 trên 76 trang (25/12/2026) · Đã sửa

- **Chuyện gì:** phần chép trang quét mới làm báo chỉ đọc được 20 trang, không ghi lỗi gì.
- **Nguyên nhân:** bốn tiến trình cùng tạo tên tệp theo mili giây nên trùng tên và ghi đè lên nhau. Lỗi bị nuốt mất trong tác vụ chạy nền.
- **Đã sửa:** tên tệp có thêm số tiến trình, lỗi được ghi ra log, trang chưa đọc được thì đọc lại một lần.
- **Lần sau:** chạy song song thì tên tệp không được chỉ dựa vào thời gian. Tác vụ nền phải ghi lỗi ra log.

### 33. Mã trên ảnh bị mô hình tự thêm dấu (25/12/2026) · Đã sửa

- **Chuyện gì:** mã viết không dấu trên trang quét được chép thành có dấu (kiểu DH thành ĐH), nên mã trong tệp kết quả sai một ký tự. Chạy ba lần thì hai lần sai.
- **Đã sửa:** lời dặn chép mã đúng từng ký tự; trang nào có ô chỉ gồm một mã viết hoa có dấu thì được đọc lại riêng.
- **Lần sau:** so kết quả giữa nhiều lần chạy, chỗ nào khác nhau thì mở ảnh gốc ra xem.

### 34. Phân loại câu viết tự do bằng từ khóa (25/12/2026) · Đã sửa lời dặn, còn theo dõi

- **Chuyện gì:** agent viết bộ dò từ khóa cho cột trạng thái, câu "chưa…", "thiếu…" hay "không hủy" bị hiểu ngược. Agent tự thấy sai rồi sửa đi sửa lại nhiều lượt, tốn hơn 200 giây.
- **Đã sửa:** dặn đọc từng câu rồi ghi thành bảng tra đủ mọi giá trị, không dùng từ khóa.

### 35. Mô hình viết mã thay vì lập kế hoạch (25/12/2026) · Đã sửa

- **Chuyện gì:** ở bước lập kế hoạch, Pro viết luôn cả bài giải bằng Python, mất 75 đến 85 giây rồi phải hỏi lại.
- **Đã sửa:** câu cuối của yêu cầu nhắc rõ lượt này chỉ lập kế hoạch, trả lời bằng JSON.
- **Lần sau:** yêu cầu về định dạng đặt ở cuối tin nhắn, sau phần dữ liệu dài.

### 36. Trang "xác nhận thao tác" bị tính là đã lưu (25/12/2026) · Đã sửa

- **Chuyện gì:** có phần mềm trả về trang hỏi lại sau mỗi lần gửi. Agent xác nhận các phiếu nhưng quên xác nhận thư, nên không thư nào được gửi. Hộp "đã gửi" trống mà agent vẫn báo xong.
- **Nguyên nhân:** công cụ thấy mã HTTP 200 thì ghi là đã gửi, rồi chặn lần gửi lại vì tưởng trùng.
- **Đã sửa:** công cụ nhận ra trang xác nhận, ghi rõ CHƯA LƯU, và cho xác nhận tất cả bằng một lần gọi. Còn thao tác chờ xác nhận thì chưa cho kết thúc.
- **Lần sau:** HTTP 200 không có nghĩa là đã lưu. Đọc lại danh sách trên phần mềm sau khi ghi.

### 37. Cổng VNPT giới hạn cả token mỗi phút, không chỉ số lượt gọi (25/12/2026) · Đã giảm bớt

- **Chuyện gì:** hai bài chạy song song chỉ gọi 5 đến 10 lượt mỗi phút mà vẫn bị lỗi 429, mỗi lần phải chờ tới phút sau.
- **Đo được:** gửi liên tiếp các yêu cầu 28 nghìn token thì bị chặn khi tổng trong phút khoảng 200 nghìn token. Mục cũ ghi 20 lượt mỗi phút chỉ đúng với yêu cầu ngắn.
- **Đã sửa:** bài màn hình chỉ giữ 2 ảnh chụp gần nhất, bớt khoảng 4 nghìn token mỗi lượt.
- **Lần sau:** muốn chạy nhanh thì giảm token mỗi lượt. Chạy nhiều hơn 2 bài song song chỉ làm mọi bài chậm lại.

### 38. Trang quan trọng bị xếp sau hàng chục phiếu phụ (25/12/2026) · Đã sửa

- **Chuyện gì:** bài có hơn 100 trang quét, bản chép không đủ chỗ trong tin đầu nên phiếu chính bị cắt. Agent đọc lướt lại và ghi sai một giờ (thiếu số phút).
- **Đã sửa:** tệp được đề nêu tên xếp trước, loạt phiếu đánh số xếp sau; dặn so từng giá trị với câu gốc trước khi ghi.

### 39. Bước soát lại suy nghĩ quá lâu (25/12/2026) · Đã sửa

- **Chuyện gì:** người soát dùng hết 12 nghìn token để suy luận mà không trả lời, hỏi lại lần hai mất thêm 73 giây. Tổng cộng hơn 4 phút.
- **Đã sửa:** quá 110 giây thì bỏ bước soát, giữ kết quả đã có.

### 40. Bài màn hình hết giờ vì xem từng trang một (25/12/2026) · Đã sửa, đang chạy thử

- **Chuyện gì:** mỗi lần gọi chỉ mở một trang nên 3 đơn hàng tốn 48 bước, hết giờ trước khi ghi báo cáo. Hai lần bấm bị chặn oan vì cờ `commits` nằm bên trong thao tác.
- **Đã sửa:** cứ 3 lần xem lẻ liên tiếp (kể cả đọc quy chế từng nấc cuộn) thì nhắc gộp 2 đến 4 màn hình; nhận cờ `commits` ở cả hai chỗ.

### 41. Tự viết lại phần đọc HTML để kiểm tra (25/12/2026) · Đã sửa

- **Chuyện gì:** sau khi ghi xong, agent tự viết regex đọc HTML, sai ba lần, tốn 4 bước.
- **Đã sửa:** dặn dùng `brok.page(url)`, cùng dạng văn bản với dữ liệu đã đọc sẵn.

### 42. Báo cáo ghi thêm loại mã và tệp không ai yêu cầu (25/12/2026) · Đã sửa

- **Chuyện gì:** mẫu JSON của đề chỉ ghi mã "YC-...", agent ghi thêm mã của phiếu phụ, và để thêm một bảng giải trình trong `/app/output`.
- **Đã sửa:** trước khi kết thúc, mã nguồn so loại mã trong báo cáo với mẫu của đề và liệt kê tệp thừa, rồi hỏi lại agent một lần.

### 43. Mỗi bước bài màn hình gửi lại hai ảnh cũ (25/12/2026) · Đang chạy thử

- **Chuyện gì:** trong 541 giây của một bài thì khoảng 150 giây là chờ cổng VNPT mở lại (quá giới hạn token mỗi phút). Mỗi ảnh màn hình khoảng 4.000 token và bị gửi lại ở bước sau.
- **Đã sửa:** chỉ giữ ảnh của lần chụp mới nhất; dữ kiện đã đọc nằm trong ghi chú.

### 44. Bấm duyệt rồi sang đơn khác khi trang xác nhận còn chờ (25/12/2026) · Đang chạy thử

- **Chuyện gì:** agent gộp hai đơn vào lần bấm ghi đầu tiên. Phần mềm hỏi xác nhận, agent đã mở đơn khác nên đơn đầu không được ghi. Đơn thứ hai suýt bị duyệt nhầm.
- **Đã sửa:** lần bấm ghi đầu tiên luôn dừng ở ảnh chụp ngay sau nút, các đối tượng sau mới được gộp. Thao tác "back" nay dùng được. Bước lập kế hoạch của bài màn hình suy nghĩ ngắn hơn.

### 45. Chốt chặn bấm nhầm chặn cả menu "Duyệt công nợ" (25/12/2026) · Đã sửa

- **Chuyện gì:** mục menu bên trái có chữ "Duyệt" nên bị coi là nút ghi, agent bị chặn ba lần và mất khoảng một phút.
- **Đã sửa:** phân biệt menu với nút; mỗi chỗ chỉ cảnh báo một lần, gọi lại y như cũ thì cho qua.

### 46. Tin số dư chốt đầu ngày, bỏ qua khoản thu trong ngày (25/12/2026) · Đang chạy thử

- **Chuyện gì:** agent xem đủ hóa đơn và khoản thu cho khách thứ nhất, còn khách thứ hai thì dùng luôn số dư đầu ngày, nên từ chối nhầm một đơn.
- **Đã sửa:** bước rà trước khi ghi nay yêu cầu tính lại từ giao dịch gốc và xem đủ các loại trang cho mọi đối tượng.

### 47. Đoạn mã dài bị cắt ở 4.096 token (25/12/2026) · Đã sửa

- **Chuyện gì:** đoạn mã phân loại 45 tệp bị cắt giữa chừng, phải viết lại, mất thêm 70 giây. Trong lần nộp b0001 có khoảng 10 lần như vậy.
- **Đã sửa:** cho mỗi câu trả lời dài tới 7.000 token.

### 48. Tưởng ô nhập bị gõ thiếu vì ô hẹp hơn chữ (25/12/2026) · Đã sửa, đang chạy thử

- **Chuyện gì:** địa chỉ dài hơn ô nên ô chỉ hiện đoạn cuối. Agent tưởng gõ sai, xóa và gõ lại hơn mười lần đến hết giờ.
- **Đã sửa:** sau khi gõ chữ dài, công cụ nhắc rằng ô chỉ hiện một đoạn và cách xem đoạn đầu.

### 49. Chữ tiếng Việt trong lời gọi bị lỗi mã hóa (25/12/2026) · Đã sửa

- **Chuyện gì:** V Pro viết "QuÃ¡n cÆ¡m" thay cho "Quán cơm" khi điền form, thấy ô sai rồi kết luận nhầm là công cụ không gõ được dấu, thử đủ cách đến hết giờ. Gặp 1 lần trong khoảng 180 lượt chạy.
- **Đã sửa:** công cụ tự sửa chữ lỗi mã hóa trước khi gõ hay gửi; không sửa được thì trả lại và nói rõ nguyên nhân.

### 50. Bấm trượt nút "Gửi" sau khi trang dài ra (25/12/2026) · Đã sửa, đang chạy thử

- **Chuyện gì:** gửi xong thư đầu, trang thêm một dòng nên nút "Gửi" dịch xuống. Agent bấm vào chỗ cũ năm lần, hai thư sau không được gửi.
- **Đã sửa:** trước mỗi lần bấm ghi, công cụ xem dưới điểm bấm có nút không; bấm vào chỗ trống thì dừng lại một lần và đưa ảnh mới để nhắm lại.

### 51. Đoán địa chỉ trang rồi mở nhầm trang 404 nhiều lần (25/12/2026) · Đang chạy thử

- **Chuyện gì:** agent tự đoán địa chỉ hộp thư và danh sách yêu cầu, gặp trang 404, sau đó quên và mở lại đúng địa chỉ sai ấy. Khoảng 7 trên 25 lần gọi bị phí, hết giờ khi còn hai thư chưa gửi. Thư thứ hai còn điền lệch một ô vì trang đã dài ra sau thư đầu.
- **Đã sửa:** lời dặn yêu cầu ghi địa chỉ thật của từng trang vào ghi chú, chưa biết thì bấm menu; địa chỉ báo 404 không mở lại; chụp lại trang trước khi điền phiếu hay thư thứ hai.
- **Lần sau:** bài màn hình hết giờ thì đếm số lần gọi không đem lại thông tin mới trước, đừng vội đổ cho tốc độ mô hình.

### 52. Danh sách dài làm sót đúng những bản ghi cần xử lý (25/12/2026) · Đã sửa

- **Chuyện gì:** bước đọc trước trang web chỉ lấy 120 trang chi tiết đầu của mỗi loại. Phần mềm có 155 phiếu, năm phiếu "Chờ duyệt" nằm cuối nên không được đọc sẵn; agent mất hơn nửa thời gian đi tìm.
- **Đã sửa:** đọc hết phần còn lại nếu còn giờ, bản ghi còn chờ xử lý trước, rồi đến bản ghi mới nhất. Phần nào vẫn chưa đọc thì báo rõ số trang.
- **Lần sau:** đặt trần số lượng thì phải nghĩ cái bị bỏ là cái nào; việc cần làm thường nằm ở cuối danh sách.

### 53. Gọi lại y hệt một lệnh 14 lần (25/12/2026) · Đã sửa

- **Chuyện gì:** V Pro chạy cùng một đoạn mã, nhận cùng một kết quả, từ giây 240 đến giây 440. Mỗi lần kết quả được chép lại thì mô hình càng dễ lặp tiếp.
- **Đã sửa:** lần gọi giống hệt lần trước không được chép kết quả nữa, thay bằng lời nhắc chuyển sang bước khác, và lượt sau mô hình suy luận kỹ.

### 54. Điền xong form rồi rời đi, mất chữ và kẹt hộp "Leave site?" (25/12/2026) · Đã sửa, đang chạy thử

- **Chuyện gì:** agent điền mã lý do cho đơn thứ nhất, bị bước rà soát dừng lại, liền mở đơn thứ hai. Form bị xóa, trình duyệt hỏi có rời trang không, mất thêm bốn lần gọi và hết giờ.
- **Đã sửa:** xem đủ mọi đối tượng rồi mới điền; khi bước rà soát dừng lại thì lưu ngay đối tượng đã chắc trước khi mở đối tượng khác.

### 55. Hai bài chạy song song giành lượt của nhau (25/12/2026) · Đang theo dõi

- **Chuyện gì:** cổng VNPT cho khoảng 200 nghìn token mỗi phút. Một bài có hội thoại dài dùng 40 nghìn token mỗi lần gọi, nên bài màn hình chạy cùng lúc bị báo 429 chín lần trong chín phút, chờ tổng cộng hơn hai phút rồi hết giờ.
- **Đã loại trừ:** tham số `max_tokens` không ảnh hưởng (9 lần gọi liền với 50.000 đều qua).
- **Cách tránh:** muốn điểm cao nhất thì chạy `-n 1`, chậm hơn nhưng không bài nào phải chờ.

### 56. Tự viết regex tách dòng bảng, hỏng vì ô trống (25/12/2026) · Đã sửa

- **Chuyện gì:** ô trống trong bảng hiện thành `| |` một dấu cách, regex của mô hình đòi hai dấu cách nên trượt mọi dòng. Mất 9 lần gọi để dò.
- **Đã sửa:** thêm `brok.rows(đường dẫn)` trả bảng thành danh sách {tên cột: ô}, ô trống là chuỗi rỗng, và dặn không tách dòng bảng bằng regex.

### 57. Dừng `track2` nhưng `harbor` vẫn chạy ngầm (25/12/2026) · Đang theo dõi

- **Chuyện gì:** khi thử nghiệm, tắt tiến trình `track2 run` bằng `kill` thì tiến trình con `harbor` vẫn sống, chạy lại bài đó và giành lượt gọi của bài khác.
- **Cách tránh:** dừng bằng một lần Ctrl+C trong terminal và chờ nó dọn xong. Nghi còn sót thì xem `ps aux | grep harbor`.

### 58. Quên phần dồn vào từ tháng trước khi có ngày khóa sổ (25/12/2026) · Đang theo dõi

- **Chuyện gì:** quy ước nói phiếu hoàn lập sau ngày khóa sổ thì trừ vào tháng lập phiếu. Agent bỏ đúng phiếu bị đẩy sang tháng sau nhưng quên phiếu của tháng trước bị đẩy vào tháng này. Sai một câu, điểm bài mẫu còn 0,375. Bước soát lỗi đáng lẽ bắt được thì lần thứ nhất không kịp giờ, lần thứ hai nghĩ quá 110 giây.
- **Đã sửa:** bước lập kế hoạch phải viết đủ hai chiều vào công thức; bước soát lỗi quá giờ thì soát lại nhanh trong 40 giây, không bỏ luôn.

### 59. Tính xong rồi còn đối chiếu đi đối chiếu lại (25/12/2026) · Đang theo dõi

- **Chuyện gì:** bài mẫu `d1` có đáp số đúng từ giây 260 nhưng agent so chéo thêm sáu lần tới giây 500, không còn giờ cho bước soát lỗi.
- **Đã sửa:** qua giây 270, bài tệp và bài web được nhắc: phần đã khớp thì không kiểm lại, đủ kết quả thì ghi và kết thúc.

### 60. Lập kế hoạch nghĩ quá 100 giây rồi hỏi lại y hệt (25/12/2026) · Đã sửa

- **Chuyện gì:** V Pro đang nghĩ thì hết 100 giây, agent hỏi lại cùng mức suy luận và lại hết 100 giây. Mất 213 giây trước khi bắt đầu làm bài.
- **Đã sửa:** hết giờ khi đang nghĩ thì lần sau hạ mức suy luận xuống thấp. Trường hợp cổng im lặng từ đầu vẫn hỏi lại như cũ.

### 61. Thư khách chỉ nhờ báo giá: có trả lời hay không (25/12/2026) · Đã sửa ở mục 115

- **Chuyện gì:** đề bảo trả lời khách "đặt hàng hoặc yêu cầu báo tổng tiền". Khách nhờ báo giá kèm số lượng thì hai lần chạy hiểu khác nhau: một lần không trả lời, một lần gửi báo giá. Đơn hàng thì hai lần giống hệt nhau.
- **Còn lại:** câu chữ của đề cho phép cả hai cách hiểu, chưa có căn cứ để chọn nên chưa sửa.

### 62. Chép trang quét bị lệch một trang (26/12/2026) · Đã sửa

- **Chuyện gì:** V Flash chép 14 ảnh trang trong một lượt thì đếm sai: chữ của trang này bị ghi sang trang kế bên. Đo trên 75 trang có in số trang: 14 trang bị gán sai. Agent vì thế gán nhầm nội dung sang văn bản khác. Đây là lỗi ngầm, không báo lỗi gì.
- **Đã sửa:** in thẳng số thứ tự lên một dải vàng trên đầu từng ảnh và bắt mô hình chép lại đúng số đó. Đo lại: 0 trên 75 trang sai, cả khi gửi 8 hay 14 ảnh một lượt.
- **Cách tránh:** gửi nhiều ảnh một lượt thì tên của ảnh phải nằm trong chính ảnh, không trông vào mô hình tự đếm.

### 63. Bài màn hình lặp mãi một thao tác (26/12/2026) · Đã sửa

- **Chuyện gì:** ba bài hết bước trong batch `b0002` vì gọi y hệt một thao tác 15 đến 40 lần. Lịch sử càng nhiều lượt giống nhau, mô hình càng viết lại y như cũ.
- **Đã sửa:** gọi giống nhau 4 lần liền, hoặc hai thao tác luân phiên 3 vòng, thì bị nhắc, các lượt trùng bị xóa khỏi lịch sử, lượt sau dùng V Pro có suy luận. Số bước tối đa tăng từ 45 lên 120, chỉ còn giới hạn bằng thời gian.

### 64. Chữ hoa có dấu gõ vào phần mềm thành chữ thường (26/12/2026) · Đã sửa

- **Chuyện gì:** `xdotool type` gõ `À`, `Ê`, `Ô`... thành `à`, `ê`, `ô`. Agent thấy sai, xóa, gõ lại, vẫn sai, lặp đến hết giờ.
- **Đã sửa:** các chữ này gõ bằng phím `shift+<chữ thường>`. Đã thử trên ô nhập thật.

### 65. Người soát lỗi phá kết quả đúng (26/12/2026) · Đã sửa

- **Chuyện gì:** 20 trên 85 lần soát dùng hết 8.000 token để suy luận mà không ra câu trả lời, mất 35 đến 90 giây. Lần soát nhanh thay thế, không suy luận, bắt lỗi 17 trên 18 lần và gần như lần nào cũng sai; có bài đúng bị sửa thành sai. Một lần khác, người soát lấy con số phỏng đoán trong kế hoạch làm bằng chứng.
- **Đã sửa:** bỏ hẳn lần soát không suy luận (thay cho cách sửa ở mục 58), không có câu trả lời thì coi như không có ý kiến; trích dẫn từ bản kế hoạch không được tính là bằng chứng; kế hoạch không được nêu sẵn đáp số.

### 66. Hiểu dòng ✗ là hủy dòng ✓ ở văn bản khác (26/12/2026) · Đã sửa

- **Chuyện gì:** dòng đánh ✗ chỉ có nghĩa là dòng đó không áp dụng, agent lại dùng nó để bỏ một dòng ✓ ở văn bản khác.
- **Đã sửa:** ghi rõ trong lời dặn làm bài, lập kế hoạch và soát lỗi.

### 67. Gửi yêu cầu đầu tiên khi chưa xét hết điều kiện (26/12/2026) · Đang theo dõi

- **Chuyện gì:** agent gửi một yêu cầu hoàn tiền rồi mới tính ra đơn đó đã quá hạn. Thao tác không rút lại được.
- **Đã sửa:** phải kết luận xong mọi đối tượng, theo từng điều kiện, rồi mới gửi cái đầu tiên. Bài màn hình: nút duyệt, từ chối, ghi sổ được nhận ra cả khi mô hình quên khai báo.

### 68. V Pro im lặng làm mất 20 giây mỗi lần (26/12/2026) · Đã sửa

- **Chuyện gì:** trung bình mỗi bài có 1,5 lần cổng không trả chữ nào trong 25 giây rồi mới hỏi lại.
- **Đã sửa:** im lặng 10 giây thì gửi thêm một lượt giống hệt, bên nào trả lời trước thì dùng, bên kia hủy.

### 69. Hai bài song song cùng im lặng 13 phút (26/12/2026) · Chưa sửa được từ phía agent

- **Chuyện gì:** hai bài hết giờ trong `b0002` ghi 883 và 2.313 giây dù giới hạn là 600. Ở `b0001`, hai bài chạy song song cùng dừng và cùng chạy lại một lúc, nên khả năng cao là máy Codespace bị treo chứ không phải agent.
- **Cách tránh:** giữ tab Codespace mở, máy tính không ngủ. Chạy lại bài lẻ thì không được tính vào batch cũ.

### 70. Cuộn quá tay nên sót dòng trong danh sách (26/12/2026) · Đã sửa

- **Chuyện gì:** lời hướng dẫn ghi "cuộn 5 là khoảng nửa màn hình", đo thật thì 5 đã là 500 trên 605 điểm ảnh. Agent cuộn 8, 10 rồi 25 nên nhảy qua nhiều dòng, không thấy đủ nên cuộn lại từ đầu, hết giờ.
- **Đã sửa:** thêm thao tác `read_page`: tự cuộn mỗi lần 4 nấc từ đầu đến cuối trang, V Flash chép ra chữ. Chữ nằm lại trong hội thoại nên không phải xem lại.
- **Cách tránh:** con số ghi trong lời hướng dẫn phải đo trên máy thật trước.

### 71. Cho V Swift tự làm phần tìm hiểu của bài web (26/12/2026) · Đã bỏ

- **Chuyện gì:** V Swift nhanh hơn V Pro, nhưng trên bài mẫu `d1` nó tải nhầm hàng nghìn trang, sửa script nhiều lượt và quá giờ.
- **Kết luận:** V Pro làm mọi quyết định; V Flash chép chữ từ ảnh; V Swift nhìn xem điểm sắp bấm là nút gì và thay V Pro khi V Pro im lặng.

### 72. Chồng các chuỗi sao lưu cũ lên bản toàn phần mới (26/12/2026) · Đã sửa

- **Chuyện gì:** khi khôi phục, agent áp dụng mọi chuỗi hợp lệ theo thứ tự ngày, nên tệp chỉ có ở chuỗi cũ còn sót lại trong kết quả.
- **Nguyên nhân:** lời dặn đã có nhưng bước lập kế hoạch không được đọc nó.
- **Đã sửa:** bước lập kế hoạch đọc cả lời dặn riêng của loại bài; câu dặn viết rõ là chỉ giải nén một chuỗi.

### 73. Cắt phóng một chữ viết tay hơn 40 lần (26/12/2026) · Đã sửa

- **Chuyện gì:** một chữ trong phiếu thu không rõ, agent cắt và phóng to hết chỗ này đến chỗ khác, mất hơn 300 giây.
- **Đã sửa:** 6 bước liền chỉ soi ảnh thì bị nhắc xem lại ảnh nguyên và chốt cách đọc hợp lý nhất, 14 bước thì không cho soi tiếp. Ảnh nhỏ được phóng to sẵn trước khi đọc.

### 74. Không tin bản chép của `read_page` nên đọc lại (26/12/2026) · Đã sửa

- **Chuyện gì:** `read_page` đã chép đủ quy chế, V Pro nhìn ảnh nhỏ lại tưởng còn thiếu nên phóng to, cuộn lại, và đọc nhầm một con số.
- **Đã sửa:** kết quả ghi rõ là đã đọc trọn trang và bản chép đáng tin hơn ảnh nhỏ.

> Mục 75 đến 80 nằm ở nhánh `optimization/verified-execution` (bản 1.3.0rc), nên ở đây đánh số tiếp từ 81.

### 81. Hết hạn mức ngày của V Pro giữa batch, cháy 8 bài (27/12/2026) · Đã sửa ở bản 1.2.1

- **Chuyện gì:** batch `b0003` đến bài 78 thì V Pro từ chối mọi lượt gọi (mã 429), V Flash và V Swift vẫn trả lời. Agent tưởng chỉ hết lượt trong phút, nên mỗi lần thử chờ khoảng 8 phút, mỗi bài 3 lần thử.
- **Nguyên nhân:** V Pro có hạn mức riêng 40 triệu token mỗi ngày (tài liệu API v1.2, mục 3.8). Key của đội chạy batch cùng ngày với bộ thử Reason100, nên nhiều khả năng hai việc cộng lại vượt mức này. `b0002` dùng khoảng 35 triệu token V Pro mà không bị chặn, tức là một batch vẫn vừa một ngày nếu không dùng key vào việc khác.
- **Đã sửa:** bị từ chối 3 phút liền mà mô hình khác vẫn trả lời thì dừng bài với đúng lỗi `RateLimitError`; những lần thử sau biết ngay trong vài giây.
- **Cách tránh:** ngày chạy batch thì không chạy bộ thử nào bằng key của đội. Gặp dòng "HẾT HẠN MỨC NGÀY" thì bấm Ctrl+C, chờ V Pro mở lại rồi `track2 batch resume`.

### 82. Hết lượt gọi lúc gần xong thì bài không được chạy lại (27/12/2026) · Đã sửa ở bản 1.2.1

- **Chuyện gì:** hai bài của `b0003` bị từ chối sau giây 470, lúc đã có tệp kết quả. Agent kết thúc như bình thường nên `track2 batch resume` giữ nguyên, dù bài có thể còn dở.
- **Đã sửa:** `RateLimitError` luôn được báo ra ngoài. `resume` chỉ chạy lại bài hỏng vì `RateLimitError`, `ServiceUnavailableError`, `InternalServerError`, `APIConnectionError` hoặc bị ngắt; bài hết giờ thì không.

### 83. Hai bài ghi 1.973 và 2.506 giây (27/12/2026) · Chưa rõ nguyên nhân

- **Chuyện gì:** `d5.don-hang-b2b` s0100 và s0101 của `b0003` quá xa giới hạn 600 giây dù agent tự dừng ở giây 580. Giống mục 69, có thể máy Codespace bị treo. Chưa xem được nhật ký của hai bài này.
- **Lần sau:** xem mốc thời gian trong `trajectory.json` và `trial.log` của hai bài trước khi kết luận.

### 84. V Pro bị siết số lượt mỗi phút, bài màn hình hết giờ (28/12/2026) · Đã sửa ở bản 1.3

- **Chuyện gì:** từ 00:07 đến khoảng 01:20, V Pro chỉ nhận 30 đến 60 nghìn token mỗi phút (khoảng 3 lượt gọi của agent), trong khi ngày 26/12 nhận trên 120 nghìn. Bài `d6.han-muc-cong-no` hết giờ hai lần vì mỗi phút phải chờ 20 đến 40 giây. Khoảng 01:45 thì hạn mức thoáng trở lại.
- **Đã sửa:** mã 429 chỉ đóng riêng mô hình bị từ chối. Trong lúc V Pro đóng, V Flash làm tiếp tối đa 2 bước chỉ xem hoặc điền form; bước ghi, tệp kết quả và `finish` của V Flash bị bỏ, để V Pro làm. Hội thoại được rút gọn sớm hơn (20 nghìn token).
- **Cách tránh:** đo lại hạn mức ngay trước khi chạy batch, đừng dùng số đo của hôm trước.

### 85. Để V Flash đi nhiều bước liền thì nó đi vòng (28/12/2026) · Đã sửa

- **Chuyện gì:** cho 6 bước liền, không suy luận: mỗi bước V Flash chỉ bấm một chỗ, quay lại trang đã xem, làm hội thoại dài thêm mà không gần kết quả hơn.
- **Đã sửa:** tối đa 2 bước, có suy luận, được nhắc chỉ lấy dữ kiện còn thiếu và gộp thao tác vào một lần gọi.

### 86. Bị từ chối lượt gọi lúc sát giờ làm bài chạy lại từ đầu (28/12/2026) · Đã sửa

- **Chuyện gì:** gần hết giờ mà gặp 429 thì agent báo `RateLimitError`, kit xóa bài và chạy lại, mất thêm 9 phút mỗi lần.
- **Đã sửa:** không kịp chờ sang phút mới thì kết thúc như bài hết giờ, giữ phần đã làm. Chỉ khi hết hạn mức ngày mới báo `RateLimitError`.

### 87. Hết giờ soát lỗi vì chờ lượt gọi, bài mẫu `d1` tụt còn 0.375 (28/12/2026) · Đã sửa

- **Chuyện gì:** script in ra tổng 515.428.000, phần trừ 3.095.000 nhưng kết quả ghi 513.658.000, vì bỏ qua một phiếu hoàn của đơn tháng trước. Script có in cảnh báo mà agent không để ý. Bước soát lỗi có 60 giây thì dùng gần hết để chờ V Pro sang phút mới, nên không kịp báo.
- **Đã sửa:** giờ chờ lượt gọi không tính vào 60 giây; người soát phải cộng trừ lại các số trong báo cáo; báo cáo phải viết đủ phép tính và khớp với tệp.
- **Lần sau:** chạy lại bài mẫu có chấm điểm sau mỗi thay đổi về lượt gọi, không chỉ nhìn bài có "xong" hay không.

### 88. Batch `b0004` (bản 1.3) đạt 90.3 điểm, 9 bài hết giờ (28/12/2026)

- **Kết quả:** 100/100 bài, 91 xong, 9 hết giờ; `b0002` được 85.5, `b0001` được 80.3. Khoảng 40% thời gian là chờ V Pro hết bị từ chối theo phút, nên mỗi lượt gọi thừa đều đắt.

### 89. Thao tác đã quyết định đúng nhưng không được lưu (28/12/2026) · Đã sửa

- **Chuyện gì:** phần mềm hỏi "có chắc không" sau khi gửi. Agent gọi lại với `send_held = true` nhưng kèm cả tệp yêu cầu cũ, nên harness gửi lại từ đầu và lại bị hỏi, lặp tới hết giờ.
- **Đã sửa:** `send_held` luôn gửi phần đang chờ xác nhận. Khi sắp hết giờ, trang xác nhận được xác nhận ngay trong cùng lần gọi.

### 90. Đọc lại cùng một trang, cùng một kết quả nhiều lần (28/12/2026) · Đã sửa

- **Chuyện gì:** có bài 25–30% lượt gọi chỉ in lại dữ liệu đã có ở trên.
- **Đã sửa:** kết quả y hệt mà vẫn còn trong hội thoại thì không chép lại, agent được nhắc làm bước tiếp theo.

### 91. Danh sách dài làm mất phần cần đọc sẵn (28/12/2026) · Đã sửa

- **Chuyện gì:** phần mềm có hơn 1.000 hồ sơ. Bước đọc sẵn dùng hết số lượt tải cho hồ sơ cũ nên không tải tệp đính kèm, agent mất hơn 30 lượt đi tìm địa chỉ tệp.
- **Đã sửa:** hồ sơ mà đề nêu, hồ sơ còn chờ xử lý và hồ sơ liên quan được tải trước và xếp trước, kèm tệp đính kèm của chúng.
- **Lần sau:** mọi giới hạn (số lượt, thời gian, độ dài) phải chia phần cho việc quan trọng trước, và phải báo rõ phần nào chưa tải.

### 92. V Pro so sánh ngày sai: viết "28.11 < 31.10" (28/12/2026) · Đã sửa

- **Chuyện gì:** agent từ chối hai đơn hợp lệ vì phép so sánh này, rồi nhắc lại nó cả lúc rà soát.
- **Đã sửa:** `compare.py` tính lại mọi phép so sánh ngày và số tiền mà agent viết ra. Sai thì chặn thao tác ghi một lần và yêu cầu xét lại.

### 93. Ghi chú nói cùng một ý bằng từ khác thì bị xếp sai (28/12/2026) · Đã sửa

- **Chuyện gì:** quy định loại một tình trạng, ghi chú tả đúng tình trạng đó bằng từ khác, agent giữ lại vì không trùng chữ. Lần chạy này sai chỗ này, lần kia sai chỗ khác.
- **Đã sửa:** lời nhắc nói rõ phải xét theo ý nghĩa, kèm hai câu hỏi để phân xử.

### 94. Số trang vượt quá trang cuối thì phần mềm trả lại trang cuối (28/12/2026) · Đã sửa

- **Chuyện gì:** script lặp "đọc tới khi trống" đếm trang cuối tới 40 lần, agent thấy số liệu lạ nên kiểm đi kiểm lại.
- **Đã sửa:** `brok.rows` trả về rỗng khi đã qua trang cuối; thêm `brok.all_rows` đọc hết danh sách, mỗi dòng một lần.

### 95. Chữ số viết tay 8 và 5 bị đọc lẫn (28/12/2026) · Chưa sửa

- **Chuyện gì:** cả ba mô hình cùng đọc sai một số chứng từ viết tay ở `b0004`, trong khi `b0002` đọc đúng. Chưa có cách sửa chung nào đã thử là chắc hơn.

### 96. Danh sách "thao tác ghi" thiếu địa chỉ khi lệnh viết nhiều dòng (28/12/2026) · Đã sửa

- **Chuyện gì:** bước đọc sẵn dò lệnh gọi trong script bằng một mẫu quá hẹp, nên lệnh có ngoặc lồng nhau hoặc `encodeURIComponent(...)` trong đường dẫn không được liệt kê. Agent mất hơn 20 lượt tự tìm địa chỉ lập phiếu.
- **Đã sửa:** đếm ngoặc để lấy trọn tham số, và chép kèm đoạn script tạo ra dữ liệu gửi đi.

### 97. Bài web kết thúc mà chưa ghi gì (28/12/2026) · Đã sửa

- **Chuyện gì:** khi chạy thử bằng V Flash, agent báo xong dù chưa bấm lưu lần nào.
- **Đã sửa:** chưa có thao tác ghi nào thì hỏi lại đúng một lần; nếu kết luận đúng là không làm gì thì agent chỉ cần kết thúc lại.

### 98. Câu ghi chú lạ nằm sâu trong bảng bị bỏ sót khi xếp loại (28/12/2026) · Đã sửa một phần

- **Chuyện gì:** cùng nguyên nhân với mục 93. Script lọc theo từ khóa, câu lạ ở dòng 40 không ai nhìn tới.
- **Đã sửa:** bước đọc sẵn liệt kê mọi câu khác nhau trong cột chữ tự do, mỗi câu một lần; bước rà soát phải xét từng câu. Mô hình vẫn có thể hiểu sai nghĩa một câu.

### 99. Docker báo "all predefined address pools have been fully subnetted" (28/12/2026) · Đã sửa

- **Chuyện gì:** bài chạy thử bị dừng giữa chừng để lại container và mạng, lâu ngày hết dải địa chỉ, bài mới không khởi động được.
- **Lần sau:** trước mỗi batch, xóa container đã dừng của mình và chạy `docker network prune -f`.

### 100. Lại quên khoản của tháng trước dồn vào tháng này (28/12/2026) · Đã sửa một phần

- **Chuyện gì:** lỗi của mục 87 và các lần trước quay lại khi chạy thử bằng V Flash: agent bỏ đúng phiếu hoàn bị đẩy sang tháng sau, nhưng quên phiếu của tháng trước rơi vào tháng này. Bài mẫu `d1` còn 0.375.
- **Đã sửa:** đề hoặc quy ước có điều khoản đổi kỳ mà báo cáo không nhắc tới khoản của kỳ trước thì bị hỏi lại đúng một lần, yêu cầu liệt kê cả hai chiều.
- **Kết quả thử:** chạy lại thì V Flash đã tính đủ hai chiều, nhưng tự viết sai script tính tổng tiền hàng nên bài vẫn 0.375. Chưa thử bằng V Pro.
- **Lần sau:** số tổng phải khớp với số chi tiết trong cùng bài. Lần này tổng cả tháng nhỏ hơn tổng mua của một khách mà không ai để ý.

### 101. Bài chỉ tra cứu cũng bị nhắc "chưa ghi gì" (28/12/2026) · Đã sửa

- **Chuyện gì:** lời nhắc thêm ở mục 97 hiện cả ở bài tra cứu, nơi đề cấm tạo hay sửa. Mất gần một phút cho một lượt thừa.
- **Đã sửa:** đề nói là việc tra cứu, hoặc cấm tạo, sửa bất cứ thứ gì, thì không nhắc.

### 102. Đã liệt kê câu ghi chú mà script vẫn lọc theo từ khóa (28/12/2026) · Đã sửa

- **Chuyện gì:** sau khi sửa mục 98, một câu nói cùng ý bằng từ khác vẫn bị cộng nhầm.
- **Đã sửa:** yêu cầu script chép từng câu thành bảng "câu, quyết định" rồi tra bảng, không dò từ khóa. Chạy lại một lần bằng V Flash thì đúng.

### 103. Sửa mã mà quên ghi nhật ký (28/12/2026) · Đã bổ sung

- **Chuyện gì:** lần đẩy `0628220` sửa mã nhưng không kèm mục nào ở đây. Các mục 100 đến 102 được ghi bù.
- **Lần sau:** mỗi lần đẩy có sửa lỗi thì thêm mục nhật ký trong cùng lần đó.

### 104. Bảng nhập liệu hai trang bị gửi thành hai lần, phiếu nào cũng lập đôi (29/12/2026) · Đã sửa, chưa chạy batch

- **Chuyện gì:** ở batch `b0005`, agent tách một bảng hai trang thành hai yêu cầu nhưng yêu cầu nào cũng chứa thay đổi của cả hai trang. Phần mềm lưu cả hai nên mọi phiếu bị nhân đôi. Chỗ chặn gửi trùng cũ chỉ so nguyên yêu cầu, không so từng ô.
- **Đã sửa:** ô nhập gắn với một dòng mà đã có trong yêu cầu khác, hoặc đã lưu rồi, thì không gửi và báo rõ ô nào.

### 105. Batch dừng khi thread nghỉ (29/12/2026) · Đã sửa cách chạy

- **Chuyện gì:** `b0005` chạy ngầm, khoảng 5 phút sau khi thread gửi tin cuối thì máy bị tắt. Mất 30 phút.
- **Lần sau:** giữ một lệnh chờ chạy liên tục tới khi batch xong. Nếu bị tắt thì bật lại Docker rồi `track2 batch resume`.

### 106. So sánh kỳ dạng (tháng, năm) nên sai khi qua năm mới (29/12/2026) · Đã sửa, chưa chạy batch

- **Chuyện gì:** ở `b0005`, script coi tháng 10/2026 đứng sau tháng 5/2027 vì so cặp (tháng, năm). Script kiểm tra viết cùng cách nên cũng báo đúng.
- **Đã sửa:** script giữ kỳ theo dạng đó mà có so sánh thì kết quả kèm cảnh báo đổi sang (năm, tháng).

### 107. Bấm "Duyệt" khi đang chọn nhầm dòng cùng tên (29/12/2026) · Đã sửa một phần

- **Chuyện gì:** hai đơn của cùng một người nằm sát nhau. Agent bấm chọn dòng và bấm duyệt trong một lần gọi, dòng được chọn lại là dòng dưới, phần mềm không cho sửa lại.
- **Đã sửa:** lời nhắc yêu cầu nhìn thấy đúng dòng được tô rồi mới bấm nút ghi khi có dòng trùng tên.

### 108. Gửi một thư hai lần trên màn hình (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** bấm Gửi xong thì nút đổi thành "Đã lưu" và trang dài ra. Agent bấm lại, công cụ báo "nút đã đổi chỗ, nhắm lại", nên agent điền lại form và gửi bản thứ hai.
- **Đã sửa:** câu báo đó giờ nói rõ thư có thể đã được gửi, phải mở danh sách đã gửi để kiểm trước.

### 109. Làm theo thư đặt hàng cũ dù thư sau xin hoãn (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** ở `b0005`, agent tạo đơn theo thư đầu của một khách, trong khi thư sau của chính khách đó nói chưa chốt. Hai batch trước làm đúng.
- **Đã sửa:** lời nhắc chung và bước rà trước khi ghi đều hỏi: người này có thư sau xin hoãn, hủy, đổi không. Vẫn trả lời vào thư mới nhất.

### 110. Cách đếm ngày chỉ áp cho hạn đứng gần nhất (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** quy định nêu hạn chung, rồi hạn riêng cho một nhóm, rồi mới nói cách đếm ngày. `b0005` chỉ đếm ngày làm việc cho nhóm riêng nên coi một yêu cầu là quá hạn. Hai batch trước đếm cho cả hai hạn.
- **Sửa lần đầu chưa đủ:** câu nhắc chỉ nằm ở bước làm, không có ở bước lập kế hoạch. Chạy lại lần hai thì kế hoạch hiểu sai và cả bài sai theo. Một lần chạy đúng chưa chứng minh được gì.
- **Đã sửa:** thêm vào cả bước lập kế hoạch và câu hỏi lại khi không gửi thao tác nào: cách đếm nêu ở cuối câu áp dụng cho mọi hạn trong câu. Kết luận không điền vừa mẫu kết quả thì đọc lại điều khoản.

### 111. Tự điền ô ghi chú không ai yêu cầu (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** agent ghi lời giải thích vào ô ghi chú khi duyệt đơn, có batch ghi có batch không. Chưa rõ có bị trừ điểm không.
- **Đã sửa:** ô không bắt buộc thì để trống, trừ khi đề hoặc quy chế bảo ghi.

### 112. Tự đóng phiếu yêu cầu dù đề cấm làm việc khác (29/12/2026) · Đã sửa

- **Chuyện gì:** khi thử bản đang sửa, agent hoàn tiền đúng rồi tự đổi phiếu yêu cầu sang "Đã đóng". Đề không giao việc đó và dặn không làm thao tác nào khác. Kế hoạch đã tự thêm việc này.
- **Đã sửa:** kế hoạch chỉ gồm việc có trong đề hoặc quy chế. Đề dặn như vậy mà agent đổi trạng thái một loại hồ sơ khác thì bị hỏi lại một lần trước khi gửi.

### 113. Dùng số dư chốt đầu ngày thay vì tính từ hóa đơn và khoản thu (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** khi chạy thử lại một bài xét hạn mức, agent lấy số dư có sẵn trên trang khách hàng, bỏ qua khoản thu mới trong ngày mà nó đã đọc, nên từ chối nhầm một đơn. Ba batch trước làm đúng bài này.
- **Đã sửa:** quy chế nói cách tính thì phải tính đúng như vậy từ từng dòng. Bước rà trước khi ghi yêu cầu chạy script cộng trừ từng dòng cho mọi đối tượng.

### 114. Câu hỏi về khoản chuyển kỳ hiện ở bài không có chuyển kỳ (29/12/2026) · Đã sửa

- **Chuyện gì:** kế hoạch chép lại lời nhắc của chính mình về khoản chuyển kỳ, rồi bước kết thúc tưởng quy chế có điều khoản đó và hỏi lại. Dấu hiệu này có ở kế hoạch của 6 bài trong `b0005`; khi thử lại, một bài màn hình mất thêm khoảng một phút vì vậy.
- **Đã sửa:** chỉ tính câu có trong đề, tài liệu, hoặc câu trong kế hoạch không phải lời nhắc chép lại.

### 115. Trả lời cả thư chỉ hỏi giá (29/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** đề nêu việc riêng cho từng loại thư. Bản v1.5 gộp "chỉ hỏi giá" vào loại "yêu cầu báo tổng tiền" nên gửi thừa một thư. Các batch trước lúc gửi lúc không.
- **Căn cứ để sửa:** trong cùng một bài có một thư khác xin báo tổng tiền, nên hai loại là hai loại khác nhau.
- **Đã sửa:** mỗi thư, phiếu chỉ thuộc một loại và chỉ làm việc đề nêu cho loại đó. Loại đề gọi là "chỉ ..." thì không trả lời. Lần sửa đầu chưa đủ mạnh, kế hoạch vẫn gộp; phải nói rõ hơn mới đúng. Hai bài chạy lại đều đúng.

### 116. Lấy nhầm nhãn của ô trong bảng, vá regex nhiều lần, gõ đè kết quả đã tính (29/12/2026) · Đã sửa

- **Chuyện gì:** khi phân loại nhiều tệp, script lấy ô đầu dòng làm nhãn thay vì tên cột, nên mã số thuế và đầu số công khai bị xếp thành số điện thoại. Agent vá regex hơn mười lần, rồi gõ tay lại kết quả sau khi script lỗi và gõ thiếu một loại. Sai 3 trên 46 tệp.
- **Đã sửa:** thêm `brok.cells(path)` trả về từng ô kèm tên cột. Lời nhắc: gom hết giá trị và nhãn, in ra, đọc, rồi mới ghi; sai hai lần thì bỏ regex; không gõ đè lên kết quả đã tính. Chạy lại đúng cả 3 tệp.

### 117. Đọc nhầm một chữ số, một họ tên viết tay (29/12/2026) · Đã sửa

- **Chuyện gì:** số 8 viết tay bị đọc thành số 5 ở hầu hết các lần đọc cả trang. Hỏi lại "A hay B" thì mô hình ngả theo số nêu trước.
- **Các cách đã thử mà không được:** nhắc agent tự phóng to (nó cắt đúng một chữ số nên càng khó đọc); gửi nhiều mảnh cắt trong một lần gọi; bước kiểm tra còn bắt đổi số đúng thành sai vì tin bản chép đầu.
- **Đã sửa:** với phiếu điền tay, chương trình tự tìm chỗ có số phiếu và họ tên, cắt đủ cả con số, phóng to rồi hỏi từng mảnh một; hai lần đọc giống nhau thì sửa bản chép. Đo số phiếu: 16 trên 16 lần đúng. Câu chữ thì ngược lại, phóng to đọc kém hơn, nên chỉ đọc riêng trên ảnh nguyên.
- **Giới hạn:** không dùng cho phiếu in sẵn, vì ở đó mảnh cắt đọc kém hơn cả trang.
- **Bài học:** đo từng cách trên nhiều ảnh trước khi đưa vào agent, đừng chỉ sửa lời nhắc rồi chạy lại một bài.

### 118. Tải thử và chạy bài cùng lúc trên một key (29/12/2026) · Đã tránh

- **Chuyện gì:** vừa chạy một bài vừa đo ảnh bằng cùng key nên bài đó bị giới hạn lượt gọi, chậm gần gấp đôi.
- **Cách tránh:** mỗi lúc chỉ một việc dùng key, nhất là khi chạy batch.

### 119. Tìm đi tìm lại một dữ kiện đã có trong khi thao tác đã quyết định vẫn chờ gửi (29/12/2026) · Đã sửa

- **Chuyện gì:** một bài mẫu mọi khi chạy 3–5 phút lần này mất 8 phút 40 (vẫn được 1.0). Sau bước rà soát, agent chạy cùng một phép tìm hơn mười lần, mỗi lần viết khác một chút, ra đúng một dòng như cũ. Bộ chặn lặp chỉ xét kết quả dài trên 300 ký tự nên không thấy.
- **Đã sửa:** kết quả ngắn ra y hệt lần thứ ba thì báo là đã đủ dữ kiện, nhắc gửi các thao tác đang chờ và để V Pro suy nghĩ ở bước kế tiếp. Chưa thử được với V Pro thật vì đã hết hạn mức ngày.
- **Bài học:** đúng điểm chưa đủ, phải so cả thời gian với các lần chạy trước để thấy vòng lặp.

### 120. Coi thứ Bảy là ngày thường khi tính hệ số làm thêm (30/12/2026) · Đã sửa lời nhắc

- **Chuyện gì:** script gộp nhãn "T7" vào ngày trong tuần. Agent thấy ngày công chuẩn sai nên sửa chỗ đó, nhưng chỗ chọn hệ số làm thêm vẫn dùng cách hiểu cũ. Sai 2 trên 12 dòng.
- **Đã sửa:** phân loại ngày bằng `date.weekday()`, một hàm dùng cho mọi chỗ, in bảng ngày và hệ số trước khi tính. Chạy lại đúng.

### 121. Bấm "Từ chối" khi hộp chọn chưa đúng mã lý do (30/12/2026) · Đã sửa

- **Chuyện gì:** agent mở hộp chọn, bấm mục theo vị trí đoán rồi bấm nút ngay trong một lần gọi, nên ghi nhầm mã; thao tác này không sửa lại được.
- **Đã sửa:** trước lần bấm cuối, chương trình chụp màn hình và đọc hộp chọn; mã khác với mã nêu trong ghi chú, hay danh sách còn đang mở, thì dừng lại. Hai bài chạy lại đều đúng, mỗi bài phần chặn bắt được một lần.

### 122. Nhắm lệch một dòng nhiều lần liền rồi hết giờ (30/12/2026) · Đã sửa

- **Chuyện gì:** mô hình đọc điểm bấm đã thấy tên người khác, nhưng thông tin đó không được báo lại khi lần gọi là thao tác ghi.
- **Đã sửa:** tên hoặc mã dưới điểm bấm không có trong ghi chú thì dừng và nói đang ở dòng của ai. Đo trên ba batch: 6 trên 168 lần ghi bị dừng, 5 lần đúng là nhắm lệch.

### 123. Danh sách đã rà đủ nhưng chỉ gửi một thao tác (30/12/2026) · Đã sửa

- **Chuyện gì:** bước rà soát đang giữ một đơn. Agent gọi `send_held` kèm tệp có đủ ba đơn và ba thư, nhưng chương trình bỏ qua tệp, chỉ gửi đơn đang giữ. Sau đó các dòng hàng bị từ chối, V Flash lại kết thúc bài dù còn thiếu.
- **Đã sửa:** danh sách mới đi kèm `send_held` được gửi trọn; thao tác bị phần mềm từ chối thì phải xử lý hoặc xác nhận rồi mới được kết thúc. Chạy lại đủ ba đơn, ba thư.

### 124. Họ tên viết tay: hai lần đọc sai thắng một lần đọc đúng (30/12/2026) · Đã sửa

- **Đã sửa:** lần đọc của V Flash trên ảnh phóng to được tính hai phiếu (đo trước đó đúng 16 trên 16, V Swift thì không); bằng phiếu thì hỏi V Pro.

### 125. Liệt kê được khoản dồn vào nhưng lúc cộng lại bỏ sót (30/12/2026) · Đã sửa

- **Chuyện gì:** khoản hoàn của tháng trước đã được in ra và nhắc trong báo cáo, nhưng công thức lọc theo đơn của tháng nên không trừ. Lỗi này lúc có lúc không ở bài mẫu d1 từ những bản đầu. Báo cáo có nhắc tới khoản đó nên bước hỏi lại bị bỏ qua.
- **Đã sửa:** luôn hỏi lại, và bắt in hai tổng (theo kỳ áp dụng, và thật sự đã trừ) để so. Bài mẫu từ 0.375 lên 1.0, mới chạy lại một lần.

### 126. V Pro không còn đủ hạn mức cho batch thứ hai trong ngày (30/12/2026) · Đã đổi cách chia việc

- **Chuyện gì:** `b0006` dùng 25,9 triệu token V Pro, trong đó 24,1 triệu là các bước thao tác, còn hạn mức mỗi ngày là 40 triệu. Khi V Pro hết hạn mức, bản cũ dừng cả bài.
- **Đã đổi:** bài web và bài tệp để V Flash (có suy luận) thao tác; V Pro vẫn lập kế hoạch, quyết định và rà soát. V Pro hết hạn mức ngày thì V Flash nhận luôn các vai đó. V Flash cũng bị từ chối thì lỗi vẫn báo đúng tên gốc.
- **Giới hạn:** phần chuyển vai mới kiểm bằng test với cổng giả lập, chưa gặp thật.

### 127. Để V Flash tự thao tác trên màn hình thì hết giờ (30/12/2026) · Đã tránh

- **Chuyện gì:** thử giao cả bài màn hình cho V Flash: 547 giây, chưa xong và ghi thiếu. Các bài web và tệp thử cùng lúc thì đúng.
- **Đã tránh:** bài màn hình vẫn do V Pro thao tác.
- **Cách né:** đổi mô hình thì thử riêng từng loại việc, không lấy kết quả loại này suy ra loại khác.

### 128. Chạy thử hai bài cùng lúc làm bài màn hình hết giờ (30/12/2026) · Đã tránh

- **Chuyện gì:** chạy thử một bài màn hình song song với một bài khác: cổng từ chối 7 lần, bài hết giờ khi còn một lần bấm. Chạy lại một mình thì đúng, nhưng mất 545 giây và vẫn bị từ chối 10 lần, vì V Pro lúc này được ít lượt mỗi phút.
- **Cách né:** luôn chạy từng bài một (`-n 1`), kể cả khi chạy thử. Bài màn hình còn sát giờ, là việc cần tối ưu tiếp ở vòng 2.

### 129. Đọc trang đầu của danh sách dài mà tưởng đã đọc hết (30/12/2026) · Đã sửa, đang kiểm trong batch

- **Chuyện gì:** ở bài thứ tư của lần chạy `b0008` đầu tiên, V Flash lọc trên kết quả của `brok.rows`, vốn chỉ trả 50 dòng của trang đầu. Nó kết luận "không có chứng từ nào sau ngày chốt" rồi ghi thừa bốn điều chỉnh. V Pro rà lại cũng không thấy, vì kết quả in ra không nói là còn trang sau.
- **Đã sửa:** `brok.rows` tự in cảnh báo khi danh sách còn trang sau và chỉ sang `brok.all_rows`; lời dặn cũng ghi rõ. Dừng lần chạy đầu ở bài 8 và chạy lại `b0008` từ đầu bằng bản đã sửa.
- **Cách né:** công cụ trả về một phần dữ liệu thì phải tự nói ra, không trông vào việc mô hình nhớ.

### 130. Dừng batch mà tiến trình con vẫn chạy và ghi tiếp (30/12/2026) · Đã sửa

- **Chuyện gì:** dừng `track2 batch run` để chạy lại, nhưng `harbor run` do nó mở vẫn sống và ghi thêm một bài vào thư mục của lần chạy mới. Thấy ngay nên bỏ cả hai, chạy lại từ đầu; không tệp nào của lần cũ lẫn vào batch.
- **Cách né:** dừng cả `track2 batch` lẫn `harbor run`, kiểm lại không còn tiến trình nào rồi mới bắt đầu lần mới. Tín hiệu Ctrl+C không có tác dụng với tiến trình chạy nền.

### 131. Vòng 2 chạy theo điều kiện khác vòng 1 (30/12/2026) · Đã đổi, đã chạy thử 12 bài

- **Khác gì:** lỗi cổng và hết giờ không được chạy lại; mỗi bài có hạn mức riêng 30 lượt, 300.000 token mỗi phút và 5 lượt cùng lúc; bài màn hình làm bằng đường khác thì bị loại.
- **Đã đổi:** V Pro thao tác lại ở mọi bài như bản được 95,8. Tối đa 4 lượt gọi cùng lúc. Lỗi cổng thì chờ và gọi lại đến khi hết giờ, không dừng bài; nếu không gọi được nữa thì giữ kết quả đang có. Bài màn hình không còn lệnh shell, script chỉ được tính toán và đọc, ghi tệp của đề.
- **Khi chạy batch vòng 1** thì thêm `--ak rerun=true` để lỗi cổng báo ra và `batch resume` chạy lại được.

### 132. Tưởng câu trả lời luôn về từng đoạn (30/12/2026) · Đã sửa, mới thử với cổng giả lập

- **Chuyện gì:** agent bỏ cuộc sau 18 đến 25 giây im lặng. Nếu đường nối của vòng 2 gom cả câu trả lời rồi mới gửi, mọi lượt suy nghĩ lâu của V Pro sẽ bị bỏ, và V Swift trả lời thay. Phát hiện khi thử image với một cổng giả lập kiểu đó.
- **Đã sửa:** agent tự nhận ra câu trả lời có về từng đoạn hay không; không thì kiên nhẫn chờ và không hỏi lặp.

### 133. V Flash loay hoay ở bài web khó đến hết giờ (30/12/2026) · Vòng 2 đã tránh

- **Chuyện gì:** trong `b0008`, V Flash tính đúng rồi nhưng không tìm ra chỗ ghi trên phần mềm, xem lại cùng một trang nhiều lần, hết giờ mà chưa ghi gì.
- **Cách né:** vài bài thử đúng chưa đủ để kết luận mô hình nhỏ thay được mô hình lớn. Vòng 2 không phải tiết kiệm V Pro nên V Pro thao tác lại.

### 134. Bấm "Từ chối" trong khi định bấm "Duyệt" (30/12/2026) · Đã sửa, chạy lại đúng 1 lần

- **Chuyện gì:** ở một bài màn hình, V Pro vừa từ chối đơn thứ nhất xong thì dùng lại đúng tọa độ nút đó cho đơn thứ hai, dù ghi chú của chính nó viết "bấm Duyệt". Đơn đúng bị từ chối và phần mềm không cho sửa lại.
- **Nguyên nhân:** agent chỉ kiểm mã lý do khi từ chối, chưa so tên nút dưới điểm bấm với tên nút trong ghi chú.
- **Đã sửa:** trước cú bấm cuối, đọc chữ trên nút dưới điểm bấm. Ghi chú nói duyệt mà nút là từ chối (hoặc ngược lại) thì không bấm và đưa lại ảnh hiện tại.

### 135. Không thấy form ghi vì nhiều trang gửi về cùng một địa chỉ (30/12/2026) · Đã sửa, chạy lại đúng 1 lần

- **Chuyện gì:** phần xem trước trang web chỉ giữ một form cho mỗi địa chỉ nhận. Phần mềm có vài trang gửi về cùng một địa chỉ, nên form cần dùng không có trong danh sách và agent mất nhiều phút đi tìm.
- **Đã sửa:** form khác trường thì liệt kê riêng, kèm tên trang chứa nó.

### 136. Nén hội thoại quá sớm và nén cả khi sắp hết giờ (30/12/2026) · Đã sửa, chạy lại đúng 1 lần

- **Chuyện gì:** ngưỡng nén 20.000 token đặt cho hạn mức mỗi phút của vòng 1. Dữ kiện bị tóm tắt rơi mất nên agent phải tra lại; một bài hết giờ khi đang nén, chưa kịp ghi tệp kết quả.
- **Đã sửa:** nâng ngưỡng lên 32.000 token, và không nén khi còn dưới 90 giây.

### 137. Quy tắc dồn khoản sang kỳ sau chỉ được nhắc lúc kết thúc (30/12/2026) · Đã sửa, chạy lại đúng 1 lần

- **Chuyện gì:** câu hỏi kiểm tra ở mục 125 chỉ hiện khi agent gọi kết thúc. Bài làm chậm thì đến lúc đó không còn giờ để tính lại, và lỗi cũ quay lại.
- **Sửa lần một chưa đủ:** nhắc ngay trong lời mở đầu, nhưng kế hoạch lập trước đó chỉ ghi một chiều (khoản bị đẩy đi) và agent làm theo kế hoạch.
- **Đã sửa:** đưa lời nhắc vào cả lúc lập kế hoạch; lúc kết thúc vẫn hỏi lại.

### 138. Bản chép bài mẫu để chạy thử bị thiếu tệp (30/12/2026) · Đã sửa

- **Chuyện gì:** một bài mẫu được 0 điểm vì tệp đính kèm trong thư trả về 404. Tệp đó có trong bộ kit, nhưng bản chép để chạy thử lại thiếu. Lỗi ở cách chạy thử, không phải ở agent.
- **Cách né:** chép bài mẫu xong thì so danh sách tệp với bản gốc rồi mới chạy. Điểm thấp bất thường thì xem môi trường trước khi sửa agent.

### 139. Đọc trước 600 trang nhưng lại là các trang cũ nhất (30/12/2026) · Đã sửa, chạy lại đúng 1 lần

- **Chuyện gì:** danh sách có hơn 2.600 đơn, phần đọc trước lấy 120 đơn đầu rồi thêm vài trăm đơn theo thứ tự không liên quan tới đề. Các đơn của tháng được hỏi thì thiếu, agent mất khoảng 3 phút tải lại từng nhóm và hội thoại bị nén giữa chừng.
- **Đã sửa:** dòng nào có tháng nêu trong đề (và tháng liền trước) thì mở trang chi tiết trước.

### 140. Image phải giống ZIP từng file (30/12/2026) · Đã tránh

- **Chuyện gì:** Python tự tạo `__pycache__` khi chạy, và Docker mặc định thêm một phần "attestation" vào image xuất ra, dễ làm lệch yêu cầu "khớp từng file" và "đúng 1 image".
- **Đã tránh:** đóng gói chỉ bằng `packaging/pack.py`: lấy mã từ một commit, dựng image với `--provenance=false --sbom=false`, so mã băm từng file, chạy phép thử mục 7, rồi mới tính sha256.
- **Lần sau:** không nén tay, không dựng lại image sau khi đã tính sha256 (dựng lại thì mã đổi).

### 141. Không xóa được nhánh GitHub từ máy đám mây, và bản sao lưu đầu tiên bị hỏng (30/12/2026) · Đã sửa phần sao lưu

- **Chuyện gì:** lệnh xóa nhánh bị ngắt, gọi qua API thì bị từ chối (403). Trước đó, `git bundle verify` báo ổn nhưng thử khôi phục thì thiếu dữ liệu.
- **Nguyên nhân:** máy đám mây không được phép xóa nhánh (giống lỗi đẩy tag ở mục 16). Bản sao lưu hỏng vì repo trên máy chỉ có một phần lịch sử.
- **Đã sửa:** tải đủ lịch sử (`git fetch --unshallow`), tạo lại và thử khôi phục thành công cả ba nhánh.
- **Lần sau:** xóa nhánh trên trang GitHub. Bản sao lưu nào cũng phải thử khôi phục, không chỉ tin lệnh kiểm tra.

### 142. Script của mô hình hay gọi một tham số không có (30/12/2026) · Đã sửa

- **Chuyện gì:** `brok.rows` nhận `fresh=True` để hỏi lại phần mềm, nên mô hình viết luôn `brok.page(..., fresh=True)`. Hàm đó không nhận nên báo lỗi: 45 lần trong các lần chạy thử, mỗi lần mất thêm một lượt gọi.
- **Đã sửa:** các hàm đọc trang đều nhận `fresh`.
- **Cách né:** đếm lỗi lặp lại trong nhật ký chạy của mọi bài rồi sửa công cụ, thay vì dặn thêm mô hình.
