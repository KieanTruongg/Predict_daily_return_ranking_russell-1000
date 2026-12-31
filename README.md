# Predict Daily Return Rankings

Dự án nghiên cứu ứng dụng học máy để dự đoán thứ hạng lợi suất ngày tiếp theo giữa các chứng khoán thuộc universe (danh mục thành phần) Russell 1000 theo từng thời kỳ. Dữ liệu được tổ chức theo cấu trúc tọa độ 2D (ngày giao dịch × định danh chứng khoán), kết hợp chuỗi giá lịch sử, sự kiện doanh nghiệp và danh sách thành viên rổ chỉ số theo năm.

Đây là đồ án môn CO3101 (Đồ án Tổng hợp - Hướng Trí tuệ Nhân tạo), HK261, HCMUT. Báo cáo đầy đủ: **[Bao_cao_cuoi_ky_Nhom_Problem2.pdf](docs/reports/v2/final_report/Bao_cao_cuoi_ky_Nhom_Problem2.pdf)**.

| Thành viên | Phụ trách |
|---|---|
| Bùi Quang Nhân | Alpha A01, H06–H10, M05; chạy OOS; tổng hợp báo cáo |
| Phạm Lê Trường Kiên | Dữ liệu, sổ điều chỉnh, phiên bản dữ liệu v2 |
| Lê Vĩnh Thiện | Alpha H01–H05; turnover và chi phí giao dịch |
| Dương Minh Nhật | Khung long–short, mô hình học máy, quy tắc chọn alpha |

---

## 1. Bài toán và phạm vi nghiên cứu

- **Bài toán:** Tại mỗi ngày giao dịch $t$, dùng thông tin đã biết đến hết ngày $t$ để dự báo thứ hạng tương đối của lợi suất ở phiên $t+1$ giữa các mã trong rổ. Đây là bài toán xếp hạng cắt ngang (*cross-sectional ranking*), không dự đoán mức giá tuyệt đối.
- **Đầu vào:** Giá và khối lượng lịch sử, danh sách thành viên theo từng năm. Mô hình học máy dùng 13 đặc trưng Close/Volume.
- **Đầu ra:** Một score cho mỗi mã mỗi ngày, sau đó chuyển thành position của danh mục long–short cân bằng.
- **Mục tiêu dự báo:** Rank của lợi suất giá Close $t$ → Close $t+1$, đã điều chỉnh split, chưa gồm cổ tức. Xem [đặc tả target/timing](docs/specifications/target_and_timing_v1.md).
- **Cách đánh giá:** PnL close-to-close của danh mục long–short, đúng chân trời dự báo. Đây là lợi nhuận lý thuyết: score chỉ có sau khi đóng cửa ngày $t$ nên không thể khớp lệnh ở đúng giá đó. Vì vậy nhóm báo kèm kịch bản trễ một phiên và các mức phí 0/2/5/10 bps.

---

## 2. Phương pháp và kết quả

### 2.1. Từ score đến kết quả

1. **16 alpha ứng viên:** 12 alpha công thức (A01, A02, H01–H10) và 4 mô hình học máy (M03 Ridge, M04 GBDT, M05 Ridge trên feature rank, M06 LightGBM LambdaRank).
2. **Đánh giá trên Development** bằng walk-forward từng năm 2005–2023.
3. **Quy tắc chọn cố định** gồm bốn điều kiện: cận dưới CI 95% của Sharpe lớn hơn 0; Sharpe dương ở cả ba giai đoạn; t-stat của Rank IC lớn hơn 3; tương quan PnL với alpha đã chọn không quá 0,7. Quy tắc giữ lại **bốn alpha: A01, H10, M04, H04**.
4. **Position của từng alpha:** `a = rank(s) − mean(rank(s))`, `w = a / Σ|a|` trên các mã hợp lệ tại $t$, nên hai chân long và short bằng nhau.
5. **Danh mục gộp C01:** trung bình đều position của bốn alpha, chuẩn hóa lại để `Σ|w| = 1`.

### 2.2. Kết quả chính

C01 với position theo hạng, trước chi phí trừ khi ghi khác. Trong ngoặc vuông là khoảng tin cậy 95%.

| | Development 2005–2023 | OOS 01/2024–10/2026 |
|---|---|---|
| Sharpe | **1,67** [1,17; 2,16] | **1,19** [0,25; 2,11] |
| Lợi suất/năm | 9,2% | 7,3% |
| Sụt giảm lớn nhất | −10,7% | −4,8% |
| Turnover/ngày | 1,15 | 1,16 |
| Phí hòa vốn | 3,2 bps | 2,5 bps |
| Sharpe khi trễ một phiên | 0,76 | 0,70 |
| Bản làm mượt (EMA 0,3 + đệm 0,5): turnover/ngày | 0,42 | 0,44 |
| Bản làm mượt: Sharpe sau phí 5 bps | 0,44 | −0,05 |

