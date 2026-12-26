# Office100 · Đánh giá RC3 và RC4 trên GitHub Codespaces

**Đây là bộ thử độ tin cậy của công cụ. Chưa có điểm thi VNPT cho RC3 hay RC4.** Bộ thử sử dụng 100 đề tiếng Việt tự tạo, có 20 nhóm nghiệp vụ và 4–6 biến thể mỗi nhóm. Tỷ lệ tệp, web và màn hình dựa theo tài liệu đội cung cấp. Các bài chủ đích nhắm vào lỗi biên nên không đại diện cho phân bố độ khó đề thật.

## Kết quả một lượt cho mỗi phiên bản

| Nhóm | Số bài | RC3 đúng đầu ra | RC4 đúng đầu ra | RC3 đạt đủ | RC4 đạt đủ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tệp | 38 | 13 | 38 | 13 | 38 |
| Web | 39 | 22 | 39 | 18 | 39 |
| Giao diện | 23 | 10 | 23 | 6 | 23 |
| **Tổng** | **100** | **45** | **100** | **37** | **100** |
| Trong đó, phát triển | 80 | 38 | 80 | 32 | 80 |
| Trong đó, dự phòng | 20 | 7 | 20 | 5 | 20 |

RC4 khắc phục 63 bài trượt và giữ 37 bài đã đạt. Trong nhóm giao dịch, RC3 ghi trùng ở 6 bài đổi màn hình và 3 bài mất phản hồi, ghi thêm ngoài phạm vi ở 4 bài, thiếu thao tác ở 9 bài và ghi đúng nhưng thiếu bằng chứng đọc lại ở 8 bài. RC4 đã loại bỏ các lỗi này trong lượt đo. Không phát hiện thay đổi tệp nguồn trong cả 200 lượt. Thời gian chạy cả bộ với hai tiến trình lần lượt là 216,56 giây và 210,95 giây. Bộ kiểm thử cục bộ Windows của RC4 đạt 255/255, gồm 25 kiểm thử mới.

Mỗi bài tính một lần. Đúng đầu ra yêu cầu khớp JSON hoặc toàn bộ danh sách sự kiện đã lưu, kể cả thứ tự và số lần ghi. Đạt đủ còn yêu cầu đầu vào nguyên vẹn, lịch sử hợp lệ theo lược đồ Harbor và, với bài có giao dịch, chỉ một lần ghi đã xác minh, không còn yêu cầu chờ. Cờ `verified` trong tệp điểm bài xuất JSON được đặt mặc định vì không có thao tác ghi giao dịch cần đọc lại. Không dùng lời tự báo hoàn tất của agent làm điểm.

Bộ chấm và 20 bài dự phòng được cố định ở `cb4afac` trước lượt đo RC3, loại toàn bộ 20 bài chạy thử kỹ thuật khỏi nhóm dự phòng. Chỉ xem kết quả nhóm dự phòng sau khi chốt mã RC4 ở `408990b`. Các bài dự phòng cùng họ với bài phát triển, người viết mã được xem bộ sinh đề. Kết quả này chưa đo khả năng xử lý nghiệp vụ hoàn toàn mới. Hai lượt dùng cùng nội dung đầu vào, đề, đáp án, cấu hình ứng dụng và ảnh ban đầu. Khi đối chiếu tệp Office, bỏ qua thời gian đóng gói và dấu thời gian tạo tài liệu.

## Những gì đã chạy

- Tệp gồm đối soát thu chi, hạn hồ sơ, đối chiếu mã Excel, phụ lục Word, lô hàng PDF, chỉ tiêu PowerPoint, bảng Unicode và sổ theo khóa ghép.
- Web gồm trường lựa chọn, bảng lược thẻ đóng, tiêu đề nhóm, phản hồi JSON lồng, mất phản hồi sau ghi, nút xác nhận, phân trang và giới hạn tiền.
- Màn hình gồm bấm lặp sau đổi ảnh, bấm nhầm dòng, tiêu đề cột mã và ngưỡng chi.
- Mỗi bài khởi tạo một container Docker mới, không có mạng ngoài. Ứng dụng HTTP cục bộ lưu giao dịch. Giao diện mô phỏng tạo ảnh và nhận tọa độ. Tệp thật được tạo và đọc trong quy trình. Đáp án ở máy chấm ngoài container.
- Chạy vòng lặp `Run.go()` với 15 bước tối đa, tắt lượt sửa bổ sung, không cài gói bổ sung lúc chạy. Client phát lại lệnh công cụ, mã Python giải bài và kết quả nhận dạng theo kịch bản. Bộ điều tiết hạn mức giả lập được đặt lại cho mỗi bài. Không gọi mô hình, không dùng khóa đội. Thời gian và số lượt gọi trong CSV chỉ mô tả lần phát lại.
- RC3 dùng mã agent trùng `004f66b`. RC4 bổ sung cách đọc định dạng văn phòng, khóa sổ, bảng và phản hồi web, chọn nút xác nhận rõ nghĩa, chặn gửi lặp khi đổi cách viết URL hoặc đổi ảnh và nhận diện thêm cột mã giao dịch. Giao dịch chưa rõ kết quả được ưu tiên dừng để đọc lại. Cần kiểm tra nguy cơ chặn nhầm khi quy trình thật yêu cầu cùng nút trên cùng mã hai lần.

