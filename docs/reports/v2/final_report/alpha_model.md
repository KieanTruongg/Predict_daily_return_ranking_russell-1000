# Alpha và mô hình

*Phần Alpha/Model của báo cáo cuối kỳ. Người viết: NickCT1612yuri. Bản nháp ngày 13/12/2026, chỉ dùng Development (01/07/2000 → 29/12/2023). Kết quả OOS sẽ được bổ sung ở mục 7 sau khi thầy duyệt phương pháp và nhóm chạy OOS đúng một lần.*

Phần này trình bày 16 tín hiệu ứng viên (12 alpha công thức và 4 mô hình học máy), cách đánh giá chúng như danh mục long–short, quy tắc chọn alpha và danh mục gộp cuối cùng. Phần Dữ liệu mô tả universe, sổ điều chỉnh và các mask. Phần Turnover/Chi phí phân tích độ nhạy theo phí giao dịch.

## 1. Khung đánh giá chung

**Từ tín hiệu đến danh mục.** Mỗi ngày t, tín hiệu s[i,t] của mỗi mã trong universe (thành viên Russell 1000 point-in-time, dữ liệu hợp lệ tại t, khoảng 950 mã/ngày) được biến đổi theo một trong hai cách:
- **raw:** giữ nguyên giá trị;
- **rank:** hạng phần trăm theo ngày.

Sau đó tín hiệu được trừ trung bình cắt ngang và chuẩn hóa theo tổng trị tuyệt đối:

```
a[i,t] = s̃[i,t] − mean_j s̃[j,t],    w[i,t] = a[i,t] / Σ_j |a[j,t]|
```

Danh mục luôn trung tính đô la (Σw = 0) với gross bằng 1 (mỗi chân 0,5). Mọi tín hiệu, kể cả score của mô hình, đi qua cùng một hàm này. Vì vậy kết quả so sánh được trực tiếp giữa các ứng viên.

**PnL.** Lợi nhuận được đo khớp với chân trời dự báo: `PnL[t+1] = Σ_i w[i,t] · (C[t+1]/C[t] − 1)`, với C là giá đóng cửa điều chỉnh split. Sharpe = √252 · mean / std. Đây là đánh giá tín hiệu lý thuyết, không phải lợi nhuận giao dịch: prediction chỉ có sau Close ngày t nên không khớp lệnh được ở Close t (mục 6.4 báo thêm trường hợp trễ một phiên). Mọi số liệu là gross, chưa tính phí, và chưa gồm cổ tức. Vị thế thiếu lợi suất t+1 (hủy niêm yết, ngừng giao dịch) được tính lợi suất 0; phần này trung bình chỉ khoảng 0,02% gross/ngày.

**Chỉ số.** Với mỗi ứng viên và mỗi biến thể, nhóm báo cáo:
- Sharpe kèm CI 95% (circular block bootstrap, khối 20 ngày, 2.000 lần);
- lợi suất/năm, max drawdown, hit rate, turnover Σ|Δw|/ngày;
- rank IC theo ngày (trung bình và t-stat);
- top-minus-bottom decile spread;
- Sharpe theo ba giai đoạn 2005–2012, 2013–2018, 2019–2023 và theo từng năm.

Kỳ đánh giá chung là 2005–2023 (4.781 phiên), cũng là kỳ dự báo walk-forward của các mô hình.

## 2. Alpha công thức

### 2.1 Danh sách và trực giác kinh tế

