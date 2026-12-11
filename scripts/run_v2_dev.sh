#!/usr/bin/env bash
# Chạy lại toàn bộ pipeline v2 trên Development theo đúng thứ tự (việc D2).
# Dùng khi có bản data mới trên Drive: giải nén vào data/processed/ rồi chạy
#     bash scripts/run_v2_dev.sh "<ngày bản data KieanTruongg thông báo>"
# Không đọc dữ liệu sau 2023-12-29: mọi script đều nạp dev_only và báo lỗi nếu gặp ngày OOS.
set -euo pipefail
export PYTHONIOENCODING=utf-8   # Windows: tránh UnicodeEncodeError khi in tiếng Việt
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
DATA_VERSION="${1:-}"

$PY scripts/01_pipeline/41_walk_forward_extended_dev.py      # Ridge + GBDT 7 lá (M03, M04)
$PY scripts/01_pipeline/42_walk_forward_rank_features_dev.py # Ridge feature rank (M05)
$PY scripts/01_pipeline/43_walk_forward_lambdarank_dev.py    # LambdaRank (M06), ~15 phút
$PY scripts/01_pipeline/40_evaluate_long_short_alphas_dev.py ${DATA_VERSION:+--data-version "$DATA_VERSION"}
$PY scripts/01_pipeline/44_select_alphas_and_combine_dev.py  # quy tắc chọn + danh mục gộp