- **Tín hiệu tồn tại ngoài mẫu nhưng chưa phải chiến lược có lãi sau chi phí.** Phí hòa vốn chỉ khoảng 2,5–3 bps, và trễ một phiên làm Sharpe giảm 41–54%.
- **Chín cách chuyển score thành position** được so sánh trên Development, gồm cách chuẩn hóa riêng hai chân (sign-split) trong ví dụ của giảng viên. So với trừ trung bình trên cùng score gốc, sign-split tăng lợi suất từ 10,0% lên 11,1% mỗi năm nhưng giảm Sharpe từ 1,59 xuống 1,50. Không cách nào hơn rõ cách dùng hạng, nên nhóm giữ cách này. Chi tiết: [kết quả position](docs/reports/v2/position/ket_qua_position.md).

### 2.3. Cách dùng dữ liệu ngoài mẫu

- OOS của v2 được chạy **đúng một lần** ngày 18/12/2026, từ commit `9247f95`, sau khi đã khóa phương pháp. Nhóm đã xin ý kiến giảng viên trước đó nhưng chạy khi chưa nhận được phản hồi. Ngày 19/12 giảng viên chấp nhận việc này, với điều kiện giữ cố định bốn alpha đã chọn.
- OOS **không còn là phép thử mù hoàn toàn**: M04, H10 và H04 đã từng được chạy trên giai đoạn này trước v2. Nhóm không dùng số OOS để chọn alpha và ghi nhãn từng ứng viên trong báo cáo.
- Phần so sánh position làm sau khi đã biết kết quả OOS của hai trong chín cách, và chỉ dùng Development. Cách được giữ lại chính là cách đã chạy OOS, nên không cần mở OOS thêm lần nào.
- Bảng kết quả của lần chạy: [`docs/reports/v2/oos_tables/`](docs/reports/v2/oos_tables/).

### 2.4. Report v1 (giữa kỳ)

Report v1 (11/2026) đánh giá Ridge và GBDT bằng Rank IC và danh mục long-only Top 20 Open→Close. Sau nhận xét của giảng viên, v2 thay cách đánh giá này bằng danh mục long–short close-to-close. Số liệu v1 chỉ còn giá trị lịch sử: xem [báo cáo v1](docs/reports/baseline/comprehensive_course_project_report.md). Các script OOS của v1 nằm trong [`scripts/archive/oos_v1_deprecated/`](scripts/archive/oos_v1_deprecated/README.md) và không chạy lại.

---

## 3. Nguồn dữ liệu và cách chia thời gian

### 3.1. Universe theo năm
- **Nguồn gốc:** Tổng hợp từ tài liệu lưu trữ của nhà cung cấp chỉ số (Frank Russell / FTSE Russell), báo cáo danh mục ETF iShares Russell 1000 (IWB) và các bản lưu trữ web lịch sử qua Wayback Machine.
- **Quy ước niên độ:** Danh sách năm $Y$ được áp dụng cho chu kỳ từ **01/07/Y đến 30/06/Y+1**.
- **Tính chất xấp xỉ:** Đây là xấp xỉ thường niên dựa trên snapshot; quy ước này không tái hiện được toàn bộ các đợt thêm/bớt đột xuất trong năm (*intra-year additions/deletions*) hoặc ngày hiệu lực chính thức của từng năm. Ngày snapshot chưa rõ được ghi như giả định nghiên cứu; không gán nhầm 2001–2004 là thiếu ngày. Nguồn 2026 có dấu ngày tháng 9 cần đối chiếu với khoảng dùng từ tháng 7 (chi tiết xem tại [`docs/reports/data_pipeline/data_lineage_report.md`](docs/reports/data_pipeline/data_lineage_report.md)).
- **Ticker vs. Chứng khoán:** 2.884 ticker duy nhất trong lịch sử snapshot không đồng nghĩa với 2.884 chứng khoán duy nhất, do hiện tượng một công ty đổi ticker hoặc cùng một ticker được tái cấp cho công ty khác ở các thời kỳ khác nhau.

### 3.2. Dữ liệu thị trường
- **Nguồn trích xuất:** Dữ liệu thanh nến ngày (OHLCV) và các sự kiện doanh nghiệp (splits, cash dividends) được trích xuất từ nền tảng QuantConnect Lean.
- **Bảo toàn lịch sử:** Lịch sử giao dịch của cổ phiếu được trích xuất cả ở các giai đoạn trước khi cổ phiếu gia nhập Russell 1000 nhằm giữ dữ liệu khởi động (*warm-up*) cho các phép tính rolling lookback dài ngày.
- **Nguyên tắc sử dụng:** Việc một cổ phiếu có dòng giá trong kho dữ liệu không đồng nghĩa với việc cổ phiếu đó được phép đưa vào universe tại mọi ngày; quyền tham gia phụ thuộc vào mặt nạ thành viên (*membership mask*).
- **Giá thô và giá điều chỉnh:** Dữ liệu điều chỉnh chia tách được dùng để tính toán lợi suất liên tục; dữ liệu giá thô được giữ nguyên vẹn trong kho để phục vụ đối chiếu kiểm toán.

