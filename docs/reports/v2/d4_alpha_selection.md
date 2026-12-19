# D4: chốt danh sách alpha và danh mục gộp (Development)

*Việc D4 của NickCT1612yuri, ngày 11/12/2026, chạy lại 13/12. Chỉ dùng Development (≤ 29/12/2023), không có số OOS.*

## 1. Cách chạy

| | |
|---|---|
| Data | `data_v2_20261209`, xem `docs/data_versions/data_v2_20261209.md` |
| Code | Nhánh `docs/v2-d4-methodology-report` (gồm `feat/v2-d2-combine` và `feat/v2-long-short-c2c` với H01–H05 từ PR #6); `run_stamp` ghi commit `fc7cd8f`, tree sạch |
| Lệnh | `bash scripts/run_v2_dev.sh "data_v2_20261209"` (41 → 42 → 43 → 40 → 44 → 47 → 46) |
| Lần chạy 13/12 | Chạy lại sau khi `CleanBars` lọc `adj_close` theo mask chất lượng (trước đó 52 ô lỗi lọt vào). Danh sách chọn và số của C01 không đổi; vài số làm tròn đổi ở chữ số thứ hai (H07 rank 0,49 → 0,50) |
| Kỳ đánh giá | Walk-forward theo năm 2005–2023 (4.781 phiên), PnL gross close-to-close |
| Bảng số liệu | [`d4_tables/`](d4_tables/), chép từ `outputs/reports/long_short_dev/` |

PnL là đánh giá tín hiệu lý thuyết, không phải lợi nhuận giao dịch: prediction chỉ có sau Close ngày t, nên không khớp lệnh được ở Close t. Số liệu chưa tính phí.

## 2. Quy tắc chọn (mục 6 của `02_huong_dan_va_quy_uoc`, áp máy móc)

Một alpha được chọn khi thỏa cả bốn điều kiện:
1. **C1:** cận dưới CI 95% của Sharpe > 0 (block bootstrap 20 ngày, 2.000 lần).
2. **C2:** Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023.
3. **C3:** t-stat của Rank IC > 3.
4. **C4:** xét theo Sharpe giảm dần, loại alpha có tương quan PnL ngày > 0,7 với alpha đã chọn.

Quy tắc áp riêng cho từng transform. Ngưỡng không đổi so với lúc đề xuất (trước khi có H01–H05).

## 3. Kết quả: 16 ứng viên, transform rank (biến thể đề xuất chính)

| Alpha | Sharpe [CI95] | 05–12 / 13–18 / 19–23 | IC t | Spread bps | TO | Kết quả |
|---|---|---|---|---|---|---|
| A01 reversal 5 ngày (giá tại t) | 1,20 [0,79; 1,62] | 1,76 / 0,88 / 0,86 | 5,8 | 7,0 | 0,62 | **Chọn** |
| H10 CLV pressure | 1,19 [0,73; 1,65] | 2,36 / 0,69 / 0,18 | 8,0 | 6,1 | 1,24 | **Chọn** (corr 0,30 với A01) |
| M04 GBDT 7 lá | 1,13 [0,67; 1,62] | 1,49 / 1,35 / 0,58 | 11,2 | 9,9 | 0,67 | **Chọn** (corr 0,17) |
| H02 reversal 5 ngày trễ 1 phiên | 1,06 [0,67; 1,44] | 1,47 / 0,66 / 0,92 | 3,1 | 5,8 | 0,62 | Loại C4: corr 0,78 với A01 |
| H03 reversal 1 ngày decay | 0,75 [0,31; 1,23] | 1,30 / 0,54 / 0,43 | 5,9 | 3,5 | 0,84 | Loại C4: corr 0,78 với A01 |
| H04 intraday range reversal | 0,72 [0,24; 1,22] | 1,54 / 0,27 / 0,15 | 5,9 | 3,0 | 1,33 | **Chọn** (corr 0,59 với H10) |
| M06 LambdaRank | 0,71 [0,27; 1,19] | 1,01 / 0,83 / 0,32 | 9,9 | 6,0 | 0,78 | Loại C4: corr 0,86 với M04 |
| A02 reversal 5 ngày (lợi suất) | 0,66 [0,28; 1,04] | 0,80 / 0,45 / 0,69 | 4,7 | 5,3 | 0,63 | Loại C4: corr 0,86 với A01 |
| H07 reversal 21 ngày / vol | 0,50 [0,06; 0,94] | 0,63 / 0,45 / 0,45 | 1,6 | 3,8 | 0,28 | Loại C3 |
| H09 −corr(Open, Volume) | 0,48 [0,04; 0,90] | 0,86 / 0,43 / 0,09 | 2,9 | 1,9 | 0,45 | Loại C3 |
| M03 Ridge | 0,29 [−0,13; 0,74] | 0,45 / 0,36 / 0,09 | 6,2 | 3,0 | 0,50 | Loại C1 |
| M05 Ridge feature rank | 0,27 [−0,17; 0,73] | 0,22 / 0,66 / 0,12 | 7,3 | 3,1 | 0,67 | Loại C1 |
| H08 momentum 12–1 / vol | 0,25 [−0,15; 0,70] | 0,35 / 0,45 / 0,08 | 5,6 | 2,1 | 0,09 | Loại C1 |
| H01 Amihud | 0,20 [−0,28; 0,67] | 0,58 / −0,19 / −0,03 | −2,2 | 1,4 | 0,04 | Loại C1, C2, C3 |
| H06 nén biến động Yang–Zhang | 0,14 [−0,27; 0,59] | 0,15 / 0,22 / 0,09 | 1,2 | 0,9 | 0,42 | Loại C1, C3 |
| H05 reversal xác nhận bằng volume | 0,04 [−0,40; 0,46] | 0,04 / 0,26 / −0,12 | 3,2 | −0,4 | 1,28 | Loại C1, C2 |

Transform raw chọn đúng 4 alpha như trên (M04, A01, H04, H10), xem [`d4_tables/selection_raw.csv`](d4_tables/selection_raw.csv).

## 4. Danh mục gộp trung bình đều

Công thức: `w_C = Σ_k w_k / Σ|Σ_k w_k|`, với k chạy qua 4 alpha được chọn. Không ước lượng trọng số; danh mục vẫn cân bằng long–short và có gross = 1.

| | Sharpe [CI95] | 05–12 / 13–18 / 19–23 | Lợi suất/năm | Vol/năm | Max DD | TO/ngày | IC (t) | Spread bps | Phí hòa vốn |
|---|---|---|---|---|---|---|---|---|---|
| **C01 rank** | **1,67 [1,17; 2,16]** | 2,80 / 1,25 / 0,73 | 9,2% | 5,5% | −10,7% | 1,15 | 0,022 (11,7) | 10,7 | 3,2 bps |
| C01 raw | 1,59 [1,15; 2,03] | 2,49 / 1,46 / 0,65 | 10,0% | 6,3% | −9,4% | 1,14 | 0,021 (11,9) | 10,9 | 3,5 bps |

- **Theo năm (rank):** Sharpe dương ở 18/19 năm. Năm duy nhất âm là 2022 (−0,26); năm cao nhất là 2008 (4,26).
- **Tương quan PnL** giữa các thành phần: 0,13–0,59. Với danh mục gộp: 0,61–0,79.
- **Turnover** ổn định khoảng 1,12–1,18/ngày qua các năm. Phí hòa vốn chỉ khoảng 3 bps, nên giảm turnover (việc T3/T4 của LevinDaWiz) là bước quyết định để tín hiệu sống được sau phí.

## 5. Điểm cần nhóm biết

1. **Thêm H04 làm danh mục gộp yếu đi.** Trước khi có H01–H05, quy tắc chọn {A01, H10, M04} và danh mục gộp rank đạt Sharpe 1,81 [1,33; 2,29]. H04 qua đủ 4 điều kiện, nhưng thêm vào lại làm Sharpe gộp giảm còn 1,67 và max DD tăng từ −8,2% lên −10,7%. Lý do: H04 yếu ở hai giai đoạn sau (0,27 / 0,15) và tương quan khá cao với H10 (0,59).
   - Theo quy ước, nhóm **giữ nguyên quy tắc** và báo cáo bản 4 alpha là kết quả chính.
   - Bản 3 alpha chỉ ghi lại như độ nhạy, không dùng để chọn.
   - Muốn đổi quy tắc (ví dụ: chỉ thêm alpha nếu làm tăng Sharpe gộp) thì phải đề xuất trong nhóm, ghi rõ là quyết định sau khi xem kết quả, và áp lại cho mọi alpha.
2. **Chưa có ứng viên 16 feature (K3).** Code đã sẵn: `41_walk_forward_extended_dev.py --feature-set 16` ghi `val_predictions_wf_extended16_2005_2023.parquet`, và script 40 đã khai báo trước M07 (Ridge 16 feature) và M08 (GBDT 7 lá 16 feature), tự bỏ qua khi chưa có file. Khi K3 nghiệm thu feature OHLC trên bản data đang dùng, chạy `FEATURES16=1 bash scripts/run_v2_dev.sh "<phiên bản data>"`; M07/M08 đi qua cùng bốn điều kiện như mọi ứng viên khác.
3. **Siêu tham số của M04** (7 lá) và Ridge (α = 1) được chọn trên 2019–2023 ở v1 (quy tắc L5). Giai đoạn 2019–2023 của hai model này không hoàn toàn "chưa từng thấy".
4. **Tín hiệu suy giảm theo thời gian.** Sharpe gộp giảm qua ba giai đoạn: 2,80 → 1,25 → 0,73. Kết quả OOS nên được kỳ vọng ở mức khiêm tốn.
