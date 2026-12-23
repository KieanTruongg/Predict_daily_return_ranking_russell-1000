# Đề xuất chốt phương pháp v2 (sau feedback v1)

*Trạng thái (cập nhật 23/12/2026): **đã áp dụng**. Nhóm gửi giảng viên ngày 16/12 và chạy OOS một lần ngày 18/12 từ commit `9247f95`, khi chưa nhận được phản hồi. Ngày 19/12 giảng viên trả lời: việc đã mở OOS là chấp nhận được và danh sách bốn alpha (A01, H10, M04, H04) được giữ cố định. Kết quả OOS ở `docs/reports/v2/oos_tables/`; phần chọn cách tạo position làm sau đó ở `docs/reports/v2/position/`.*

*Nội dung bên dưới giữ nguyên như khi viết, trước lần chạy OOS, nên vẫn dùng thì tương lai cho các bước đã xong.*

*Bản này thay bản 07/12: thêm 12 ứng viên (H01–H10, M05, M06), sửa lỗi look-ahead của A01, chạy trên dữ liệu `data_v2_20261209`, ghi kết quả áp quy tắc chọn, công khai mức độ đã xem OOS của từng ứng viên (mục 1.1) và bổ sung kiểm tra độ bền (mục 6.6). Mọi số liệu dưới đây chỉ dùng Development.*

## 1. Dữ liệu và cửa sổ thời gian

| Giai đoạn | Thời gian | Dùng để |
|---|---|---|
| Warm-up | 02/01/1998 → 30/06/2000 | Chỉ tính feature (lookback) |
| Development | 01/07/2000 → 29/12/2023 | Mọi thử nghiệm, lựa chọn và tinh chỉnh |
| OOS (đóng băng) | 02/01/2024 → 30/10/2026 | Chạy một lần sau khi chốt phương pháp |

- Code nạp dữ liệu chặn mọi truy cập sau 29/12/2023 (`dev_only=True`). Hàm tính PnL báo lỗi nếu có ngày thực hiện nằm sau 29/12/2023.
- Các script OOS của v1 đã được chuyển vào `scripts/archive/oos_v1_deprecated/` và không chạy lại.
- Phiên bản dữ liệu: `data_v2_20261209` (thêm CORR_020–035 cho spin-off và cách ly 321 nến OHLC lỗi; xem `docs/data_versions/data_v2_20261209.md`). Mỗi lần chạy ghi phiên bản dữ liệu và commit vào `run_stamp.json`.

### 1.1 OOS không còn là phép thử mù

Feedback v1 (mục 2.1) đã nêu: phần OOS đã bị xem nên không còn là blind test độc lập. Với các ứng viên của v2, mức độ "đã xem" như sau:

| Ứng viên | Đã có kết quả trên OOS trước v2 | Nguồn |
|---|---|---|
| M03, M04 | **Có, trên toàn bộ OOS.** Cùng mô hình (Ridge α = 1, GBDT 7 lá, 13 feature) đã được đánh giá IC trên 710 phiên OOS (02/01/2024 → 30/10/2026: 624 phiên chính và 85 phiên mở rộng 07–10/2026) và backtest Top-20 | Report v1, `docs/reports/baseline/oos_evaluation_report.md` |
| H01–H10 | **Có.** Công việc trước (My_work, Phase 4) đã chạy OOS; số liệu không được chép vào repo | `docs/research/ideas_from_my_work_new_work.md` |
| M06 | **Một phần.** New_work đã chạy OOS cho bản LambdaMART của họ (khác feature và tham số) | như trên |
| A01, A02, M05 | Chưa ở dạng v2. Tuy vậy H02 (A01 trễ một phiên) nằm trong My_work | — |
| C01 | Chưa, nhưng ba trong bốn thành phần (H10, M04, H04) đã từng được xem | — |

- Trong v2, nhóm không dùng số OOS nào để chọn hay loại alpha. Tuy vậy, nhóm không loại trừ được ảnh hưởng gián tiếp, chẳng hạn ý tưởng nào được giữ lại trong My_work. Kết quả OOS sau này vì vậy là bằng chứng yếu hơn một blind test, và được báo cáo kèm nhãn ở bảng trên (mục 6.5).
- Không còn đoạn OOS nào chưa bị xem đối với M03/M04: Report v1 đã chấm IC cả đoạn mở rộng 01/07/2026 → 30/10/2026 (85 phiên). Bản 13/12 của tài liệu này ghi nhầm rằng đoạn đó chưa được dùng; đã sửa.
- Nhóm vẫn chạy OOS đúng một lần và báo kèm nhãn ở bảng trên (mục 8, câu 7).

