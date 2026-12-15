# Ý tưởng kế thừa từ My_work/ và New_work/ (đã xoá 2026-12-07)

Hai thư mục thử nghiệm cá nhân `My_work/` và `New_work/` đã được dọn khỏi workspace. Tài liệu này giữ lại
những gì đáng dùng cho checkpoint v2 (alpha long–short, PnL close-to-close). Mã nguồn tham khảo được chép
nguyên trạng vào [`legacy_reference/`](legacy_reference/). Thư mục này **chỉ để đọc**: mã ở đó import package
cũ (`dath`, `src.methods`) nên không chạy trực tiếp trong repo này.

## 0. Quy tắc bắt buộc khi kế thừa

- **Không dùng bất kỳ con số OOS (≥ 2024-01-01) nào** từ hai thư mục cũ để chọn, loại hay xếp hạng ý tưởng.
  Cả hai đều đã chạy OOS (My_work Phase 4, New_work `results/output/*/oos_*`). Các số đó không được chép sang đây.
- Số liệu in-sample bên dưới tính trên **dữ liệu riêng của My_work** (bộ CSV theo năm trong `Raw_data/`, không phải
  ma trận 7.252 × 3.711 của Team). Chúng chỉ là gợi ý ban đầu; phải tính lại toàn bộ trên ma trận của Team,
  trong cửa sổ development (≤ 2023-12-29).

## 1. Cách tính PnL và position: My_work đã làm đúng kiểu thầy yêu cầu

`legacy_reference/my_work/portfolio.py` và `metrics.py`:

- `scores_to_weights`: lọc theo mask PIT → (tuỳ chọn) winsorize 1% → demean theo ngày → chia `Σ|a|` để `Σ|w| = 1`.
- `portfolio_returns`: `PnL_t = Σ_i w_{i,t} · r_{i,t+1}`, với `r` là forward return close-to-close tính từ `adj_close` và đặt tại ngày t.
- Khác biệt so với feedback cần sửa khi port sang:
  1. Winsorize không có trong công thức của thầy, nên để tắt mặc định và chỉ dùng như một biến thể.
  2. `fillna(0)` trên `r` làm mất dấu các vị thế không có lợi suất ngày t+1 (hủy niêm yết, halt). Cần đếm
     và báo cáo tổng `|w|` bị ảnh hưởng.
  3. Tập mã dùng để demean phải là tập biết được tại t (membership + score hợp lệ). Không lọc bằng nhãn t+1.

## 2. Thư viện alpha thủ công H01–H10 (`alphas.py`)

Đều tính từ OHLCV, không cần huấn luyện, nên chạy được trên toàn bộ development 2000–2023. Gợi ý in-sample
(dữ liệu My_work, long–short close-to-close, chưa tính phí):

| Alpha | Ý tưởng | Sharpe IS | Rank IC IS | Turnover |
|---|---|---:|---:|---:|
| H10 `clv_pressure_delta9` | −Δ9(CLV × volume), Alpha#53 | 1.06 | 0.011 | 0.69 |
| H01 `amihud_21d` | Illiquidity premium | 0.93 | 0.001 | 0.02 |
| H02 `5_day_reversal` | **Alpha mẫu của thầy** | 0.76 | 0.007 | 0.35 |
| H09 `open_vol_corr10` | −corr(open, volume, 10), Alpha#6 | 0.73 | 0.004 | 0.24 |
| H03 `rev_1d_decay3` | Đảo chiều 1 ngày chia vol, decay tuyến tính 3 ngày | 0.71 | 0.013 | 0.46 |
| H07 `rev_21d_volnorm` | Đảo chiều 1 tháng chia vol | 0.66 | 0.005 | 0.15 |
| H04 `intraday_range_rev` | −(C−O)/(H−L), Alpha#101 đảo dấu | 0.49 | 0.011 | 0.68 |
| H08 `mom_252_skip21` | Momentum 12M−1M chia vol 63 ngày | 0.05 | 0.014 | 0.05 |
| H06 `vol_compression_yz` | Tỷ lệ vol Yang–Zhang 5/21 | −0.11 | 0.000 | 0.22 |
| H05 `vol_confirmed_rev` | sign(ΔV)·(−ΔC), Alpha#12 | −0.75 | 0.002 | 0.68 |

