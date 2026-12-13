# Turnover và chi phí giao dịch (bản nháp phần báo cáo — T4)

*Dữ liệu: data_v2_20261209, Development 2005–2023 (walk-forward), gross close-to-close, không có số OOS. Nguồn số liệu: `outputs/reports/long_short_dev` (script 40, 44), `turnover_dev` (script 45), `cost_dev` (script 48).*

## 1. Phương pháp
- Danh mục long–short cân bằng: `w = (s − mean s) / Σ|·|`, gross = 1, turnover ngày `Σ|w[t] − w[t−1]|` (2,0 là thay toàn bộ sổ).
- Phí: `net[t+1] = gross[t+1] − c·10⁻⁴·turnover[t]`, c = 0, 2, 5, 10 bps trên mỗi đơn vị giá trị giao dịch (tính trên tổng Δ|w|). Phí hòa vốn = 10⁴·mean(gross)/mean(turnover), cùng định nghĩa với `breakeven_cost_bps` ở script 44.
- Biện pháp giảm turnover (script 45, lưới 15 biến thể khai báo trước): EMA score (α = 0,5/0,3/0,2/0,1), dải đệm trên w (0,25/0,5/1,0 lần trọng số trung bình), giữ vị thế k ngày (k = 2/3/5), k tranche gối nhau (k = 2/3/5), EMA 0,3 + dải đệm 0,5.
- Biến thể được chọn theo quy tắc khai báo trước: Sharpe ròng cao nhất ở 5 bps trên 2005–2023, cho từng (alpha, transform).
- Đây là đánh giá tín hiệu lý thuyết: prediction chỉ có sau Close ngày t nên không khớp lệnh được ở Close t. Chỉ có phí tỷ lệ turnover; chưa có tác động thị trường, phí vay cổ phiếu bên short, giới hạn thanh khoản.

## 2. Kết quả

**Bảng 1 — Đường cơ sở (không giảm turnover), 2005–2023.** Sharpe ròng theo mức phí.

| Alpha | Transform | Turnover/ngày | Sharpe 0 bps | 2 bps | 5 bps | 10 bps | Phí hòa vốn (bps) |
|---|---|---|---|---|---|---|---|
| A01 | rank / raw | 0,62 / 0,71 | 1,20 / 1,23 | 0,62 / 0,68 | −0,27 / −0,14 | −1,73 / −1,51 | 4,1 / 4,5 |
| A02 | rank / raw | 0,63 / 0,71 | 0,66 / 0,56 | 0,21 / 0,20 | −0,46 / −0,34 | −1,57 / −1,23 | 3,0 / 3,1 |
| M03 (Ridge) | rank / raw | 0,50 / 0,56 | 0,29 / 0,29 | −0,05 / 0,00 | −0,56 / −0,43 | −1,41 / −1,15 | 1,7 / 2,0 |
| M04 (GBDT) | rank / raw | 0,67 / 0,74 | 1,13 / 1,34 | 0,62 / 0,86 | −0,15 / 0,13 | −1,43 / −1,07 | 4,4 / 5,5 |

**Bảng 2 — Biến thể được chọn (Sharpe ròng cao nhất ở 5 bps) so với cơ sở.**

| Alpha | TF | Biến thể | Sharpe gross cơ sở → chọn | Turnover cơ sở → chọn | Hòa vốn (bps) cơ sở → chọn | Sharpe ròng 5 bps [CI95] | 10 bps |
|---|---|---|---|---|---|---|---|
| A01 | rank | EMA 0,3 + đệm 0,5 | 1,20 → 1,20 | 0,62 → 0,34 | 4,1 → 7,8 | 0,43 [−0,00; 0,85] | −0,34 |
| A01 | raw | EMA 0,3 + đệm 0,5 | 1,23 → 1,19 | 0,71 → 0,33 | 4,5 → 9,2 | 0,54 [0,15; 0,96] | −0,10 |
| A02 | rank | EMA 0,3 + đệm 0,5 | 0,66 → 0,81 | 0,63 → 0,34 | 3,0 → 7,3 | 0,26 [−0,15; 0,69] | −0,30 |
| A02 | raw | EMA α 0,1 | 0,56 → 0,59 | 0,71 → 0,22 | 3,1 → 10,7 | 0,31 [−0,11; 0,68] | 0,04 |
| M03 | rank | giữ 3 ngày | 0,29 → 0,39 | 0,50 → 0,22 | 1,7 → 5,2 | 0,02 [−0,43; 0,44] | −0,36 |
| M03 | raw | giữ 3 ngày | 0,29 → 0,41 | 0,56 → 0,25 | 2,0 → 6,5 | 0,09 [−0,37; 0,52] | −0,23 |
| M04 | rank | giữ 2 ngày | 1,13 → 0,98 | 0,67 → 0,37 | 4,4 → 6,8 | 0,26 [−0,24; 0,71] | −0,45 |
| M04 | raw | giữ 2 ngày | 1,34 → 1,14 | 0,74 → 0,42 | 5,5 → 8,3 | 0,46 [−0,04; 0,95] | −0,23 |

**Bảng 3 — Danh mục gộp C01 (trung bình đều các alpha được chọn ở script 44, chuẩn hóa gross = 1), 2005–2023.**

