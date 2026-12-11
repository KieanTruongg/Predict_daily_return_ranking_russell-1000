# Đề xuất chốt phương pháp v2 (sau feedback v1)

*Trạng thái: **bản đề xuất, chờ thầy duyệt**. OOS (từ 02/01/2024) vẫn đóng. Sau khi thầy duyệt, nhóm khóa tài liệu này cùng commit code tương ứng và chỉ mở OOS **một lần**.*

## 1. Dữ liệu và cửa sổ thời gian

| Giai đoạn | Thời gian | Dùng để |
|---|---|---|
| Warm-up | 02/01/1998 → 30/06/2000 | Chỉ tính feature (lookback) |
| Development | 01/07/2000 → 29/12/2023 | Mọi thử nghiệm, lựa chọn và tinh chỉnh |
| OOS (đóng băng) | 02/01/2024 → 30/10/2026 | Chạy một lần sau khi chốt phương pháp |

- Code nạp dữ liệu chặn mọi truy cập sau 29/12/2023 (`dev_only=True`). Hàm tính PnL báo lỗi nếu có ngày thực hiện nằm sau 29/12/2023.
- Các script OOS của v1 đã được chuyển vào `scripts/archive/oos_v1_deprecated/` và không chạy lại.

## 2. Universe tại ngày t

Universe gồm các mã thỏa đồng thời ba điều kiện:
- là thành viên Russell 1000 tại t, theo danh sách point-in-time;
- có dữ liệu giá/khối lượng hợp lệ tại t;
- có score hữu hạn.

Universe trung bình khoảng 950 mã/ngày. Mọi điều kiện chỉ dùng thông tin có tại t; mask phụ thuộc phiên t+1 không được dùng để lọc mã.

## 3. Từ score đến trọng số (đúng feedback 2.3)

```
s̃[i,t] = T(s[i,t])            T ∈ {raw, rank}  (rank: hạng phần trăm theo ngày)
a[i,t] = s̃[i,t] − mean_j s̃[j,t]
w[i,t] = a[i,t] / Σ_j |a[j,t]|    (w = 0 nếu mẫu số = 0 hoặc < 2 mã)
```

Danh mục luôn có Σw = 0 và Σ|w| = 1, nên chân long và chân short mỗi bên 0,5.

## 4. PnL và chỉ số (đúng feedback 2.2)

```
r[i,t+1]   = C[t+1]/C[t] − 1          (giá điều chỉnh split, chưa gồm cổ tức)
PnL[t+1]   = Σ_i w[i,t] · r[i,t+1]    (gross, lý thuyết, gán nhãn tại ngày t+1)
ann_return = 252 · mean(PnL),  Sharpe = √252 · mean / std
```

Chỉ số báo cáo kèm theo:
- t-stat, hit rate, max drawdown (cộng dồn), turnover Σ|Δw|;
- rank IC theo ngày (Spearman);
- khoảng tin cậy 95% của Sharpe bằng *circular block bootstrap* (khối 20 ngày, 2.000 lần lấy mẫu).

Kiểm tra dữ liệu: `target_next_return` khớp `adj_close[t+1]/adj_close[t] − 1` với sai lệch tối đa 4·10⁻¹⁶.

## 5. Alpha ứng viên và cách đánh giá trên Development

| Mã | Định nghĩa |
|---|---|
| A01 | Reversal 5 ngày theo ghi chú của thầy: `(C[t−4] − C[t]) / 5` |
| A02 | Reversal 5 ngày dạng lợi suất: `−(C[t]/C[t−4] − 1)` |
| M03 | Ridge (α = 1) trên 13 feature giá/khối lượng, dự báo hạng lợi suất t+1 |
| M04 | GBDT (HistGradientBoosting, 7 lá, 100 cây, lr 0,05) với cùng feature và target |

