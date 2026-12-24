# Dữ liệu và mô hình

## Các bộ dữ liệu

| Bộ | Ai làm khảo sát | Số người | Dùng để |
|---|---|---|---|
| NHANES 2005–2018 và 2021–2023 | CDC, Hoa Kỳ | 20.988 người có đủ 4 chỉ số; thêm 15.404 người chỉ có một xét nghiệm để học | Mô hình trong chat và trang Đánh giá mô hình |
| BRFSS 2021–2023 | CDC, Hoa Kỳ | 1.272.330 | Mô hình lối sống trên trang Đánh giá mô hình |
| BRFSS 2015–2023 | CDC, Hoa Kỳ | 3.830.441 | Thử xem thêm dữ liệu có giúp không |
| UCI Early Stage | Một bệnh viện ở Sylhet, Bangladesh | 251 hồ sơ khác nhau | Mô hình triệu chứng |
| NAGALA | Một bệnh viện ở Nhật | 15.464 | Thử dự báo người sẽ mắc bệnh sau khoảng 5 năm |

Hai bộ của CDC hỏi "bác sĩ đã từng nói bạn bị tiểu đường chưa?" và lấy câu trả lời làm nhãn. Mô hình vì thế chỉ biết một hồ sơ giống người đã được chẩn đoán hay chưa. Nó không đoán được ai sẽ mắc bệnh, cũng không thay được xét nghiệm.

Chưa có dữ liệu người Việt. Bộ phù hợp nhất tìm được là WHO STEPS Việt Nam 2021, phải đăng ký với WHO mới tải được.

Cách tải và ghép từng bộ được ghi trong [luu_tru/DATA.md](luu_tru/DATA.md).

## Mô hình đang chạy trên web

| Mô hình | Kiến trúc | Đầu vào | ROC-AUC trên tập kiểm tra | F1 | Ngưỡng |
|---|---|---|---|---|---|
| NHANES rút gọn (dùng trong chat) | MLP | tuổi, BMI, đường huyết lúc đói, HbA1c; thiếu một trong hai xét nghiệm vẫn chạy | 0,956 | 0,769 | 0,29 |
| NHANES đầy đủ | CNN 1D | 15 chỉ số | 0,958 | 0,768 | 0,36 |
| BRFSS lối sống | MLP | tuổi, giới, BMI, hút thuốc, vận động | 0,764 | 0,382 | 0,5 |
| UCI triệu chứng | MLP | tuổi, giới và 14 triệu chứng | 0,923 | 0,833 | 0,5 |

Hai mô hình NHANES học từ bảy đợt khảo sát 2005–2018 và được kiểm tra trên đợt 2021–2023, tức là trên những người của giai đoạn sau. Với bản rút gọn: 29.650 người để học (14.246 người có đủ hai xét nghiệm, số còn lại có một), 3.584 để chọn mô hình, 3.158 để kiểm tra. Trong 437 người đã được chẩn đoán ở tập kiểm tra, mô hình nhận ra 350, bỏ sót 87 và báo nhầm 123.

Mô hình UCI chỉ có 51 hồ sơ để kiểm tra, nên con số 0,923 không chắc.

## So với cách đơn giản hơn

| Trên cùng tập kiểm tra 2021–2023 | 4 chỉ số | 15 chỉ số |
|---|---|---|
| Mạng nơ-ron đang dùng (MLP, CNN 1D) | 0,956 | 0,958 |
| Gradient boosting | 0,952 | 0,958 |
| Hồi quy logistic | 0,945 | 0,944 |

Mạng nơ-ron chỉ nhỉnh hơn một chút. Đường huyết và HbA1c chính là hai xét nghiệm bác sĩ dùng để chẩn đoán, có chúng rồi thì mô hình nào cũng làm tốt. Điểm cao ở đây không có nghĩa là mô hình tìm ra được bệnh còn ẩn.

## Khi người dùng thiếu một xét nghiệm

Bản cũ đòi đủ bốn chỉ số, thiếu một cái là không chạy. Mà người hỏi thường chỉ có một tờ kết quả. Bản mới học trên cả những người chỉ có một trong hai xét nghiệm, và được báo cho biết chỉ số nào đang thiếu. Mỗi tình huống có ngưỡng riêng.

| Trên tập kiểm tra | ROC-AUC mạng nơ-ron | Nhận ra người đã được chẩn đoán | Gradient boosting |
|---|---|---|---|
| Đủ cả hai xét nghiệm | 0,956 | 350/437 | 0,952 |
| Thiếu đường huyết lúc đói | 0,948 | 346/437 | 0,947 |
| Thiếu HbA1c | 0,923 | 293/437 | 0,916 |

Tập kiểm tra này đã dùng cho bản cũ, nên quyết định thay hay giữ dựa trên một phép thử khác: lần lượt để riêng từng đợt trong bảy đợt 2005–2018, học trên sáu đợt còn lại. Khi có đủ chỉ số, bản mới đạt trung bình 0,949, bản cũ 0,948, và bản mới cao hơn ở 6 trên 7 đợt. Chênh lệch nhỏ, nên kết luận đúng là "không kém bản cũ mà chạy được trong nhiều trường hợp hơn", không phải "chính xác hơn hẳn".