| Nhóm | Mã | Công thức | Trực giác |
|---|---|---|---|
| Đảo chiều ngắn hạn | A01 | `(C[t−4] − C[t]) / 5`, đổi về thang giá tại t | Công thức mẫu của thầy: mã giảm mạnh trong 5 ngày có xu hướng hồi lại |
| | A02 | `−(C[t]/C[t−4] − 1)` | Cùng ý tưởng, đo bằng lợi suất thay cho chênh lệch giá |
| | H02 | `(C[t−5] − C[t−1]) / 5`, thang giá tại t | A01 trễ một phiên |
| | H03 | Đảo chiều 1 ngày chia σ(21), làm mượt 3 phiên | Phản ứng thái quá trong ngày, chuẩn hóa theo biến động |
| | H07 | `−r(21 ngày) / σ(21)` | Đảo chiều theo tháng |
| Cấu trúc nến và khối lượng | H04 | `−(C − O) / (H − L)` | Phiên có thân nến dài so với biên độ dễ đảo chiều |
| | H05 | `sign(ΔVolume) × (−r[t])` | Đảo chiều khi khối lượng tăng, tiếp diễn khi khối lượng giảm |
| | H09 | `−corr(Open, Volume, 10)` | Giá mở cửa tăng cùng khối lượng là dấu hiệu quá đà |
| | H10 | `−Δ9(CLV × Volume)` | Áp lực mua/bán đo bằng vị trí giá đóng cửa trong biên độ, nhân khối lượng |
| Thanh khoản, biến động | H01 | Trung bình 21 ngày của `|r| / dollar volume` | Phần bù kém thanh khoản (Amihud) |
| | H06 | `−σ_YZ(5) / σ_YZ(21)` | Biến động ngắn hạn nén lại so với 1 tháng |
| Động lượng | H08 | `(C[t−21]/C[t−252] − 1) / σ(63)` | Momentum 12 tháng bỏ tháng gần nhất |

