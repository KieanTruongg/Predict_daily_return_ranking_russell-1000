<!-- Bản nguồn của báo cáo cuối kỳ. Xuất Word: node md2docx.js bao_cao_cuoi_ky.md bao_cao_cuoi_ky.docx cover.json -->
<!-- toc -->

# 1. Tổng quan

Đồ án dự đoán, cho mỗi ngày giao dịch t, thứ hạng tương đối của các cổ phiếu trong rổ Russell 1000 (thành phần tại từng thời điểm, point-in-time) theo tỷ suất sinh lời ngày kế tiếp, từ giá đóng cửa ngày t đến ngày t+1. Đây là bài toán xếp hạng cắt ngang, không phải dự báo giá.

Report v1 (tháng 11/2026) đã xây xong quy trình dữ liệu, kho đặc trưng, hai mô hình baseline (Ridge, GBDT) và một lần đánh giá ngoài mẫu. Feedback v1 của thầy yêu cầu ba thay đổi, và báo cáo này trình bày phiên bản v2 thực hiện đúng ba yêu cầu đó:

1. **Đánh giá dự báo bằng danh mục long–short cân bằng** tạo từ score: `a = s − mean(s)`, `w = a / Σ|a|`, thay cho backtest Top-20 của v1.
2. **Đo PnL close-to-close khớp với chân trời dự báo**: `PnL[t+1] = Σ w[i,t] · r[i,t+1]`, Sharpe = √252 · mean / std.
3. **Không mở OOS cho tới khi chốt phương pháp.** Mọi lựa chọn (alpha, quy tắc chọn, cách gộp, cách giảm turnover) được làm trên Development 2000–2023. Nhóm gửi thầy đề xuất phương pháp ngày 15–16/12/2026, chốt các lựa chọn còn mở, rồi chạy OOS 2024–2026 đúng một lần (mục 7).

Kết quả chính:
- Từ 16 tín hiệu ứng viên (12 alpha công thức, 4 mô hình học máy), một quy tắc chọn khai báo trước giữ lại 4 alpha: A01 (đảo chiều 5 ngày theo ghi chú của thầy), H10, M04 (GBDT) và H04.
- Danh mục gộp trung bình đều C01 đạt Sharpe gross 1,67 [CI 95%: 1,17; 2,16] trên walk-forward 2005–2023, nhưng tín hiệu yếu dần theo thời gian, rất nhạy với chi phí (hòa vốn khoảng 3 bps) và với độ trễ thực thi.
- **Trên OOS 02/01/2024 → 30/10/2026 (chạy một lần, phương pháp giữ nguyên), C01 rank đạt Sharpe gross 1,20 [0,25; 2,11]**, dương cả ba năm 2024, 2025, 2026. Tín hiệu vẫn tồn tại ngoài mẫu nhưng yếu hơn Development, và giống Development, không sống qua phí 5 bps hay trễ thực thi một phiên.

Mã nguồn, dữ liệu phiên bản hóa và các bảng số liệu: https://github.com/KieanTruongg/Predict_daily_return_ranking_russell-1000.

# 2. Dữ liệu

## 2.1 Nguồn và universe point-in-time

- **Rổ Russell 1000 theo năm 2000–2026** tổng hợp từ FTSE Russell, iShares IWB và Wayback Machine. Danh sách chốt cuối tháng 6 năm Y áp dụng cho niên độ 01/07/Y → 30/06/(Y+1). Cách làm này giữ lại các công ty đã phá sản, sáp nhập hoặc hủy niêm yết, nên tránh được thiên lệch sống sót.
- **Giá và sự kiện doanh nghiệp** (OHLCV, chia tách, cổ tức) xuất từ QuantConnect Lean cho 3.711 chứng khoán, lấy toàn bộ lịch sử 1998–2026 của từng mã, kể cả trước khi vào rổ, để cửa sổ trượt dài (đến 252 phiên) có đủ dữ liệu.
- **Định danh:** mỗi chứng khoán có một SID chuẩn hóa (3.711 SID từ 4.737 dòng ánh xạ), xử lý việc đổi và tái sử dụng mã.
- **Lưu trữ:** mọi trường được căn về cùng lưới ma trận ngày × SID kích thước 7.252 × 3.711.

| Giai đoạn | Thời gian | Số phiên | Dùng để |
|---|---|---|---|
| Warm-up | 02/01/1998 → 30/06/2000 | 630 | Chỉ tính feature (lookback) |
| Development | 01/07/2000 → 29/12/2023 | 5.911 | Mọi thử nghiệm, lựa chọn, tinh chỉnh |
| OOS (đóng băng) | 02/01/2024 → 30/10/2026 | 711 | Chạy một lần sau khi chốt phương pháp |

*Bảng 1. Phân chia dữ liệu theo thời gian.*

Code nạp dữ liệu chặn mọi truy cập sau 29/12/2023 trừ khi bật cờ `allow_oos` một cách tường minh, và hàm tính PnL báo lỗi nếu có ngày thực hiện nằm ngoài cửa sổ cho phép.

