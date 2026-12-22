# Kết quả: các cách tạo position trên Development 2005–2023

Danh mục C01 (A01, H10, M04, H04). Cách thử và quy tắc chọn: `ke_hoach_position.md`. Số đầy đủ: `tables/`.
Script 50 tính lại đúng C01 của báo cáo (rank 1,67; raw 1,59).

## Không làm mượt

| Cách | Sharpe | Lợi suất năm | Biến động | Sụt giảm lớn nhất | Turnover | CI 95% chênh lệch Sharpe so với P1 |
|---|---|---|---|---|---|---|
| P4 winsor_demean | 1,70 | 9,7% | 5,7% | −10,4% | 1,14 | [−0,03; 0,08] |
| P1 rank_demean (cơ sở) | 1,67 | 9,2% | 5,5% | −10,7% | 1,15 | |
| P5 winsor_split | 1,62 | 10,7% | 6,6% | −13,1% | 1,18 | [−0,27; 0,16] |
| P8 rank_invvol | 1,61 | 7,9% | 4,9% | −9,7% | 1,15 | [−0,15; 0,04] |
| P9 split_invvol | 1,61 | 9,6% | 6,0% | −10,3% | 1,19 | [−0,28; 0,16] |
| P6 tail20 | 1,60 | 9,0% | 5,6% | −11,5% | 1,20 | [−0,12; −0,01] |
| P2 raw_demean | 1,59 | 10,0% | 6,3% | −9,4% | 1,14 | [−0,31; 0,13] |
| P7 tail10 | 1,53 | 9,5% | 6,2% | −12,4% | 1,25 | [−0,25; −0,03] |
| P3 raw_split | 1,49 | 11,1% | 7,5% | −14,0% | 1,19 | [−0,51; 0,13] |

## Áp quy tắc chọn

- **Tăng hiệu quả:** P4 đứng đầu nhưng chỉ hơn P1 0,03 và khoảng tin cậy chứa 0. Giữ P1.
- **Giảm turnover (Sharpe ròng ở 5 bps, có làm mượt):** P3 đạt 0,55, P5 đạt 0,55, P1 đạt 0,44. Chênh lệch P3 so với P1 có khoảng tin cậy [−0,11; 0,34], chứa 0. Giữ P1 có làm mượt.

## Nhận xét

- Cân riêng hai chân làm lợi suất tăng như ví dụ của giảng viên (raw: 10,0% lên 11,1%), nhưng biến động tăng nhiều hơn (6,3% lên 7,5%), nên Sharpe giảm từ 1,59 xuống 1,49.
- Các cách giữ độ lớn của score dễ dồn vào vài mã: ở P3, có ngày một mã chiếm 17% tổng giá trị vị thế của C01, còn ở P1 mức cao nhất là 0,5%.
- Tác dụng khác nhau theo alpha. Với M04, P3 tăng Sharpe từ 1,13 (P1) lên 1,41. Với H10, P3 giảm từ 1,19 xuống 0,76. Đây là quan sát sau khi xem kết quả, không dùng để chọn.
- Chỉ giữ hai đầu bảng xếp hạng (P6, P7) kém P1, khoảng tin cậy nằm dưới 0: phần giữa bảng vẫn góp vào việc giảm rủi ro.
- Làm mượt giảm turnover từ khoảng 1,15 xuống 0,42 và đưa phí hòa vốn của P1 từ 3,2 lên 7,5 bps. Chọn có làm mượt hay không ảnh hưởng tới kết quả sau phí nhiều hơn chọn giữa chín cách.
