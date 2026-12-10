# K3 — Xác minh OHLC features sau follow-up corrections

## Phạm vi và mục tiêu

K3 kiểm tra ba đặc trưng phụ thuộc OHLC (`ret_intraday`, `ret_overnight`, `vol_parkinson_20d`) sau khi rà soát các extreme observations còn lại trong data v2. Mục tiêu là phân biệt lỗi dữ liệu với biến động thị trường thật, cách ly đúng trường lỗi, và bảo đảm rolling features không sử dụng nến bị lỗi.

Phạm vi tính toán là Development (2000-07-03–2023-12-29), trên lưới PIT Russell 1000. `NaN` trong membership được giữ nguyên khi cửa sổ không đủ hoặc có bar bị quarantine; không fill thành 0.

## Quy trình tái lập

Đã chạy tuần tự:

1. `06_process_corporate_actions_and_adjusted_prices.py` — nạp 360 correction events và tái tạo Tier 2 adjusted warehouse.
2. `07_build_2d_matrices_and_masks.py` — tái tạo OHLCV matrices, quality flags, membership/data/label masks và target matrices.
3. `12_generate_feature_store.py` — sinh lại đủ 16 features.
4. `17_build_baseline_dataset.py` — dựng lại dataset baseline 17 cột.

## Coverage sau khi sinh lại

| Feature | Membership cells | Valid cells | NaN trong membership | Coverage |
|---|---:|---:|---:|---:|
| `ret_intraday` | 5,607,409 | 5,590,186 | 17,223 | 99.693% |
| `vol_parkinson_20d` | 5,607,409 | 5,587,283 | 20,126 | 99.641% |
| `ret_overnight` | 5,607,409 | 5,590,150 | 17,259 | 99.692% |

Không có giá trị hợp lệ ngoài membership được dùng làm sample huấn luyện. Các NaN còn lại là kết quả của warm-up, thiếu bar hoặc quality quarantine.

## Phân phối và extreme observations

| Feature | Min | Max | Skewness | Excess kurtosis |
|---|---:|---:|---:|---:|
| `ret_intraday` | -0.875897 | 1.583333 | 0.4811 | 51.2811 |
| `vol_parkinson_20d` | 0.000000 | 0.455873 | 3.5432 | 23.5203 |
| `ret_overnight` | -0.931217 | 1.056095 | 6.7843 | 655.9868 |

Các đuôi phân phối vẫn tồn tại sau correction. Đây không phải bằng chứng rằng toàn bộ extreme là lỗi: Parkinson volatility khuếch đại các giai đoạn stress, còn overnight return có thể chứa gap thật hoặc sự kiện doanh nghiệp. Vì vậy K3 không winsorize và không tự động xóa các giá trị cực trị.

## Các ca điều tra và quyết định

| Case | Quyết định | Kiểm tra hậu kỳ |
|---|---|---|
| BA 2007-02-08 | Cách ly `open/high/adj_open/adj_high` (CORR_357) | `ret_intraday` và `ret_overnight` tại ngày này là NaN; Close/daily return được giữ. |
| CKH 2007-07-27 | Cách ly các trường Open/High tương tự (CORR_358) | Feature dùng OHLC tại ngày này là NaN; không coi đây là ngày split vì tài liệu doanh nghiệp ghi split bắt đầu 2007-07-09. |
| RESM 2006-02-07 | Cách ly Open/High (CORR_359) | Hệ số split tích lũy không đổi; Close được giữ. |
| WCNX 2016-06-01 | Đánh dấu `SPECIAL_CORPORATE_SPINOFF` (CORR_360) | `is_spinoff_discontinuity=True`; `ret_intraday` và `ret_overnight` tại ngày này là NaN, đồng thời nhãn kế tiếp bị loại theo policy. |
| WHIT 2001-04-11/12 | `NO_CORRECTION` | SID `WHIT R735QTJ8XC9X` ánh xạ lịch sử sang `MRCH` (MarchFirst), không phải Whittier Education. Biến động là sự kiện doanh nghiệp/thị trường thật trong chuỗi MRCH; giữ lại và ghi rõ giới hạn diễn giải. |

Follow-up ledger bổ sung `CORR_357–CORR_360`; các dòng này chưa được xem là thay thế lịch sử của data v2 đã phát hành trên Drive cho đến khi PR K3 được review và merge.

## Baseline dataset sau tái tạo

`data/processed/baseline_dataset_v1.parquet` được dựng lại với **5,510,523 dòng × 17 cột**, dung lượng khoảng 622.55 MB. Sáu kiểm định builder đều pass: schema, finite values, unique key, target-rank range, sample check (bỏ qua vì sample file không có), và purge ngày 2023-12-29.

## Kết luận và giới hạn

- Follow-up corrections đã xử lý đúng các lỗi OHLC được chứng minh bằng continuity/corporate-action evidence.
- Extreme còn lại phải được xem là quan sát cần phân tích, không được gọi là “lỗi” chỉ dựa vào độ lớn.
- K3 xác minh dữ liệu và feature hygiene; chưa refit model, chưa tuning và chưa mở lại OOS/backtest.
- Trước khi phát hành data release mới, cần review diff ledger, chạy test suite và ghi rõ version/mã commit trong manifest.