H01–H10 lấy từ thư viện alpha của công việc trước (My_work); một phần chuyển thể từ bộ 101 formulaic alphas (Kakushadze, 2016). Dấu của H04 (đảo Alpha#101) được chọn trong công việc trước để khớp hiện tượng đảo chiều ngày kế tiếp. Mỗi alpha đã được kiểm tra lại theo các quy tắc chống look-ahead L1–L7 của nhóm. Lưu ý: H01–H10 đã có số chẩn đoán in-sample 2000–2023 và đã từng được chạy trên OOS trong công việc trước (mục 7).

### 2.2 Bài học về giá điều chỉnh lùi (quy tắc L2)

Bản đầu của A01 tính `(C[t−4] − C[t]) / 5` trực tiếp trên giá điều chỉnh lùi. Giá điều chỉnh lùi chia toàn bộ lịch sử cho hệ số của mọi split xảy ra *sau* ngày t. Vì vậy một chênh lệch tính bằng đô la tại ngày t đã mang thông tin về split tương lai: mã sắp split có mức giá quá khứ bị thu nhỏ. Chỉ riêng mức `adj_close` đã cho Sharpe 0,96, một tín hiệu hoàn toàn giả.

Test perturbation có sẵn không phát hiện lỗi này. Test đó chỉ thay đổi giá *sau* ngày t, còn back-adjust lại sửa giá *trước* ngày t. Nhóm sửa bằng cách nhân với `close[t] / adj_close[t]`, đưa mọi mức giá về thang giá mà người đứng ở ngày t nhìn thấy. Nhóm cũng thêm một test mới: chèn một split giả sau ngày t và kiểm tra alpha tại t không đổi.

Các alpha dùng *mức* giá hoặc *mức* khối lượng (H02, H10) được sửa tương tự. Các alpha chỉ dùng tỷ số giá trong cùng một chuỗi (A02, H03, H04, H07, H08) không bị ảnh hưởng.

## 3. Mô hình học máy

### 3.1 Thiết lập chung

- **Đầu vào:** 13 feature giá/khối lượng tại t, gồm:
  - lợi suất 1/5/20/60 ngày và momentum 12–1 tháng;
  - biến động thực hiện 20/60 ngày và downside deviation;
  - Amihud, tỷ lệ khối lượng 5/20, log dollar volume;
  - RSI 14 ngày, Bollinger %b.
  
  Ba feature dùng Open/High/Low (thuộc bộ 16 feature) chưa được dùng, vì đang chờ nghiệm thu sau khi sửa nến lỗi.
- **Target:** hạng của lợi suất t+1 trong ngày, chuẩn hóa về [0, 1].
- **Walk-forward theo năm, cửa sổ mở rộng:** fold năm Y huấn luyện trên 01/07/2000 → 31/12/(Y−1), dự báo mọi phiên của năm Y, Y = 2005…2023. Phiên huấn luyện có nhãn rơi vào năm Y bị loại (purge). Scaler và tham số chỉ fit trên phần train của từng fold.
- **Universe khi dự báo:** mọi mã thuộc universe tại t có đủ feature. Mô hình chỉ huấn luyện trên dòng có nhãn, nhưng dự báo không lọc theo nhãn t+1.

### 3.2 Bốn mô hình

| Mã | Mô hình | Cấu hình |
|---|---|---|
| M03 | Ridge | α = 1, StandardScaler trên feature |
| M04 | GBDT (HistGradientBoosting) | 7 lá, 100 cây, learning rate 0,05, tối thiểu 100 mẫu/lá, không early stopping |
| M05 | Ridge trên feature hạng | Mỗi feature đổi sang hạng theo ngày − 0,5, NaN → 0; α = 1 |
| M06 | LightGBM LambdaRank | Nhãn decile 0–9 theo ngày, mỗi ngày là một query, feature hạng theo ngày; 300 cây, 15 lá, độ sâu 4, learning rate 0,05, subsample 0,8, L1 = 1, L2 = 10 |

Số lá của GBDT (7) và α của Ridge được chọn bằng validation 2019–2023 trong v1. Tham số LambdaRank lấy từ code tham khảo, không tinh chỉnh.

### 3.3 Nhận xét

- **GBDT có tín hiệu mạnh nhất và bền nhất.**
  - M04 có rank IC 0,025 (t = 11,2), spread 9,9 bps/ngày, cao nhất trong 16 ứng viên.
  - Sharpe đạt 1,34 (raw) và 1,13 (rank).
  - Đây cũng là ứng viên duy nhất có Sharpe trên 1,3 ở cả hai giai đoạn 2005–2012 và 2013–2018.
- **IC t-stat cao không đảm bảo Sharpe cao.**
  - M03 và M05 có IC t-stat 6,2 và 7,3, nhưng CI 95% của Sharpe đều chứa 0.
  - IC tính tương quan thứ hạng mỗi ngày với trọng số như nhau. PnL thì phụ thuộc vào biên độ lợi suất, nên những ngày biến động mạnh chi phối kết quả.
  - Hai mô hình tuyến tính có PnL tương quan 0,86–0,88 với M04: chúng nắm phần lớn cùng một thông tin nhưng yếu hơn.
- **Đổi feature sang hạng (M05) không cải thiện Sharpe.**
  - IC tăng từ 0,015 lên 0,020, nhưng Sharpe giữ khoảng 0,27–0,29.
  - Điểm cải thiện chính của M05 là phương pháp: feature được rank trong universe tại t, đúng quy tắc L6.
- **LambdaRank (M06) học tốt phần đầu bảng xếp hạng nhưng chân short yếu.**
  - IC là 0,021 (t = 9,9), nhưng Sharpe rank chỉ 0,71.
  - Chân short đóng góp −3,1%/năm, so với −1,2% của M04.
  - Hàm mục tiêu NDCG với mức cắt mặc định 30 chỉ tập trung vào các mã đứng đầu mỗi ngày, trong khi danh mục long–short cần xếp hạng tốt ở cả hai đầu.
  - M06 bị loại vì tương quan PnL 0,86 với M04.

## 4. Kết quả của 16 ứng viên

Bảng dưới xếp theo Sharpe của biến thể rank. Kết quả chọn theo quy tắc ở mục 5. Bảng đầy đủ cho cả hai biến thể nằm trong `docs/reports/v2/d4_tables/candidates_wf_2005_2023.csv`.

| Alpha | Sharpe rank [CI 95%] | 05–12 / 13–18 / 19–23 | Max DD | Sharpe raw | IC (t) | Spread bps | Kết quả (rank) |
|---|---|---|---|---|---|---|---|
| A01 | 1,20 [0,79; 1,62] | 1,76 / 0,88 / 0,86 | −7,6% | 1,23 | 0,011 (5,8) | 7,0 | **Chọn** |
| H10 | 1,19 [0,73; 1,65] | 2,36 / 0,69 / 0,18 | −12,5% | 0,65 | 0,012 (8,0) | 6,1 | **Chọn** |
| M04 | 1,13 [0,67; 1,62] | 1,49 / 1,35 / 0,58 | −15,8% | 1,34 | 0,025 (11,2) | 9,9 | **Chọn** |
| H02 | 1,06 [0,67; 1,44] | 1,47 / 0,66 / 0,92 | −8,3% | 0,98 | 0,006 (3,1) | 5,8 | Loại C4 (A01) |
| H03 | 0,75 [0,31; 1,23] | 1,30 / 0,54 / 0,43 | −16,6% | 0,66 | 0,012 (5,9) | 3,5 | Loại C4 (A01) |
| H04 | 0,72 [0,24; 1,22] | 1,54 / 0,27 / 0,15 | −16,0% | 0,71 | 0,011 (5,9) | 3,0 | **Chọn** |
| M06 | 0,71 [0,27; 1,19] | 1,01 / 0,83 / 0,32 | −18,3% | 0,92 | 0,021 (9,9) | 6,0 | Loại C4 (M04) |
| A02 | 0,66 [0,28; 1,04] | 0,80 / 0,45 / 0,69 | −21,0% | 0,56 | 0,011 (4,7) | 5,3 | Loại C4 (A01) |
| H07 | 0,50 [0,06; 0,94] | 0,63 / 0,45 / 0,45 | −19,6% | 0,54 | 0,003 (1,6) | 3,8 | Loại C3 |
| H09 | 0,48 [0,04; 0,90] | 0,86 / 0,43 / 0,09 | −7,8% | 0,47 | 0,003 (2,9) | 1,9 | Loại C3 |
| M03 | 0,29 [−0,13; 0,74] | 0,45 / 0,36 / 0,09 | −25,7% | 0,29 | 0,015 (6,2) | 3,0 | Loại C1 |
| M05 | 0,27 [−0,17; 0,73] | 0,22 / 0,66 / 0,12 | −34,6% | 0,29 | 0,020 (7,3) | 3,1 | Loại C1 |
| H08 | 0,25 [−0,15; 0,70] | 0,35 / 0,45 / 0,08 | −20,7% | 0,21 | 0,015 (5,6) | 2,1 | Loại C1 |
| H01 | 0,20 [−0,28; 0,67] | 0,58 / −0,19 / −0,03 | −18,3% | 0,14 | −0,004 (−2,2) | 1,4 | Loại C1, C2, C3 |
| H06 | 0,14 [−0,27; 0,59] | 0,15 / 0,22 / 0,09 | −15,3% | 0,11 | 0,001 (1,2) | 0,9 | Loại C1, C3 |
| H05 | 0,04 [−0,40; 0,46] | 0,04 / 0,26 / −0,12 | −10,7% | −0,19 | 0,004 (3,2) | −0,4 | Loại C1, C2 |

Ba điểm rút ra:
- **Đảo chiều ngắn hạn là nguồn tín hiệu ổn định nhất trong nhóm alpha công thức.** Bốn alpha đảo chiều giá 1–5 ngày (A01, A02, H02, H03) đều có CI của Sharpe nằm trên 0, nhưng PnL của chúng tương quan 0,48–0,86 với nhau. Vì vậy chỉ A01 được chọn. H03 còn tương quan 0,78 với H04, alpha đảo chiều theo cấu trúc nến.
- **Alpha thanh khoản, nén biến động và momentum (H01, H06, H08) gần như không có tín hiệu** ở chân trời 1 ngày trong Russell 1000. Kết quả này phù hợp với việc các yếu tố đó thường được nghiên cứu ở chân trời tháng.
- **Biến thể raw và rank cho kết quả gần nhau ở đa số alpha.** Ngoại lệ là H10, nơi raw (0,65) kém hơn rank (1,19) nhiều. Có thể vì H10 nhân với *mức* khối lượng, nên ở biến thể raw vài mã giao dịch rất nhiều chiếm phần lớn trọng số. Nhóm chưa kiểm tra riêng giả thuyết này.

## 5. Quy tắc chọn alpha

Quy tắc được khai báo trong đề xuất phương pháp ngày 07/12 và áp dụng máy móc trên walk-forward 2005–2023, riêng cho từng biến thể. Quy tắc có trước khi nhóm chạy 12 ứng viên mới trong khung v2. Tuy vậy, H01–H10 đã có số in-sample từ công việc trước, nên chỉ M05 và M06 là hoàn toàn mới khi áp quy tắc. Một alpha được chọn khi thỏa cả bốn điều kiện:
1. **C1 (ý nghĩa thống kê):** cận dưới CI 95% của Sharpe > 0.
2. **C2 (độ bền theo thời gian):** Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023.
3. **C3 (khả năng xếp hạng):** t-stat của rank IC > 3.
4. **C4 (không trùng lặp):** xét theo Sharpe giảm dần, loại alpha có tương quan PnL ngày > 0,7 với alpha đã chọn.

Kết quả: cả hai biến thể đều chọn **A01, H10, M04, H04**. Sáu ứng viên thỏa C1–C3 nhưng bị loại ở C4: H02, H03, A02 (cùng họ đảo chiều với A01) và M06 (trùng M04). Tương quan PnL giữa bốn alpha được chọn (rank) nằm trong khoảng 0,13–0,59:

| | A01 | H10 | M04 |
|---|---|---|---|
| H10 | 0,30 | | |
| M04 | 0,17 | 0,13 | |
| H04 | 0,53 | 0,59 | 0,19 |

Bốn alpha đại diện cho ba nguồn thông tin khác nhau: đảo chiều giá 5 ngày (A01), áp lực mua/bán trong phiên (H10, H04) và mô hình phi tuyến trên 13 feature (M04).

## 6. Danh mục gộp C01

### 6.1 Quy tắc và kết quả

Danh mục gộp lấy trung bình đều trọng số của các alpha được chọn rồi chuẩn hóa lại gross bằng 1: `w_C = Σ_k w_k / Σ_i |Σ_k w_k|`. Không có trọng số nào được ước lượng.

| | Sharpe [CI 95%] | 05–12 / 13–18 / 19–23 | Lợi suất/năm | Vol/năm | Max DD | Hit rate | TO/ngày | IC (t) | Spread bps |
|---|---|---|---|---|---|---|---|---|---|
| **C01 rank** | **1,67 [1,17; 2,16]** | 2,80 / 1,25 / 0,73 | 9,2% | 5,5% | −10,7% | 55,8% | 1,15 | 0,022 (11,7) | 10,7 |
| C01 raw | 1,59 [1,15; 2,03] | 2,49 / 1,46 / 0,65 | 10,0% | 6,3% | −9,4% | 56,0% | 1,14 | 0,021 (11,9) | 10,9 |

Danh mục gộp có Sharpe cao hơn mọi thành phần (cao nhất là A01 với 1,20). Đây là lợi ích của đa dạng hóa giữa các tín hiệu tương quan thấp. Spread 10,7 bps/ngày cũng cao hơn mọi thành phần.

![PnL cộng dồn của danh mục gộp C01 và 4 alpha thành phần, 2005–2023](figures/cumulative_pnl_rank_2005_2023.png)

*Hình 1. PnL cộng dồn (cộng lợi suất ngày, không gộp lãi) của C01 rank và bốn thành phần, walk-forward 2005–2023, gross. Tạo bằng `scripts/01_pipeline/46_plot_alpha_model_figures_dev.py`.*

### 6.2 Độ bền

- **Theo năm:** C01 rank có Sharpe dương ở 18/19 năm. Năm âm duy nhất là 2022 (−0,26). Năm cao nhất là 2008 (4,26).
- **Phụ thuộc vào giai đoạn khủng hoảng:**
  - 2008–2009 đóng góp khoảng 40% tổng PnL cộng dồn của C01 rank.
  - Bỏ hai năm này, Sharpe còn 1,26 (raw: 1,33).
  - Mức phụ thuộc khác nhau rõ giữa các thành phần. Sharpe của M04 gần như không đổi (1,13 → 1,14), trong khi H04 có 63% PnL đến từ 2008–2009 (Sharpe còn 0,33 khi bỏ hai năm này).
  - Nhóm chỉ ghi nhận điều này như mô tả; danh sách alpha không được chọn lại.
- **Suy giảm theo thời gian:** Sharpe giảm qua ba giai đoạn (2,80 → 1,25 → 0,73). Xu hướng này phù hợp với nhận định phổ biến rằng tín hiệu đảo chiều ngắn hạn yếu dần khi thị trường hiệu quả hơn. Nhóm kỳ vọng kết quả OOS khiêm tốn.
- **Độ nhạy theo quy tắc:** trước khi có H01–H05, quy tắc chọn {A01, H10, M04} và danh mục gộp đạt Sharpe 1,81 [1,33; 2,29]. H04 qua đủ bốn điều kiện nhưng làm Sharpe gộp giảm còn 1,67, do yếu ở hai giai đoạn sau và tương quan 0,59 với H10. Nhóm giữ nguyên quy tắc và báo cáo bản bốn alpha. Đổi quy tắc sau khi thấy kết quả là một dạng chọn theo dữ liệu.

### 6.3 Chi phí

Turnover của C01 khoảng 1,15/ngày, ổn định qua các năm (1,12–1,18). Phí hòa vốn, tức mức phí trên mỗi đơn vị giao dịch làm lợi suất bằng 0 (lợi suất/năm ÷ (252 × turnover)), chỉ khoảng 3,2 bps (rank) và 3,5 bps (raw). Như vậy tín hiệu có ý nghĩa thống kê nhưng rất nhạy với chi phí: ở 5 bps, Sharpe ròng của C01 là −0,96 (rank). Làm mượt bằng EMA 0,3 + dải đệm 0,5 đưa turnover về khoảng 0,4 và Sharpe ròng ở 5 bps lên 0,44 (rank) / 0,48 (raw). Khi trễ thêm một phiên, Sharpe ròng này về khoảng 0. Chi tiết ở phần Turnover/Chi phí và mục 6.4 của tài liệu phương pháp.

### 6.4 Kiểm tra độ bền bổ sung

Các kiểm tra dưới đây không đổi quy tắc chọn hay danh sách C01; chúng cho biết kết quả ở mục 6.1 đáng tin đến đâu. Tất cả chạy bằng `scripts/01_pipeline/47_robustness_dev.py`, transform rank.

**Chọn alpha trên chính dữ liệu đánh giá có làm kết quả đẹp hơn không?**
- Nhóm mô phỏng lại việc chọn như thể đang đứng ở đầu mỗi năm Y = 2010…2023: áp quy tắc chỉ với dữ liệu 2005 → Y−1, rồi giữ danh mục gộp đó trong năm Y.
- Danh mục chọn theo cách này đạt Sharpe 1,02 [0,55; 1,54] trên 2010–2023. C01 cố định đạt 1,08 [0,58; 1,61] trên cùng kỳ. Phần lạc quan do chọn trên cùng dữ liệu vì vậy nhỏ.
- A01, H10, M04 được chọn ở cả 14 năm; H04 ở 12 năm; H09 ở 9 năm.
- Deflated Sharpe Ratio (Bailey & López de Prado, 2014) với 32 phép thử (16 alpha × 2 transform) cho ngưỡng Sharpe 0,84. Xác suất C01 vượt ngưỡng này là 0,9998, đã tính độ lệch và độ nhọn cao (21,4) của PnL ngày.

**Nếu không giao dịch kịp ở Close t.**
- Prediction chỉ có sau Close ngày t. Vì vậy nhóm thử kịch bản bảo thủ: vị thế được lập ở Close t+1 và hưởng lợi suất t+2.

| | Sharpe gốc | Trễ 1 phiên [CI 95%] |
|---|---|---|
| A01 | 1,20 | 1,06 [0,67; 1,44] |
| M04 | 1,13 | 0,53 [0,06; 0,96] |
| H10 | 1,19 | 0,21 [−0,26; 0,67] |
| H04 | 0,72 | 0,25 [−0,18; 0,68] |
| **C01** | **1,67** | **0,76 [0,35; 1,14]** |

- Lợi nhuận của H10 và H04, hai alpha dựa trên cấu trúc nến trong ngày, gần như chỉ nằm trong phiên ngay sau tín hiệu.
- A01 (đảo chiều 5 ngày) bền nhất với độ trễ.
- Đây là phát hiện quan trọng nhất cho việc triển khai thực tế: Sharpe 1,67 là cận trên lý thuyết.

**Rủi ro thị trường.**
- Hồi quy PnL của C01 lên lợi suất bình quân đều của universe cho β = 0,01 (tương quan 0,03). Sharpe sau khi trừ beta là 1,66: danh mục trung tính thị trường.
- Các thành phần có beta riêng: M04 β = −0,13 (tương quan −0,43), A01 β = 0,07. Chúng bù trừ nhau trong danh mục gộp.

**Độ nhạy của quy tắc.**
- IC theo ngày gần như không tự tương quan (hệ số bậc 1 từ −0,03 đến 0,05), nên t-stat Newey–West gần với t-stat thường.
- Riêng H09 nằm sát ngưỡng C3: 2,90 theo t-stat thường, 3,07 theo Newey–West. Nếu C3 dùng t-stat Newey–West, H09 cũng được chọn.
- Nhóm giữ t-stat thường như đã khai báo trước.

## 7. Kết quả ngoài mẫu (OOS)

*Để trống có chủ đích.* OOS (02/01/2024 → 30/10/2026) chỉ được chạy một lần, sau khi thầy duyệt phương pháp và nhóm khóa commit:
- M03–M06 được huấn luyện lại một lần trên toàn bộ Development.
- Nhóm báo cáo mọi alpha ở mục 4 (cả raw và rank) và danh mục C01 với đúng các chỉ số ở mục 1, kèm PnL trễ 1 phiên, kể cả khi kết quả xấu.

**OOS không còn là phép thử mù.**
- Report v1 đã đánh giá Ridge và GBDT 7 lá (cùng mô hình với M03, M04) trên toàn bộ OOS: 624 phiên chính (02/01/2024 → 30/06/2026) và 85 phiên mở rộng (01/07/2026 → 30/10/2026).
- Công việc trước của nhóm đã chạy OOS cho H01–H10 (My_work) và cho một bản LambdaMART (New_work).
- Kết quả OOS của các alpha này vì vậy được ghi kèm nhãn "đã từng xem". Đoạn 01/07/2026 → 30/10/2026 được báo riêng như Report v1, vì danh sách thành viên của đoạn này dựng từ snapshot tháng 9/2026.

## 8. Hạn chế

- **OOS đã bị xem một phần:** xem mục 7; kết quả OOS sau này là bằng chứng yếu hơn một blind test.
- **Thực thi:** PnL lý thuyết giả định giao dịch ở Close t. Trễ một phiên làm Sharpe của C01 giảm còn 0,76 (mục 6.4).
- **Thiên lệch chọn lọc:** chọn từ 16 ứng viên × 2 biến thể. Thiên lệch đo được là nhỏ (mục 6.4), nhưng CI trong các bảng chính chưa hiệu chỉnh cho kiểm định bội. H01–H10 đã có số in-sample từ công việc trước khi áp quy tắc.
- **Siêu tham số:** số lá GBDT và α của Ridge được chọn trên 2019–2023 (v1), nên giai đoạn này không hoàn toàn chưa từng thấy đối với M03/M04.
- **Phạm vi feature:** mô hình chưa dùng ba feature Open/High/Low; ứng viên 16 feature đang chờ nghiệm thu dữ liệu.
- **Đo lường:** lợi suất giá chưa gồm cổ tức; PnL là lý thuyết, gross, giả định khớp tại Close t.
- **Tập trung vào khủng hoảng:** khoảng 40% PnL của danh mục gộp đến từ 2008–2009.

---

**Tái lập** (từ thư mục `quant/`, dữ liệu `data_v2_20261209`):
- `bash scripts/run_v2_dev.sh "data_v2_20261209"` chạy script 41 → 42 → 43 → 40 → 44 → 47 → 46: model, đánh giá, quy tắc chọn, các kiểm tra ở mục 6.4 và Hình 1.
- Số liệu ở trên lấy từ lần chạy ở commit `fc7cd8f` (ghi trong các `run_stamp.json`).

Số liệu chép tại `docs/reports/v2/d4_tables/`. Phương pháp đầy đủ: `docs/methodology/v2_methodology_lock_proposal.md`.
