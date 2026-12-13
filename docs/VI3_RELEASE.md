# NutriLens • Dữ liệu và RAG ngày 13/12/2026

## Điều kiện phát hành

Bộ kiểm tra xuất bản vi-v3 gồm 65 câu cũ và 120 câu tổng hợp mới. Cả 185 câu phải đạt, cùng với các ngưỡng về truy xuất, thời gian và an toàn. Một bản nháp thiếu nguồn bắt buộc sẽ bị chặn. Chỉ phục hồi bản cũ nếu mọi nguồn của bản đó còn dùng được. Xem [quy trình phát hành](RAG_RUNBOOK.md).

Bộ mới gồm 80 câu về món, 50 câu nhãn giả lập, 40 câu nhãn kèm giải thích và 30 câu thiếu căn cứ. Trong đó 80 câu được tách khỏi tập huấn luyện và kho công khai, mã băm SHA-256 là
e164b9549fcb2248164f61e85b1c83ace3bd7bddd0cde12f88590a314f83c087.
Lần kiểm tra riêng đạt 80/80 trên cả snapshot và bản nhập SQLite. Mã sản phẩm giả lập và các mã món của nhóm tính lượng tách giữa hai tập. Các mẫu câu và chủ đề vẫn có thể tương tự. Dữ liệu tự tạo kiểm tra tính nhất quán nội bộ. Cần chấm chéo bằng người thật để đo độ đúng trên lưu lượng người dùng.

## Thử nghiệm truy xuất

Trên 20 câu có nguồn biên tập thuộc tập pilot giữ riêng cũ, trước khi lọc theo chủ đề, điểm đo theo đoạn truy xuất như sau.

| Phương án | Recall@3 | MRR |
|---|---:|---:|
| BM25 | 0,95 | 0,9292 |
| Kết hợp hiện tại | 1,00 | 0,9333 |
| Huấn luyện với 4 tài liệu dễ nhầm nhất mỗi câu | 1,00 | 0,9333 |
| Kết hợp E5 nhỏ đa ngôn ngữ INT8 | 1,00 | 0,9333 |

Ứng viên mới học từ 84 truy vấn có cặp đối chiếu, tổng cộng 333 cặp. Chưa đạt điều kiện cải thiện ít nhất 5 điểm phần trăm. Giữ trọng số đang chạy và feature-hash-v4-256d. [E5](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx) chỉ chạy ngoại tuyến với 384 chiều, tách khỏi dữ liệu PostgreSQL. Tệp model_qint8_avx512_vnni.onnx được lưu với tên model.onnx cạnh tokenizer.json trong thư mục thí nghiệm. Dùng môi trường riêng có onnxruntime và tokenizers.

~~~bash
export PYTHONPATH=apps/api
python tools/train_passage_ranker.py
python tools/compare_retrievers.py /tmp/e5 --candidate 0.263056 0.068085 0.359992 0.289984 0.018882
python tools/bench_chat.py
pytest -q
~~~

Đo trên máy kiểm thử với ASGI và SQLite tệp tạm, 8 truy vấn mỗi người. 10 người đồng thời có p95 chat 249 ms, p95 truy xuất 66 ms. Với 25 người, kết quả tương ứng là 739 ms và 168 ms. Không bao gồm mạng, thời gian khởi động Render và PostgreSQL. SQLite trong bộ nhớ dùng chung một kết nối không thích hợp cho phép thử ghi audit đồng thời.

## Vận hành trong hạn mức miễn phí

- Đối chiếu 10 bài hết hạn ngày 01/01/2027 với tài liệu nguồn. Siêu dữ liệu lưu phạm vi kiểm tra bằng AI và liên kết bổ sung. Thời hạn mới là 13/03/2027. Người phụ trách là vai trò biên tập, không phải chữ ký người duyệt. Các nhóm khác vẫn hết hạn vào 09/03 và 12/03/2027.
- Khi khởi động và sau mỗi 24 giờ dịch vụ đang chạy, kiểm tra nguồn phục vụ theo các mốc 30, 14 và 7 ngày. Khi máy ngủ lần kiểm tra tiếp theo diễn ra lúc thức dậy. Không tự động gia hạn. Mỗi truy vấn đều kiểm tra hạn riêng trước khi dùng cache.
- Báo cáo quản trị GET /api/admin/data/quality trả danh sách nguồn cần duyệt cùng tối đa 50 nhãn công khai có điểm đầy đủ dưới 80 hoặc quá hạn bộ nhớ đệm, ưu tiên số lượt trong lịch sử quét 30 ngày gần nhất. Không bao gồm mã không tìm thấy vì bảng lịch sử chỉ tham chiếu sản phẩm có sẵn. Không dùng danh sách này làm mẫu số tỷ lệ quét thành công.
- Bổ sung trường diagnostics trên bảng audit. Tự đồng bộ khi ứng dụng khởi động. Hệ thống dùng migration riêng có thể áp dụng [009](../infra/migrations/009_rag_diagnostics.sql) trước khi chạy dbt. Chỉ lưu mã phiên bản, chiến lược, thời gian và trạng thái. Không lưu văn bản câu hỏi vào trường này.
- [Luồng duyệt nhãn](PRODUCT_DATA.md) tiếp tục giữ dữ liệu riêng tách khỏi nhãn chung. Chỉ công bố nhãn đã duyệt. Hằng tuần chọn tối đa 20 phiên đã có sự đồng ý, khử định danh trước khi đánh giá. Ảnh cho bộ OCR phải có ngôn ngữ, nhóm bao bì, đơn vị, mẫu số, vùng chữ và người chấm độc lập cho ít nhất 20% từng tập. Không dùng việc đọc được ảnh làm điểm chính xác.