## 2. Universe tại ngày t

Universe gồm các mã thỏa đồng thời ba điều kiện:
- là thành viên Russell 1000 tại t, theo danh sách point-in-time;
- có dữ liệu giá/khối lượng hợp lệ tại t;
- có score hữu hạn.

Universe trung bình khoảng 950 mã/ngày. Mọi điều kiện chỉ dùng thông tin có tại t; mask phụ thuộc phiên t+1 (`valid_label_mask`) không được dùng để lọc mã.

Với mô hình, "score hữu hạn" nghĩa là đủ 13 feature tại t. Mô hình **dự báo** trên mọi mã thuộc universe tại t, kể cả mã chưa có nhãn t+1. Mô hình chỉ **huấn luyện** trên dòng có nhãn. Bản 07/12 chỉ dự báo trên các dòng của bảng huấn luyện (đã lọc theo nhãn t+1), nên đã được sửa.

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

PnL là đánh giá tín hiệu lý thuyết, không phải lợi nhuận giao dịch: prediction chỉ có sau Close ngày t, nên không khớp lệnh được ở Close t. Mục 6.6 báo thêm PnL khi trễ một phiên.

Vị thế có w ≠ 0 nhưng thiếu lợi suất t+1 (hủy niêm yết, ngừng giao dịch, dữ liệu lỗi) được tính lợi suất 0. Phần gross này trung bình khoảng 0,02%/ngày, tối đa 0,13% tùy alpha, nên không ảnh hưởng đáng kể tới kết quả.

Chỉ số báo cáo cho mọi alpha, cả raw và rank:
- Sharpe kèm khoảng tin cậy 95% bằng *circular block bootstrap* (khối 20 ngày, 2.000 lần lấy mẫu);
- lợi suất/năm, t-stat, hit rate, max drawdown (trên PnL cộng dồn), turnover Σ|Δw|/ngày;
- rank IC theo ngày (Spearman), trung bình và t-stat;
- top-minus-bottom decile spread: lợi suất t+1 trung bình của 10% mã có score cao nhất trừ 10% thấp nhất (nhóm xác định trên universe tại t);
- Sharpe theo ba giai đoạn con 2005–2012, 2013–2018, 2019–2023 và theo từng năm.

Kiểm tra dữ liệu: `target_next_return` khớp `adj_close[t+1]/adj_close[t] − 1` với sai lệch tối đa 4·10⁻¹⁶.

## 5. Alpha ứng viên và kết quả trên Development

### 5.1 Danh sách ứng viên

Mọi ứng viên được khai báo trong script 40 trước khi xem kết quả. Alpha công thức tính lại theo ngày. Mô hình chạy cùng một lịch walk-forward.

| Mã | Định nghĩa (C = giá đóng cửa điều chỉnh split) |
|---|---|
| A01 | Reversal 5 ngày theo ghi chú của thầy, đổi về thang giá tại t: `(C[t−4] − C[t]) / 5 × close[t]/adj_close[t]` |
| A02 | Reversal 5 ngày dạng lợi suất: `−(C[t]/C[t−4] − 1)` |
| H01 | Amihud 21 ngày: trung bình `|r| / dollar volume` |
| H02 | A01 trễ một phiên: `(C[t−5] − C[t−1]) / 5`, thang giá tại t |
| H03 | Đảo chiều 1 ngày chia biến động 21 ngày, làm mượt tuyến tính 3 phiên |
| H04 | `−(C − O) / (H − L)` (đảo chiều sau phiên có thân nến dài) |
| H05 | `sign(ΔVolume) × (−r[t])` |
| H06 | `−σ_YZ(5) / σ_YZ(21)` (nén biến động Yang–Zhang) |
| H07 | `−r(21 ngày) / σ(21)` |
| H08 | Momentum 12 tháng bỏ tháng gần nhất, chia σ(63) |
| H09 | `−corr(Open, Volume, 10)` |
| H10 | `−Δ9(CLV × Volume)`, khối lượng đổi về thang cổ phiếu tại t |
| M03 | Ridge (α = 1, StandardScaler) trên 13 feature giá/khối lượng, target là hạng lợi suất t+1 |
| M04 | GBDT (HistGradientBoosting, 7 lá, 100 cây, lr 0,05, tối thiểu 100 mẫu/lá), cùng feature và target |
| M05 | Ridge (α = 1) trên feature đổi sang hạng theo ngày − 0,5 (NaN → 0) |
| M06 | LightGBM LambdaRank: nhãn decile 0–9 theo ngày, mỗi ngày là một query, feature hạng theo ngày; 300 cây, 15 lá, độ sâu 4, lr 0,05 |

