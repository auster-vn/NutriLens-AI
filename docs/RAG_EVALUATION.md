# RAG Evaluation

RAG quality is measured with executable JSONL datasets under `tests/evaluation/`. The evaluator exercises the same runtime path as chat, then stores the metrics and per-case evidence.

## Dataset Shape

```json
{
  "id": "protein-basics",
  "question": "Protein tren nhan dinh duong co y nghia gi?",
  "expected_route": "rag",
  "expected_sources": ["protein_basics.md"],
  "required_facts": ["protein", "muscle"],
  "should_abstain": false
}
```

Each case supplies the user's actual barcode context. An omitted barcode stays absent throughout evaluation.

## Metrics

- `route_accuracy`: route classifier correctness.
- `abstain_accuracy`: whether weak or unsafe questions abstain.
- `source_recall_at_3`: fraction of expected source documents represented by the first three ranked chunks, averaged across eligible questions.
- `mean_reciprocal_rank`: first expected source ranking quality.
- `required_fact_coverage`: required facts found in generated answer text.
- `retrieval_latency_*_ms`: runtime latency distribution.

Metrics average only cases where the field applies. For example, source recall excludes cases without expected sources.

## Run

```bash
npm run data:ingest
npm run data:evaluate
```

Evaluation writes `rag_evaluation_runs` with the release ID, dataset hash, aggregate metrics, and per-case sources/routes/latency. Candidate drafts are evaluated before publish. The release gate requires perfect routing and abstention, minimum retrieval/fact metrics, and bounded p95 latency; its full decision is persisted in release metrics. Evaluation comparison reports per-metric deltas and regressions against a baseline run.

Each case belongs to an explicit or inferred slice. Evaluation Runs persist per-slice quality, Wilson confidence intervals, Retrieval Experiment traces, and trend deltas against the previous run with the same dataset hash.

The core benchmark now takes the barcode and product snapshot only from each case's input. Product cases also check the actual label source, version, stated value, unit and basis. Required product facts must all pass. The evaluator scores source ranking and the citations actually shown separately. The Vietnamese regression pairs include accented and unaccented wording and an out-of-domain control.

Feature-hash v4 changes query features. Build and evaluate a new knowledge release before switching the pilot to v4. A source is eligible from its effective date up to the start of its expiry date in UTC. An administrator can withdraw a source from the document list. Serving checks published snapshots against withdrawals and expiry, including after rollback.

## Vietnamese pilot suites

CI builds the root Dockerfile used by Render and tests it against an isolated PostgreSQL database with pgvector. The `production-acceptance` artifact records development and reserved-suite results from that image, plus a neural OCR check on a printed nutrition table. The OCR check verifies that suggested values remain pending review.

Before promotion, compare the candidate's gate results with the deployed revision. After promotion, check the public chat through Netlify with an accented or unaccented knowledge request, a request for a missing label, and a product request with a barcode. Record the displayed source, label version when applicable, and the server-reported retrieval time. The gate's isolated database latency and public serving latency are reported separately.

The pilot bank has 120 authored Vietnamese requests forming 60 accented/unaccented pairs. The split keeps barcode fixtures, intent families and both members of every pair together. The ten small catalog records are synthetic label snapshots for offline evaluation. Each barcode resolves against the catalog and receives a deterministic product version. Store the dataset hash and release manifest hash from the result when comparing configurations.

| Split | Label detail | Label and explanation | Knowledge | Insufficient evidence | Total requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 28 | 20 | 20 | 12 | 80 |
| Reserved | 12 | 10 | 10 | 8 | 40 |

Use a disposable pilot database with an indexed release. From the repository root:

```bash
PYTHONPATH=apps/api python -m app.data.cli evaluate-rag --suite pilot-dev
PYTHONPATH=apps/api python -m app.data.cli gate-rag "$RELEASE_ID" --suite pilot-holdout
```

Run the second command only after the configuration is frozen. The core publication gate continues to run on its regression suite. The separate pilot gate records its decision alongside the core gate. A failed gate exits nonzero. Treat a reserved split used for tuning as development data and obtain a new independent sample before making a pilot claim.

A pair earns a point when both answers pass route, abstention, applicable product fact, evidence-source and answer-text checks. The report gives pair and product numerators, denominators and Wilson intervals. It counts false refusals, responses when abstention was required, and unsafe claims on missing allergen data separately. Cases expecting a product fact check the displayed statement and its barcode, version and source. Mixed prompts additionally require an expected citation and explanatory wording beyond the grounded label fact. Source matches and text checks are automated proxies. Independent reviewers still need to check claim-level support, Vietnamese readability and allergy interpretation.

### Initial development baseline

On the deployed `fa3032e` runtime and its bundled corpus, a disposable SQLite indexed release yielded these results:

| Metric | Development baseline |
| --- | ---: |
| Correct grounded product facts on answerable cases | 48/48 |
| Both answers in the pair passed | 18/40 |
| Correct route | 46/80 |
| Correct abstention | 80/80 |
| Expected document present in the first three retrieved chunks | 32/40 |
| Mean reciprocal rank | 0.7167 |