## Học sâu và học máy phối hợp thế nào

Mạng nơ-ron cho kết quả chính. Gradient boosting, một phương pháp học máy cổ điển học trên cùng dữ liệu, làm ý kiến thứ hai. Hai bên cùng kết luận thì chat nói bình thường. Hai bên khác nhau thì chat nói phần so sánh này chưa chắc và khuyên xét nghiệm lại.

Không lấy trung bình hai điểm, vì với bốn chỉ số, cộng lại không tốt hơn mạng nơ-ron đứng một mình. Cái có ích là chỗ hai bên bất đồng: đó là những hồ sơ khó.

| Bảy đợt, mỗi đợt để riêng một lần | Hai bên giống nhau | Hai bên khác nhau |
|---|---|---|
| Đủ hai xét nghiệm | 17.621 người, sai 6,1% | 209 người, sai 40,7% |
| Thiếu đường huyết lúc đói | 17.627 người, sai 6,4% | 203 người, sai 44,8% |
| Thiếu HbA1c | 17.465 người, sai 7,8% | 365 người, sai 47,4% |

"Sai" ở đây là mạng nơ-ron kết luận khác nhãn. Bất đồng hiếm, khoảng 1 đến 2 trên 100 người, nên tín hiệu này không làm phiền người dùng.

## Mô hình sai ở đâu: xem lại nhãn

Nhãn là "đã từng được bác sĩ nói là bị tiểu đường", không phải "đang có đường huyết cao". Hai điều này lệch nhau, và phần lớn lỗi của mô hình nằm ở chỗ lệch:

- Trong 87 người bị bỏ sót, 83 người có cả hai xét nghiệm dưới ngưỡng chẩn đoán. Có thể họ đang điều trị tốt. Khảo sát ghi họ là "có bệnh", nhưng các con số thì không còn cao.
- Trong 123 người bị báo nhầm, 97 người có ít nhất một xét nghiệm đạt ngưỡng chẩn đoán. Có thể họ mắc bệnh mà chưa ai nói. Khảo sát ghi là "không".

Vì vậy điểm số khó tăng thêm chỉ bằng cách đổi mô hình. Lấy luôn ngưỡng xét nghiệm làm luật thì F1 là 0,742, mô hình là 0,769. Trong chat, ngưỡng xét nghiệm do code đọc luôn được nói trước, mô hình chỉ bổ sung.

Theo nhóm người, ROC-AUC từ 0,921 (gốc Mexico) đến 0,989 (nhóm khác). Nhóm gốc Á đạt 0,974 nhưng chỉ có 167 người, trong đó 24 người mang nhãn bệnh, nên chưa nói được gì về người Việt.

## Thêm dữ liệu có giúp không

- NHANES: dùng 10% rồi 100% dữ liệu học, ROC-AUC tăng từ 0,939 lên 0,945. Có giúp, nhưng ít dần.
- BRFSS: tăng từ 3 lên 9 năm khảo sát, dữ liệu học gấp 4,4 lần, kết quả đứng yên ở 0,82.
- BRFSS: giữ nguyên số người, hỏi thêm 15 câu, ROC-AUC tăng từ 0,765 lên 0,822.

Thêm loại thông tin mới có ích hơn nhiều so với thêm người trả lời cùng một bộ câu hỏi.

## Dự báo mắc mới

Trên dữ liệu Nhật, mô hình có đường huyết và HbA1c đạt ROC-AUC 0,864. Trong 74 người sau này mắc bệnh, nó nhận ra 39 nhưng báo nhầm 138 người. Kết quả này dừng ở thí nghiệm, không đưa lên web.

## Học tăng cường

Learning Agent chọn một trong bốn chủ đề (tổng quan, ăn uống, vận động, theo dõi) để gợi ý hỏi tiếp. Mô hình DQN học trong một môi trường giả lập: gợi ý đúng chủ đề còn thiếu được 1 điểm, gợi ý lại chủ đề đã học bị trừ 0,25.

| Cách chọn | Điểm trung bình mỗi lượt |
|---|---|
| DQN | 2,026 |
| Luật "chọn chủ đề còn thiếu" | 2,026 |
| Chọn ngẫu nhiên | 0,932 |

DQN học được cách chọn tốt nhất nhưng không hơn một luật đơn giản, vì bài toán nhỏ. Phần này để minh họa học tăng cường, không phải bằng chứng y khoa.

## Huấn luyện lại

11 notebook trong [notebooks/training](../notebooks/training/README.md) giữ nguyên kết quả đã chạy. Mô hình trên web được tạo bằng:

```sh
python -m ml.train_nhanes_v3 --cross-cycles   # so bản mới với bản cũ trên từng đợt
python -m ml.train_nhanes_v3                  # mô hình trong chat và ý kiến thứ hai
python -m ml.train_nhanes_v2 --features 15
python -m ml.train brfss data/raw/LLCP2021.XPT data/raw/LLCP2022.XPT data/raw/LLCP2023.XPT
python -m ml.train symptoms data/raw/diabetes_data_upload.csv
python -m ml.rl
```

Kết quả nằm trong `artifacts/`, mỗi mô hình có một `report.json` ghi dữ liệu, cách chọn và mọi chỉ số.