Ứng viên 16 feature (việc K3) chưa có prediction walk-forward. Hai ứng viên đã được khai báo trước khi có kết quả: M07 (Ridge, 16 feature) và M08 (GBDT 7 lá, 16 feature), cùng cấu hình với M03/M04. Code đã sẵn (`41_walk_forward_extended_dev.py --feature-set 16`). Nếu có trước khi khóa, hai ứng viên này được thêm vào bảng và chạy lại đúng quy tắc ở mục 6.2.

**Sửa lỗi look-ahead của A01 (quy tắc L2).** Bản 07/12 tính A01 trên `adj_close`. Giá điều chỉnh lùi chứa thông tin split xảy ra sau ngày t, nên chênh lệch theo đô la bị méo theo split tương lai. Bản hiện tại nhân với `close[t]/adj_close[t]` để đưa về thang giá mà người đứng ở ngày t nhìn thấy. Test chèn split giả sau ngày t xác nhận alpha tại t không đổi. Các alpha dùng **mức** giá hoặc khối lượng (H02, H10) được xử lý tương tự. Alpha chỉ dùng tỷ số (A02, H03, H04…) không bị ảnh hưởng.

### 5.2 Lịch walk-forward cho mô hình

- Fold năm Y huấn luyện trên 01/07/2000 → 31/12/(Y−1) và dự báo mọi phiên của năm Y, với Y = 2005, …, 2023 (19 fold).
- Có *purge*: bỏ phiên huấn luyện có nhãn t+1 rơi vào năm Y.
- Scaler và tham số chỉ fit trên phần train của từng fold. Không có early stopping.
- Trên dữ liệu bản 07/12, dự báo 2019–2023 của M03/M04 trùng tuyệt đối (sai lệch 0) với walk-forward của Report v1. Trên `data_v2_20261209`, dữ liệu đã đổi nên phép so khớp này không còn áp dụng.

### 5.3 Kết quả 2005–2023

Số liệu trên 4.780–4.781 ngày, gross, chưa tính phí; xếp theo Sharpe biến thể rank. TO là turnover/ngày; IC là rank IC trung bình (t-stat); spread là top-minus-bottom decile theo bps/ngày. Kết quả chọn theo quy tắc ở mục 6.2, ghi riêng cho rank và raw.

