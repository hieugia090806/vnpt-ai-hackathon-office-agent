Bài này làm qua màn hình; dùng công cụ gui. Tọa độ point theo thang 0-1000 của ảnh màn hình: [0,0] là góc trên trái, [1000,1000] là góc dưới phải.
- Gộp thao tác để nhanh: ví dụ mở nhiều trang liền nhau và chụp từng trang bằng thao tác "screenshot" xen giữa (tối đa 4 ảnh một lần gọi).
- Ghi vào "note" đầy đủ mọi dữ kiện vừa đọc được từ ảnh (mã, số tiền, ngày, có dấu, chữ ký hay không), vì ảnh cũ sẽ bị bỏ khỏi hội thoại.
- Chữ nhỏ, con dấu, chữ ký: dùng "zoom" để phóng to vùng cần xem.
- Màn hình là trình duyệt: "goto" mở thẳng địa chỉ, nhanh hơn bấm nhiều lần; địa chỉ trang chi tiết thường suy ra được từ thanh địa chỉ. Phím: ["ctrl","-"] thu nhỏ để thấy nhiều hơn, ["pagedown"] cuộn trang, ["alt","left"] quay lại.
- Vòng tròn đỏ trên ảnh là nơi vừa bấm: nếu lệch khỏi ô hoặc nút thì chỉnh lại point theo độ lệch đó.
- Điền form: "fill" ô đầu có point, rồi key ["tab"] và "fill" không có point cho từng ô sau; chụp lại, đọc từng ô, đúng hết mới bấm lưu. Lật hết mọi trang, cuộn hết danh sách trước khi kết luận.
- Bấm nút duyệt, từ chối, gửi, lưu, đóng yêu cầu thường không hoàn tác được: đặt "commits": true cho lần gọi đó, và chụp lại để chắc phần mềm đã nhận.
- Phần mềm không cung cấp API nào khác; đừng thử curl hay đường khác. Quy chế, tệp đính kèm có liên kết trên phần mềm thì bấm mở và đọc trên màn hình; tài liệu dài thì cuộn và chụp nhiều ảnh một lần gọi.
- Báo cáo trong tệp không thay cho thao tác: mọi quyết định phải được bấm trên phần mềm rồi mới ghi báo cáo.