**Universe tại ngày t** gồm các mã thỏa đồng thời: là thành viên Russell 1000 tại t (`strict_membership_mask`), có dữ liệu giá/khối lượng hợp lệ tại t (`valid_data_mask`) và có score hữu hạn. Trung bình khoảng 950 mã/ngày trên Development. Mọi điều kiện chỉ dùng thông tin có tại t; mask phụ thuộc phiên t+1 không được dùng để lọc mã.

## 2.2 Điều chỉnh và chất lượng dữ liệu (phiên bản `data_v2_20261209`)

Giá được điều chỉnh lùi theo chia tách; lợi suất là lợi suất giá, chưa gồm cổ tức. Các điểm dữ liệu lỗi được đặt NaN thay vì điền. Sau v1, nhóm rà soát lại toàn bộ các bước nhảy giá bất thường và phát hành phiên bản dữ liệu `data_v2_20261209`, dùng cho toàn bộ báo cáo này:

| Hạng mục | v1 | v2 | Ghi chú |
|---|---|---|---|
| Sự kiện trong sổ điều chỉnh | 19 | 356 | Mỗi sự kiện có bằng chứng (SEC 8-K hoặc dữ liệu gốc) |
| Spin-off / gián đoạn doanh nghiệp | 4 | 20 | 16 ca mới (F, TYC, MOT, UTX, …); 2 ca giữ nguyên vì là biến động thật |
| Cách ly toàn nến | 6 | 8 | Lỗi ngay ở giá Close |
| Cách ly riêng trường OHLC | 4 | 323 | Chỉ cách ly Open/High/Low lỗi, giữ Close |
| Dòng dataset baseline | 5.514.324 | 5.510.546 | Cửa sổ trượt đi qua ô mới cách ly bị đặt NaN |

*Bảng 2. Thay đổi của phiên bản dữ liệu v2 so với v1.*

Mỗi lần chạy ghi phiên bản dữ liệu và commit vào `run_stamp.json`. Lợi suất t+1 dùng để tính PnL (`target_next_return`) được đối chiếu với `adj_close[t+1]/adj_close[t] − 1`, sai lệch tối đa 4·10⁻¹⁶.

## 2.3 Chống look-ahead

Ngoài mask point-in-time và purge ranh giới train/validation như v1, v2 phát hiện và sửa một nguồn look-ahead tinh vi: **giá điều chỉnh lùi chứa thông tin split tương lai** (quy tắc L2). Giá `adj_close` tại ngày t đã chia cho hệ số của mọi split xảy ra sau t, nên một chênh lệch tính bằng đô la (như công thức A01) hay một mức khối lượng mang thông tin về split tương lai. Riêng mức `adj_close` đã cho Sharpe 0,96, một tín hiệu hoàn toàn giả. Nhóm đổi mọi mức giá và khối lượng về thang mà người đứng ở ngày t nhìn thấy (nhân với `close[t]/adj_close[t]` hoặc `volume[t]/adj_volume[t]`). Mỗi alpha có test chèn một split giả sau ngày t và kiểm tra giá trị tại t không đổi, cùng test thay đổi dữ liệu tương lai.

# 3. Phương pháp đánh giá

## 3.1 Từ score đến danh mục

Mỗi ngày t, score s[i,t] của mọi mã trong universe được biến đổi theo một trong hai cách: **raw** (giữ nguyên) hoặc **rank** (hạng phần trăm theo ngày), rồi:

```
a[i,t] = s̃[i,t] − mean_j s̃[j,t]
w[i,t] = a[i,t] / Σ_j |a[j,t]|
```

Danh mục luôn trung tính đô la (Σw = 0) với gross bằng 1 (mỗi chân 0,5). Mọi tín hiệu, kể cả score của mô hình, đi qua cùng một hàm, nên các ứng viên so sánh được trực tiếp. Nhóm chọn **rank** làm biến thể chính vì không phụ thuộc thang đo và bền với outlier; kết quả raw được báo kèm.

## 3.2 PnL và chỉ số

```
r[i,t+1] = C[t+1]/C[t] − 1
PnL[t+1] = Σ_i w[i,t] · r[i,t+1]
lợi suất/năm = 252 · mean(PnL),   Sharpe = √252 · mean(PnL) / std(PnL)
```

PnL là gross, chưa tính phí, và là **đánh giá tín hiệu lý thuyết**: prediction chỉ có sau Close ngày t nên không khớp lệnh được ở Close t. Vì vậy nhóm báo thêm PnL khi trễ một phiên, `w[t] · r[t+2]`. Vị thế thiếu lợi suất t+1 (hủy niêm yết, ngừng giao dịch) được tính lợi suất 0; phần này trung bình chỉ khoảng 0,02% gross/ngày.