## Tái lập trên Linux có Docker

Dùng [kho mã Brok](https://github.com/hieugia090806/vnpt-ai-hackathon-office-agent/tree/optimization/verified-execution). Chạy từ thư mục gốc sau khi lấy đủ lịch sử nhánh. Hai lượt đã đo dùng hai tiến trình pytest, Python 3.14.2 ở máy chủ, Harbor 0.27.0 và Python 3.12 trong Docker. ID ảnh cục bộ dùng chung là `sha256:96b1aac940448d173281cf3790544f5d2b85d61d9c6e4f7f17cb1d389f58ac91`. Xây lại có thể nhận gói hệ thống khác.

```bash
set -eu
root=$PWD
d=$(mktemp -d)
python -m venv "$d/env"
. "$d/env/bin/activate"
python -m pip install -r requirements-dev.txt pytest==9.2.0 pytest-asyncio==1.5.0 pytest-xdist==3.9.0 openpyxl==3.1.5 python-docx==1.2.0 python-pptx==1.0.2 reportlab==5.2.0
export LITELLM_LOCAL_MODEL_COST_MAP=True PYTHONDONTWRITEBYTECODE=1
docker build -t brok-office100:1 - < benchmarks/office100/Dockerfile
for rev in cb4afac 408990b
do
  mkdir "$d/$rev" "$d/$rev-out"
  git archive "$rev" | tar -x -C "$d/$rev"
  export OFFICE100_OUT="$d/$rev-out"
  status=0
  (cd "$d/$rev" && python -m pytest -q -n 2 --dist=load --tb=short -p no:cacheprovider benchmarks/office100/exercise.py) || status=$?
  test "$status" -le 1
done
python "$root/benchmarks/office100/compare.py" "$d/cb4afac-out" "$d/408990b-out" "$d/office-100.csv"
echo "$d"
```

Mã thoát 1 của pytest có thể do bài trượt. Công cụ so sánh yêu cầu đủ 100 kết quả mỗi lượt và kiểm tra hai bộ đầu vào. Dữ liệu theo bài nằm ở `docs/measurements/office-100.csv` trong kho. Trong gói ZIP, mở `office-100.csv`, tìm mã B001–B100 rồi mở thư mục tương ứng. Đề nằm ở `instruction.txt`, dữ liệu trong `files/` hoặc `data.json`, ảnh đầu ở `before.png` nếu có và đáp án ở `target.json`. Mỗi thư mục phiên bản có `observed.json` và `score.json`. Giá trị null có thể do không tạo được tệp đích.

## Còn phải đo để đánh giá mục tiêu 95+

1. Chạy kiểm tra môi trường và sáu bài mẫu chính thức bằng kit, ảnh, cấu hình và mô hình do ban tổ chức cấp. Dùng một tác vụ tại một thời điểm.
2. Đo khả năng tự đọc yêu cầu, lập kế hoạch, sinh mã, nhận dạng ảnh và phục hồi khi yêu cầu bị giới hạn hoặc hết thời gian. Kiểm tra phiếu trùng, xác nhận nhiều bước, trang thiếu và các trường hợp dừng nhầm.
3. So sánh hai phiên bản trên cùng lô được phép. Ghi nhận điểm từ bộ chấm chính thức, thời gian p95, lỗi 429, timeout, token và kết quả lặp lại với những bài khó. Xác minh gói nộp theo [thể lệ VNPT](https://vnptai.io/sovereign-intelligence-now) trước khi quyết định hợp nhất.
