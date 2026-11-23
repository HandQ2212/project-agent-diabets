# T01 — Dọn dẹp trước phát hành

**Mục tiêu:** mã sạch lint, ảnh có GPS không còn được git theo dõi, có file báo cáo phát hành.
**Cỡ:** S. **Phụ thuộc:** không.

## Hiện trạng

- `IMG_7908.jpeg` ở thư mục gốc có toạ độ GPS trong EXIF.
  - File đã có trong `.gitignore` nhưng **vẫn đang được theo dõi**.
  - Ảnh **đã nằm trong lịch sử git trên GitHub ở mọi nhánh**.
- `ruff check backend ml` báo đúng 2 lỗi E741 (tên biến `l`):
  - `backend/clinical/predictive/trees.py:46`
  - `ml/risk/models.py:112`
- `ruff check --select F backend ml eval` đã sạch.
- `python -m eval.report` in báo cáo phần tất định ra stdout, kèm cổng chặn phát hành.

## Được sửa

`backend/clinical/predictive/trees.py`, `ml/risk/models.py` (chỉ đổi tên biến), `docs/RELEASE_REPORT.md` (tạo mới), chỉ mục
git của `IMG_7908.jpeg`.

## Không được sửa

Mọi file khác. Đặc biệt không đổi logic tính toán trong `trees.py` và `models.py`.

## Các bước

1. Đổi tên biến `l` cho rõ nghĩa ở 2 chỗ trên. Chỉ đổi tên, không đổi logic. Chạy lại `ruff check backend ml` để xác nhận
   sạch.
2. Bỏ ảnh khỏi git nhưng **giữ file trên máy**: `git rm --cached IMG_7908.jpeg`.
   - **Không xoá file**: đó là ảnh của người dùng.
   - **Không tự viết lại lịch sử git.** Nếu người dùng muốn gỡ hẳn khỏi GitHub (cần `git filter-repo` và force-push mọi
     nhánh, ảnh hưởng cả nhóm), chỉ ghi lệnh đề xuất vào báo cáo.
3. Sinh báo cáo: `.venv/bin/python -m eval.report > docs/RELEASE_REPORT.md`.
   - Thêm phần đầu ngắn: ngày, commit, cách sinh lại.
   - Thêm phần "Các phép đo cần LLM": **chép** số lần chạy đầu từ `eval/README.md` (đầu-cuối 66/72 lần đầu, 70/72 sau sửa; lớp
     an toàn LLM; Verifier lớp LLM). **Không chạy lại bộ mù rồi báo như lần đầu.**

## Tiêu chí hoàn thành

- `ruff check backend ml` → `All checks passed!`
- `git ls-files IMG_7908.jpeg` → rỗng; `ls IMG_7908.jpeg` → file vẫn còn.
- `pytest` toàn bộ pass (310 test hiện có). `eval.report` thoát mã 0.
- `docs/RELEASE_REPORT.md` có cổng phát hành "đạt", kèm phần LLM ghi rõ nguồn số liệu.
