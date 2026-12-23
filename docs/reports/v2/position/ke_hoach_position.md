# Kế hoạch: chuyển score thành position (finalizing position)

Ngày ghi: 22/12/2026. File này được commit trước khi chạy script 50, nên các cách thử và quy tắc chọn có trước kết quả.

## 1. Phạm vi

- Bốn alpha giữ nguyên theo yêu cầu của giảng viên: A01, H10, M04, H04. Danh mục C01 vẫn là trung bình đều của bốn sổ, chuẩn hóa lại gross = 1.
- Chỉ dùng Development, walk-forward 2005–2023. Script không đọc dữ liệu sau 29/12/2023.
- Việc chạy OOS cho cách được chọn chờ ý kiến giảng viên. Nếu không có ý kiến, báo cáo chỉ nêu kết quả Development cho phần này.

## 2. Những gì đã biết trước khi ghi kế hoạch

- Kết quả Development của P1, P2 và của cách làm mượt EMA 0,3 + dải đệm 0,5 đã có từ trước.
- Kết quả OOS của P1 và P2 (có và không làm mượt) đã xem ngày 18/12/2026. Vì vậy lựa chọn ở đây không hoàn toàn độc lập với OOS, và báo cáo phải nói rõ điều này.
- P3 đến P9 chưa được chạy trên dữ liệu của nhóm. Riêng P3 đã có kết quả của giảng viên trên S&P 500 với đảo chiều 5 ngày.

## 3. Các cách tạo position

Áp cùng một cách cho cả bốn alpha. Gọi x là score trừ điểm trung tính: 0 với A01, H10, H04 và 0,5 với M04 (nhãn huấn luyện là rank trong [0, 1]).
"Cân hai chân" nghĩa là chia chân long cho tổng của nó, chia chân short cho tổng của nó, mỗi chân được 0,5. Thiếu một chân thì ngày đó không giữ vị thế.

| Mã | Tên | Cách tính |
|---|---|---|
| P1 | rank_demean | rank theo ngày, trừ trung bình, chia tổng trị tuyệt đối (cách đang dùng, là cơ sở) |
| P2 | raw_demean | như P1 nhưng trên score gốc (công thức trong feedback v1) |
| P3 | raw_split | giữ dấu của x, cân hai chân (ví dụ của giảng viên) |
| P4 | winsor_demean | chặn score ở phân vị 5% và 95% trong ngày, rồi như P2 |
| P5 | winsor_split | chặn trị tuyệt đối của x ở phân vị 95% trong ngày, rồi như P3 |
| P6 | tail20 | chỉ giữ 20% mã đầu và 20% mã cuối theo rank, trọng số đều |
| P7 | tail10 | như P6 với 10% |
| P8 | rank_invvol | (rank trừ trung bình) chia độ biến động, cân hai chân |
| P9 | split_invvol | x chia độ biến động, cân hai chân |

Độ biến động là độ lệch chuẩn 60 phiên của lợi suất ngày, tính đến hết phiên t, cần ít nhất 40 quan sát. Trong mỗi ngày, giá trị dưới phân vị 5% được nâng lên phân vị 5%, giá trị thiếu được thay bằng trung vị của ngày.

Mỗi cách chạy hai bản: không làm mượt, và làm mượt EMA 0,3 + dải đệm 0,5 (tham số đã chốt từ trước, không dò lại). Tổng cộng 18 biến thể của C01.

## 4. Quy tắc chọn

Hai mục tiêu theo hướng dẫn của giảng viên, xét trên C01, 2005–2023:

1. **Tăng hiệu quả:** trong 9 bản không làm mượt, lấy bản có Sharpe gross cao nhất. So với P1 không làm mượt.
2. **Giảm turnover:** trong cả 18 bản, lấy bản có Sharpe ròng cao nhất ở mức phí c = 5 bps trên mỗi đơn vị giá trị giao dịch (bằng mức trong notebook của giảng viên). So với P1 có làm mượt.

Bản được lấy phải có Sharpe dương ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023. Nó chỉ thay cách cơ sở nếu cận dưới khoảng tin cậy 95% của chênh lệch Sharpe (bootstrap theo khối 20 phiên, ghép cặp theo ngày, 2.000 lần) lớn hơn 0. Nếu không, giữ cách cơ sở và báo là chưa thấy khác biệt rõ.

Position cuối cùng là kết quả của mục tiêu 1, trừ khi giảng viên muốn tiêu chí khác. Kết quả của mục tiêu 2 được báo kèm.

Báo đủ 18 biến thể: Sharpe, lợi suất năm, độ biến động, sụt giảm lớn nhất, turnover, Sharpe ròng ở 2, 5, 10 bps, phí hòa vốn, trọng số lớn nhất của một mã. Kết quả từng alpha đơn được báo để giải thích, không dùng để chọn.

Không thêm cách thử hoặc đổi quy tắc sau khi xem kết quả. Nếu buộc phải đổi, ghi rõ lý do và thời điểm vào file này.