| Alpha | Sharpe rank [CI 95%] | 05–12 / 13–18 / 19–23 (rank) | Max DD | TO | Sharpe raw [CI 95%] | IC (t) | Spread | Rank | Raw |
|---|---|---|---|---|---|---|---|---|---|
| A01 | 1,20 [0,79; 1,62] | 1,76 / 0,88 / 0,86 | −7,6% | 0,62 | 1,23 [0,79; 1,64] | 0,011 (5,8) | 7,0 | **Chọn** | **Chọn** |
| H10 | 1,19 [0,73; 1,65] | 2,36 / 0,69 / 0,18 | −12,5% | 1,24 | 0,65 [0,25; 1,07] | 0,012 (8,0) | 6,1 | **Chọn** | **Chọn** |
| M04 | 1,13 [0,67; 1,62] | 1,49 / 1,35 / 0,58 | −15,8% | 0,67 | 1,34 [0,89; 1,80] | 0,025 (11,2) | 9,9 | **Chọn** | **Chọn** |
| H02 | 1,06 [0,67; 1,44] | 1,47 / 0,66 / 0,92 | −8,3% | 0,62 | 0,98 [0,56; 1,37] | 0,006 (3,1) | 5,8 | C4 (A01) | C4 (A01) |
| H03 | 0,75 [0,31; 1,23] | 1,30 / 0,54 / 0,43 | −16,6% | 0,84 | 0,66 [0,23; 1,10] | 0,012 (5,9) | 3,5 | C4 (A01) | C4 (H04) |
| H04 | 0,72 [0,24; 1,22] | 1,54 / 0,27 / 0,15 | −16,0% | 1,33 | 0,71 [0,23; 1,21] | 0,011 (5,9) | 3,0 | **Chọn** | **Chọn** |
| M06 | 0,71 [0,27; 1,19] | 1,01 / 0,83 / 0,32 | −18,3% | 0,78 | 0,92 [0,48; 1,39] | 0,021 (9,9) | 6,0 | C4 (M04) | C4 (M04) |
| A02 | 0,66 [0,28; 1,04] | 0,80 / 0,45 / 0,69 | −21,0% | 0,63 | 0,56 [0,19; 0,93] | 0,011 (4,7) | 5,3 | C4 (A01) | C4 (A01) |
| H07 | 0,50 [0,06; 0,94] | 0,63 / 0,45 / 0,45 | −19,6% | 0,28 | 0,54 [0,11; 0,98] | 0,003 (1,6) | 3,8 | C3 | C3 |
| H09 | 0,48 [0,04; 0,90] | 0,86 / 0,43 / 0,09 | −7,8% | 0,45 | 0,47 [0,03; 0,91] | 0,003 (2,9) | 1,9 | C3 | C3 |
| M03 | 0,29 [−0,13; 0,74] | 0,45 / 0,36 / 0,09 | −25,7% | 0,50 | 0,29 [−0,13; 0,74] | 0,015 (6,2) | 3,0 | C1 | C1 |
| M05 | 0,27 [−0,17; 0,73] | 0,22 / 0,66 / 0,12 | −34,6% | 0,67 | 0,29 [−0,16; 0,75] | 0,020 (7,3) | 3,1 | C1 | C1 |
| H08 | 0,25 [−0,15; 0,70] | 0,35 / 0,45 / 0,08 | −20,7% | 0,09 | 0,21 [−0,18; 0,66] | 0,015 (5,6) | 2,1 | C1 | C1 |
| H01 | 0,20 [−0,28; 0,67] | 0,58 / −0,19 / −0,03 | −18,3% | 0,04 | 0,14 [−0,26; 0,51] | −0,004 (−2,2) | 1,4 | C1, C2, C3 | C1, C3 |
| H06 | 0,14 [−0,27; 0,59] | 0,15 / 0,22 / 0,09 | −15,3% | 0,42 | 0,11 [−0,32; 0,56] | 0,001 (1,2) | 0,9 | C1, C3 | C1, C2, C3 |
| H05 | 0,04 [−0,40; 0,46] | 0,04 / 0,26 / −0,12 | −10,7% | 1,28 | −0,19 [−0,57; 0,21] | 0,004 (3,2) | −0,4 | C1, C2 | C1, C2 |

Max DD và TO ở bảng trên là của biến thể rank. Bảng đầy đủ cho cả hai biến thể, cùng ma trận tương quan PnL: `docs/reports/v2/d4_tables/` và `docs/reports/v2/d4_alpha_selection.md`.

## 6. Đề xuất cần thầy quyết

### 6.1 Raw hay rank: đề xuất giữ **rank** làm biến thể chính

- Rank không phụ thuộc thang đo, bền với outlier và áp dụng thống nhất cho alpha công thức lẫn score mô hình.
- Hai biến thể chọn **cùng một tập alpha** (mục 6.2). Danh mục gộp rank có Sharpe 1,67 so với 1,59 của raw, nhưng hai khoảng tin cậy chồng lên nhau gần hết.
- Bản 07/12 lập luận rằng A01 raw chỉ đạt Sharpe 0,06. Khoảng cách đó chủ yếu do lỗi L2 ở mục 5.1. Sau khi sửa, A01 raw (1,23) và rank (1,20) gần như bằng nhau. Nhóm giữ đề xuất rank vì lý do nguyên tắc ở trên, không phải vì kết quả.
- Kết quả raw vẫn được báo cáo kèm cho mọi alpha.

### 6.2 Quy tắc chọn alpha (áp dụng máy móc trên walk-forward 2005–2023)

Một alpha được chọn nếu thỏa cả bốn điều kiện:
1. **C1:** cận dưới CI 95% của Sharpe > 0.
2. **C2:** Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023.
3. **C3:** t-stat của rank IC > 3.
4. **C4:** không trùng lặp. Xét alpha theo Sharpe giảm dần; loại alpha có tương quan PnL ngày > 0,7 với một alpha đã chọn.