Chỉ số báo cáo cho mọi alpha và mọi biến thể:
- Sharpe kèm khoảng tin cậy 95% bằng circular block bootstrap (khối 20 ngày, 2.000 lần lấy mẫu);
- lợi suất/năm, max drawdown (trên PnL cộng dồn), hit rate, turnover Σ|Δw|/ngày;
- rank IC theo ngày (Spearman giữa score và lợi suất t+1), trung bình và t-stat;
- top-minus-bottom decile spread (lợi suất t+1 của 10% mã có score cao nhất trừ 10% thấp nhất);
- Sharpe theo ba giai đoạn 2005–2012, 2013–2018, 2019–2023 và theo năm.

# 4. Alpha ứng viên và mô hình

## 4.1 Alpha công thức

| Nhóm | Mã | Công thức (C = giá đóng cửa điều chỉnh split) | Trực giác |
|---|---|---|---|
| Đảo chiều ngắn hạn | A01 | `(C[t−4] − C[t]) / 5`, thang giá tại t | Công thức mẫu của thầy: mã giảm mạnh 5 ngày dễ hồi lại |
| | A02 | `−(C[t]/C[t−4] − 1)` | Cùng ý tưởng, đo bằng lợi suất |
| | H02 | `(C[t−5] − C[t−1]) / 5`, thang giá tại t | A01 trễ một phiên |
| | H03 | Đảo chiều 1 ngày chia σ(21), làm mượt 3 phiên | Phản ứng thái quá, chuẩn hóa theo biến động |
| | H07 | `−r(21 ngày) / σ(21)` | Đảo chiều theo tháng |
| Cấu trúc nến, khối lượng | H04 | `−(C − O) / (H − L)` | Phiên thân nến dài so với biên độ dễ đảo chiều |
| | H05 | `sign(ΔVolume) × (−r[t])` | Đảo chiều khi khối lượng tăng |
| | H09 | `−corr(Open, Volume, 10)` | Giá mở cửa tăng cùng khối lượng là dấu hiệu quá đà |
| | H10 | `−Δ9(CLV × Volume)`, khối lượng thang tại t | Áp lực mua/bán theo vị trí giá đóng cửa trong biên độ |
| Thanh khoản, biến động | H01 | Trung bình 21 ngày của `abs(r) / dollar volume` | Phần bù kém thanh khoản (Amihud) |
| | H06 | `−σ_YZ(5) / σ_YZ(21)` | Biến động ngắn hạn nén lại |
| Động lượng | H08 | `(C[t−21]/C[t−252] − 1) / σ(63)` | Momentum 12 tháng bỏ tháng gần nhất |

*Bảng 3. Mười hai alpha công thức.*

H01–H10 lấy từ thư viện alpha của công việc trước của nhóm (một phần chuyển thể từ 101 formulaic alphas, Kakushadze 2016) và được kiểm tra lại theo các quy tắc chống look-ahead của nhóm.

## 4.2 Mô hình học máy

- **Đầu vào:** 13 feature giá/khối lượng tại t: lợi suất 1/5/20/60 ngày, momentum 12–1 tháng, biến động thực hiện 20/60 ngày, downside deviation, Amihud, tỷ lệ khối lượng 5/20, log dollar volume, RSI 14 ngày, Bollinger %b.
- **Target:** hạng của lợi suất t+1 trong ngày, chuẩn hóa về [0, 1].
- **Walk-forward theo năm, cửa sổ mở rộng:** fold năm Y huấn luyện trên 01/07/2000 → 31/12/(Y−1) và dự báo mọi phiên của năm Y, Y = 2005…2023 (19 fold). Phiên huấn luyện có nhãn rơi vào năm Y bị loại (purge). Scaler và tham số chỉ fit trên phần train.
- **Universe khi dự báo:** mọi mã thuộc universe tại t có đủ feature; nhãn t+1 chỉ dùng khi huấn luyện, không để lọc mã.

| Mã | Mô hình | Cấu hình |
|---|---|---|
| M03 | Ridge | α = 1, StandardScaler |
| M04 | GBDT (HistGradientBoosting) | 7 lá, 100 cây, learning rate 0,05, tối thiểu 100 mẫu/lá |
| M05 | Ridge trên feature hạng | Feature đổi sang hạng theo ngày − 0,5; α = 1 |
| M06 | LightGBM LambdaRank | Nhãn decile 0–9 theo ngày, mỗi ngày một query; 300 cây, 15 lá, độ sâu 4 |

*Bảng 4. Bốn mô hình học máy.*

## 4.3 Kết quả trên Development (walk-forward 2005–2023)

| Alpha | Sharpe rank [CI 95%] | 05–12 / 13–18 / 19–23 | Max DD | Sharpe raw | IC (t) | Spread bps | Kết quả |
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

*Bảng 5. Mười sáu ứng viên trên walk-forward 2005–2023 (4.781 ngày, gross), xếp theo Sharpe rank.*

