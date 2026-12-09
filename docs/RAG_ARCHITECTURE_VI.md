# Kiến trúc hỏi đáp tiếng Việt của NutriLens

## Quyết định thiết kế

Một câu hỏi có thể cần hai loại bằng chứng. Hàm tra nhãn đọc đúng phiên bản sản phẩm để trả số, đơn vị và mẫu số. Bộ truy xuất tìm đoạn tài liệu còn hiệu lực để giải thích khái niệm. Chat kết hợp phần có bằng chứng, đánh dấu phần còn thiếu và cho phép mở nguồn. Thiết kế dùng tìm kiếm lai và trình kết xuất trích đoạn trên hạ tầng FastAPI, PostgreSQL/pgvector và Next.js hiện có.

Microsoft mô tả cách kết hợp kết quả từ khóa và vector bằng thứ hạng RRF. Thử nghiệm của Anthropic cho thấy thông tin ngữ cảnh và bước xếp hạng lại có thể cải thiện truy xuất ở một số bộ dữ liệu. NutriLens dùng tiêu đề, đường dẫn đề mục và chủ đề biên tập làm ngữ cảnh. Vector mặc định là feature hashing 256 chiều, chỉ phản ánh đặc trưng từ vựng. Hiệu quả trên tiếng Việt được đo ngay trong ứng dụng. [Microsoft](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking) · [Anthropic](https://www.anthropic.com/research/contextual-retrieval)

## Luồng phục vụ

```mermaid
flowchart TD
    Q["Câu hỏi, barcode và phiên bản"] --> R{"Yêu cầu bằng chứng gì?"}
    R -->|Dữ kiện| P["Đọc nhãn theo barcode và phiên bản"]
    R -->|Kiến thức| K["Chọn release hoặc snapshot"]
    R -->|Câu ghép| M["Tách phần nhãn và giải thích"]
    M --> P
    M --> K
    K --> T["Lấy ứng viên và xếp hạng"]
    T --> C["Chọn câu nguồn, giữ điều kiện đi kèm"]
    P --> A["Ghép trả lời và ghi trạng thái"]
    C --> A
```

| Thành phần | Hành vi và nơi triển khai |
| --- | --- |
| Đầu vào | `POST /api/chat/stream` nhận câu hỏi, barcode và phiên bản nhãn tùy chọn. Bộ phân luồng nhận diện tham chiếu đến sản phẩm, câu định nghĩa và câu ghép. API phân giải nhãn khi câu hỏi cần sản phẩm. Một định nghĩa độc lập vẫn có thể dùng kho tri thức khi người dùng mở chat từ trang sản phẩm. Xem `rag/router.py`, `rag/service.py`. |
| Nhãn | `products/evidence.py` đọc dữ kiện có cùng barcode, giữ số gốc, đơn vị, điều kiện “nhỏ hơn” và mẫu số khi có. Thiếu thông tin dị ứng được báo riêng. Dữ liệu OCR hoặc OFF được nhận diện qua nguồn và phiên bản của nhãn. |
| Kho tri thức | `rag/pipeline.py` hợp nhất Markdown và tài liệu đã duyệt. Một bộ kiểm tra xét metadata, kỳ hiệu lực, nội dung rỗng và quy tắc lọc nội dung của dự án cho cả bản đóng gói lẫn bản xuất bản. Chỉ mục ghi hash nguồn, cấu hình chia đoạn và mô hình embedding. Việc sửa hoặc thu hồi tài liệu trong cơ sở dữ liệu được xét khi truy vấn. |
| Chọn ứng viên | Khi có release, PostgreSQL lấy hợp của hai danh sách ứng viên toàn văn và pgvector, tối đa 80 ứng viên mỗi nhánh theo cấu hình mặc định. Backend thử nghiệm SQLAlchemy đọc các đoạn của release. Khi chưa xuất bản release, dịch vụ dựng chỉ mục trong bộ nhớ từ nguồn hợp lệ và dùng lại theo dấu vân tay nội dung. |
| Xếp hạng | BM25 ưu tiên tiêu đề, đề mục, chủ đề và nội dung. Hệ thống kết hợp thứ hạng BM25 và cosine bằng RRF, rồi dùng trọng số đã học cho năm đặc trưng gồm BM25 chuẩn hóa, cosine, khớp tiêu đề, khớp chủ đề và RRF. Cần điểm từ vựng dương. Với câu trùng đề mục sau khi chuẩn hóa tiếng Việt, ưu tiên phần đó. Khi câu nằm ngoài từ vựng của router, miền chủ đề do biên tập viên khai báo có thể xác nhận ứng viên. |
| Trích dẫn | Chỉ mục mới ghi biên từng câu hoàn chỉnh theo vị trí từ trong đoạn gốc. Phần chồng lấn dùng để tìm kiếm. Câu bị cắt ở biên đoạn được bỏ qua khi trích dẫn. Trong một nguồn, đoạn khớp cụm từ riêng của câu hỏi được đưa lên đầu, giữ cả câu giải thích đi kèm. Mỗi đoạn trích mang `chunk_id`, mỗi nguồn có số tham chiếu trong câu trả lời. Release cũ dùng cơ chế đọc tương thích đến khi lập lại chỉ mục. |
| Quan sát | API trả chiến lược, thời gian truy xuất, phiên bản release hoặc hash snapshot. Bảng audit lưu hash câu hỏi, route, số nguồn, trạng thái từ chối và độ trễ. UI hiển thị kết quả một phần và liên kết nguồn khi có URL công khai. |

### Khi một phần câu hỏi thiếu bằng chứng

| Đầu vào | Kết quả |
| --- | --- |
| “Hộp này có bao nhiêu đường?” và thiếu barcode | Hỏi mã vạch. Không gán số liệu từ tài liệu chung cho sản phẩm. |
| “Hộp này có bao nhiêu đường và đường bổ sung là gì?” | Khi thiếu nhãn, hỏi mã vạch rồi trả định nghĩa kèm nguồn. API trả `partial=true`, `abstained=false`. |
| “Hộp này có bao nhiêu đường và vì sao cần hạn chế đường bổ sung?” | Khi thiếu nhãn, phần lý do chỉ được trả nếu có đề mục đã duyệt tương ứng. Trích đúng phần của WHO. |
| “Hộp này có bao nhiêu đường và vì sao cần dùng nó?” | Thiếu nhãn và bằng chứng cho lời giải thích phụ thuộc sản phẩm. Báo thiếu dữ liệu. |
| Nhãn có số liệu, nguồn giải thích đã thu hồi | Giữ số liệu có phiên bản và báo phần giải thích còn thiếu. |
| Cả hai phần có bằng chứng | Kết quả đầy đủ, có nguồn nhãn và trích dẫn kiến thức riêng. |

`partial` mô tả hai phần nhãn và giải thích của câu ghép. `abstained` tiếp tục mô tả quyết định dừng của nhánh trả lời. Với câu chỉ hỏi nhãn, hệ thống vẫn liệt kê trường đọc được và trường còn thiếu theo hợp đồng dữ liệu sản phẩm.

## Kế hoạch triển khai và tiêu chí nghiệm thu

| Bước | Đầu ra và phép kiểm tra |
| --- | --- |
| 1. Đóng băng mốc so sánh | Commit gốc `50d134a`. Chạy bộ hồi quy, 80 câu phát triển, 40 câu giữ riêng và kiểm tra câu bị từ chối dù có nguồn. Giữ nguyên câu hỏi, đáp án, trọng số xếp hạng và ngưỡng. |
| 2. Sửa truy xuất và ráp câu | Thêm chủ đề theo metadata, ưu tiên đề mục, ghi biên câu khi lập chỉ mục, thống nhất kiểm tra nguồn. Kiểm thử trên snapshot và release, gồm cả câu có hoặc thiếu dấu. |
| 3. Kiểm tra dữ kiện theo nguồn | Lưu phần giải thích WHO về đường tự do và ví dụ yến mạch từ Purdue Extension. Chỉ dùng định lượng của công thức khi ghi rõ khẩu phần và nguồn. Kiểm tra trường hợp thiếu nhãn, mất nguồn giải thích và hai phần cùng có bằng chứng. |
| 4. Chạy kiểm thử trước phát hành | Pytest, Ruff, lint/build web, CI của repository. Docker production được thử với PostgreSQL/pgvector, gồm kiểm tra xuất bản, rollback và câu hỏi từ API công khai trong môi trường CI. |
| 5. Phát hành và kiểm tra đường người dùng | Cập nhật nhánh production sau khi các phép kiểm tra đạt. Kiểm tra Netlify và Render, gọi API qua hostname công khai, xác nhận nguồn, nhãn trạng thái và các ca phải từ chối. Ghi riêng độ trễ máy chủ và độ trễ đầu cuối. |

Kiểm tra truy xuất bằng Recall@3 ≥ 0,80, MRR ≥ 0,70 và p95 ≤ 250 ms. P95 dùng vị trí ⌈0,95 × N⌉ trong các lượt thực sự đi vào truy xuất, gồm cả lượt tìm mà không có bằng chứng. Trả lời trực tiếp từ nhãn không được tính thành lượt truy xuất 0 ms. Cặp có/không dấu chỉ đạt khi cả hai câu đạt. Điểm trích đúng tài liệu và kiểm tra số liệu không đo được toàn bộ ý nghĩa của từng nhận định. Chấm độc lập mức hỗ trợ của nguồn và độ dễ hiểu là bước riêng của pilot. [ARES](https://aclanthology.org/2024.naacl-long.20/) · [Quy trình chấm của dự án](RAG_EVALUATION.md)

## Dữ liệu rau Việt Nam

Kho bổ sung 18 mục tra thành phần trên 100 g phần ăn được và 5 mục nhận diện thực vật, bao phủ 19 loại rau. Mỗi mục định lượng ghi tên thực phẩm, năm xuất bản, mã thực phẩm, trang in và liên kết đến đúng trang PDF. Chỉ tiêu xơ giữ tên phương pháp *celluloza* của bảng gốc. Ô trống không được quy thành số 0. [Bảng thành phần thực phẩm Việt Nam 2007](https://www.fao.org/fileadmin/templates/food_composition/documents/pdf/VTN_FCT_2007.pdf#page=173)

Bộ tra tên ưu tiên cụm dài nhất, xử lý tiếng Việt bỏ dấu và tên đồng nghĩa trước bước xếp hạng. Ví dụ “rau diếp”, “rau diếp cá” và “rau má rừng” có mã riêng. Câu hỏi cần số liệu lọc tiếp theo chỉ tiêu và dạng thực phẩm. Nếu nguồn phù hợp hết hạn hoặc chưa có số liệu, hệ thống báo thiếu bằng chứng. Trên PostgreSQL, truy vấn tên chọn các đoạn cùng mã thực phẩm ngay từ cơ sở dữ liệu.

Khi bổ sung thực phẩm, ghi tên và biến thể trong `food_lookup.py`, gắn cùng `food_key` cho các tài liệu liên quan và tách nguồn nhận diện khỏi nguồn định lượng. Mỗi ca thử tiếng Việt ghi rõ nguồn mong đợi, số liệu hoặc hành vi từ chối. Bộ kiểm tra được thực thi trên cả snapshot và release. [Các ca nghiệm thu](../tests/evaluation/vietnamese_food_names.jsonl)

## Vận hành và khôi phục

Đường công khai đi qua Netlify đến dịch vụ Render. Git quản lý mã, corpus đóng gói và thay đổi định dạng chỉ mục. PostgreSQL quản lý release xuất bản và các lần đánh giá. Đưa thay đổi Markdown vào một hệ thống đang có release bằng quy trình tạo draft, chạy gate và publish trong runbook. Snapshot sử dụng ngay corpus đi kèm ảnh triển khai khi chưa có release đang hoạt động. [Runbook](RAG_RUNBOOK.md)

Khi một bản ứng dụng có lỗi, trở về bản triển khai đã kiểm tra ở cả API lẫn web. Khi nội dung hay thứ hạng của release có lỗi, quay về release trước còn hiệu lực bằng quy trình rollback tri thức. Hai thao tác có phạm vi khác nhau. Kiểm tra lại một câu nhãn, một câu ghép, một câu kiến thức và một câu thiếu bằng chứng qua hostname công khai sau khi phục hồi.

Các tài liệu có ngày hết hạn riêng. Nguồn hết hiệu lực sẽ biến mất khỏi câu trả lời. Nhóm biên tập cần rà soát các nguồn còn hạn đến 01/01/2027 trước ngày đó. Với embedding đa ngôn ngữ hoặc cross-encoder, điều kiện thử nghiệm tiếp theo là lỗi truy xuất có ví dụ, snapshot cố định và đo chất lượng lẫn độ trễ trước khi thay cấu hình production.