Quy tắc được áp riêng cho từng biến thể. Quy tắc và ngưỡng được khai báo ở bản 07/12 và trong quy ước nhóm (08/12), trước khi nhóm chạy 12 ứng viên mới trong khung v2; ngưỡng không đổi. Tuy vậy, chỉ M05 và M06 là hoàn toàn mới:
- H01–H10 đã có số chẩn đoán in-sample 2000–2023 từ My_work (`docs/research/legacy_reference/my_work/alpha_diagnostics_insample.csv`). Danh sách này cũng là kết quả lựa chọn của công việc trước.
- Dấu của H04 (đảo Alpha#101) được chọn trong My_work để khớp hiện tượng đảo chiều ngày kế tiếp.

**Kết quả** (script 44): cả rank và raw đều chọn **A01, H10, M04, H04**.

| Bị loại theo | Alpha (rank) |
|---|---|
| C4, trùng lặp | H02, H03, A02 (tương quan 0,78–0,86 với A01); M06 (0,86 với M04) |
| C3, IC t ≤ 3 | H07, H09 |
| C1, CI chứa 0 | M03, M05, H08, H01, H06, H05 |

Tương quan PnL giữa 4 alpha được chọn (rank) nằm trong khoảng 0,13–0,59. Cặp cao nhất là H04–H10.

### 6.3 Quy tắc gộp: **trung bình đều**, không ước lượng trọng số

```
w_C[i,t] = Σ_k w_k[i,t] / Σ_i |Σ_k w_k[i,t]|     (k chạy qua các alpha được chọn)
```

- Danh mục gộp vẫn cân bằng long–short và có gross = 1.
- Không có tham số nào được fit, nên không thêm bậc tự do để overfit.
- Quy tắc gộp được khai báo ở bản 07/12, trước khi chạy danh mục gộp.

Kết quả danh mục gộp C01 trên 2005–2023 (4.781 ngày, gross):

| | Sharpe [CI 95%] | 05–12 / 13–18 / 19–23 | Lợi suất/năm | Vol/năm | Max DD | TO/ngày | IC (t) | Spread bps | Phí hòa vốn |
|---|---|---|---|---|---|---|---|---|---|
| **C01 rank** | **1,67 [1,17; 2,16]** | 2,80 / 1,25 / 0,73 | 9,2% | 5,5% | −10,7% | 1,15 | 0,022 (11,7) | 10,7 | 3,2 bps |
| C01 raw | 1,59 [1,15; 2,03] | 2,49 / 1,46 / 0,65 | 10,0% | 6,3% | −9,4% | 1,14 | 0,021 (11,9) | 10,9 | 3,5 bps |

Danh mục C01 rank có Sharpe dương ở 18/19 năm; năm âm duy nhất là 2022 (−0,26). Phí hòa vốn = lợi suất/năm ÷ (252 × turnover), tính trên mỗi đơn vị giao dịch.

### 6.4 Giảm turnover và chi phí

Số liệu lấy từ việc T3/T4 của LevinDaWiz (PR #9 và #11, script 45 và 48, chưa merge). NickCT1612yuri đã chạy lại độc lập phần C01 bằng code của PR #11 và ra đúng các số dưới đây.
- Phí: `net[t+1] = gross[t+1] − c · 10⁻⁴ · turnover[t]`, với turnover = Σ|Δw| (2,0 là thay toàn bộ sổ). Chỉ có phí tỷ lệ với turnover, chưa có tác động thị trường hay phí vay bên short.
- Cách giảm turnover được chọn trong lưới 15 biến thể khai báo trước (EMA score, dải đệm, giữ k ngày, tranche gối nhau), theo Sharpe ròng cao nhất ở 5 bps trên 2005–2023. Với C01, cả rank và raw đều chọn EMA 0,3 + dải đệm 0,5, áp lên trọng số gộp `w_C`.

| C01, 2005–2023 | Turnover/ngày | Sharpe gross | Phí hòa vốn (bps) | Sharpe ròng 2 / 5 / 10 bps | Ròng 5 bps [CI 95%] | Ròng 5 bps, trễ 1 phiên |
|---|---|---|---|---|---|---|
| rank, cơ sở | 1,15 | 1,67 | 3,2 | 0,62 / −0,96 / −3,58 | −0,96 [−1,53; −0,47] | −2,01 |
| rank, EMA 0,3 + đệm 0,5 | 0,42 | 1,30 | 7,5 | 0,95 / 0,44 / −0,43 | 0,44 [0,02; 0,87] | −0,11 |
| raw, cơ sở | 1,14 | 1,59 | 3,5 | 0,68 / −0,69 / −2,98 | −0,69 [−1,19; −0,23] | −1,67 |
| raw, EMA 0,3 + đệm 0,5 | 0,40 | 1,24 | 8,1 | 0,94 / 0,48 / −0,29 | 0,48 [0,08; 0,90] | −0,03 |

- **Không làm mượt thì C01 không sống qua phí 5 bps**: Sharpe ròng âm, CI nằm hoàn toàn dưới 0.
- **EMA 0,3 + đệm 0,5** cắt khoảng 64% turnover, giữ Sharpe gross 1,24–1,30 và nâng phí hòa vốn lên 7,5–8,1 bps. Sharpe ròng ở 5 bps là 0,44 / 0,48, cận dưới CI dương nhưng sát 0. Giai đoạn 2013–2018 vẫn âm ở 5 bps (−0,36 / −0,15).
- **Trễ 1 phiên** (`w[t] · r[t+2]`, cùng turnover, tính bằng code PR #11): Sharpe gross của bản làm mượt gần như giữ nguyên so với cơ sở trễ (0,78 / 0,76, so với 0,76 / 0,70), nhưng Sharpe ròng ở 5 bps về khoảng 0. Nói cách khác, khi vừa trễ một phiên vừa chịu phí 5 bps, chưa có cấu hình nào cho lợi nhuận ròng dương trên Development.
- Biến thể được chọn trên chính dữ liệu dùng để báo cáo, trong 15 biến thể (quy tắc L5), nên số ròng ở trên lạc quan.

**Nhóm chốt (16/12):** kết quả chính trên OOS vẫn là C01 gross theo mục 6.2. Nhóm báo kèm C01 EMA 0,3 + đệm 0,5 với đúng tham số trên, ở 0/2/5/10 bps và với trễ 1 phiên. Không chọn lại biến thể sau khi xem OOS.

### 6.5 Quy trình mở OOS (một lần duy nhất)

1. Khóa commit code, file cấu hình, phiên bản dữ liệu `data_v2_20261209` và tài liệu này. Các điều chỉnh dữ liệu phát hiện sau phiên bản này (CORR_357–360, PR #12) không được đưa vào, để Development và OOS dùng cùng một bộ dữ liệu.
2. Huấn luyện lại M03–M06 một lần trên toàn bộ Development (01/07/2000 → 29/12/2023, có purge), với đúng tham số ở mục 5.1. Nếu thầy không có ý kiến khác, không refit trong OOS.
3. Chạy một lần trên 02/01/2024 → 30/10/2026. Báo cáo **mọi** alpha ở mục 5.3 (cả raw và rank) và danh mục gộp C01, với đúng các chỉ số ở mục 4. Danh sách alpha của C01 giữ nguyên như mục 6.2, không chọn lại trên OOS.
   - Mỗi alpha ghi kèm nhãn "đã từng xem trên OOS" hoặc "chưa" theo mục 1.1.
   - Báo kèm PnL trễ 1 phiên (`w[t] · r[t+2]`) như mục 6.6.
   - Báo kèm C01 EMA 0,3 + đệm 0,5 ở 0/2/5/10 bps, tham số khóa như mục 6.4.
   - Báo riêng đoạn 01/07/2026 → 30/10/2026 như Report v1, vì danh sách thành viên của đoạn này dựng từ snapshot tháng 9/2026.
4. Không sửa phương pháp sau khi xem OOS. Kết quả xấu vẫn được báo cáo nguyên trạng.

### 6.6 Kiểm tra độ bền (bổ sung sau khi tự rà soát; không đổi quy tắc và danh sách C01)

Chạy bằng script 47, transform rank, walk-forward 2005–2023. Bảng số liệu nằm ở `docs/reports/v2/d4_tables/robustness/`.

| Kiểm tra | Kết quả | Ý nghĩa |
|---|---|---|
| t-stat của IC có hiệu chỉnh tự tương quan (Newey–West, độ trễ 20) | Tự tương quan bậc 1 của IC theo ngày chỉ từ −0,03 đến 0,05. t-stat thay đổi ít (M04: 11,2 → 11,5; H10: 8,0 → 7,2; H04: 5,9 → 5,1). Riêng **H09 vượt ngưỡng** (2,90 → 3,07): nếu C3 dùng t-stat này, H09 cũng được chọn ở cả raw và rank | C3 không bị t-stat thường làm lệch một cách có hệ thống, nhưng nhạy ở sát ngưỡng. Quy tắc giữ t-stat thường như đã khai báo |
| Chọn alpha theo walk-forward: mỗi năm Y = 2010…2023, áp quy tắc chỉ trên 2005 → Y−1 (C2 dùng ba phần bằng nhau của cửa sổ) | Sharpe 2010–2023 là **1,02 [0,55; 1,54]**, so với 1,08 [0,58; 1,61] của C01 cố định cùng kỳ. A01, H10, M04 được chọn ở cả 14 năm; H04 ở 12/14 năm; H09 ở 9/14 năm | Chọn alpha trên chính dữ liệu đánh giá chỉ làm Sharpe cao hơn khoảng 0,06 trên 2010–2023 |
| Trễ thực thi 1 phiên: `w[t] · r[t+2]` | C01: **1,67 → 0,76 [0,35; 1,14]**. A01: 1,20 → 1,06; M04: 1,13 → 0,53; **H10: 1,19 → 0,21** [−0,26; 0,67]; **H04: 0,72 → 0,25** [−0,18; 0,68] | Lợi nhuận của H10 và H04 gần như chỉ nằm trong phiên ngay sau tín hiệu. A01 bền nhất |
| Beta với lợi suất thị trường (bình quân đều universe) | C01: β = 0,01, tương quan 0,03; Sharpe sau khi trừ beta 1,66. Riêng M04 có β = −0,13 (tương quan −0,43) | C01 trung tính thị trường; các thành phần bù trừ nhau |
| Deflated Sharpe Ratio, 32 phép thử (16 alpha × 2 transform) | Ngưỡng SR0 = 0,84; xác suất DSR = 0,9998 (đã tính độ lệch 0,24 và độ nhọn 21,4 của PnL ngày) | C01 vẫn có ý nghĩa sau khi tính đến số phép thử |
| Bỏ 2008–2009 / chỉ xét 2010–2023 | Sharpe 1,26 / 1,08 | Sharpe toàn kỳ 1,67 được kéo lên bởi 2005–2009 |

Bản 3 alpha (không có H04) được tái lập bằng cùng script: Sharpe 1,81 [1,33; 2,29], max DD −8,2%, turnover 1,01/ngày.

## 7. Hạn chế mà nhóm tự nhận thấy

- **OOS không còn mù (mục 1.1).** M03/M04 và H01–H10 đã từng được chạy trên OOS trong Report v1 hoặc My_work.
- **Quy tắc chọn không hoàn toàn "mù".** Quy tắc được viết sau khi nhóm đã xem kết quả Development của A01, A02, M03, M04. H01–H10 đã có số in-sample từ My_work. Chỉ M05, M06 được chạy sau khi quy tắc đã có.
- **Thêm H04 làm danh mục gộp yếu đi.** Trước khi có H01–H05, quy tắc chọn {A01, H10, M04} và danh mục gộp rank đạt Sharpe 1,81 [1,33; 2,29], max DD −8,2%. H04 qua đủ 4 điều kiện nhưng yếu ở hai giai đoạn sau (0,27 / 0,15) và tương quan 0,59 với H10. Thêm H04 làm Sharpe gộp giảm còn 1,67. Nhóm giữ nguyên quy tắc và báo cáo bản 4 alpha (câu hỏi 6).
- **Chọn từ nhiều ứng viên làm kết quả lạc quan.** Có 16 ứng viên × 2 biến thể. Mục 6.6 cho thấy thiên lệch này nhỏ (chọn theo walk-forward: 1,02 so với 1,08) và C01 vẫn có ý nghĩa sau Deflated Sharpe. Tuy vậy, CI trong các bảng chính chưa hiệu chỉnh cho kiểm định bội.
- **PnL lý thuyết đánh giá quá cao phần thực thi được.** Trễ một phiên làm Sharpe của C01 giảm còn 0,76. H10 và H04 gần như mất tín hiệu (mục 6.6).
- **C3 nhạy ở sát ngưỡng.** H09 có t-stat IC 2,90 (thường) và 3,07 (Newey–West), nên kết quả chọn phụ thuộc vào cách tính t.
- **Siêu tham số của mô hình đã được chọn trên 2019–2023.** Số lá GBDT (7) và α của Ridge được chọn bằng validation 2019–2023 ở v1 (quy tắc L5). Tham số LambdaRank lấy từ code tham khảo, không tinh chỉnh.
- **Tín hiệu suy giảm rõ theo thời gian.** Sharpe của C01 rank giảm từ 2,80 (2005–2012) xuống 1,25 (2013–2018) và 0,73 (2019–2023). Nhóm kỳ vọng kết quả OOS khiêm tốn.
- **Chi phí giao dịch có thể xóa sạch lợi nhuận.** Phí hòa vốn của C01 chỉ khoảng 3 bps. Làm mượt nâng mức này lên khoảng 8 bps, nhưng khi trễ một phiên thì Sharpe ròng ở 5 bps về khoảng 0 (mục 6.4).
- **Lợi suất chưa gồm cổ tức.** Đây là lợi suất giá, chỉ điều chỉnh split.

## 8. Các lựa chọn còn mở và cách nhóm chốt

Do sát hạn nộp, nhóm tự chốt các điểm dưới đây (16/12) và đưa vào quy trình ở mục 6.5. Ngày 16/12 nhóm đã gửi thầy bản tóm tắt kèm ba câu hỏi: chạy OOS một lần theo quy trình, cách xử lý phần OOS đã xem (câu 7) và huấn luyện một lần hay hằng năm (câu 4). Nếu đến hết thứ Năm 17/12 chưa có góp ý khác, nhóm chạy theo các lựa chọn này.

1. Thầy có đồng ý dùng rank làm biến thể chính (raw báo cáo kèm) không? **Chốt:** rank là biến thể chính, raw báo cáo kèm.
2. Bốn điều kiện chọn alpha và ngưỡng tương quan 0,7 có hợp lý không? **Chốt:** giữ nguyên.
3. Thầy có đồng ý gộp bằng trung bình đều không? **Chốt:** gộp trung bình đều.
4. Trong OOS, nhóm nên fit mô hình một lần trên Development, hay refit đầu mỗi năm 2025/2026 bằng dữ liệu OOS đã trở thành quá khứ? **Chốt (mặc định, đã hỏi thầy):** fit một lần trên Development, không refit trong OOS.
5. Nhóm sẽ báo gross kèm độ nhạy phí 0/2/5/10 bps. Thầy có muốn chỉ số sau phí ở một mức cụ thể làm kết quả chính không? **Chốt:** kết quả chính là Sharpe gross của C01; Sharpe sau phí 5 bps của C01 làm mượt là mốc tham chiếu.
6. Nhóm giữ nguyên quy tắc dù H04 làm Sharpe gộp trên Development giảm (1,81 → 1,67). Thầy có đồng ý cách xử lý này không? **Chốt:** giữ H04, không sửa quy tắc sau khi thấy kết quả.
7. Phần lớn ứng viên đã từng được chạy trên OOS (mục 1.1). Thầy muốn nhóm vẫn chạy OOS một lần và báo kèm nhãn như mục 6.5, hay dùng một cách đánh giá cuối khác? **Chốt:** chạy OOS đúng một lần, mỗi alpha ghi nhãn đã xem/chưa xem.

---

**Tái lập kết quả** (từ thư mục `quant/`, cần dữ liệu `data_v2_20261209` trong `data/processed/`):
- `bash scripts/run_v2_dev.sh "data_v2_20261209"` chạy lần lượt script 41 (M03/M04), 42 (M05), 43 (M06), 40 (đánh giá mọi alpha), 44 (quy tắc chọn và danh mục gộp), 47 (kiểm tra độ bền ở mục 6.6) và 46 (hình PnL cộng dồn). Thêm `FEATURES16=1` để chạy cả M07/M08.
- Số liệu trong tài liệu này lấy từ lần chạy ở commit `fc7cd8f` (ghi trong các `run_stamp.json`).
- Kết quả nằm ở `outputs/reports/long_short_dev/`. Bản chép để tham chiếu: `docs/reports/v2/d4_tables/`.
- Unit test: `python -m pytest -q -m "not integration"`.