Nhận xét:
- **Đảo chiều ngắn hạn là nguồn tín hiệu ổn định nhất trong nhóm alpha công thức.** A01, A02, H02, H03 đều có CI của Sharpe nằm trên 0, nhưng PnL tương quan 0,48–0,86 với nhau, nên chỉ A01 được giữ.
- **Thanh khoản, nén biến động và momentum (H01, H06, H08) gần như không có tín hiệu** ở chân trời 1 ngày, phù hợp với việc các yếu tố này thường được nghiên cứu ở chân trời tháng.
- **GBDT (M04) mạnh và bền nhất trong các mô hình:** IC 0,025 (t = 11,2), spread 9,9 bps/ngày, Sharpe trên 1,3 ở cả 2005–2012 và 2013–2018.
- **IC t-stat cao không đảm bảo Sharpe cao.** M03 và M05 có IC t-stat 6,2 và 7,3 nhưng CI của Sharpe chứa 0: IC đếm mỗi ngày như nhau, còn PnL bị chi phối bởi những ngày biến động mạnh.
- **LambdaRank (M06)** xếp tốt phần đầu bảng nhưng chân short yếu (−3,1%/năm so với −1,2% của M04), vì mục tiêu NDCG chỉ tập trung vào các mã đứng đầu.

# 5. Quy tắc chọn alpha và danh mục gộp

## 5.1 Quy tắc chọn

Quy tắc được khai báo trước khi chạy 12 ứng viên mới của v2 và áp dụng máy móc trên walk-forward 2005–2023, riêng cho từng biến thể. Một alpha được chọn khi thỏa cả bốn điều kiện:

1. **C1 (ý nghĩa thống kê):** cận dưới CI 95% của Sharpe > 0.
2. **C2 (bền theo thời gian):** Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023.
3. **C3 (khả năng xếp hạng):** t-stat của rank IC > 3.
4. **C4 (không trùng lặp):** xét theo Sharpe giảm dần, loại alpha có tương quan PnL ngày > 0,7 với alpha đã chọn.

Cả hai biến thể đều chọn **A01, H10, M04, H04**. Bốn alpha đại diện cho ba nguồn thông tin khác nhau (đảo chiều giá 5 ngày; áp lực mua/bán trong phiên; mô hình phi tuyến trên 13 feature), tương quan PnL với nhau chỉ 0,13–0,59.

## 5.2 Danh mục gộp C01

C01 lấy trung bình đều trọng số của các alpha được chọn rồi chuẩn hóa gross về 1: `w_C = Σ_k w_k / Σ_i |Σ_k w_k|`. Không có trọng số nào được ước lượng, nên không thêm bậc tự do để overfit.

| | Sharpe [CI 95%] | 05–12 / 13–18 / 19–23 | Lợi suất/năm | Vol/năm | Max DD | TO/ngày | IC (t) | Spread bps |
|---|---|---|---|---|---|---|---|---|
| **C01 rank** | **1,67 [1,17; 2,16]** | 2,80 / 1,25 / 0,73 | 9,2% | 5,5% | −10,7% | 1,15 | 0,022 (11,7) | 10,7 |
| C01 raw | 1,59 [1,15; 2,03] | 2,49 / 1,46 / 0,65 | 10,0% | 6,3% | −9,4% | 1,14 | 0,021 (11,9) | 10,9 |

*Bảng 6. Danh mục gộp C01 trên walk-forward 2005–2023 (gross).*

![Hình 1. PnL cộng dồn của C01 rank và bốn thành phần, walk-forward 2005–2023, gross.](figures/cumulative_pnl_rank_2005_2023.png)

C01 có Sharpe cao hơn mọi thành phần nhờ đa dạng hóa giữa các tín hiệu tương quan thấp, và dương ở 18/19 năm (năm âm duy nhất là 2022). Tuy vậy:
- **Tín hiệu yếu dần:** Sharpe giảm qua ba giai đoạn (2,80 → 1,25 → 0,73).
- **Phụ thuộc vào khủng hoảng:** 2008–2009 đóng góp khoảng 40% PnL cộng dồn; bỏ hai năm này Sharpe còn 1,26.
- **Thiên lệch do chọn trên cùng dữ liệu là nhỏ:** khi mô phỏng chọn lại alpha đầu mỗi năm chỉ bằng dữ liệu quá khứ, Sharpe 2010–2023 là 1,02, so với 1,08 của danh sách cố định cùng kỳ. Deflated Sharpe Ratio với 32 phép thử cho xác suất 0,9998.
- **Trung tính thị trường:** β với lợi suất bình quân của universe là 0,01.
- **Độ nhạy theo quy tắc:** trước khi có H01–H05, quy tắc chọn {A01, H10, M04} với Sharpe gộp 1,81. Nhóm giữ nguyên quy tắc khi H04 vào danh sách dù Sharpe gộp giảm, vì đổi quy tắc sau khi thấy kết quả là chọn theo dữ liệu.

## 5.3 Độ trễ thực thi

Prediction chỉ có sau Close ngày t, nên nhóm thử kịch bản vị thế lập ở Close t+1 và hưởng lợi suất t+2:

| | Sharpe gốc | Trễ 1 phiên [CI 95%] |
|---|---|---|
| A01 | 1,20 | 1,06 [0,67; 1,44] |
| M04 | 1,13 | 0,53 [0,06; 0,96] |
| H10 | 1,19 | 0,21 [−0,26; 0,67] |
| H04 | 0,72 | 0,25 [−0,18; 0,68] |
| **C01** | **1,67** | **0,76 [0,35; 1,14]** |

*Bảng 7. Ảnh hưởng của trễ thực thi một phiên (rank, 2005–2023).*

Lợi nhuận của H10 và H04 (dựa trên cấu trúc nến trong ngày) gần như chỉ nằm ở phiên ngay sau tín hiệu, còn A01 bền nhất. Sharpe 1,67 vì vậy là cận trên lý thuyết.

# 6. Turnover và chi phí giao dịch

**Mô hình phí:** `net[t+1] = gross[t+1] − c · 10⁻⁴ · turnover[t]`, turnover = Σ|w[t] − w[t−1]| (2,0 là thay toàn bộ sổ), c = 0, 2, 5, 10 bps. Phí hòa vốn = 10⁴ · mean(gross) / mean(turnover). Chỉ có phí tỷ lệ với turnover; chưa có tác động thị trường, phí vay bên short hay giới hạn thanh khoản.

**Giảm turnover:** nhóm khai báo trước lưới 15 biến thể: EMA trên score (α = 0,5/0,3/0,2/0,1), dải đệm trên trọng số (0,25/0,5/1,0 lần trọng số trung bình), giữ vị thế k ngày, k tranche gối nhau (k = 2/3/5), và EMA 0,3 + dải đệm 0,5. Biến thể được chọn theo Sharpe ròng cao nhất ở 5 bps trên 2005–2023. Với C01, cả rank và raw đều chọn **EMA 0,3 + dải đệm 0,5**, áp lên trọng số gộp.

| C01, 2005–2023 | Turnover/ngày | Sharpe gross | Hòa vốn (bps) | Sharpe ròng 2 / 5 / 10 bps | Ròng 5 bps [CI 95%] | Ròng 5 bps, trễ 1 phiên |
|---|---|---|---|---|---|---|
| rank, cơ sở | 1,15 | 1,67 | 3,2 | 0,62 / −0,96 / −3,58 | −0,96 [−1,53; −0,47] | −2,01 |
| rank, EMA 0,3 + đệm 0,5 | 0,42 | 1,30 | 7,5 | 0,95 / 0,44 / −0,43 | 0,44 [0,02; 0,87] | −0,11 |
| raw, cơ sở | 1,14 | 1,59 | 3,5 | 0,68 / −0,69 / −2,98 | −0,69 [−1,19; −0,23] | −1,67 |
| raw, EMA 0,3 + đệm 0,5 | 0,40 | 1,24 | 8,1 | 0,94 / 0,48 / −0,29 | 0,48 [0,08; 0,90] | −0,03 |

*Bảng 8. Chi phí và làm mượt cho C01 trên Development.*

Nhận xét:
- **Không làm mượt thì C01 không sống qua phí 5 bps:** Sharpe ròng âm, CI nằm hoàn toàn dưới 0. Nguyên nhân là H10 và H04 có turnover trên 1,2/ngày.
- **EMA 0,3 + đệm 0,5 cắt khoảng 64% turnover**, giữ Sharpe gross 1,24–1,30 và nâng phí hòa vốn lên 7,5–8,1 bps. Sharpe ròng ở 5 bps là 0,44 / 0,48, cận dưới CI dương nhưng sát 0; giai đoạn 2013–2018 vẫn âm ở 5 bps.
- **Khi vừa trễ một phiên vừa chịu phí 5 bps, chưa có cấu hình nào cho lợi nhuận ròng dương** trên Development.
- Biến thể được chọn trên chính dữ liệu báo cáo trong 15 biến thể, nên số ròng ở trên lạc quan.

# 7. Kết quả ngoài mẫu (OOS)

## 7.1 Quy trình

Nhóm gửi thầy đề xuất phương pháp ngày 15–16/12/2026 kèm quy trình chạy OOS, và báo trước rằng nếu đến hết 17/12 chưa có góp ý khác thì nhóm chạy theo quy trình đó. Ngày 18/12/2026 nhóm chạy OOS **đúng một lần** bằng `scripts/01_pipeline/49_run_oos_once.py`:

