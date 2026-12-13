# Dữ liệu món ăn và khẩu phần

## Phạm vi bản tháng 12/2026

| Nguồn | Đơn vị sử dụng | Số bản ghi |
|---|---|---:|
| [Viện Dinh dưỡng, món ăn](https://viendinhduong.vn/vi/cong-cu-va-tien-ich/gia-tri-dinh-duong-mon-an) | Một phần mẫu theo mã VPF hoặc SFF | 550 |
| [Viện Dinh dưỡng, thực phẩm](https://viendinhduong.vn/vi/cong-cu-va-tien-ich/gia-tri-dinh-duong-thuc-pham) | 100 g phần ăn được, theo đúng trạng thái ghi trong tên | 655 |
| [USDA SR28, NDB 20045, trang 325](https://www.ars.usda.gov/ARSUserFiles/80400535/Data/SR/SR28/reports/sr28fg20.pdf#page=325) | 100 g cơm trắng hạt dài đã nấu từ gạo tăng cường vi chất | 1 |

Các mã có thể chỉ cùng tên món nhưng khác mẫu hoặc đơn vị. Tổng cộng có 10.763 giá trị số trong 1.206 bản ghi. Trang tra cứu Viện Dinh dưỡng dùng chung URL cho nhiều món. Nhập mã in trong tiêu đề trích dẫn để kiểm tra từng mẫu.

Ngoài bảng số liệu, 12 bài hướng dẫn tiếng Việt trong [kho tri thức](../apps/api/data/nutrition_knowledge) có tên bắt đầu bằng `guide_`. Nguồn gồm [WHO về chế độ ăn](https://www.who.int/news-room/fact-sheets/detail/healthy-diet), [WHO về natri](https://www.who.int/news-room/fact-sheets/detail/sodium-reduction), [Health Canada về phối bữa](https://www.canada.ca/en/health-canada/services/food-guide/eating-support/cooking/make-healthy-meals-plate.html), [Health Canada về chất đạm](https://www.canada.ca/en/health-canada/services/food-guide/explore/healthy-eating-recommendations/eat-variety/eat-proteins.html) và NIH về [sắt](https://ods.od.nih.gov/factsheets/Iron-Consumer/), [canxi](https://ods.od.nih.gov/factsheets/Calcium-Consumer/) và [vitamin D](https://ods.od.nih.gov/factsheets/VitaminD-Consumer/). Ví dụ phối món là minh họa cho hướng dẫn chung. Dữ liệu chưa qua thẩm định lâm sàng độc lập.

## Nguyên tắc sử dụng

- Câu “phở bò” có hai mẫu bình dân, chín và tái. “Phở bò tái chín” có mã riêng. “100 g phở bò tái” tra bảng thực phẩm. Không tự suy ra khối lượng của tô, quả, cốc hoặc số miếng.
- Chỉ nhân với khối lượng chia 100 khi có giá trị trên 100 g và một khối lượng rõ ràng. Chênh lệch giữa hai mẫu chỉ diễn tả hai mẫu được dẫn nguồn. Chỉ số trên một phần khác với mật độ dinh dưỡng.
- Trích dẫn giữ số gốc. Giá trị quy đổi làm tròn tới hai chữ số thập phân. Các cột đạm, béo, carbohydrate, xơ dùng g. Năng lượng dùng kcal. Natri, kali, canxi, sắt, kẽm, vitamin C và cholesterol dùng mg. Carbohydrate và đường tổng số là hai trường riêng.
- Ô trống có thể do thiếu dữ liệu, giá trị bằng 0 chưa xác minh hoặc đơn vị không khớp. Tránh suy diễn món không có chất đó. Bảng không xác nhận dị ứng hoặc chỉ định điều trị.
- Trạng thái approved cho phép truy xuất sau kiểm tra kỹ thuật. Các bản ghi mới có thời hạn tới trước 12/03/2027 UTC. Kiểm tra lại nguồn và lịch sử thay đổi trước khi gia hạn.

## Cập nhật có kiểm soát

Trình nạp dùng dữ liệu số chọn lọc từ hai bảng công khai. Không tải dữ liệu bên ngoài khi trả lời chat. Để đối chiếu bản mới, chạy từ thư mục gốc với Python 3.13.

```bash
curl -fLsS 'https://viendinhduong.vn/api/fe/foodNatunal/getPageFoodData?page=1&pageSize=1000' -o foods.json
curl -fLsS 'https://viendinhduong.vn/api/fe/tool/getPageFoodData?page=1&pageSize=1000' -o dishes1.json
curl -fLsS 'https://viendinhduong.vn/api/fe/tool/getPageFoodData?page=2&pageSize=1000' -o dishes2.json
python tools/import_nin.py foods.json dishes1.json dishes2.json --output /tmp/nin.csv
diff -u apps/api/data/food_tables/nin.manifest.json /tmp/nin.manifest.json
diff -u apps/api/data/food_tables/nin.csv /tmp/nin.csv
pytest -q tests/test_food_tables.py tests/test_vietnamese_foods.py
```

Sau khi duyệt chênh lệch, cập nhật CSV cùng [bản kê](../apps/api/data/food_tables/nin.manifest.json) trong cùng commit. Nguồn mới cần đối chiếu lại từng mã trước khi cập nhật danh sách cho phép. Nếu mã băm đầu vào khác, trình nhập sẽ để trống cột đường chờ duyệt.

Lần nạp này chọn 1.241 trong 1.945 hàng đầu vào theo mã và tên. Trình nạp loại 36 hàng không đạt kiểm tra năng lượng và thành phần. Điểm kiểm tra là chênh lệch giữa kcal công bố và ước lượng 4 kcal/g đạm, 4 kcal/g carbohydrate, 9 kcal/g chất béo. Ngưỡng kỹ thuật là giá trị lớn hơn giữa 8 kcal và 16% năng lượng công bố. Đây chỉ là cách phát hiện bất thường. Không sửa số liệu gốc theo phép tính này.

SHA-256 của [CSV đã nạp](../apps/api/data/food_tables/nin.csv) là `9d5db88fb8455f78ceea6f78d12c6d3bad9d0c724474cc4178058ddcacc9cba6`. Dữ liệu trực tuyến có thể thay đổi. Kiểm tra số trang, mã, đơn vị, tên đồng nghĩa và các hàng thay đổi trước khi phát hành. Mỗi mã được chuyển thành một nguồn có thể thu hồi độc lập. Với cơ sở dữ liệu đã có bản công bố, thực hiện [quy trình xuất bản và khôi phục](RAG_RUNBOOK.md).


## Kiểm tra đường tổng số ngày 13/12/2026

Đã đối chiếu lại ba trang dữ liệu với mã băm ban đầu. Trên 170 hàng có trường sugars-total, 77 hàng trống, 14 hàng vượt lượng carbohydrate cùng mẫu và 1 hàng thiếu số đối chiếu. Trong 78 ứng viên còn lại, giữ riêng mã 4139 đến khi xác minh trạng thái mẫu rong biển. 77 hàng được nhập theo đúng mã, trường Sugars, total và đơn vị g trên 100 g ăn được. Cộng hàng cơm USDA, bảng có 78 hàng ghi đường tổng số. Không dùng trường này cho đường bổ sung. Đây là đối chiếu kỹ thuật với bản gốc, chưa có thẩm định độc lập. Danh sách 52 giá trị 0 cần kiểm tra ở các trường khác nằm trong bản kê.

Trường hợp cân nhiều món, chỉ cộng hoặc so sánh khi câu hỏi chỉ rõ một chất, khối lượng đứng trước mỗi món và mỗi tên khớp đúng một mẫu trên 100 g. Mỗi mẫu có trích dẫn riêng. Khi hỏi lại lượng ăn, giao diện chỉ chuyển mã món và danh sách chỉ tiêu của lượt đơn gần nhất. Hệ thống truy xuất lại bằng chứng còn hiệu lực.

## Lịch nạp dữ liệu

[Workflow nạp dữ liệu](../.github/workflows/nutrition-sync.yml) chạy trên nhánh main của kho công khai vào phút 02, 07, 12, …, 57 mỗi giờ. GitHub Actions có thể xếp hàng trễ hoặc bỏ lượt khi quá tải. Có thể chạy thủ công từ Actions. Mỗi lượt lấy hai bảng NIN dạng nén, đối chiếu số trang, mã, đơn vị, năng lượng và mã băm. Thiếu trang hoặc mất kết nối sẽ dừng lượt đó. Lượt kế tiếp đọc lại từ nguồn. Khi CSV và bản kê đều khớp, quy trình dừng trước bước cài thư viện, dựng chỉ mục hoặc lưu tệp.

Khi có thay đổi, hệ thống dựng bản nháp RAG trên SQLite tạm, chạy bộ kiểm thử phát hành rồi lưu bảng, bản kê, changes.json và gate.json trong mục Artifacts của lượt chạy trong 3 ngày. Với cùng commit và bản kê, quy trình bỏ qua kết quả đã lưu còn hạn. Xem kỹ các mã bị loại hoặc mất số liệu đường trong lost_sugar. Bản nháp đạt kiểm thử vẫn cần duyệt chênh lệch theo quy trình bên trên. Tác vụ chỉ có quyền đọc mã nguồn, không truy cập cơ sở dữ liệu production hoặc kích hoạt deploy.

Có thể chạy lại từ thư mục gốc với môi trường Python của API. Lệnh đầu chỉ tạo thư mục candidate khi có thay đổi.

```bash
work=$(mktemp -d)
python tools/sync_nin.py --output "$work/candidate"
if test -f "$work/candidate/changes.json"; then
    python tools/check_nin_draft.py "$work/candidate"
fi
```
