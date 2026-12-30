# Brok Assistant: AI agent xử lý office tasks

**Official Agent version 1.0 (v1.0)** · bản cập nhật 2.0 cho Vòng 2 (31/12/2026)

A bilingual (Vietnamese–English) AI agent that plans, executes and checks office tasks, built for VNPT AI Hackathon 2026, Track 2: The Builder.

> [!NOTE]
> Đây là bản chính thức đầu tiên. Kết quả đã đo và phần chưa thử nằm ở mục [Đã thử đến đâu](#đã-thử-đến-đâu).

![Toàn cảnh agent: máy của đội, gateway VNPT và container của từng bài](docs/images/tong-quan.png)

## Chạy agent

Cần bộ kit của ban tổ chức (tải ở portal), Docker, Python 3.12 và `.env.team` trong thư mục kit. Agent không cần thêm thư viện nào ngoài `harbor==0.27.0` mà kit đã cài.

```bash
cd <thư mục kit>
ln -s <thư mục repo>/brok_agent brok_agent        # để kit tìm thấy agent

# Thử một bài mẫu (bài mẫu có chấm điểm)
track2 run -p tasks/examples/<tên bài> --agent-import-path brok_agent.agent:BrokAgent -o jobs --job-name thu1

# Xem điểm, thời gian, token
python <thư mục repo>/scripts/summary.py jobs/thu1
```

Chạy cả 100 bài rồi đóng gói để nộp:

```bash
track2 batch run --batch-id b0004 --agent-import-path brok_agent.agent:BrokAgent -n 1 --ak rerun=true
track2 submit pack b0004
```

- Mỗi `batch-id` chỉ dùng một lần. Không mở ra sửa file ZIP, sửa là 0 điểm.
- **Nên chạy `-n 1`.** Một khóa được 20 lượt gọi và khoảng 200 nghìn token mỗi phút, 150 triệu token mỗi ngày, chung cho cả ba mô hình. Token của V Pro bị tính nặng hơn khoảng 1,6 lần (đo ngày 26/12/2026). Chạy `-n 2` thì hai bài phải chờ nhau, bài dài dễ hết 10 phút.
- Batch dừng giữa chừng thì chạy tiếp bằng `track2 batch resume b0004`.
- **V Pro có hạn mức riêng 40 triệu token mỗi ngày.** Một batch dùng gần hết, nên ngày đó không chạy bộ thử nào khác bằng key của đội. Terminal báo "HẾT HẠN MỨC NGÀY" thì bấm Ctrl+C, chờ V Pro mở lại rồi `resume`.
- Đổi cấu hình khi thử: thêm `--ak tên=giá_trị`, ví dụ `--ak model_files=pro`. Danh sách nằm trong `brok_agent/config.py`.

Kiểm thử không cần Docker và không gọi mô hình:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Đã thử đến đâu

**Điểm trên cổng nộp bài:** batch `b0001`, bản 1.0, được **80,3**; batch `b0002`, bản 1.1, được **85,5** (8 giờ 50 phút, 36,6 triệu token); batch `b0004`, bản 1.3, được **90,3** (8 giờ 54 phút, 41 triệu token, 9 bài hết giờ); batch `b0005`, bản 1.4, được **92,9** (8 giờ 20 phút, 3 bài hết giờ); batch `b0006`, bản 1.6, được **95,8** (8 giờ 46 phút, 1 bài hết giờ). Batch `b0003`, bản 1.2, dừng ở bài 78 vì V Pro hết hạn mức ngày, không nộp.

### Bản 2.0 cho Vòng 2 (31/12/2026)

Làm lại theo hướng dẫn nộp bài Vòng 2, chi tiết ở mục 130–139 trong `nhat-ky.md`:

- **V Pro làm chính ở mọi bài:** lập kế hoạch, thao tác, quyết định và rà soát, như bản 1.6. V Flash đọc trang, đọc ảnh quét, tóm tắt và làm thay khi V Pro bị từ chối liên tục. V Swift đọc tên nút dưới điểm sắp bấm.
- **Vòng 2 không chạy lại bài lỗi:** gặp lỗi cổng thì agent chờ rồi gọi lại đến khi hết giờ, giữ kết quả đang có. Tối đa 4 lượt gọi cùng lúc. Chạy batch kiểu Vòng 1 thì thêm `--ak rerun=true` để lỗi cổng báo ra và `resume` được.
- **Bài màn hình chỉ làm qua màn hình:** không có lệnh shell; script chỉ được tính toán và đọc, ghi tệp của đề.
- **Sửa lỗi:** chặn bấm "Từ chối" khi định bấm "Duyệt", thấy đủ form ghi của phần mềm, không nén hội thoại lúc sắp hết giờ, nhắc quy tắc dồn khoản từ đầu.

Chạy thử chiều 30/12 bằng mô hình thật, 12 bài, từng bài một. Lượt đầu 8 bài đúng, 4 bài sai; một trong bốn bài sai là do bản chép bài mẫu bị thiếu tệp. Sửa xong thì chạy lại 4 bài đó, mỗi bài đúng một lần (bài doanh số phải sửa hai lần). Bài mẫu có chấm được 1.0 ở cả 5 bài; bài công khai không có chấm điểm ở máy đội nên so với kết quả đã soát. Buổi thử này khóa của đội bị giới hạn lượt gọi chặt hơn Vòng 2, nên thời gian đo được dài hơn. **Chưa chạy cả 100 bài và chưa đo độ ổn định qua 3 lần.**

### Bản 1.7 (30/12/2026)

Hai thay đổi, chi tiết ở mục 120–129 trong `nhat-ky.md`:

- **Sửa lỗi:** năm bài làm sai mới của `b0006` và lỗi cộng thiếu khoản dồn từ kỳ trước. Mỗi bài đã chạy lại bằng V Pro và đúng một lần.
- **Chia lại việc cho ba mô hình:** V Pro vẫn lập kế hoạch, quyết định và rà soát ở mọi bài, và tự thao tác ở bài màn hình. Ở bài web và bài tệp, V Flash (có bật suy luận) làm các bước thao tác. Khi V Pro hết hạn mức ngày, V Flash làm thay để bài không dừng giữa chừng.

Cách chia này mới thử trên ít bài, chưa có điểm của cả batch.

### Bản 1.6 (29/12/2026)

Đọc lại cả 100 bài của `b0005` theo đề và quy chế thì thấy thêm hai bài sai và một lỗi mới có ở bản 1.5 (mục 115–118 trong `nhat-ky.md`): mỗi thư chỉ thuộc một loại và chỉ làm việc đề nêu cho loại đó; ô trong bảng đi kèm tên cột; số phiếu và họ tên viết tay được tự cắt, phóng to và đọc lại.

Chạy lại bằng V Pro, bản cuối của từng phần sửa, so với kết quả tự soát (bài công khai không có chấm điểm ở máy đội):

| Bài công khai | `b0005` | Bản 1.6 |
| --- | --- | --- |
| `d3.ra-soat-du-lieu-ca-nhan.s0100` | sai 3 trên 46 tệp | cả 3 tệp đúng |
| `d4.hoa-don-viet-tay.s0100` | sai số phiếu | đúng 1 lần với bản cuối; các cách sửa trước đó còn sai |
| `d4.hoa-don-viet-tay.s0102`, `s0104` | đúng | đúng |
| `d5.don-hang-b2b.s0100`, `s0101` | `s0100` tạo thừa đơn | đúng đơn, không gửi thư thừa |
| `d5.tra-cuu-bao-hanh.s0103`, `d6.hoan-tien.s0101` | đúng | giống `b0005` |

Hai bài mẫu có chấm điểm (`d3`, `d6`) đều được 1.0, nhưng `d6` mất 8 phút 40 vì tìm đi tìm lại một dữ kiện (mục 119). Phần chặn thêm sau đó mới qua kiểm thử đơn vị và một lần chạy bài `d6` bằng V Flash thay cho V Pro (1.0, 2 phút 34; vòng lặp không xuất hiện nên phần chặn chưa được dùng tới), vì V Pro đã hết hạn mức ngày.

Chưa chạy trọn batch với bản này.

### Bản 1.5 (29/12/2026)

Sửa theo các bài làm sai của `b0005` (mục 104–114 trong `nhat-ky.md`): không lưu một ô nhập hai lần, không gửi một thư hai lần, so sánh kỳ đúng khi qua năm mới, nhìn đúng dòng trước khi bấm duyệt, thư sau xin hoãn thì không làm theo thư trước, cách đếm ngày áp cho mọi hạn trong câu, không tự đóng phiếu yêu cầu khi đề không giao.

Sáu bài công khai bị nghi sai ở `b0005`, chạy lại mỗi bài một lần bằng V Pro. Bài công khai không có chấm điểm ở máy đội, nên chỉ so kết quả với `b0002` và `b0004` hoặc tự đọc quy chế:

| Bài công khai | `b0005` | Bản đang sửa của 1.5 |
| --- | --- | --- |
| `d1.dieu-chinh-ton-kho.s0106` | lập phiếu hai lần | mỗi mã một phiếu, 322 s |
| `d2.max-theo-nhom.s0100` | so sai kỳ | giống `b0002`, `b0004`, 360 s |
| `d2.duyet-don-nghi-phep.s0100` | duyệt nhầm dòng | đúng dòng, 374 s |
| `d5.chon-nha-cung-cap.s0103` | gửi thư hai lần | một thư, 419 s |
| `d5.don-hang-b2b.s0100` | tạo thừa một đơn | không còn đơn thừa, 268 s |
| `d6.hoan-tien.s0106` | coi là quá hạn | lần đầu tự đóng phiếu yêu cầu, lần hai lại coi là quá hạn; sửa thêm rồi đúng 2 lần liền |

Bốn bài mẫu có chấm điểm (`d1`, `d2`, `d3`, `d6`) đều được 1.0, mỗi bài một lần. Chưa chạy trọn batch với bản này.

### Bản 1.4 (28/12/2026)

Sửa theo 9 bài hết giờ và các bài làm sai của `b0004` (mục 88–95 trong `nhat-ky.md`): hồ sơ mà đề nêu hoặc còn chờ xử lý được đọc sẵn đủ kèm tệp đính kèm, thao tác đã quyết định luôn được lưu, không đọc lại trang cũ, phép so sánh ngày và số tiền được tính lại bằng mã.

Bốn bài công khai hết giờ hoặc không lưu được ở `b0004`, chạy lại mỗi bài một lần với các bản đang sửa dở của 1.4:

| Bài công khai | `b0004` | Bản 1.4 |
| --- | --- | --- |
| `d6.ap-dung-ma-giam-gia.s0103` | hết giờ | xong, 426 s, cùng kết quả với `b0002` |
| `d1.dieu-chinh-ton-kho.s0105` | không lưu được phiếu nào | xong, 429 s, cùng kết quả với `b0002` |
| `d6.cong-tac-phi.s0102` | hết giờ | xong, 521 s, cùng kết quả với `b0002` (trước khi sửa mục 91 cho tệp đính kèm) |
| `d5.doi-chieu-ba-ben.s0101` | hết giờ | chưa thử được: V Pro hết hạn mức ngày |

Bước đọc sẵn đã chạy riêng trên cả 50 bài có phần mềm, không bài nào lỗi.

### Bản 1.3 (28/12/2026)

V Pro có lúc chỉ nhận khoảng 3 lượt gọi mỗi phút. Khi đó V Flash xem tiếp hoặc điền form, còn mọi quyết định, bước lưu và tệp kết quả vẫn do V Pro làm. Đã chạy thử mỗi bài một lần, lúc V Pro bị siết hoặc vừa thoáng lại:

| Bài công khai | Trước đó | Bản 1.3 |
| --- | --- | --- |
| `d2.duyet-chi-quy.s0100` | hết giờ ở `b0002` và `b0003` | xong, 361 s |
| `d6.han-muc-cong-no.s0100` | hết giờ hai lần khi V Pro bị siết | xong, 484 s |
| `d5.doi-chieu-ba-ben.s0100` | xong, 339 s | xong, cùng kết quả, 445 s |
| `d5.don-hang-b2b.s0101` | hết giờ ở `b0003` | vẫn hết giờ, 536 s (chạy chung lượt gọi với bài khác), đã gửi đơn và thư |

Bài mẫu có bộ chấm: `d1.tra-cuu-doanh-so` 1.0 (526 s, trước khi sửa mục 87 được 0.375), `d6.huy-doi-don` 1.0 (149 s).

Bài công khai không có bộ chấm nên "xong" không có nghĩa là chắc chắn đúng.

### Bản 1.2 (26/12/2026)

Chạy lại 11 bài, phần lớn từng sai hoặc hết giờ ở batch `b0002`, hai bài cùng lúc. Bài công khai không có bộ chấm: kết quả là so với các batch trước và tự kiểm từ tài liệu của đề, không phải điểm chính thức.

| Bài công khai | Batch `b0002` | Bản 1.2 | Thời gian |
| --- | --- | --- | --- |
| `d1.duyet-phieu-chi-gui.s0105` | hết bước, chưa làm gì | làm đủ 2 phiếu | 296 s |
| `d1.nhap-kho-theo-giao-hang.s0106` | hết giờ | làm xong, giống `b0001` | khoảng 270 s |
| `d3.don-thu-muc-chung.s0100` | gán nhầm tệp | khớp cách tính riêng, 16 tệp | 450 s |
| `d3.don-thu-muc-chung.s0102` | xong | cùng kết quả | 335 s |
| `d3.phan-tich-nhat-ky.s0100` | đếm sai số lỗi | đúng theo dòng ✓ | khoảng 360 s |
| `d4.xem-tim-hoa-don.s0103` | hết bước | điền và lưu đủ 4 ô | 135 s |
| `d5.chon-nha-cung-cap.s0103` | loại hết ứng viên | chọn được và gửi thư | 259 s |
| `d5.doi-chieu-ba-ben.s0100` | từ chối nhầm một phiếu | duyệt đúng cả 4 | 339 s |
| `d6.han-muc-cong-no.s0100` | hết bước | đúng cả 3 đơn (lần đầu hết lượt gọi, tự chạy lại) | 447 s |
| `d6.hoan-tien.s0105` | gửi khoản đã quá hạn | chỉ gửi khoản còn hạn | 190 s |
| `d3.khoi-phuc-sao-luu.s0100` | trộn chuỗi sao lưu cũ | chỉ dùng chuỗi mới nhất (lần đầu còn sai, sửa thêm rồi đúng) | 257 s |

Sáu bài khác loại chạy thêm để tìm lỗi mới: `d2.duyet-thanh-toan-ncc.s0100`, `d4.tim-hoa-don.s0100`, `d6.ap-dung-ma-giam-gia.s0103` giống hoặc tốt hơn batch trước; `d5.ho-so-du-thau.s0104` và `d4.hoa-don-viet-tay.s0102` lần đầu lộ lỗi, sửa rồi chạy lại thì đúng (216 s và 76 s); `d6.duyet-nghi-phep.s0100` xong trong khoảng 310 s, trước là 503 s.

| Bài mẫu có bộ chấm | Điểm | Thời gian | Bản 1.1 |
| --- | --- | --- | --- |
| `d1.tra-cuu-doanh-so` | 1.0 | 236 s | 276–509 s |
| `d2.tra-nhieu-ma` | 1.0 | 38 s | 168 s |
| `d3.chuyen-du-lieu-cu` | 1.0 | 330 s | 230 s |
| `d6.huy-doi-don` | 1.0 | 130 s | 202 s |

Mỗi bài mẫu chỉ chạy một lần, chung lượt gọi với bài khác.

### Bản 1.1 (25/12/2026)

Chạy lại khoảng 40 bài công khai, đủ các loại hay sai. Bài công khai không có bộ chấm: kết quả dưới đây là so với batch `b0001` và tự tính tay từ tài liệu của đề, không phải điểm chính thức.

| Bài công khai | Batch `b0001` | Bản 1.1 | Thời gian |
| --- | --- | --- | --- |
| `d5.cap-nhat-thong-tin-khach.s0100` | hết giờ | làm đủ mọi việc | 378 s |
| `d6.han-muc-cong-no.s0113` | xong nhưng chưa thao tác trên phần mềm | đúng cả 3 đơn | 496 s |
| `d6.han-muc-cong-no.s0100` | hết giờ | làm đủ mọi việc | 492 s |
| `d3.sua-cau-hinh.s0101` | sai 2 chỗ | khớp cách tính tay | 364 s |
| `d3.don-thu-muc-chung.s0100` | sai 4 tệp | khớp cách tính tay | 347 s |
| `d3.ra-soat-du-lieu-ca-nhan.s0100` | tìm được 11 tệp | tìm được 25 tệp | 451 s |
| `d4.hoa-don-viet-tay.s0100` | đọc nhầm một chữ | đọc đúng | 225 s |
| `d6.cong-tac-phi.s0100` | xong | cùng kết quả | 237 s |
| `d6.duyet-nghi-phep.s0100` | xong | cùng kết quả | 503 s |

Lần chạy đầu của `d6.duyet-nghi-phep.s0100` bằng bản 1.1 bị hết giờ khi chạy song song với bài khác; chạy một mình thì xong. Bài màn hình vẫn là phần dễ hết giờ nhất.

Bài mẫu có bộ chấm, chạy bằng bản 1.1:

| Bài mẫu | Điểm | Thời gian |
| --- | --- | --- |
| `d1.tra-cuu-doanh-so` | 1.0 cả 3 lần sau khi sửa (trước đó 0.375 hai lần) | 276–509 s |
| `d2.tra-nhieu-ma` | 1.0 | 168 s |
| `d3.chuyen-du-lieu-cu` | 1.0 | 230 s |
| `d6.huy-doi-don` | 1.0 | 202 s |

### Bản 1.0 (24/12/2026)

Chạy thật với mô hình VNPT ngày 24/12/2026, mỗi bài một lần trừ khi ghi khác. Bài `d2`, `d3`, `d6` chạy đúng ảnh gốc của đề và container không có mạng ra ngoài:

| Bài | Loại | Kết quả | Thời gian | Token |
| --- | --- | --- | --- | --- |
| Mẫu `d1.tra-cuu-doanh-so` | web | 1.0 | 451 s | 433 nghìn |
| Mẫu `d2.tra-nhieu-ma` | Excel | 1.0 cả 4 lần | 49–64 s | 20–25 nghìn |
| Mẫu `d3.chuyen-du-lieu-cu` | tệp | 1.0 | 157 s | 224 nghìn |
| Mẫu `d6.huy-doi-don` | web | 1.0 | 166 s | 159 nghìn |
| Công khai `d4.xem-bao-cao` | màn hình | làm xong, không có bộ chấm | 408 s | 181 nghìn |
| Công khai `d2.duyet-chi-quy` | màn hình | làm xong, không có bộ chấm | 406 s | 236 nghìn |
| Công khai `d6.duyet-nghi-phep` (quy chế tự viết thay bản gốc) | desktop | đúng cả 2 đơn | 485 s | 469 nghìn |
| 3 ảnh hóa đơn tự tạo | ảnh | đúng cả 3 | 68 s | 29 nghìn |
| Bài tự tạo: hóa đơn trong PDF quét, ảnh nằm ngang, ảnh PNG, quy định trong Word, không có mạng | ảnh, tài liệu | đúng cả 3 | 82 s | 58 nghìn |

Lần đầu bài `d1.tra-cuu-doanh-so` chỉ được 0.375, vì agent bỏ sót phiếu hoàn tiền của tháng trước lập sau ngày khóa sổ. Bản 1.0 đã sửa bằng lời hướng dẫn chung, không ghi đáp án riêng cho bài nào.

Chưa thử, hoặc chưa đủ để kết luận:

- Hai bài mẫu `d4` và `d5` đạt 1.0 với bản 1.0 trên Codespace của đội, chưa chạy lại với bản 1.1 và 1.2.
- Đủ 100 bài với bản 1.2. Các lỗi đã sửa nằm ở mục 21 đến 87 trong `nhat-ky.md`.
- Các bài màn hình khi container không có mạng. `openpyxl` đi kèm agent nên bài Excel không cần tải gì; thư viện phụ (pandas, python-docx, pdfplumber) chỉ được cài khi có mạng.
- Mô hình Pro đôi lúc treo. Sau 10 giây im lặng agent hỏi thêm một lượt giống hệt và dùng câu trả lời đến trước; cả hai cùng im lặng thì chuyển sang Swift.

## Cấu trúc thư mục

```text
vnpt-ai-hackathon-office-agent/
├── brok_agent/            code của agent, phần đội nộp
│   ├── agent.py           lớp BrokAgent, vòng lặp 5 bước
│   ├── planner.py         xem trước máy làm việc và lập kế hoạch
│   ├── checker.py         kiểm tra kết quả bằng mã và bằng người đọc thứ hai
│   ├── conversation.py    lịch sử hội thoại, bỏ ảnh cũ, rút gọn khi dài
│   ├── compare.py         tính lại bằng mã các phép so sánh ngày, số tiền mà mô hình viết ra
│   ├── llm.py             gọi gateway VNPT, thử lại, chờ khi hết lượt
│   ├── trajectory.py      ghi trajectory.json sau mỗi lượt gọi
│   ├── config.py          trần thời gian, token, chọn mô hình
│   ├── prompts/           lời hướng dẫn cho mô hình
│   ├── container/brok.py  chương trình phụ chép vào container của bài
│   ├── container/libs/    openpyxl mang sẵn, cài được khi container không có mạng
│   └── tools/             9 công cụ của agent
│       ├── shell.py       run_command, run_python
│       ├── documents.py   read_document, write_output
│       ├── images.py      view_image, read_images
│       ├── web.py         http_request
│       └── screen.py      gui
├── tests/                 kiểm thử từng module, không gọi mô hình
├── scripts/summary.py     tổng hợp điểm, thời gian, token
├── docs/                  thiết kế PDF, sơ đồ draw.io, chỗ cho báo cáo kỹ thuật
├── requirements.txt       phiên bản harbor của bộ kit
├── nhat-ky.md             nhật ký lỗi, đọc trước khi làm
├── .gitignore             chặn khóa, bộ kit và kết quả chạy
└── README.md
```

Công cụ thứ 9 là `finish`: nó báo đã làm xong, rồi `agent.py` cho kiểm tra lại.

## Mỗi phần nối với nhau thế nào

```mermaid
flowchart LR
  A["agent.py<br/>điều khiển"] --> P["planner.py<br/>lập kế hoạch"]
  A --> T["tools/<br/>làm việc"]
  A --> C["checker.py<br/>kiểm tra"]
  A --> J["trajectory.py<br/>ghi nhật ký"]
  P --> L["llm.py<br/>gọi mô hình"]
  A --> L
  C --> L
  L --> G(["Gateway VNPT"])
  T --> D(["Container của bài"])
  C --> D
```

Chỉ `llm.py` được gọi gateway.

## Không đưa lên GitHub

| Thứ | Lý do |
| --- | --- |
| `api-keys.json`, `.env.team` | Chứa khóa API của đội |
| Bộ kit và `tasks/` của ban tổ chức | Sửa nhầm đề thì bài đó 0 điểm. Để kit ở thư mục riêng ngoài repo |
| `jobs/`, file `.zip` | Kết quả chạy phải giữ nguyên, sửa là vi phạm thể lệ |

`.gitignore` đã chặn các mục này, nhưng vẫn nên xem lại `git status` trước mỗi lần commit.

## Cách làm chung

Đọc [nhật ký lỗi](nhat-ky.md) trước khi làm. Gặp lỗi mới thì ghi thêm vào đó.

1. Tạo nhánh riêng cho mỗi gói việc, ví dụ `feature/screen`.
2. Mở pull request vào `main` và nhờ một người khác đọc.
3. Muốn góp ý cấu trúc thì mở Issue.
