# Báo cáo đồ án

Bản mới nhất: `projectThi_CT_04_hainn.277.pdf`. Các file `v2`, `v3` và `project01_CT_04_hainn.277.pdf` là bản đã nộp trước đó, giữ lại để đối chiếu.

| Thư mục, file | Nội dung |
|---|---|
| `Bao_cao_Project_Diabetes.tex` | File chính |
| `kieu_chung.tex` | Font, lề, tiêu đề, mục lục, khung câu hỏi. Giống hệt file cùng tên bên tiểu luận, sửa một bên thì chép sang bên kia |
| `noi_dung/` | Mỗi mục của báo cáo một file |
| `noi_dung/07_van_dap.tex` | Câu hỏi vấn đáp 39–51, cùng nội dung với Chương 9 tiểu luận |
| `hinh_anh/` | Ảnh chụp từ bản đang chạy |
| `notebook/` | Notebook tổng hợp đời đầu |

Tạo lại PDF, chạy ba lần trong thư mục này:

```sh
xelatex -interaction=nonstopmode -halt-on-error Bao_cao_Project_Diabetes.tex
```