Mô hình M03/M04 được đánh giá bằng **walk-forward theo năm, cửa sổ mở rộng**:
- Fold năm Y huấn luyện trên 01/07/2000 → 31/12/(Y−1) và dự báo năm Y, với Y = 2005, …, 2023 (19 fold).
- Có *purge*: bỏ phiên huấn luyện có nhãn t+1 rơi vào năm Y.
- Trên 2019–2023, dự báo trùng tuyệt đối (sai lệch 0) với kết quả walk-forward của Report v1.

Kết quả trên 2005–2023 (4.762–4.781 ngày, gross, chưa tính phí):

| Alpha | T | Sharpe [CI 95%] | Lợi suất/năm | Max DD | Turnover/ngày | Rank IC (t) |
|---|---|---|---|---|---|---|
| A01 | raw | 0,06 [−0,30; 0,42] | 1,0% | −49,9% | 0,67 | 0,010 (5,4) |
| A01 | rank | 1,05 [0,64; 1,45] | 5,6% | −7,1% | 0,62 | ″ |
| A02 | raw | 0,56 [0,19; 0,93] | 5,5% | −25,6% | 0,71 | 0,011 (4,7) |
| A02 | rank | 0,66 [0,28; 1,04] | 4,7% | −21,0% | 0,63 | ″ |
| M03 Ridge | raw | 0,31 [−0,10; 0,77] | 3,0% | −33,1% | 0,56 | 0,016 (6,3) |
| M03 Ridge | rank | 0,32 [−0,10; 0,78] | 2,4% | −25,6% | 0,50 | ″ |
| M04 GBDT | raw | 1,37 [0,91; 1,84] | 10,6% | −15,0% | 0,74 | 0,025 (11,3) |
| M04 GBDT | rank | 1,17 [0,70; 1,67] | 7,7% | −15,3% | 0,67 | ″ |

Sharpe theo giai đoạn (dùng cho quy tắc chọn ở mục 6):

| Alpha | T | 2005–2012 | 2013–2018 | 2019–2023 |
|---|---|---|---|---|
| A01 | raw | 0,00 | −0,03 | 0,41 |
| A01 | rank | 1,45 | 0,77 | 0,83 |
| A02 | raw | 0,76 | 0,19 | 0,60 |
| A02 | rank | 0,80 | 0,45 | 0,69 |
| M03 | raw / rank | 0,55 / 0,49 | 0,25 / 0,42 | 0,07 / 0,09 |
| M04 | raw / rank | 2,07 / 1,58 | 1,39 / 1,39 | 0,51 / 0,56 |

Tương quan PnL ngày 2005–2023 (biến thể rank):

| | A01 | A02 | M03 | M04 |
|---|---|---|---|---|
| A02 | 0,89 | | | |
| M03 | 0,31 | 0,41 | | |
| M04 | 0,18 | 0,22 | 0,85 | |

## 6. Đề xuất cần thầy quyết

### 6.1 Raw hay rank: đề xuất dùng **rank** làm biến thể chính

- A01 dạng raw đo chênh lệch tính bằng đô la, nên mã giá cao chi phối danh mục. Sharpe chỉ đạt 0,06 và max drawdown −50%.
- Cùng tín hiệu sau khi rank đạt Sharpe 1,05.
- Rank không phụ thuộc thang đo, bền với outlier và áp dụng thống nhất cho cả alpha thủ công lẫn score mô hình.
- Kết quả raw vẫn được báo cáo kèm để đối chiếu với công thức gốc.

### 6.2 Quy tắc chọn alpha (áp dụng máy móc trên walk-forward 2005–2023)

Một alpha được chọn nếu thỏa cả bốn điều kiện:
1. Cận dưới CI 95% của Sharpe > 0.
2. Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023.
3. t-stat của rank IC > 3.
4. Không trùng lặp: xét alpha theo Sharpe giảm dần; loại alpha có tương quan PnL > 0,7 với một alpha đã chọn.

Áp dụng với biến thể rank:

| Thứ tự | Alpha | Kết quả |
|---|---|---|
| 1 | M04 | **Chọn** |
| 2 | A01 | **Chọn** (tương quan với M04 là 0,18) |
| 3 | A02 | Loại theo điều kiện 4 (tương quan với A01 là 0,89) |
| 4 | M03 | Loại theo điều kiện 1 (cận dưới −0,10) |