### 3.3. Phân vùng thời gian
Tổng thể dữ liệu gồm **7.252 phiên giao dịch NYSE** từ 1998 đến 2026, được phân chia theo cấu hình tại [`configs/base_config.yaml`](configs/base_config.yaml):
- **Warm-up (Khởi động):** Từ 1998-01-02 đến 2000-06-30 (**630 phiên**). Dùng để tích lũy dữ liệu lịch sử lookback (ví dụ: momentum 252 ngày, độ biến động quá khứ). Giai đoạn này không dùng để tính nhãn hay đánh giá mô hình.
- **Development (Phát triển):** Từ 2000-07-01 đến 2023-12-29 (**5.911 phiên**). Dùng cho toàn bộ quá trình nghiên cứu: khám phá dữ liệu (EDA), thiết kế features, phân chia train/validation theo thời gian, lựa chọn mô hình và tinh chỉnh siêu tham số.
- **Out-of-Sample (OOS):** Từ 2024-01-02 đến 2026-10-30 (**711 phiên**). Phân vùng dữ liệu được đóng băng theo nguyên tắc phương pháp luận: tuyệt đối không dùng để lựa chọn đặc trưng (feature selection), định hình kiến trúc mô hình hay tinh chỉnh siêu tham số. Điều này không đồng nghĩa với việc dữ liệu chưa từng được quét qua ở khâu tiền xử lý (các kiểm tra kỹ thuật về cú pháp, schema bảng và lịch ngày đã xử lý toàn bộ dải 1998–2026 để bảo đảm tính tương thích hạ tầng). Việc truy cập ngoài mẫu trong quá trình nghiên cứu được kiểm soát bởi cơ chế chặn tự động trong thư viện nạp ma trận (`OOSFreezeViolationError`). Cách nhóm đã dùng phân vùng này được ghi ở mục 2.3.

*Lưu ý:* Tập Development không phải là một tập huấn luyện duy nhất. Mô hình v2 dùng walk-forward mở rộng: mỗi năm từ 2005 đến 2023 được dự báo bởi mô hình chỉ huấn luyện trên các năm trước đó, có loại mẫu ở ranh giới (*purge*).

---

## 4. Pipeline tổng quan

Quy trình dữ liệu được tổ chức theo đồ thị luồng xử lý (DAG):

```
[Snapshots Universe] + [Dữ liệu thị trường Lean]
                    │
                    ▼
     [Hợp nhất và kiểm tra dữ liệu thô]
                    │
                    ▼
          [Chuẩn hóa định danh SID]
                    │
                    ▼
  [Xử lý Corporate Actions & Quality Flags]
                    │
                    ▼
     [Tái tạo Membership theo thời gian]
                    │
                    ▼
        [Trích xuất 2D Matrices & Masks]
                    │
                    ▼
    [Kiểm định Sanity & EDA Development] ◄─── (Kiểm toán & điều chỉnh nếu phát hiện sai lệch)
                    │
                    ▼
         [Feature Engineering: 13 đặc trưng]
                    │
                    ▼
   [16 alpha ứng viên, walk-forward 2005–2023]
                    │
                    ▼
     [Quy tắc chọn → 4 alpha → danh mục C01]
                    │
          ┌─────────┴──────────┐
          ▼                    ▼
 [Turnover, chi phí,    [Đánh giá OOS
  cách tạo position]     một lần duy nhất]
```

Thứ tự thực thi thực tế của các script không hoàn toàn đi theo số thứ tự tên file mà tuân theo quan hệ phụ thuộc nhân quả. Ví dụ: script kiểm toán danh mục cần đọc kho giá đã điều chỉnh để đối chiếu. Chi tiết về thứ tự chạy và các ràng buộc phụ thuộc được mô tả tại [`docs/pipeline_dag.md`](docs/pipeline_dag.md). Tài liệu này viết cho phần dữ liệu; thứ tự chạy của phần alpha và đánh giá ở mục 6.5.

---

## 5. Cấu trúc repository

