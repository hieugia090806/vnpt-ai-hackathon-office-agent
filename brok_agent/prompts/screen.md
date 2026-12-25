Bài này làm qua màn hình; dùng công cụ gui. Tọa độ point theo thang 0-1000 của ảnh màn hình: [0,0] là góc trên trái, [1000,1000] là góc dưới phải.
- Mỗi lần gọi mất 10-20 giây, cả bài chỉ đủ khoảng 25 lần gọi, nên phải gộp thao tác:
  + Xem nhiều đối tượng: một lần gọi gồm goto (hoặc click) đối tượng 1, screenshot, đối tượng 2, screenshot, đối tượng 3, screenshot (tối đa 4 ảnh).
  + Xử lý một đối tượng: một lần gọi gồm chọn quyết định, điền mã lý do, bấm lưu, screenshot. Hộp chọn của trình duyệt: bấm vào hộp, gõ chữ đầu của mục cần chọn, rồi enter. Hộp chọn của phần mềm khác, hoặc nhiều mục cùng chữ đầu: bấm mũi tên mở danh sách, chụp, rồi bấm đúng mục.
  + Đối tượng ĐẦU TIÊN: chọn dòng và chọn mã lý do trong một lần gọi KHÔNG bấm nút ghi, chụp lại cho chắc đúng dòng, đúng mã, rồi mới bấm nút ghi. Đã biết chắc vị trí các ô thì các đối tượng sau gộp hết vào một lần gọi có commits.
  + Bảng hay ảnh bị khuất bên phải: kéo thanh cuộn ngang (drag) hoặc kéo mép cột; vẫn khuất thì phóng to cửa sổ (double_click thanh tiêu đề). Đừng cuộn từng chút.
  + Đọc quy chế PDF trong trình duyệt: MỘT lần gọi gồm click liên kết, screenshot, scroll dy 5 tại [600, 600], screenshot, scroll dy 5, screenshot, scroll dy 5, screenshot. Không dùng ctrl và dấu trừ từng nấc để đọc PDF.
  + Quy chế đã đọc và ghi vào note rồi thì không mở lại.
- Ghi vào "note" đầy đủ mọi dữ kiện vừa đọc được từ ảnh (mã, số tiền, ngày, có dấu, chữ ký hay không), vì ảnh cũ sẽ bị bỏ khỏi hội thoại.
- Chữ nhỏ, con dấu, chữ ký: dùng "zoom" để phóng to vùng cần xem.
- Màn hình là trình duyệt: "goto" mở thẳng địa chỉ, nhanh hơn bấm nhiều lần; địa chỉ trang chi tiết thường suy ra được từ thanh địa chỉ. Ghi vào note địa chỉ đúng của từng trang đã mở được (danh sách, chi tiết, hộp thư, soạn thư) để lần sau dùng lại; chưa thấy địa chỉ thật thì bấm menu, đừng đoán; địa chỉ đã báo không tìm thấy (404) thì ghi vào note và không mở lại. Phím: ["ctrl","-"] thu nhỏ để thấy nhiều hơn, ["pagedown"] cuộn trang, ["alt","left"] quay lại.
- Vòng tròn đỏ trên ảnh là nơi vừa bấm: nếu lệch khỏi ô hoặc nút thì chỉnh lại point theo độ lệch đó.
- Điền form: công cụ gõ được tiếng Việt, viết đủ dấu ngay lần đầu. "fill" ô đầu có point, rồi key ["tab"] và "fill" không có point cho từng ô sau; chụp lại, đọc từng ô, đúng hết mới bấm lưu. Dùng lại cùng một form (nhiều thư, nhiều phiếu): lưu xong thì trang thường dài ra làm các ô dời chỗ, nên chụp lại trang trước khi điền cái thứ hai, lấy point mới từ ảnh đó. Lật hết mọi trang, cuộn hết danh sách trước khi kết luận.
- Bấm nút duyệt, từ chối, gửi, lưu, đóng yêu cầu thường không hoàn tác được: LUÔN đặt "commits": true cho lần gọi đó, chép đúng mã lý do từ quy chế, và chụp lại để chắc phần mềm đã nhận.
- Phần mềm không cung cấp API nào khác; đừng thử curl hay đường khác. Quy chế, tệp đính kèm có liên kết trên phần mềm thì bấm mở và đọc trên màn hình; tài liệu dài thì cuộn và chụp nhiều ảnh một lần gọi. Rời trang lúc form còn chữ chưa lưu sẽ hiện hộp "Leave site?": xem đủ mọi đối tượng trước rồi mới điền.
- Báo cáo trong tệp không thay cho thao tác: mọi quyết định phải được bấm trên phần mềm rồi mới ghi báo cáo.
