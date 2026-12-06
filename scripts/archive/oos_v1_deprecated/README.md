# OOS v1 – đã ngừng sử dụng (không chạy lại)

Các script trong thư mục này đọc dữ liệu Out-of-Sample (2024-01-02 → 2026-10-30) và đã được chạy ở Report v1:

| Script | Nội dung |
|---|---|
| `28_run_oos_evaluation.py` | Rank IC OOS của Ridge/GBDT |
| `30_run_oos_backtest_slice.py` | Backtest Top-20 Open→Close trên một lát OOS |
| `31_run_oos_backtest_primary.py` | Backtest Top-20 Open→Close trên toàn bộ OOS chính |
| `32_build_reconciliation_table.py` | Bảng đối chiếu vị thế OOS |
| `33_generate_report_figures.py` | Biểu đồ báo cáo OOS |

Theo feedback v1 của giảng viên (mục 2.1 và 3):

- Phần OOS đã bị xem khi phương pháp chưa chốt, nên **không còn là blind test độc lập**.
- Từ checkpoint v2, mọi thử nghiệm, lựa chọn và tinh chỉnh alpha **chỉ dùng development data (≤ 2023-12-29)**.
- **Không chạy lại** các script này và không mở OOS cho alpha mới. OOS chỉ được mở ở bước cuối, sau khi nhóm và
  giảng viên đã thống nhất, chốt toàn bộ phương pháp và quy tắc đánh giá.

Các script được giữ lại chỉ để truy vết số liệu trong Report v1.