```
Predict_daily_return_rankings/
├── configs/                     # Cấu hình tham số hệ thống và phân vùng thời gian
│   └── base_config.yaml
├── data/
│   ├── raw/                     # Dữ liệu snapshot universe thô
│   └── processed/
│       ├── constituents_market_data/  # Kho dữ liệu giá thô và giá điều chỉnh
│       └── matrices/            # 26 tệp: ma trận 2D (7.252 x 3.711), masks và chỉ mục
├── docs/
│   ├── data_dictionary.md       # Từ điển dữ liệu chi tiết từng cột và từng ma trận
│   ├── pipeline_dag.md          # Đồ thị phụ thuộc và thứ tự thực thi pipeline
│   ├── data_versions/           # Mô tả phiên bản dữ liệu data_v2_20261209
│   ├── methodology/             # Đề xuất chốt phương pháp v2
│   ├── reports/                 # Báo cáo kỹ thuật chi tiết theo từng cột mốc
│   │   └── v2/                  # Báo cáo cuối kỳ (final_report) và bảng kết quả
│   │                            #   (d4_tables, position, oos_tables)
│   ├── Data report/             # Báo cáo HTML tương tác và bảng kiểm toán dữ liệu
│   └── archive/                 # Báo cáo và tài liệu giai đoạn cũ (lưu trữ tham khảo)
├── scripts/
│   ├── 01_pipeline/             # Script của pipeline: 01–17 dữ liệu và đặc trưng, 18–29 mô hình v1, 40–51 đánh giá v2
│   ├── run_v2_dev.sh            # Chạy lại phần chọn alpha trên Development
│   └── archive/                 # Scripts và prototype cũ đã ngừng sử dụng
├── src/                         # Thư viện mã nguồn dùng chung
│   ├── alpha/                   # Alpha công thức và danh mục long–short cân bằng
│   ├── data/                    # Nạp ma trận, xử lý universe và masks
│   ├── evaluation/              # PnL close-to-close, Sharpe, khoảng tin cậy
│   ├── features/                # Lớp cơ sở tính toán đặc trưng và biến đổi chéo
│   ├── models/                  # Walk-forward của các mô hình học máy
│   ├── portfolio/               # Chín cách tạo position, làm mượt và chi phí
│   ├── quality/                 # Kiểm soát cửa sổ chất lượng và chặn truy cập OOS
│   ├── utils/                   # Xử lý cấu hình và đường dẫn dự án
│   ├── backtest/                # Simulator Top 20 của v1, không còn là thước đo chính
│   └── archive_v1/              # Mã nguồn cũ từ giai đoạn 1 (lưu trữ tham khảo)
├── tests/                       # Bộ kiểm thử tự động
│   ├── test_alpha_library.py    # Kiểm thử alpha, gồm chống nhìn trước tương lai
│   ├── test_position.py         # Kiểm thử các cách tạo position
│   ├── test_matrix_loader.py    # Kiểm thử bộ nạp ma trận và biến đổi
│   ├── test_pipeline_integrity.py  # Kiểm thử tính toàn vẹn pipeline và hợp đồng dữ liệu
│   ├── test_library_fixes.py    # Kiểm thử hồi quy các trường hợp biên
│   ├── run_tests.py             # Runner unittest cũ, chỉ chạy một phần tests
│   └── archive_v1/              # Các bài test cũ phụ thuộc vào src/archive_v1/
├── pytest.ini                   # Cấu hình pytest (bỏ qua các thư mục archive)
├── requirements.txt             # Danh sách thư viện Python phụ thuộc
└── README.md
```

*Lưu ý:* Các thư mục có hậu tố `archive/` hoặc `archive_v1/` chứa các tệp mã nguồn và báo cáo lịch sử phục vụ mục đích đối chiếu nguồn gốc dữ liệu; chúng không nằm trong luồng thực thi mặc định của pipeline hiện hành.

---

## 6. Bắt đầu sử dụng

### 6.1. Thiết lập môi trường
Dùng **Python 3.11 trở lên**. GitHub Actions chạy bộ kiểm thử không cần dữ liệu trên Python 3.10 và 3.14, với danh sách thư viện rút gọn trong `requirements-ci.txt`.

Khởi tạo môi trường ảo trên Windows PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Kiểm tra cài đặt (198 kiểm thử, không cần dữ liệu thật):
```powershell
python -m pytest -q -m "not integration"
```

### 6.2. Chuẩn bị dữ liệu
Kết quả v2 dùng phiên bản dữ liệu `data_v2_20261209`; nội dung thay đổi và nơi lưu ở [`docs/data_versions/data_v2_20261209.md`](docs/data_versions/data_v2_20261209.md). Dữ liệu đã xử lý khoảng 3,2 GB nên không đưa lên GitHub.