| Transform | Biến thể | Sharpe gross | Turnover/ngày | Phí hòa vốn (bps) | Sharpe ròng 2 / 5 / 10 bps | Sharpe ròng 5 bps [CI95] | Lợi suất ròng/năm 5 bps | Max DD ròng 5 bps |
|---|---|---|---|---|---|---|---|---|
| rank | cơ sở | 1,67 | 1,15 | 3,2 | 0,62 / −0,96 / −3,58 | −0,96 [−1,53; −0,47] | −5,3% | −1,31 |
| rank | EMA 0,3 + đệm 0,5 | 1,30 | 0,42 | 7,5 | 0,95 / 0,44 / −0,43 | 0,44 [0,02; 0,87] | 2,6% | −0,28 |
| raw | cơ sở | 1,59 | 1,14 | 3,5 | 0,68 / −0,69 / −2,98 | −0,69 [−1,19; −0,23] | −4,4% | −1,14 |
| raw | EMA 0,3 + đệm 0,5 | 1,24 | 0,40 | 8,1 | 0,94 / 0,48 / −0,29 | 0,48 [0,08; 0,90] | 3,2% | −0,21 |

Max drawdown tính trên PnL cộng dồn (đơn vị: phần của vốn với gross = 1). Biến thể EMA 0,3 + đệm 0,5 được chọn theo quy tắc khai báo trước (Sharpe ròng cao nhất ở 5 bps). Sharpe gross của C01 cơ sở khớp với script 44 (1,67 và 1,59).

**Bảng 4 — Sharpe ròng ở 5 bps theo giai đoạn con (cơ sở → biến thể chọn).**

| Alpha (TF) | 2005–2012 | 2013–2018 | 2019–2023 |
|---|---|---|---|
| A01 (raw) | 0,48 → 1,00 | −1,15 → −0,15 | −0,29 → 0,45 |
| A02 (raw) | −0,16 → 0,51 | −1,02 → −0,17 | −0,10 → 0,40 |
| M03 (raw) | −0,14 → 0,21 | −0,87 → −0,52 | −0,54 → 0,34 |
| M04 (raw) | 0,94 → 0,88 | −0,47 → 0,06 | −0,57 → 0,17 |
| C01 (rank) | 0,17 → 1,07 | −2,83 → −0,36 | −1,29 → 0,19 |
| C01 (raw) | 0,29 → 1,13 | −2,03 → −0,15 | −1,19 → 0,12 |

## 3. Nhận xét
1. Turnover ổn định theo năm (A01 raw cơ sở 0,69–0,74; C01 cơ sở 1,11–1,17 và sau làm mượt 0,38–0,45), nên chi phí kéo giảm Sharpe tương tự ở mọi năm; không có năm nào turnover tự giảm.
2. Cơ sở không sống qua phí thực tế: phí hòa vốn 1,7–5,5 bps; ở 5 bps chỉ có M04 raw còn dương (0,13, CI95 [−0,36; 0,63]).
3. Các biện pháp giảm turnover cắt 45–70% turnover mà Sharpe gross thay đổi ít (A01 và M04 mất 0–0,2; A02, M03 không giảm, chênh lệch nằm trong nhiễu). Phí hòa vốn tăng khoảng gấp đôi, lên 5–11 bps.
4. Sau giảm turnover, Sharpe ròng ở 5 bps dương cho cả 8 cấu hình (0,02–0,54) nhưng khoảng tin cậy phần lớn chứa 0; chỉ A01 raw có cận dưới CI95 > 0 (0,15). Ở 10 bps hầu hết âm.
5. Giai đoạn 2013–2018 là giai đoạn yếu nhất, và Sharpe gross của C01 cũng giảm dần theo giai đoạn (rank: 2,80 → 1,25 → 0,73), phù hợp với việc tín hiệu đảo chiều ngắn hạn yếu đi theo thời gian.
6. Danh mục gộp C01 có turnover cao (≈ 1,15, gấp ~1,6–1,9 lần A01 hoặc M04) vì gồm các alpha có turnover > 1,2 (H10, H04). Phí hòa vốn chỉ 3,2–3,5 bps và ròng âm từ 5 bps (Sharpe ròng −0,96 / −0,69, CI95 hoàn toàn âm). Sau khi áp EMA 0,3 + đệm 0,5, turnover còn 0,40–0,42, phí hòa vốn tăng lên 7,5–8,1 bps, Sharpe ròng ở 5 bps là 0,44 / 0,48 (cận dưới CI95 đều > 0) và drawdown giảm từ −1,1…−1,3 xuống −0,2…−0,3. Tuy vậy mức này tương đương A01 raw đã làm mượt (0,54) chứ không vượt rõ: gộp alpha nâng Sharpe gross (1,24–1,30 so với 1,19–1,20) nhưng chưa tạo cải thiện ròng đáng kể ở 5 bps. Ở 10 bps cả hai đều âm.
7. Giai đoạn 2013–2018 vẫn ≤ 0 ròng ở 5 bps cho C01 sau khi giảm turnover (−0,36 / −0,15), trong khi 2005–2012 là 1,07 / 1,13: độ bền theo giai đoạn của lợi suất ròng còn yếu.

## 4. Hạn chế
- Biến thể chọn và số báo cáo dùng cùng giai đoạn Development (quy tắc L5): kết quả ròng của biến thể chọn lạc quan hơn kết quả thật, đặc biệt vì chọn trong 15 biến thể.
- Chỉ phí tỷ lệ turnover; chưa có phí vay short, tác động thị trường, thanh khoản.
- Chưa mở OOS; OOS chỉ mở sau khi thầy duyệt phương pháp.

## 5. Tái lập
```
python scripts/01_pipeline/45_turnover_reduction_dev.py
python scripts/01_pipeline/45_turnover_reduction_dev.py --only-combined --out-dir outputs/reports/turnover_dev_combined
python scripts/01_pipeline/48_cost_sensitivity_dev.py
```
Kết quả đầy đủ: `outputs/reports/cost_dev/` (`cost_sensitivity.csv`, `breakeven.csv`, `turnover_by_year.csv`, `selected_variants.csv`). Script 40: commit 2624abf, data 20261209.