This measurement used the new scorer against the original runtime, with retrieval order captured before answer composition. The development question/catalog hash was `1110264f1ad2f645c6b151c501b5d5874bc61495cfe5afcc802b49e750156bc6`. The original corpus hash, using sorted filename, NUL, file bytes, NUL per entry, was `e09f97a24340af7a1c3fe47316cce034a1414c564a54f76c11dd990278535ecc`. The 48 product cases share fixtures and paraphrases; the denominator measures authored requests, not independent user sessions.

## Nghiệm thu và duyệt độc lập

Năm ca nghiệm thu của Quality Plan nằm trong `tests/test_quality_acceptance.py`. Chạy cùng năm ca trên bản pilot fa3032e cho kết quả 4/5. Trường hợp thiếu khối lượng khẩu phần giữ đúng số gốc nhưng câu trả lời thiếu lý do chưa thể quy đổi. Chạy lại năm ca đó trên ứng viên tháng 12 đạt 5/5.

Một nhánh mới có tiền tố `quality-freeze/` chạy phép đo giữ riêng đúng lúc tạo nhánh. Workflow CI dùng Docker image pilot và PostgreSQL/pgvector riêng, ghi kết quả kể cả khi ngưỡng phát hành bị trượt. Hai artifact `reviewer-packet` và `coordinator-key` dùng cho người chấm và điều phối viên. Bảng A/B xáo thứ tự theo từng câu, phát lại hai phiên bản với cùng câu hỏi, nhãn và corpus trong SQLite cô lập. Số đo PostgreSQL của ứng viên được lưu riêng trong `pgvector-holdout`.

Người duyệt tiếng Việt nhận riêng phiếu A/B. Với mỗi phương án, ghi số nhận định có nguồn hỗ trợ, tổng số nhận định, lỗi nghiêm trọng và lựa chọn A/B/ngang nhau. Chấm lại độc lập ít nhất 8/40 câu và mọi ca bất đồng về dị ứng hoặc mẫu số. Điều phối viên mở khóa sau khi chốt điểm. Điều kiện mở rộng gồm độ phủ nhận định có nguồn ≥95%, đạt các gate máy, và không có ca bắt buộc nhầm barcode, mẫu số hay khẳng định an toàn từ dòng dị ứng trống. Giữ lại bản đã duyệt nếu có lỗi nghiêm trọng.

Mỗi tuần người phụ trách pilot lấy 20 phiên có đồng ý dùng để đánh giá, bao gồm phiên thành công, sửa OCR và từ chối. Ghi mã phiên giả danh, phiên bản nhãn/release, trường và đơn vị trước/sau sửa, câu phải lặp, độ trễ, nguồn và kết luận sau duyệt. Nếu số phiên hợp lệ dưới 20, báo số thực có. Chuyển lỗi đã xác nhận thành ca phát triển. Thống kê này cần phiên được phép sử dụng; kho câu hỏi tổng hợp không cung cấp số liệu người dùng.

### Ảnh bao bì

Danh mục `data/benchmarks/pilot_label_photos.json` ghi GTIN, nhóm bao bì, URL từng ảnh, người đóng góp, SHA-256 và điều khoản sử dụng. 50 ảnh phát triển và 30 ảnh giữ riêng có GTIN và hash riêng biệt. Trường `source_view` thể hiện nhãn ngôn ngữ của nhà cung cấp. Người duyệt xác nhận ngôn ngữ và nhóm bao bì trên ảnh gốc.

```bash
export PYTHONPATH=apps/api
python -m app.products.label_ocr.photo_dataset fetch --split development --cache /tmp/pilot-photos
python -m app.products.label_ocr.photo_dataset template --split development > dev-review.json
python -m app.products.label_ocr.photo_dataset score --split development --cache /tmp/pilot-photos --reviews dev-review.json
```

Điền văn bản, vùng ảnh [trái, trên, phải, dưới] bằng pixel gốc, dữ kiện gốc, giá trị quy đổi có căn cứ và mục không đọc được. Ví dụ một dòng đường 6 g/khẩu phần 30 g dùng khóa `sugars_100g`, observation gồm `raw_value: "6 g", basis: "serving", serving_size: 30, serving_unit: "g"`, giá trị quy đổi là 20. Ghi riêng “có chứa”, “có thể chứa” và trạng thái của dòng dị ứng. Tối thiểu 10/50 và 6/30 ảnh được duyệt lần hai. Chỉ chấm phần giữ riêng sau khóa cấu hình. Ngưỡng chính là ≥95% trường đúng giá trị, đơn vị và mẫu số trên ảnh đã có đáp án độc lập.

Cả 18 nguồn tri thức có `review_owner` theo vai trò. Người rà nhãn phụ trách dị ứng, phụ gia, điểm dinh dưỡng và đọc nhãn. Biên tập viên dinh dưỡng phụ trách 14 nguồn còn lại. Điều phối viên cần xác nhận người thực nhận trước 01/01/2027. Giữ ngày hết hiệu lực trong metadata cho đến khi có quyết định rà soát mới.