Dữ liệu thô của dự án được lưu trữ tại liên kết Google Drive sau:
- **Tải dữ liệu:** [Google Drive Raw Data Archive](https://drive.google.com/file/d/1M8AvM3C0uGnw5I1zrtiqNpRa-IlxdiLK/view?usp=sharing)

Đây là bản dữ liệu thô do người thực hiện cung cấp. Trước khi giải nén, người sử dụng cần đối chiếu cấu trúc thư mục mục tiêu trong [`configs/base_config.yaml`](configs/base_config.yaml) và [`docs/data_dictionary.md`](docs/data_dictionary.md) để đặt đúng các tệp vào `data/raw/` và `data/processed/`.

Các ZIP và Parquet không đi kèm Git clone. Các bài test nạp dữ liệu cần matrices/mapping cục bộ; clone code đơn thuần chưa đủ để chạy các tests cần dữ liệu cục bộ. Link Drive hiện là bản raw do chủ dự án cung cấp, chưa xác nhận chứa matrices đã xử lý. Xem DAG để tái tạo nếu chưa được chia sẻ matrices riêng.

File tài liệu `docs/Teacher Resource/quant overview.pdf` (~77 MB) và audit sinh tự động `2t_stitching_conflict_audit.csv` (~63 MB) được giữ cục bộ, không đưa vào commit bàn giao. Audit có thể tái tạo bằng script 06 sau khi chuẩn bị input theo DAG; tài liệu giảng dạy được nhận riêng từ người phụ trách.

### 6.3. Sử dụng các đầu ra có sẵn (Dành cho thành viên phát triển Features)
Nếu đã có sẵn kho ma trận tại `data/processed/matrices/`, thành viên không cần tải lại dữ liệu từ QuantConnect hay chạy lại toàn bộ pipeline từ đầu:

1. Đọc kỹ quy ước ma trận tại [`docs/data_dictionary.md`](docs/data_dictionary.md).
2. Chạy kiểm thử để xác nhận môi trường:
   ```powershell
   python -m pytest -q
   ```
3. Nạp dữ liệu lát Development thông qua API thư viện hiện hành:
   ```python
   from src.data.matrix_loader import load_matrix, load_bar_quality_mask, load_layer1_mask

   # Nạp cùng tọa độ Warm-up + Development cho input và masks
   adj_close_dev = load_matrix("adj_close", dev_only=True, include_warmup=True)
   print("Shape adj_close (Warmup + Dev):", adj_close_dev.shape)  # (6541, 3711)

   # Nạp Bar Quality Mask (kèm 630 phiên warm-up) để làm sạch đầu vào trước khi tính rolling
   bar_quality_warmup = load_bar_quality_mask(dev_only=True, include_warmup=True)
   print("Shape bar_quality (Warmup + Dev):", bar_quality_warmup.shape)  # (6541, 3711)

   # Nạp Membership Mask cùng tọa độ; warm-up có membership=False
   membership_dev = load_layer1_mask(strict=True, dev_only=True, include_warmup=True)
   print("Shape membership (Warmup + Dev):", membership_dev.shape)  # (6541, 3711)
   ```

### 6.4. Tái tạo pipeline từ dữ liệu thô
Để chạy lại các bước sinh dữ liệu từ tệp thô:
- Xem chi tiết thứ tự chạy và sơ đồ phụ thuộc tại [`docs/pipeline_dag.md`](docs/pipeline_dag.md).
- **Phân biệt môi trường:**
  - Các script như `02_quantconnect_availability_scan.py`, `02_quantconnect_export_10_batches.py`, `05_quantconnect_export_corporate_actions.py` được đánh dấu `[CLOUD-ONLY]`, cần chạy trên tài khoản QuantConnect Cloud kết nối kho dữ liệu Lean.
  - Các script từ `01`, `03`, `04`, `06`, `07`, `08`, `09`, `10` chạy trực tiếp tại dòng lệnh Local CLI khi đã có tệp đầu vào tương ứng.
- Pipeline hiện tại gồm các giai đoạn riêng biệt theo DAG; người dùng không chạy gộp toàn bộ bằng một lệnh duy nhất khi chưa kiểm tra các điều kiện phụ thuộc.

### 6.5. Chạy lại kết quả của báo cáo
Cần dữ liệu `data_v2_20261209` trong `data/processed/`. Các script nằm trong `scripts/01_pipeline/`.

| Bước | Script | Kết quả |
|---|---|---|
| 1 | 06 → 07 → 12 → 17 | Giá điều chỉnh, ma trận và mask, kho đặc trưng, bộ dữ liệu huấn luyện |
| 2 | 41, 42, 43 | Dự báo walk-forward của M03–M06 |
| 3 | 40 | Đánh giá 16 ứng viên |
| 4 | 44, 47, 46 | Quy tắc chọn, C01, kiểm tra độ bền, hình PnL |
| 5 | 45, 48, 52 | Giảm turnover, độ nhạy theo chi phí, C01 khi trễ một phiên |
| 6 | 49 | Kết quả OOS |
| 7 | 50, 51 | So sánh chín cách tạo position |

Bước 2–4 gộp trong một lệnh (Git Bash hoặc Linux):
```bash
bash scripts/run_v2_dev.sh "data_v2_20261209"
```

Bước 5 và 7:
```bash
python scripts/01_pipeline/45_turnover_reduction_dev.py
python scripts/01_pipeline/45_turnover_reduction_dev.py --only-combined --out-dir outputs/reports/turnover_dev_combined
python scripts/01_pipeline/48_cost_sensitivity_dev.py
python scripts/01_pipeline/50_position_methods_dev.py
python scripts/01_pipeline/51_plot_position_dev.py
python scripts/01_pipeline/52_c01_lag_cost_dev.py
```

Script của các bước 2–5 và 7 chỉ đọc dữ liệu đến 29/12/2023. Bước 6 đã chạy một lần và **không chạy lại**: script 49 từ chối chế độ `oos` khi kết quả đã tồn tại. Muốn kiểm tra đường đi của script, dùng chế độ chạy thử trên Development:
```bash
python scripts/01_pipeline/49_run_oos_once.py --mode pseudo
```

---

## 7. Quy ước sử dụng dữ liệu và masks

- **Cấu trúc tọa độ 2D:** Mọi ma trận dữ liệu đều có hàng là ngày giao dịch NYSE và cột là mã định danh chứng khoán canonical SID (ví dụ: `AAPL R735QTJ8XC9X`). Định danh này cố định theo thực thể chứng khoán, giải quyết triệt để vấn đề thay đổi hoặc tái sử dụng ticker.
- **Phân tách mặt nạ đầu vào và đầu ra:**
  - `bar_quality_mask`: Độc lập hoàn toàn với tư cách thành viên chỉ số. Mặt nạ này xác định xem tại một ngày, thanh giá có hợp lệ trên sàn hay không (không dính bad tick, không phải phiên nhảy giá do spin-off chưa điều chỉnh). Dùng để làm sạch dữ liệu đầu vào trước khi tính toán.
  - `membership_mask`: Xác định tư cách thành viên Russell 1000 theo quy ước Point-In-Time. Mặt nạ này **chỉ áp dụng để lọc kết quả tại ngày đầu ra $T$**, không lọc dữ liệu lịch sử đầu vào. Nhờ đó, cổ phiếu mới vào rổ vẫn giữ được dữ liệu warm-up sạch từ các phiên trước ngày gia nhập.
  - `valid_data_mask`: Điều kiện kết hợp giữa tư cách thành viên và tính sẵn có của thanh nến sạch tại ngày $T$. Đây là điều kiện kỹ thuật của dữ liệu, không phải cam kết rằng cổ phiếu có thể giao dịch không có tác động thị trường.
  - `valid_label_mask`: Dành riêng cho việc lọc nhãn mục tiêu ở ngày tương lai ($t+1$). **Tuyệt đối không dùng mặt nạ này để lọc biến đầu vào của ngày $t$**.
- **Kiểm soát cửa sổ chất lượng (Quality-Window Hygiene):**
  - Mọi thanh giá không thỏa mãn `bar_quality_mask` bị gán thành `NaN` trước khi đưa vào hàm rolling.
  - Nếu trong cửa sổ lookback có bất kỳ phiên nào không hợp lệ, giá trị feature tại ngày đầu ra sẽ tự động nhận giá trị `NaN`.
- **Nguyên tắc xử lý dữ liệu định lượng:**
  - Không tự ý điền giá trị 0 vào các phiên thiếu lợi suất.
  - Không điền tiến (*forward-fill*) chuỗi giá qua các giai đoạn gián đoạn định danh hoặc sự kiện doanh nghiệp chưa rõ nguyên nhân.
  - Mọi thao tác chuẩn hóa (*standardization*), điền khuyết (*imputation*) hoặc lựa chọn biến đều phải được fit riêng trên tập huấn luyện của từng fold, không fit trên toàn bộ dữ liệu.

Chi tiết về cấu trúc và ý nghĩa kinh tế từng cột xem tại [`docs/data_dictionary.md`](docs/data_dictionary.md) và [`docs/reports/data_pipeline/step4_matrices_masks_report.md`](docs/reports/data_pipeline/step4_matrices_masks_report.md).

---

## 8. Kiểm thử và phạm vi xác minh

GitHub Actions chạy **code/synthetic tests**, không có kho dữ liệu cục bộ. Dùng `python -m pytest -q -ra --strict-markers -m "not integration"` để chạy cùng phạm vi CI. Các tests cần dữ liệu thật được đánh dấu `integration`; lệnh không lọc marker bên dưới vẫn chạy toàn suite và báo lỗi nếu thiếu input. Xem [hướng dẫn kiểm thử](docs/testing.md).

Lệnh thực thi toàn bộ kiểm thử từ thư mục gốc dự án:
```powershell
python -m pytest -q
```

Các nhóm kiểm thử chính đang vận hành:
- **Alpha và mô hình v2 (`tests/test_alpha_library.py`, `tests/test_walk_forward_v2.py`):** Chống nhìn trước tương lai cho từng alpha công thức; walk-forward loại mẫu ở ranh giới năm và dự báo đủ mọi phiên.
- **Danh mục và PnL (`tests/test_long_short_alpha.py`, `tests/test_pnl_close_to_close.py`, `tests/test_position.py`, `tests/test_position_choice.py`, `tests/test_portfolio_smoothing.py`, `tests/test_cost_sensitivity.py`):** Danh mục cân bằng, PnL đúng ngày $t+1$, các cách tạo position và quy tắc chọn, làm mượt và chi phí.
- **Nạp ma trận và phân vùng (`tests/test_matrix_loader.py`):** Kiểm tra kích thước ma trận ($7.252 \times 3.711$), trích xuất phân vùng Development (5.911 phiên) và kiểm tra cơ chế chặn truy cập OOS.
- **Tính toàn vẹn pipeline (`tests/test_pipeline_integrity.py`):** Biên dịch cú pháp các script pipeline hiện có, kiểm tra không còn đường dẫn ổ đĩa tuyệt đối, đối chiếu đường dẫn đầu ra bước 03 và đầu vào bước 04, và phân lập bảng kiểm toán giữa bước 04b và bước 05.
- **Kiểm thử hồi quy các trường hợp biên (`tests/test_library_fixes.py`):**
  - Tra cứu SID theo ngày không tự ý fallback sang toàn bộ lịch sử.
  - Truy vấn thành viên năm 2020 không phát sinh cảnh báo OOS giả.
  - Cửa sổ rolling tự động trả về `NaN` khi đi qua phiên có cờ dữ liệu xấu.
  - Bảo toàn warm-up sạch trước ngày gia nhập chỉ số, cho phép tính feature ngay ngày đầu tiên vào rổ.
  - Kiểm tra công thức xếp hạng đồng nhất: $\text{rank}_{\text{norm}} = \frac{\text{rank} - 1}{N - 1} \in [0, 1]$.
  - Kiểm tra cơ chế xóa nhãn ranh giới (*boundary purge*) tại ngày 2023-12-29.

*Phạm vi xác minh:* Các bài test tự động xác nhận rằng mã nguồn và các quy tắc kỹ thuật vận hành đúng theo thiết kế. Kết quả test không phải là bằng chứng khẳng định toàn bộ lịch sử thị trường hoặc mọi sự kiện corporate actions trong 26 năm qua đều không có sai sót thực tế. Các nội dung đối chiếu tài liệu và chứng cứ được ghi nhận trong các báo cáo kiểm toán riêng.

---

## 9. Giới hạn hiện tại

1. **Giả định xấp xỉ danh sách thành viên:** Quy ước 01/07 – 30/06 dựa trên snapshot thường niên bỏ qua các thay đổi phát sinh đột xuất giữa hai kỳ tái cơ cấu. Chi tiết tại [`docs/reports/data_pipeline/data_lineage_report.md`](docs/reports/data_pipeline/data_lineage_report.md).
2. **Các ca mapping heuristic:** 752 trường hợp mã tạm ` 2T` được nối định danh vào SID chính dựa trên khoảng cách ngày dương lịch ($\le 10$ ngày lịch: 456 nối phía sau, 296 nối phía trước). Các trường hợp này được gắn nhãn giả định và cách ly riêng trong báo cáo kiểm toán [`docs/reports/data_pipeline/step3_corporate_actions_report.md`](docs/reports/data_pipeline/step3_corporate_actions_report.md) để đánh giá độ nhạy khi cần thiết.
3. **Cổ phiếu penny, OTC và hủy niêm yết:** Một số thực thể giao dịch trên thị trường phi tập trung hoặc giải thể trong quá khứ không có chuỗi giá đầy đủ trên các nhà cung cấp dữ liệu thương mại.
4. **Sự kiện spin-off chưa xử lý toàn diện:** Các trường hợp công ty mẹ tách công ty con quy mô lớn (ví dụ: KSU năm 2000) hiện được cách ly bằng cờ gián đoạn (`is_spinoff_discontinuity = True`, lợi suất gán `NaN`) do chưa có chuỗi giá độc lập của tài sản được chia tách để tái hiện giá trị tổng lợi nhuận (*Total Return*).
5. **Mức độ chứng cứ trong bảng điều chỉnh:** 356 sự kiện trong [`market_data_corrections_and_exceptions.csv`](docs/Data%20report/market_data_audit/tables/market_data_corrections_and_exceptions.csv) có mức độ chứng cứ khác nhau (từ hồ sơ SEC Form 8-K, thông cáo FDIC đến quan sát bất thường thống kê).
6. **Thực thi và chi phí:** Lợi nhuận là lý thuyết, giả định vào lệnh ở giá đóng cửa ngày $t$. Chi phí chỉ gồm phí tỷ lệ với turnover, chưa có tác động giá và phí vay để bán khống.
7. **OOS không hoàn toàn mù** và cách tạo position được so sánh sau khi đã xem OOS của hai trong chín cách (mục 2.3).
8. **Tín hiệu yếu dần theo thời gian:** Sharpe của C01 trên Development là 2,80 (2005–2012), 1,25 (2013–2018) và 0,73 (2019–2023).
9. **Lợi suất chưa gồm cổ tức.**

Danh sách đầy đủ nằm ở mục Hạn chế của báo cáo cuối kỳ.

---

## 10. Tài liệu nên đọc tiếp

Đọc [báo cáo cuối kỳ](docs/reports/v2/final_report/Bao_cao_cuoi_ky_Nhom_Problem2.pdf) trước, rồi mở các bảng số khi cần đối chiếu:

- [Đề xuất chốt phương pháp v2](docs/methodology/v2_methodology_lock_proposal.md): quy tắc và quy trình đã khóa trước khi chạy OOS.
- [Chọn alpha](docs/reports/v2/d4_alpha_selection.md) và [bảng số Development](docs/reports/v2/d4_tables/).
- [Kế hoạch](docs/reports/v2/position/ke_hoach_position.md) và [kết quả](docs/reports/v2/position/ket_qua_position.md) so sánh cách tạo position.
- [Bảng số OOS](docs/reports/v2/oos_tables/).

[Mục lục docs](docs/README.md) liệt kê toàn bộ tài liệu, gồm cả tài liệu giai đoạn v1. [Hướng dẫn v1 cho người mới](docs/learning/README.md) giải thích từng bước xử lý dữ liệu và mô hình của Report v1.

Tùy theo nhu cầu nghiên cứu, người đọc có thể tham khảo các tài liệu chuyên biệt sau:

- **Dành cho thành viên mới bắt đầu:**
  - [`docs/reports/data_pipeline/data_lineage_report.md`](docs/reports/data_pipeline/data_lineage_report.md): Hành trình dữ liệu từ tệp snapshot thô, cấu trúc SID đến ma trận 2D.
  - [`docs/reports/migration/code_review_report.md`](docs/reports/migration/code_review_report.md): Rà soát chi tiết mã nguồn từng script trong pipeline.
- **Dành cho thành viên xây dựng Features và Mô hình:**
  - [`docs/data_dictionary.md`](docs/data_dictionary.md): Bảng tra cứu định nghĩa, kiểu dữ liệu, đơn vị và ý nghĩa kinh tế của các trường dữ liệu và ma trận.
  - [`docs/reports/data_pipeline/step4_matrices_masks_report.md`](docs/reports/data_pipeline/step4_matrices_masks_report.md): Chi tiết kiến trúc 3 lớp mặt nạ và kết quả kiểm định ma trận.
  - [Đặc tả 16 features v1](docs/specifications/features_v1.md): Công thức, input, lookback, NaN và kế hoạch pilot.
  - [Đặc tả target/timing v1](docs/specifications/target_and_timing_v1.md): Nhãn, tập đối tượng, ranh giới và giới hạn khớp lệnh.
  - [Context bàn giao](docs/pipeline_migration_and_feature_readiness_context.md): Quyết định và lộ trình của giai đoạn chuẩn bị feature (11/2026).
- **Dành cho thành viên vận hành và tái tạo dữ liệu:**
  - [`docs/pipeline_dag.md`](docs/pipeline_dag.md): Đồ thị phụ thuộc, thứ tự thực thi và hướng dẫn chạy các script Local / Cloud.
  - [`docs/reports/migration/phase2_pipeline_verification_log.md`](docs/reports/migration/phase2_pipeline_verification_log.md): Nhật ký chạy kiểm định end-to-end của pipeline.
- **Dành cho kiểm toán chất lượng và pháp y dữ liệu:**
  - [`docs/reports/data_pipeline/step3_corporate_actions_report.md`](docs/reports/data_pipeline/step3_corporate_actions_report.md): Báo cáo chuẩn hóa định danh và bảng 13 trường hợp điều chỉnh bổ sung.
  - [`docs/reports/data_pipeline/step6_eda_report.md`](docs/reports/data_pipeline/step6_eda_report.md): Báo cáo thống kê mô tả (Kurtosis, Volatility) và điều tra pháp y 34 ca ngoại lai.
  - [`docs/reports/library/library_edge_cases_and_fixes_report.md`](docs/reports/library/library_edge_cases_and_fixes_report.md): Báo cáo chi tiết về việc khắc phục các ca biên trong thư viện nền tảng.
  - [`docs/Data report/project_report.html`](docs/Data%20report/project_report.html): Báo cáo trực quan tổng thể dự án.
- **Dành cho việc tra cứu lịch sử:**
  - [`docs/archive/README.md`](docs/archive/README.md), [`scripts/archive/README.md`](scripts/archive/README.md), [`src/archive_v1/README.md`](src/archive_v1/README.md): Giải trình lý do lưu trữ các mã nguồn và báo cáo cũ.

---

## 11. Hướng phát triển

1. Đưa chi phí và độ trễ vào ngay mục tiêu huấn luyện, ví dụ dự báo lợi suất $t+2$ hoặc tối ưu trọng số có phạt turnover.
2. Bổ sung đặc trưng từ giá mở/cao/thấp vào mô hình học máy.
3. Ước lượng theo walk-forward trọng số gộp và cách tạo position riêng cho từng alpha.