Nếu thầy chọn raw thay cho rank, cùng quy tắc cho ra tập {M04 raw, A02 raw}.

### 6.3 Quy tắc gộp: **trung bình đều**, không ước lượng trọng số

```
w_C[i,t] = Σ_k w_k[i,t] / Σ_i |Σ_k w_k[i,t]|     (k chạy qua các alpha được chọn)
```

- Danh mục gộp vẫn cân bằng long–short và có gross = 1.
- Không có tham số nào được fit, nên không có thêm bậc tự do để overfit.
- Nhóm chưa chạy danh mục gộp trên Development, để quy tắc được khai báo trước khi thấy kết quả.

### 6.4 Quy trình mở OOS (một lần duy nhất)

1. Khóa commit code, file cấu hình và tài liệu này.
2. Huấn luyện lại M03/M04 một lần trên toàn bộ Development (01/07/2000 → 29/12/2023, có purge). Không refit trong OOS, trừ khi thầy chọn phương án refit theo năm (câu hỏi 4).
3. Chạy một lần trên 02/01/2024 → 30/10/2026. Báo cáo **mọi** alpha ở mục 5 (cả raw và rank) và danh mục gộp, với đúng các chỉ số ở mục 4.
4. Không sửa phương pháp sau khi xem OOS. Kết quả xấu vẫn được báo cáo nguyên trạng.

## 7. Hạn chế mà nhóm tự nhận thấy

- **Quy tắc chọn được viết sau khi nhóm đã xem kết quả Development của vòng này.** Thầy cho phép làm việc này trên Development, nhưng quy tắc không hoàn toàn "mù".
- **Siêu tham số của mô hình đã được chọn trên dữ liệu 2019–2023.** Số lá của GBDT (7) và α của Ridge được chọn bằng validation 2019–2023 ở v1. Phần 2005–2018 chưa từng được dùng để chọn.
- **Tín hiệu suy giảm rõ theo thời gian.** Sharpe của M04 (raw) giảm từ 2,07 (2005–2012) xuống 0,51 (2019–2023), và năm 2023 là −0,5. Nhóm kỳ vọng kết quả OOS khiêm tốn.
- **Chi phí giao dịch có thể xóa sạch lợi nhuận.** Turnover khoảng 0,6–0,75 gross/ngày. Mức phí hòa vốn (lợi suất/năm ÷ (252 × turnover)) chỉ khoảng 3,6 bps cho A01 rank, 4,6 bps cho M04 rank và 5,7 bps cho M04 raw, tính trên mỗi đơn vị giao dịch.
- **Lợi suất chưa gồm cổ tức.** Đây là lợi suất giá, chỉ điều chỉnh split.

## 8. Câu hỏi xin ý kiến thầy

1. Thầy có đồng ý dùng rank làm biến thể chính (raw báo cáo kèm) không?
2. Bốn điều kiện chọn alpha và ngưỡng tương quan 0,7 có hợp lý không?
3. Thầy có đồng ý gộp bằng trung bình đều không?
4. Trong OOS, nhóm nên fit mô hình một lần trên Development, hay refit đầu mỗi năm 2025/2026 bằng dữ liệu OOS đã trở thành quá khứ?
5. Nhóm chỉ báo cáo gross, hay thêm phân tích độ nhạy theo phí (ví dụ 2/5/10 bps)?

---

**Tái lập kết quả** (từ thư mục `quant/`):
- `python scripts/01_pipeline/41_walk_forward_extended_dev.py` tạo walk-forward 2005–2023 và kiểm tra trùng khớp với v1.
- `python scripts/01_pipeline/40_evaluate_long_short_alphas_dev.py` tạo các bảng trong `outputs/reports/long_short_dev/`.
- Unit test: `tests/test_long_short_alpha.py`, `tests/test_pnl_close_to_close.py`.
