# Reason100 · Thử nghiệm tự giải với mô hình VNPT

Bộ đề gồm 20 nhóm nghiệp vụ với 38 bài tệp, 39 bài web và 23 bài giao diện. Mỗi bài có dữ liệu riêng và một đáp án đặt bên ngoài container. Nhóm phát triển gồm 80 bài, nhóm dự phòng có 20 biến thể cùng họ. Mã sinh đề và công cụ chấm nằm ngoài gói agent.

## Kết quả đã đo

RC4 tự lập kế hoạch, chọn công cụ và viết mã giải trên GitHub Codespaces bằng gateway VNPT. Trong 66 bài phát triển đã chấm xong trước khi chuyển sang bộ thi public, RC4 đạt **59/66**. Phần đã chấm gồm 28/30 bài tệp, 26/31 bài web và 5/5 bài giao diện. Còn 34 bài chưa có kết quả, gồm toàn bộ nhóm dự phòng. Không quy đổi lượt thử dở thành điểm trên 100.

Những lỗi đã quan sát gồm tính tổng thời gian làm việc chưa loại nghỉ, đảo chiều sắp xếp, gửi biểu mẫu sai địa chỉ và chọn thêm người hoặc phương án khi đã đủ số lượng. RC5 bổ sung đối chiếu tổng và thành phần, kiểm tra thứ tự cột, kiểm tra action của form và giới hạn số đối tượng khi đề chỉ rõ một phạm vi chung. Việc nhận diện giới hạn phụ thuộc cách viết đề và trường mã mà agent sử dụng. Khi gặp nhiều nhóm, nhiều trường mã hoặc biểu mẫu phức tạp, vẫn cần kiểm tra hành vi trên từng ứng dụng.

RC5 qua 296 kiểm thử cục bộ. Chưa đo đủ một cặp RC4 và RC5 trên Reason100. Lượt chạy public của ban tổ chức tách biệt với các phép thử này. Điểm public phải lấy từ portal sau khi chấm.

## Cách chạy trên Linux

Từ gốc kho mã, cài requirements-dev.txt vào môi trường Python riêng có Harbor 0.27.0 và Docker. Đặt thư mục kết quả bên ngoài kho.

~~~bash
export PYTHONPATH="$PWD"
export LITELLM_LOCAL_MODEL_COST_MAP=True
tmp=$(mktemp -d)
docker build -t brok-reason100:1 - < benchmarks/reason100/Dockerfile
python benchmarks/reason100/check.py "$tmp/fixtures" --containers
~~~

check.py chỉ kiểm tra đề, quyền truy cập và bộ chấm. Để đo agent, cấu hình riêng VNPTAI_API_KEY, VNPTAI_BASE_URL và VNPTAI_MODELS theo hướng dẫn của ban tổ chức. Không ghi khóa hoặc lịch sử thực thi vào Git. Các lệnh có --run sử dụng hạn mức chung của đội.

~~~bash
python benchmarks/reason100/live.py
python benchmarks/reason100/live.py --run --split dev --out "$tmp/dev"
python benchmarks/reason100/live.py --run --split reserve --out "$tmp/reserve"
~~~

Giữ riêng kết quả dự phòng khi đang sửa mã. Điểm mỗi bài dựa vào bảng kết quả, thứ tự dòng, trạng thái ghi và kiểm tra sau ghi. Một lần gửi không hợp lệ có thể làm bài mô phỏng trượt dù giá trị cuối đã đúng. Cách chấm này không thay thế bộ chấm VNPT.
