# Dữ liệu sản phẩm trong pilot

Màn hình quét, chi tiết, so sánh và chat nhận cùng một mã phiên bản của nhãn. Người dùng mở lại kết quả cũ bằng mã phiên bản đó. Dữ liệu cá nhân chỉ hiển thị cho người đã gửi bản sửa.

## Từ ảnh nhãn đến catalog

1. API chuẩn hóa GTIN, tìm bản cá nhân hoặc bản đã duyệt, rồi mới tra Open Food Facts khi cần. Các lượt làm mới cùng GTIN dùng chung kết quả. Khi nguồn ngoài gián đoạn, API có thể trả bản lưu kèm thời điểm xác minh.
2. Khi thiếu sản phẩm, người dùng tải ảnh qua `POST /api/products/label-jobs`. Trang quét giữ mã công việc trong phiên trình duyệt để tiếp tục sau khi tải lại. Worker thử lại lỗi tạm thời tối đa ba lần và xóa dữ liệu ảnh của công việc khi kết thúc.
3. OCR giữ văn bản, vùng ảnh, giá trị gốc, đơn vị và cơ sở tính. Nhãn ghi 6 g đường mỗi khẩu phần 30 g có thể quy đổi thành 20 g/100 g. Giá trị thiếu mẫu số, thiếu đơn vị hoặc có dấu giới hạn xuất hiện trong phần đối chiếu. Bảng so sánh chỉ ghép các số cùng cơ sở.
4. Xác nhận tạo bản cá nhân và một đề nghị duyệt. Người duyệt thấy văn bản OCR, nhãn đang công bố và phần thay đổi. Khi hai người cùng duyệt, người thứ hai nhận HTTP 409 nếu phiên bản đã đổi. Công bố nhãn, ghi lý do và cập nhật trạng thái nằm trong cùng giao dịch.
5. Khi nâng cấp, các lượt OCR đã xác nhận của phiên bản cũ được đưa vào hàng chờ. Giá trị gốc còn trong hồ sơ duyệt. Với bản cũ thiếu chứng cứ về mẫu số, người duyệt cần đối chiếu lại trước khi dùng số đó. Các bản khách cũ thiếu thông tin sở hữu vẫn truy được từ hàng chờ quản trị.

Chỉ bản sửa đã duyệt có đồng ý dùng để đánh giá mới được đưa vào benchmark. Tập kiểm thử có mã băm bao gồm ảnh cố định và các bản sửa đủ điều kiện. Nhãn ghi “có chứa”, “có thể chứa” và nhãn thiếu thông tin dị ứng được giữ riêng trong phần xác nhận và trả lời.

## Mốc nghiệm thu kỹ thuật ngày 07/12/2026

Đã chạy các luồng trên PostgreSQL 16.2, pgvector 0.6.2 và Tesseract với hai ảnh mẫu tiếng Anh đi kèm repository. Cả hai ảnh đều đi qua cùng hàm xử lý ảnh của worker.

| Phép đo | Kết quả trên dữ liệu phát triển |
|---|---|
| OCR đọc đúng giá trị, đơn vị và mẫu số | 9/10 trường trên 2 ảnh. Trường còn thiếu là 1,5 g chất béo trên 100 ml ở nhãn yến mạch. |
| Lỗi mẫu số và chất gây dị ứng trên hai ảnh | 0 giá trị quy đổi ngoài đáp án, nhận ra dòng có đậu phộng ở ảnh còn lại. |
| Hỏi đáp | 30/30 ca phân luồng đúng và 30/30 ca có quyết định trả lời hoặc từ chối đúng. 7/7 ca có đối chiếu riêng dữ kiện và phiên bản nhãn đạt. |
| Truy xuất nguồn | Recall@3 đạt 0,8947. MRR đạt 0,7982. Bộ chấm dùng mã vạch do từng ca cung cấp. |
| Công bố và phục hồi | Tạo và chấm hai release, công bố rồi khôi phục release đầu, sau đó truy xuất lại qua pgvector. |
| Thời gian API | Ở một lượt chạy cục bộ với 8 yêu cầu tuần tự mỗi loại, p95 quét nhãn đã lưu là 6,87 ms và p95 chat là 26,48 ms. Một ảnh nhận mã công việc sau 41 ms và cho kết quả sau 493 ms. |

Job `containers` trong CI chạy `python -m app.data.image_smoke` trên image API. Tệp `image-smoke.json` ghi Git SHA, phiên bản dữ liệu, số mẫu, chất lượng OCR, kết quả phát hành và thời gian xử lý. Bộ thử đồng thời dùng các schema PostgreSQL tạm riêng.

## Điều kiện mở rộng

Chạy lại benchmark trên cấu hình staging ở tải 10 và 25 người dùng đồng thời. Tập ảnh giữ riêng theo GTIN và mẫu bao bì cần có quyền sử dụng rõ ràng. Kế hoạch đặt mục tiêu 80 ảnh nhãn thực, trong đó ít nhất 60 ảnh có tiếng Việt, cùng 120 câu hỏi tiếng Việt. Chỉ mở rộng khi các trường chính đạt ít nhất 95% trên tập giữ riêng và các ca trọng yếu về mẫu số, dị ứng đều đạt.

Chỉ số `pilot_scan_daily` tính lượt quét có ít nhất một giá trị có nguồn và cơ sở tính trên tổng lượt gửi GTIN hợp lệ, kể cả lượt thiếu sản phẩm và lỗi nguồn ngoài. Đối soát theo ngày bằng `dbt build --project-dir analytics --profiles-dir analytics`. Workflow staging dùng các tham số PostgreSQL của môi trường `staging` và chạy lịch khi `STAGING_ANALYTICS_ENABLED=true`.