1. **Khóa trước khi chạy:** commit `9247f95`, dữ liệu `data_v2_20261209`, danh sách C01 lấy từ kết quả của script 44 trên Development (A01, H10, M04, H04), cách làm mượt EMA 0,3 + đệm 0,5. Script từ chối chạy nếu cây git chưa sạch, dữ liệu sai phiên bản hoặc kết quả OOS đã tồn tại.
2. **Huấn luyện một lần:** M03–M06 fit trên toàn bộ Development (5.510.546 dòng, 03/07/2000 → 28/12/2023, có purge), đúng tham số ở mục 4.2, không refit trong OOS.
3. **Đánh giá:** tín hiệu từ 02/01/2024 đến 29/10/2026, lợi suất thực hiện tới 30/10/2026 (709 ngày PnL, trung bình 984 mã/ngày). Báo cáo cả 16 ứng viên (raw và rank) và C01, với cùng chỉ số như Development.

**Kiểm tra trước khi tin số:** trước lần chạy thật, script được chạy thử trên một "OOS giả" lấy từ Development (huấn luyện tới 2021, đánh giá 2022–2023). Kết quả: 13 feature tính lại khớp tuyệt đối với kho feature; score M03–M06 năm 2022 khớp tuyệt đối (sai lệch 0) với fold 2022 của walk-forward; PnL từng ngày của các alpha khớp tuyệt đối với script 40. Trong lần chạy thật, phần Development của các ma trận đọc đầy đủ cũng trùng tuyệt đối với bản chỉ đọc Development.

## 7.2 Danh mục gộp C01

| C01 (OOS) | Sharpe [CI 95%] | Lợi suất/năm | Vol/năm | Max DD | Turnover | Hòa vốn (bps) |
|---|---|---|---|---|---|---|
| **Rank, gross** | **1,20 [0,25; 2,11]** | 7,3% | 6,1% | −4,8% | 1,17 | 2,5 |
| Raw, gross | 1,17 [0,24; 2,06] | 8,9% | 7,6% | −6,2% | 1,16 | 3,0 |
| Rank, trễ 1 phiên | 0,70 [−0,35; 1,72] | 4,2% | 6,0% | −6,6% | 1,17 | 1,4 |
| Rank, EMA 0,3 + đệm 0,5 | 0,86 [−0,13; 1,90] | 5,3% | 6,1% | −6,4% | 0,44 | 4,7 |
| Rank, làm mượt + trễ 1 phiên | 0,42 [−0,56; 1,49] | 2,6% | 6,1% | −8,1% | 0,44 | 2,3 |

*Bảng 9. Danh mục gộp C01 trên OOS (709 ngày, gross).*

| Sharpe ròng của C01 rank | 0 bps | 2 bps | 5 bps | 10 bps |
|---|---|---|---|---|
| Cơ sở | 1,20 | 0,23 | −1,21 | −3,62 |
| Cơ sở, trễ 1 phiên | 0,70 | −0,28 | −1,75 | −4,20 |
| EMA 0,3 + đệm 0,5 | 0,86 | 0,50 | −0,05 | −0,97 |
| EMA 0,3 + đệm 0,5, trễ 1 phiên | 0,42 | 0,05 | −0,50 | −1,42 |

*Bảng 10. Độ nhạy theo phí của C01 rank trên OOS.*

| Năm | C01 rank | Trễ 1 phiên | Làm mượt | A01 | H10 | M04 | H04 |
|---|---|---|---|---|---|---|---|
| 2024 | 1,51 | 1,14 | 1,44 | 1,17 | −0,15 | 2,09 | 0,95 |
| 2025 | 1,34 | 0,47 | 0,92 | 1,41 | 0,75 | 0,40 | 0,74 |
| 2026 (đến 30/10) | 0,88 | 0,73 | 0,51 | 0,60 | 1,92 | 0,52 | −0,39 |
| 07–10/2026 (86 ngày) | 1,57 | 0,73 | 1,34 | 1,64 | 1,96 | 1,44 | −0,51 |

*Bảng 11. Sharpe gross theo năm trên OOS (rank).*

![Hình 2. PnL cộng dồn trên OOS của C01 rank, C01 trễ một phiên và bốn thành phần, gross.](figures/cumulative_pnl_oos_2024_2026.png)

Nhận xét về C01:
- **Tín hiệu tồn tại ngoài mẫu.** Sharpe 1,20 thấp hơn 1,67 của Development nhưng cận dưới CI vẫn trên 0, và cả ba năm đều dương. Mức 1,20 nằm giữa Sharpe của giai đoạn 2013–2018 (1,25) và 2019–2023 (0,73), phù hợp với xu hướng suy giảm đã thấy trên Development.
- **Đa dạng hóa vẫn có tác dụng:** C01 cao hơn mọi thành phần (0,36–0,95). Tương quan PnL giữa các thành phần trên OOS là 0,20–0,62, gần với Development.
- **Chi phí và độ trễ vẫn là vấn đề chính.** Phí hòa vốn của C01 cơ sở chỉ 2,5 bps; ở 5 bps Sharpe ròng −1,21, CI nằm hoàn toàn dưới 0. Bản làm mượt nâng phí hòa vốn lên 4,7 bps nhưng ở 5 bps chỉ còn khoảng 0 (−0,05), thấp hơn 0,44 của Development. Trễ một phiên làm Sharpe gross giảm 40% (1,20 → 0,70), cùng mức giảm như Development (1,67 → 0,76).
- **Đoạn 07–10/2026** (86 ngày cuối, báo riêng như Report v1 vì danh sách thành viên đoạn này dựng từ snapshot tháng 9/2026) có Sharpe 1,57 [0,07; 3,56], nhưng quá ngắn để kết luận: sai số chuẩn của Sharpe năm hóa trên 86 ngày khoảng 1,7.