Lưu ý khi port:
- H02: công thức của thầy là `(price[t-5] − price[t-1]) / 5`, dùng `adj_close`.
- H04, H06, H09, H10 cần Open/High/Low. Phải dùng `adj_open/adj_high/adj_low` (đã có trong ma trận Team) để
  không lệch thang với `adj_close` khi có split.
- H05 dùng chênh lệch giá tuyệt đối (ΔC), nên bị lệch theo mức giá. Nên đổi sang lợi suất.
- Nên chấm lại theo từng năm và kiểm tra tương quan PnL giữa các alpha, rồi mới chọn bộ alpha đa dạng.

## 3. Alpha từ mô hình

- **Ridge / GBDT của Team** (13 feature, target `target_rank`): lấy prediction walk-forward 2019–2023
  (`val_predictions_*`) rồi chuyển sang alpha long–short. Đây là ứng viên chính.
- **LambdaMART** (`new_work/lambdamart.py`): LightGBM `lambdarank`, nhãn decile 0–9 theo ngày. Mục tiêu học
  khớp với bài toán xếp hạng. Bảng tham số ở đầu file.
- **Nhãn vol-scaled** (`my_work/meta_model.py::build_labels`): `(r − mean) / vol21` (vol có sàn ở quantile
  10%) thay cho rank thô. Là một biến thể target đáng thử.
- Kết quả walk-forward in-sample 2018–2023 của My_work (gợi ý): pointwise LGBM Sharpe ≈ 1.05, Ridge-WF ≈ 0.72,
  reversal_5d ≈ 0.70, equal-weight H01–H10 ≈ 0.62, LambdaMART ≈ 0.44.

## 4. Gộp alpha (meta)

`my_work/meta_model.py`:
- `cs_rank_center`: rank phần trăm theo ngày − 0.5. Đây là cách đưa mọi alpha về cùng thang trước khi gộp.
- `combine_equal_weight`: trung bình các alpha đã rank-center. Đây là baseline meta nên làm đầu tiên.
- `combine_rolling_icir`: trọng số theo IC/IR trượt 126 ngày. Chỉ dùng IC của các ngày mà nhãn đã biết
  (lùi ít nhất 1 phiên) để tránh nhìn trước.
- Walk-forward có purge 5 ngày + embargo 10 ngày.

## 5. Feature bổ sung (`new_work/ridge_features.py`)

- Lợi suất tương đối so với thị trường kiểu leave-one-out (trừ trung bình các mã khác, hoặc trung bình có
  trọng số theo dollar-volume ngày t−1).
- `garman_klass_vol_20d`, `realized_skew_20d`, `close_to_vwap_5d`, `resid_mom_12m`.
- Feature đồ thị: tìm peer bằng tương quan Ledoit–Wolf 60 ngày (10 peer, cập nhật mỗi 5 ngày), gồm
  `graph_peer_spread_5d` và `graph_leader_shock_1d`; thêm `pca_eigen_residual_5d` (phần dư sau 5 PC).
  Tốn tính toán; để sau khi có pipeline v2 chạy ổn.

## 6. Regime (`my_work/regimes.py`)

Bốn chỉ báo thị trường dạng z-score nhân quả (cửa sổ 252 ngày): vol Yang–Zhang trung vị, độ phân tán lợi suất,
Amihud trung vị, xu hướng thị trường 21 ngày. Dùng làm feature tương tác hoặc để phân tích PnL theo regime.

## 7. Symbolic GP (`my_work/symbolic_alpha.py`)

GP nhỏ với các toán tử `neg, abs, cs_rank, ts_mean5, ts_delta5, ts_std10, add, sub, mul, pdiv`, trên các biến
RET_1D, RET_5D, INTRADAY, OVERNIGHT, REL_VOL, RANGE_HL, CLV, VOL_21D. Hàm fitness là IC có phạt tương quan với
thư viện. Hai công thức đã tìm (`symbolic_formulas_frozen.json`) cho IC validation 2018–2023 gần 0 / âm, nên
đây là hướng ưu tiên thấp.

## 8. Không kế thừa

- **Kronos / foundation model**: mô hình được pretrain trên dữ liệu có thể chồng lên giai đoạn đánh giá
  (rò rỉ), chi phí tính lớn, IC không tốt.
- Backtest Top-20 Open→Close và mọi bảng so sánh OOS.
- Pipeline dữ liệu riêng của New_work (panel SID đơn giản hơn); dữ liệu của Team đã được thầy đánh giá cao.
