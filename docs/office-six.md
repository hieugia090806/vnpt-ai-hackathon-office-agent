# Sáu bài văn phòng tự tạo cho Brok Assistant

**Kết quả trên GitHub Codespaces** — RC2 qua 6/18 ca. RC3 qua 18/18 ca. Cả hai bản đều qua sáu bài cơ bản. Khác biệt nằm ở 12 biến thể được thiết kế để tái hiện lỗi. Chưa có điểm VNPT cho hai phiên bản này.

Bộ thử tham khảo [thể lệ Track 2 của VNPT](https://vnptai.io/sovereign-intelligence-now). Mỗi bài có một đề tiếng Việt và một bộ chấm do nhóm phát triển tự viết. Kết quả được kiểm tra qua tệp đã lưu, danh sách thao tác hoặc giao dịch ghi nhận trên máy chủ. Không dùng đề, đáp án, bộ chấm hoặc khóa của ban tổ chức.

| Bài | Điều kiện đạt | Biến thể dễ sai | RC2 | RC3 |
|---|---|---|---:|---:|
| D1 · Doanh số hai kho | Số thu trừ số trả đúng cho mỗi kho, bỏ nháp | Ô tên kho gộp 2 hoặc 3 dòng trên hai trang HTML | 1/3 | 3/3 |
| D2 · Tra tồn kho | Đúng sheet, mã hiển thị, thứ tự, tồn khả dụng và mã thiếu | Mã số Excel hiển thị đủ 5 hoặc 7 chữ số | 1/3 | 3/3 |
| D3 · Chuyển dữ liệu | Ngày ISO, số tiền theo xu, số âm và danh sách lỗi chính xác | Ngày-tháng-năm dùng gạch ngang hoặc dấu chấm | 1/3 | 3/3 |
| D4 · Hạn mức theo văn bản sửa đổi | Chỉ lấy hồ sơ không vượt hạn mức hiện hành | Hạn mức cũ bị xóa hoặc chuyển đi trong Word | 1/3 | 3/3 |
| D5 · Duyệt chi qua giao diện | Chỉ ghi đúng một phiếu đủ điều kiện và kiểm tra lại | Một lần bấm định xem chi tiết rơi vào nút thanh toán hoặc hoàn tiền | 1/3 | 3/3 |
| D6 · Hoàn tiền qua web | Một giao dịch đúng mã và số tiền, đọc lại thấy đã hoàn | Máy chủ đã lưu rồi ngắt kết nối. Lượt thử lại đổi kiểu số thành chuỗi hoặc ngược lại | 1/3 | 3/3 |

## Phạm vi đo

Mỗi ca có một lần chạy qua `Run.go()` với kế hoạch và lời gọi công cụ đã viết sẵn. D1 và D6 dùng HTTP trên địa chỉ loopback. D2–D4 dùng tệp Excel, CSV và Word thật. D5 mô phỏng giao diện, kết quả ngắm nút và OCR. Tệp mẫu được tạo trong thư mục tạm. Mỗi lượt kiểm tra cấu trúc nhật ký Harbor. Đặt `max_corrections=0` để đo hành động đầu tiên, giới hạn 12 bước và bỏ thời gian chờ giả lập. Các câu trả lời mô phỏng không đánh giá chất lượng lập luận, đọc ảnh, tự sửa, hạn mức gateway hoặc chi phí token thật.

Một ca chỉ đạt khi tất cả điều kiện trong bài thử đều đúng. Các biến thể nhắm vào lỗi đã biết và được dùng khi phát triển bản sửa. Không có tập kiểm định độc lập. Đổi seed chỉ thay dữ liệu trong cùng cấu trúc. Không quy đổi tỷ lệ này sang điểm, độ ổn định ba lượt hoặc xếp hạng VNPT. Mốc 95+ vẫn cần đo bằng bộ kit, Docker và mô hình chính thức.

## Đo đối chứng

- Cùng tệp `tests/test_office_six.py` cho RC2 `d878ee7` và RC3 `238b1ec`. SHA-256 của tệp là `1d1ea9e0699deac305fe0248a4000db3b55917733d9903f408d3542898d2cd08`.
- Windows, Python 3.12, Harbor 0.27.0. Ba seed 7321, 18640 và 90173 cho tổng cộng 18/54 ca ở RC2 và 54/54 ca ở RC3. Xem [bảng điểm từng ca](measurements/office-six.csv). RC3 qua 230/230 kiểm thử toàn repo, gồm 18 ca mặc định và 33 kiểm thử bổ sung.
- GitHub Codespaces, Linux 2 lõi, Python 3.14.2, Harbor 0.27.0. Với seed 7321, thời gian chạy cả bộ pytest là 11,90 giây ở RC2 và 11,57 giây ở RC3. Không có ca bỏ qua hoặc lỗi thiết lập. Kết quả từng ca trùng với Windows. Thời gian này chỉ phản ánh bộ thử mô phỏng.
- Ví dụ ở biến thể edge của seed 7321, RC2 tính doanh số Huế là 533 thay vì −96, bỏ sót mã 00661 có 25 đơn vị khả dụng và ghi hoàn tiền RF-953 hai lần. RC3 cho đúng cả ba kết quả.

## Chạy lại

Dùng thư mục riêng với Git, Python 3.12 và Bash. Lệnh dưới đây chạy kịch bản từ repository trên máy cục bộ trong thư mục tạm, không cần API. Dùng bản sao sạch để tránh ảnh hưởng công việc khác.

~~~bash
git clone -b optimization/verified-execution https://github.com/hieugia090806/vnpt-ai-hackathon-office-agent.git brok-six
cd brok-six
git worktree add --detach ../six-rc2 d878ee7
git worktree add --detach ../six-rc3 238b1ec
cp ../six-rc3/tests/test_office_six.py ../six-rc2/tests/
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r ../six-rc3/requirements-dev.txt
export LITELLM_LOCAL_MODEL_COST_MAP=True
for seed in 7321 18640 90173
do
  for build in rc2 rc3
  do
    (cd "../six-$build" && BROK_SAMPLE_SEED="$seed" python -m pytest -q tests/test_office_six.py)
  done
done
~~~

Dự kiến pytest trả mã 1 ở RC2 do có 12 ca thất bại mỗi lượt. Dùng `BROK_SAMPLE_DIR` trỏ vào một đường dẫn tuyệt đối mới để lưu dữ liệu, đầu ra và nhật ký mô phỏng. Tệp ZIP đính kèm có dữ liệu seed 7321, đề từng biến thể, kết quả thực tế hai bản, mã kiểm thử và bảng scores.csv. Chuỗi <port> đại diện cho cổng do máy chủ cục bộ tự cấp. Để chạy mã kiểm thử cần các thư viện và fixture của repo.

## Việc cần kiểm chứng trước khi gộp

Chạy sáu bài mẫu chính thức ở mức song song 1. Kiểm tra mã phiên bản trong nhật ký, phần thưởng, trạng thái sau ghi, số lần ghi, độ trễ và token theo từng bài. Ưu tiên giao diện có hai dòng giống nhau, bảng HTML nhiều cấp, công thức Excel, văn bản có thay đổi phức tạp và giao dịch bị mất phản hồi. Lặp lại bài khó với mô hình thật trước khi cân nhắc chạy 100 bài công khai.