## 7.3 Từng ứng viên

| Alpha | Đã xem OOS trước v2 | Sharpe rank [CI 95%] | Sharpe raw | IC (t) | Trễ 1 phiên | Development (rank) |
|---|---|---|---|---|---|---|
| A01 (chọn) | Chưa | 0,95 [0,05; 1,77] | 0,91 | 0,014 (2,5) | 0,84 | 1,20 |
| H10 (chọn) | Có | 0,93 [−0,12; 1,94] | 0,81 | 0,010 (2,4) | −0,19 | 1,19 |
| M04 (chọn) | Có (v1) | 0,86 [−0,24; 1,96] | 0,82 | 0,021 (3,8) | 0,91 | 1,13 |
| H04 (chọn) | Có | 0,36 [−0,60; 1,33] | 0,45 | 0,009 (1,6) | 0,51 | 0,72 |
| M03 | Có (v1) | 1,11 [0,08; 2,22] | 1,20 | 0,024 (3,9) | 0,53 | 0,29 |
| A02 | Chưa | 1,05 [0,12; 1,82] | 1,22 | 0,017 (2,7) | 0,77 | 0,66 |
| M06 | Một phần | 1,03 [0,10; 2,03] | 1,05 | 0,027 (4,8) | 0,79 | 0,71 |
| M05 | Chưa | 0,97 [−0,02; 1,99] | 0,94 | 0,027 (4,1) | 0,62 | 0,27 |
| H02 | Có | 0,82 [−0,29; 2,02] | 1,34 | 0,010 (1,8) | 0,23 | 1,06 |
| H08 | Có | 0,73 [−0,18; 1,72] | 0,82 | 0,028 (3,5) | 0,68 | 0,25 |
| H03 | Có | 0,66 [−0,26; 1,57] | 0,66 | 0,015 (2,5) | 0,62 | 0,75 |
| H09 | Có | 0,52 [−0,44; 1,44] | 0,54 | 0,004 (1,3) | 0,73 | 0,48 |
| H07 | Có | 0,40 [−0,38; 1,20] | 0,35 | 0,009 (1,4) | 0,17 | 0,50 |
| H05 | Có | −0,34 [−1,51; 0,65] | −0,23 | 0,005 (1,5) | 1,05 | 0,04 |
| H01 | Có | −0,49 [−1,46; 0,52] | −0,14 | −0,013 (−2,6) | −0,42 | 0,20 |
| H06 | Có | −0,95 [−2,16; 0,23] | −0,89 | −0,006 (−2,0) | −0,67 | 0,14 |

*Bảng 12. Mười sáu ứng viên trên OOS (709 ngày, gross). Cột 2: "Có (v1)" là đã đánh giá trong Report v1, "Có" là đã chạy trong công việc trước của nhóm. Cột cuối là Sharpe rank trên Development 2005–2023.*

Nhận xét:
- **A01, công thức mẫu của thầy và chưa từng chạy trên OOS, giữ được tín hiệu:** Sharpe 0,95 với cận dưới CI trên 0, và bền với độ trễ (0,84). Đây là bằng chứng sạch nhất trong báo cáo, vì A01 không bị ảnh hưởng bởi việc đã xem OOS.
- **Quy tắc chọn tách được tín hiệu khỏi nhiễu, nhưng chưa chọn được các alpha tốt nhất.** Các ứng viên bị loại ở C1 (CI chứa 0 trên Development) có Sharpe OOS trung bình 0,17; các ứng viên bị loại ở C4 vì trùng lặp có 0,89, ngang với nhóm được chọn (0,78). Tương quan hạng giữa Sharpe Development và Sharpe OOS của 16 ứng viên là 0,43 (rank) và 0,50 (raw).
- **Các mô hình tuyến tính tốt hơn kỳ vọng.** M03 và M05 bị loại vì CI chứa 0 trên Development (Sharpe 0,29 và 0,27), nhưng đạt 1,11 và 0,97 trên OOS. Cả bốn mô hình học máy có IC t-stat từ 3,8 trở lên, cao hơn mọi alpha công thức: khả năng xếp hạng của mô hình ổn định, còn PnL của chúng thay đổi nhiều theo giai đoạn.
- **Alpha dựa trên cấu trúc nến (H10, H04) yếu hơn và nhạy với độ trễ:** H10 âm khi trễ một phiên; H04 có CI chứa 0 và âm năm 2026.
- **Alpha thanh khoản, nén biến động (H01, H06) tiếp tục không có tín hiệu**, đúng như Development.
- **Nhãn "đã xem":** các alpha chưa từng xem OOS (A01, A02, M05) đạt 0,95–1,05, không kém các alpha đã xem. Vì vậy không có dấu hiệu kết quả OOS bị thổi phồng do đã xem trước, dù nhóm không loại trừ được hoàn toàn ảnh hưởng gián tiếp.

