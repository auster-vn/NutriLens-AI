# NutriLens AI

NutriLens giúp người mua thực phẩm ở Việt Nam đọc nhãn và hỏi về dinh dưỡng bằng tiếng Việt. Quét mã vạch để xem số liệu của một sản phẩm, hoặc hỏi về một thực phẩm như “rau diếp cá” để đọc câu trả lời kèm nguồn. Khi nhãn có đủ thông tin, bạn có thể kiểm tra mỗi con số áp dụng cho một khẩu phần, 100 g hay 100 ml.

[Hỏi NutriLens](https://nutrilens-rag.netlify.app/chat) · [Quét mã vạch](https://nutrilens-rag.netlify.app/scan) · [Tài liệu API](https://nutrilens-ai-kva8.onrender.com/docs) · [Trạng thái CI](https://github.com/auster-vn/NutriLens-AI/actions/workflows/ci.yml)

## Dùng thử

| Tình huống | NutriLens xử lý thế nào? |
| --- | --- |
| Nhập **“rau diếp cá”**, **“rau diep ca”** hoặc **“dấp cá”** | Nhận diện cùng một loại rau. Câu trả lời dẫn nguồn thực vật học và mục diếp cá trong *Bảng thành phần thực phẩm Việt Nam* năm 2007. |
| Hỏi **“Hộp này có bao nhiêu đường?”** | Đọc lượng đường, đơn vị và cơ sở tính từ nhãn của sản phẩm. Nếu thiếu mã vạch, chat hỏi lại. |
| Hỏi **“Hộp này có bao nhiêu đường và đường bổ sung là gì?”** | Trả riêng số liệu trên nhãn và phần giải thích có trích dẫn. Nếu chỉ đủ nguồn cho một phần, giao diện cho biết phần nào còn thiếu. |
| Quét một mã chưa có trong danh mục | Tải ảnh nhãn, đối chiếu phần chữ và số máy đọc được từ ảnh (OCR), rồi xác nhận bản sửa cá nhân. Bản sửa được đưa vào hàng chờ duyệt trước khi dùng chung. |

Người dùng có thể so sánh hai sản phẩm, lưu mục yêu thích, theo dõi thực phẩm trong kho và lập thực đơn theo mục tiêu, chế độ ăn và ngân sách. Điểm sản phẩm và nhu cầu năng lượng là các giá trị ước tính.

## Chạy trên máy cá nhân

### Docker Compose

Cần Git và Docker có Compose v2.

```bash
git clone https://github.com/auster-vn/NutriLens-AI.git
cd NutriLens-AI
docker compose up --build
```

Compose khởi động PostgreSQL 17 với pgvector, API FastAPI và ứng dụng Next.js. Khi API báo `ready`, mở chat và thử câu “rau diếp cá”. [Chat cục bộ](http://localhost:3000/chat) · [Trạng thái API](http://localhost:8000/health/ready) · [Swagger UI](http://localhost:8000/docs)

### Chạy trực tiếp để phát triển

Dùng Python 3.12 hoặc 3.13, Node.js 22 và npm. Mở hai terminal tại thư mục gốc của bản clone. Các lệnh dưới đây dùng Bash trên Linux, macOS hoặc WSL. Cấu hình mặc định dùng SQLite và tự tạo bảng khi API khởi động.

**Terminal 1 · API**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r apps/api/requirements.txt
npm run dev:api
```

**Terminal 2 · Web**

```bash
npm ci
npm --workspace apps/web run dev -- --hostname 127.0.0.1
```

Mở [chat trên máy](http://localhost:3000/chat). Để thử chức năng đọc ảnh nhãn khi chạy trực tiếp, cài Tesseract cùng hai gói ngôn ngữ `vie` và `eng`. Ảnh Docker của API đã có các gói này.

Bạn cũng có thể gửi câu hỏi đến API từ một terminal khác.

```bash
curl -sS http://localhost:8000/api/chat/stream \
  -H 'Content-Type: application/json' \
  -d '{"question":"rau diếp cá"}'
```

API trả một đối tượng JSON. Trường `answer` chứa câu trả lời, `citations` chứa các đoạn trích và liên kết nguồn. Với ví dụ trên, hãy tìm tên khoa học *Houttuynia cordata* và mục diếp cá ở trang 173 của bản PDF.

## Kiến trúc và nguồn dữ liệu

```mermaid
flowchart TD
    Web["Giao diện Next.js"] --> API["Chat API · FastAPI"]
    API --> Route{"Câu hỏi cần nguồn nào?"}
    Route -->|Nhãn hoặc câu ghép| Label["Tra mã vạch và phiên bản nhãn"]
    Route -->|Kiến thức hoặc câu ghép| Search["Nhận diện tên thực phẩm và truy xuất tài liệu"]
    Catalog["Nhãn đã duyệt, bản cá nhân, Open Food Facts"] --> Label
    Corpus["Kho tri thức đã xuất bản hoặc bản đóng gói"] --> Search
    Label --> Answer["Trả lời và chỉ ra phần còn thiếu"]
    Search --> Answer
```

**Nhãn sản phẩm.** API chuẩn hóa mã vạch, tìm bản nhãn phù hợp và dùng bộ nhớ đệm khi tra Open Food Facts. Mỗi dữ kiện giữ nguồn, đơn vị và cơ sở tính nếu nhãn cung cấp. OCR gợi ý các trường để người dùng đối chiếu với ảnh gốc. [Quy trình dữ liệu nhãn](docs/PRODUCT_DATA.md)

**Kiến thức dinh dưỡng.** RAG (retrieval-augmented generation) tra cứu tài liệu trước khi soạn câu trả lời. NutriLens nhận diện tên thực phẩm theo cụm, kết hợp xếp hạng từ khóa BM25 và độ tương đồng vector bằng Reciprocal Rank Fusion (RRF), rồi chọn câu từ tài liệu để trích dẫn. Cấu hình mặc định dùng vector feature hashing 256 chiều và chạy được cục bộ. Khi thiếu số liệu cho đúng dạng thực phẩm, chẳng hạn nước ép diếp cá, chat báo thiếu bằng chứng. [Thiết kế RAG tiếng Việt](docs/RAG_ARCHITECTURE_VI.md)

**Phiên bản tri thức.** Khi có bản đã xuất bản trong cơ sở dữ liệu, chat dùng bản đó. Khi chưa có, chat dựng chỉ mục từ các tài liệu hợp lệ đi kèm ứng dụng. Nếu hệ thống đang phục vụ một bản đã xuất bản, cần tạo và công bố bản tri thức mới để đưa thay đổi Markdown trong Git vào chat. [Vận hành và khôi phục](docs/RAG_RUNBOOK.md)

## Món Việt và khẩu phần

Thử [so sánh hai phần phở bò](https://nutrilens-rag.netlify.app/chat?food=pho-bo) hoặc [tính lượng đạm trong 150 g ức gà](https://nutrilens-rag.netlify.app/chat?food=uc-ga). Mỗi dòng ghi tên món, lượng chất và chỉ số nguồn. Mở **Cách tính** để kiểm tra phép quy đổi từ 100 g, hoặc chọn số nguồn để đọc đoạn trích gốc. Phần mẫu có thể khác lượng bạn thực sự ăn.

Sau khi quét, chọn **Hỏi về nhãn này** hoặc **So sánh** để giữ đúng mã vạch và phiên bản nhãn. Khi so sánh, ứng dụng tính chênh lệch theo chất đã chọn nếu cả hai nhãn có số liệu trên cùng 100 g hoặc cùng 100 ml. Trong câu hỏi kết hợp, phần giải thích chung có nguồn riêng.

API tiếp tục trả về `answer` và `citations`. Khi có số liệu phù hợp, `nutrition.items` chứa tên món, chỉ số nguồn bắt đầu từ 1 và các dòng dinh dưỡng. Mỗi dòng có thể kèm cơ sở tính và công thức quy đổi. Giao diện dùng `answer` nếu thiếu dữ liệu có cấu trúc.

[Bảng dữ liệu và cách kiểm tra](docs/FOOD_TABLES.md) gồm 550 phần món, 656 bản ghi trên 100 g và 12 hướng dẫn phối bữa, chọn thực phẩm và vi chất. Đây là số liệu tham khảo. Khẩu phần thực tế và công thức ở mỗi quán có thể khác.

## Bổ sung dữ liệu và kiểm thử RAG

1. Thêm tài liệu Markdown vào [kho tri thức](apps/api/data/nutrition_knowledge). Ghi cơ quan phát hành, URL nguồn, thời hạn hiệu lực và người phụ trách rà soát. Với thực phẩm mới, dùng chung `food_key` cho các nguồn cùng thực phẩm và khai báo các tên gọi trong [bộ nhận diện thực phẩm](apps/api/app/rag/food_lookup.py). [Ví dụ nguồn nhận diện](apps/api/data/nutrition_knowledge/diep_ca_identity.md) · [Ví dụ nguồn định lượng](apps/api/data/nutrition_knowledge/diep_ca_composition.md)
2. Thêm câu có dấu, không dấu, tên dễ nhầm và tình huống thiếu bằng chứng. Ghi nguồn mong đợi cùng dữ kiện cần xuất hiện hoặc quyết định từ chối. [Bộ kiểm thử tên thực phẩm](tests/evaluation/vietnamese_food_names.jsonl)
3. Tại thư mục gốc, kích hoạt `.venv` và chạy các lệnh dưới đây trên cơ sở dữ liệu phát triển. Pipeline tạo bản nháp, đánh giá và chỉ công bố khi đạt ngưỡng.

```bash
npm run data:pipeline
npm run data:search -- "rau diep ca"
npm run data:evaluate -- --suite pilot-dev
```

Lệnh tìm kiếm trả về tên nguồn, mã đoạn và điểm xếp hạng. Lệnh đánh giá lưu kết quả theo từng câu. Bộ `pilot-dev` có 80 câu để phát triển. Bộ `pilot-holdout` dành 40 câu riêng cho nghiệm thu. CI còn kiểm tra 35 câu về tên thực phẩm, nguồn trích và trường hợp cần từ chối. [Tiêu chí đánh giá](docs/RAG_EVALUATION.md)

Với Docker Compose, chạy `docker compose up -d --build` để đóng gói dữ liệu vừa sửa, sau đó chạy `docker compose exec -e PYTHONPATH=apps/api api python -m app.data.cli run-pipeline` để công bố vào PostgreSQL cục bộ.

## Kiểm thử và triển khai

| Mục đích | Lệnh hoặc cấu hình |
| --- | --- |
| Kiểm tra trước khi gửi thay đổi | Kích hoạt `.venv` rồi chạy `npm run validate` để lint Python, chạy pytest, lint web và build Next.js. |
| Kiểm thử qua trình duyệt | Chạy `npx playwright install chromium` rồi `npm run test:e2e`. Playwright tự khởi động API và web cho bộ thử. |
| Kiểm tra ảnh triển khai | [Workflow CI](.github/workflows/ci.yml) chạy bộ thử trên PostgreSQL/pgvector, kiểm tra công bố và khôi phục tri thức, OCR và chat. |
| Triển khai ứng dụng | [Cấu hình Netlify](netlify.toml) chuyển tiếp `/api/*` và `/health/*` từ tên miền web tới API trên Render. Render build từ [Dockerfile](Dockerfile) ở thư mục gốc. |
| Kiểm tra sau triển khai | Mở [trạng thái API](https://nutrilens-rag.netlify.app/health/ready), rồi thử một câu kiến thức và một câu về nhãn qua [chat công khai](https://nutrilens-rag.netlify.app/chat). |

Trên Render, đặt `NUTRILENS_ENVIRONMENT=production`, cấu hình `NUTRILENS_DATABASE_URL` và cấp hai giá trị bí mật riêng cho `NUTRILENS_JWT_SECRET`, `NUTRILENS_ADMIN_KEY`. Bật `NUTRILENS_AUTH_COOKIE_SECURE=true` và giới hạn `NUTRILENS_CORS_ORIGINS` theo tên miền web. [Cấu hình API](apps/api/app/core/config.py) · [Xác thực và phân quyền](docs/SECURITY.md)

## Điều hướng mã nguồn

| Thư mục | Nội dung |
| --- | --- |
| [apps/web](apps/web) | Giao diện Next.js, quét mã, chat, trang quản trị và kiểm thử Playwright. |
| [apps/api/app](apps/api/app) | FastAPI, tra nhãn, OCR, hồ sơ dinh dưỡng, thực đơn và các mô-đun [RAG](apps/api/app/rag). |
| [apps/api/data](apps/api/data) · [tests/evaluation](tests/evaluation) | Tài liệu dinh dưỡng, câu hỏi đánh giá và danh mục sản phẩm cố định dùng để chấm. |
| [tools](tools) · [data/benchmarks](data/benchmarks) | Công cụ huấn luyện bộ xếp hạng, hiệu chỉnh OCR và dữ liệu đánh giá nhãn. [Quy trình lưu phiên huấn luyện](.github/workflows/training.yml) |
| [infra/migrations](infra/migrations) · [analytics](analytics) | Lược đồ PostgreSQL, chỉ mục pgvector và mô hình phân tích dbt. |
| [docs](docs) | [Kiến trúc hệ thống](docs/ARCHITECTURE.md), [nền tảng dữ liệu](docs/DATA_PLATFORM.md) và hướng dẫn vận hành. |

Ảnh diếp cá trên trang chủ do Dinkum chụp tại Parc floral, được cung cấp theo CC0 và chuyển sang WebP. [Ảnh gốc trên Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Houttuynia_cordata_-_Parc_floral_2.JPG)