# 8. Hạn chế

- **OOS không còn là phép thử mù.** M03/M04 đã được đánh giá trên OOS ở Report v1, H01–H10 đã từng chạy OOS trong công việc trước. Nhóm không dùng số OOS nào để chọn alpha trong v2, nhưng không loại trừ được ảnh hưởng gián tiếp; mục 7 ghi nhãn cho từng alpha.
- **Thực thi:** PnL là lý thuyết, giả định khớp ở Close t. Trễ một phiên làm Sharpe giảm mạnh (mục 5.3).
- **Chi phí:** chỉ có phí tỷ lệ turnover; chưa có tác động thị trường, phí vay short. Với phí thực tế, tín hiệu khó sinh lời ròng.
- **Thiên lệch chọn lọc:** chọn từ 16 ứng viên × 2 biến thể, và biến thể làm mượt chọn từ 15 biến thể trên cùng dữ liệu. Thiên lệch đo được là nhỏ nhưng CI trong các bảng chính chưa hiệu chỉnh cho kiểm định bội.
- **Siêu tham số:** số lá GBDT và α của Ridge được chọn trên 2019–2023 ở v1.
- **Phạm vi feature:** mô hình chưa dùng ba feature Open/High/Low; ứng viên 16 feature (M07/M08) đã khai báo trước nhưng chưa chạy kịp.
- **Đo lường:** lợi suất giá chưa gồm cổ tức.

# 9. Kết luận

Đồ án xây dựng một quy trình đánh giá tín hiệu xếp hạng lợi suất ngày theo đúng ba yêu cầu của feedback v1: danh mục long–short cân bằng, PnL close-to-close khớp chân trời dự báo, và OOS chỉ mở một lần sau khi chốt phương pháp.

Những điểm chính:
1. **Dữ liệu và chống look-ahead là phần quyết định độ tin cậy.** Nhóm phát hành phiên bản dữ liệu v2 (356 sự kiện điều chỉnh có bằng chứng) và phát hiện rằng giá điều chỉnh lùi rò rỉ thông tin split tương lai; nếu không sửa, công thức mẫu A01 cho một tín hiệu giả.
2. **Trên Development, một quy tắc chọn khai báo trước giữ lại 4 trong 16 ứng viên** (A01, H10, M04, H04). Danh mục gộp trung bình đều đạt Sharpe gross 1,67, trung tính thị trường, nhưng yếu dần theo thời gian.
3. **Trên OOS 2024–2026, danh mục gộp giữ được tín hiệu với Sharpe gross 1,20 [0,25; 2,11]**, dương cả ba năm. Công thức mẫu A01 của thầy, chưa từng chạy trên OOS, đạt 0,95 với CI trên 0.
4. **Tín hiệu có ý nghĩa thống kê nhưng chưa phải chiến lược giao dịch:** phí hòa vốn chỉ 2,5–3 bps, và trễ thực thi một phiên làm Sharpe giảm khoảng 40%. Làm mượt trọng số nâng phí hòa vốn lên gần 5 bps trên OOS, vẫn chưa đủ cho mức phí thực tế.

Hướng phát triển: đưa chi phí và độ trễ vào ngay hàm mục tiêu (ví dụ dự báo lợi suất t+2 hoặc tối ưu trọng số có phạt turnover), dùng thêm 3 feature Open/High/Low và các mô hình học máy (M03, M05 tốt hơn kỳ vọng trên OOS), và thay quy tắc chọn cứng bằng cách gộp có trọng số được ước lượng theo walk-forward.

# Phụ lục A. Tái lập

- Dữ liệu: phiên bản `data_v2_20261209` (sổ điều chỉnh `docs/Data report/market_data_audit/tables/market_data_corrections_and_exceptions.csv`, 356 sự kiện). Dựng lại bằng các script 06 → 07 → 12 → 17 trong `scripts/01_pipeline/`.
- Development: `bash scripts/run_v2_dev.sh "data_v2_20261209"` chạy script 41 → 42 → 43 → 40 → 44 → 47 → 46 (mô hình, đánh giá, quy tắc chọn, kiểm tra độ bền, hình). Turnover và chi phí: script 45 và 48.
- OOS: `python scripts/01_pipeline/49_run_oos_once.py --mode pseudo` chạy thử trên Development; `--mode oos --confirm-run-once` là lần chạy OOS duy nhất. Script dừng nếu cây git chưa sạch, dữ liệu không đúng phiên bản, hoặc kết quả OOS đã tồn tại.
- Tài liệu phương pháp đầy đủ: `docs/methodology/v2_methodology_lock_proposal.md`.
