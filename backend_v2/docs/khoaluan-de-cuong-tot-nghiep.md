# Đề cương Khóa luận Tốt nghiệp

**TRƯỜNG ĐẠI HỌC LÂM NGHIỆP**
**KHOA CƠ ĐIỆN & CÔNG TRÌNH**

| | |
|---|---|
| **Đề tài** | Xây dựng Hệ thống Trợ lý Học Ngoại ngữ trên Thiết bị Di động dựa trên Mô hình Ngôn ngữ Lớn (LLM) |
| **Giảng viên hướng dẫn** | ThS. Mai Hà An |
| **Sinh viên thực hiện** | Mai Thành Đạt |
| **Mã sinh viên** | 2274801040199 |
| **Lớp** | K67-HTTT |
| **Khóa** | 2022-2026 |
| **Thời gian** | Hà Nội, Tháng 1/2026 |

---

## 1. Tên khóa luận tốt nghiệp

**XÂY DỰNG HỆ THỐNG TRỢ LÝ HỌC NGOẠI NGỮ TRÊN THIẾT BỊ DI ĐỘNG DỰA TRÊN MÔ HÌNH NGÔN NGỮ LỚN (LLM)**

## 2. Thông tin sinh viên

- **Họ và tên:** Mai Thành Đạt
- **Mã sinh viên:** 2274801040199
- **Lớp:** K67-HTTT
- **Khóa:** K67

## 3. Giáo viên hướng dẫn

ThS. Mai Hà An

## 4. Thời gian và Địa điểm thực tập làm KL/CĐTN

- **Địa điểm:** Trường Đại học Lâm Nghiệp, Khoa Cơ Điện và Công Trình.
- **Thời gian:** Từ tháng 1 năm 2026 đến tháng 5 năm 2026, tổng thời gian thực hiện khoảng 4-5 tháng, bao gồm các giai đoạn khảo sát, phân tích, lập trình, kiểm thử và hoàn thiện.

---

## 5. MỤC TIÊU NGHIÊN CỨU

### 5.1. Lý do chọn đề tài và sự cần thiết của đề tài

Nhu cầu học và sử dụng ngoại ngữ trên thiết bị di động ngày càng tăng. Tuy nhiên, nhiều công cụ chatbot hiện nay mang tính đa dụng nên phản hồi dễ lan man, người dùng phải tự viết prompt/thiết lập dài để hệ thống trả lời đúng mục tiêu học tập. Đồng thời, việc thiếu cơ chế quản lý ngữ cảnh học và lưu lịch sử theo từng người dùng làm giảm hiệu quả ôn luyện và tái sử dụng nội dung.

Vì vậy, đề tài hướng tới xây dựng hệ thống trợ lý học ngoại ngữ trên thiết bị di động theo kiến trúc client–server (Flutter, Web API Python, PostgreSQL), trong đó người dùng chọn ngữ cảnh (template) có sẵn hoặc tùy chỉnh, lưu và tái sử dụng ngữ cảnh cho các phiên chat; hệ thống tích hợp mô-đun LLM để tạo phản hồi phù hợp với ngữ cảnh học và ngôn ngữ người dùng lựa chọn.

### 5.2. Mục tiêu chung

Xây dựng hệ thống trợ lý học ngoại ngữ trên thiết bị di động bằng Flutter (Dart), hoạt động theo kiến trúc client–server với Web API backend bằng Python và cơ sở dữ liệu quan hệ PostgreSQL nhằm quản lý người dùng, ngữ cảnh (template), phiên hội thoại và lịch sử tương tác.

Hệ thống cho phép người dùng lựa chọn ngôn ngữ phản hồi (hỗ trợ **tối thiểu 10 ngôn ngữ phổ biến** trong phạm vi khóa luận và có thể mở rộng thêm theo cấu hình hệ thống) và ngữ cảnh học cho từng phiên chat, đồng thời hỗ trợ tương tác văn bản và giọng nói (STT bằng Whisper, TTS bằng gTTS).

Thành phần mô hình ngôn ngữ lớn (LLM) được tích hợp như mô-đun suy luận có thể thay thế, đảm bảo phản hồi bám đúng ngữ cảnh/template của phiên chat và đúng ngôn ngữ người dùng lựa chọn; từ đó tạo nền tảng để kiểm thử và đánh giá chất lượng hệ thống trong phạm vi khóa luận.

### 5.3. Mục tiêu cụ thể

**Khảo sát và phân tích yêu cầu**
- Khảo sát nhu cầu sử dụng trợ lý hỗ trợ ngôn ngữ trên thiết bị di động và các tình huống sử dụng phổ biến.
- Xác định yêu cầu lựa chọn ngôn ngữ phản hồi (tối thiểu 10 ngôn ngữ phổ biến trong phạm vi khóa luận) và yêu cầu sử dụng ngữ cảnh (template) khi tương tác.
- Xác định các yêu cầu chức năng và phi chức năng của hệ thống trong phạm vi khóa luận.

**Đặc tả bài toán và xây dựng tài liệu yêu cầu (SRS)**
- Đặc tả luồng xử lý phiên chat theo ngữ cảnh (template): tạo phiên (session), duy trì lịch sử hội thoại, và cơ chế phản hồi theo ràng buộc ngôn ngữ phản hồi và ngữ cảnh/template của phiên chat.
- Đặc tả quy tắc xử lý trường hợp câu hỏi nằm ngoài phạm vi hỗ trợ ngôn ngữ của ngữ cảnh đã chọn (từ chối/định hướng lại phù hợp).
- Đặc tả chức năng **quản lý ngữ cảnh/template**: hệ thống cung cấp **ngữ cảnh có sẵn**, cho phép người dùng **tùy chỉnh, lưu và tái sử dụng** ngữ cảnh theo từng tài khoản.

**Thiết kế kiến trúc hệ thống**
- Thiết kế kiến trúc tổng thể: Ứng dụng Flutter → Web API (Python) → PostgreSQL.
- Thiết kế luồng xử lý cho phiên chat theo ngữ cảnh/chủ đề: tạo phiên (session) theo ngữ cảnh đã chọn, duy trì lịch sử hội thoại, và đảm bảo phản hồi theo **ngôn ngữ phản hồi do người dùng lựa chọn** và **đúng ngữ cảnh/chủ đề** của phiên chat; xử lý trường hợp yêu cầu ngoài phạm vi ngữ cảnh bằng cơ chế từ chối/định hướng lại phù hợp.
- Thiết kế mô-đun tích hợp AI theo hướng có thể thay thế/mở rộng, ưu tiên chạy **Local LLM (Ollama)** và có thể mở rộng tích hợp mô hình/dịch vụ khác khi cần.

**Thiết kế cơ sở dữ liệu PostgreSQL**
- Thiết kế mô hình dữ liệu phục vụ tối thiểu: người dùng (users), ngữ cảnh/template (templates), phiên hội thoại (sessions), tin nhắn (messages), và nhật ký sử dụng (logs) nếu áp dụng.
- Thiết kế cấu trúc lưu trữ **ngữ cảnh hệ thống** và **ngữ cảnh người dùng** (tùy chỉnh), đảm bảo người dùng có thể lưu và tái sử dụng ngữ cảnh theo tài khoản.
- Xây dựng quy tắc lưu trữ và truy xuất lịch sử hội thoại nhằm phục vụ quản lý phiên chat và đảm bảo phản hồi theo ngữ cảnh.

**Xây dựng Web API backend bằng Python**
- Xây dựng các API quản lý tài khoản, ngữ cảnh/template, phiên chat và lịch sử hội thoại.
- Xây dựng lớp điều phối AI: tiếp nhận yêu cầu gồm nội dung người dùng + ngôn ngữ phản hồi + ngữ cảnh/template; gọi mô-đun LLM và trả kết quả theo đúng ngôn ngữ và ngữ cảnh/template.
- Áp dụng cơ chế bảo mật cơ bản cho API (xác thực/ủy quyền) nhằm đảm bảo an toàn khi giao tiếp client–server.

**Phát triển ứng dụng di động bằng Flutter (Dart)**
- Xây dựng giao diện màn hình chính (chọn nhanh ngữ cảnh) và giao diện chat theo ngữ cảnh đã chọn.
- Cung cấp chức năng lựa chọn ngôn ngữ phản hồi và thiết lập ngữ cảnh/template tương ứng cho từng phiên chat; hỗ trợ nhập bằng giọng nói và nghe phản hồi (STT/TTS).
- Hoàn thiện trải nghiệm UI/UX, đảm bảo thao tác đơn giản, trực quan và nhất quán.

**Kiểm thử và đánh giá**
- Kiểm thử chức năng và kiểm thử tích hợp giữa ứng dụng Flutter và Web API.
- Xây dựng bộ câu kiểm thử theo từng ngữ cảnh/template và tiêu chí đánh giá: phản hồi đúng ngôn ngữ đã chọn, bám đúng mục tiêu hỗ trợ ngôn ngữ của ngữ cảnh/template (rubric đạt/không đạt hoặc thang điểm).
- Ghi nhận và phân tích một số chỉ số kỹ thuật phù hợp (ví dụ: độ trễ phản hồi, tính ổn định khi sử dụng).

**Hoàn thiện báo cáo và định hướng phát triển**
- Hoàn thiện sản phẩm, tài liệu và báo cáo khóa luận.
- Đề xuất hướng phát triển: mở rộng thêm ngôn ngữ, bổ sung thêm ngữ cảnh hỗ trợ ngôn ngữ, tối ưu hiệu năng và nâng cao chất lượng trải nghiệm người dùng.

---

## 6. ĐỐI TƯỢNG VÀ PHẠM VI NGHIÊN CỨU

### 6.1. Đối tượng nghiên cứu

- **Đối tượng nghiên cứu:** HỆ THỐNG TRỢ LÝ HỌC NGOẠI NGỮ TRÊN THIẾT BỊ DI ĐỘNG DỰA TRÊN MÔ HÌNH NGÔN NGỮ LỚN (LLM)
- **Nội dung trọng tâm nghiên cứu:** cơ chế trợ lý phản hồi theo ngôn ngữ do người dùng lựa chọn và theo ngữ cảnh (template) của từng phiên chat; ngữ cảnh (template) được hệ thống cung cấp sẵn và/hoặc cho phép người dùng tùy chỉnh, lưu và tái sử dụng (ví dụ: dịch thuật, luyện hội thoại, chuyên gia ngữ pháp, luyện phát âm, xây dựng từ vựng, góp ý bài viết…).
- **Đối tượng sử dụng/khai thác hệ thống:** người học ngoại ngữ và người dùng có nhu cầu hỗ trợ ngôn ngữ trong học tập, giao tiếp và công việc.

### 6.2. Phạm vi nghiên cứu

Đề tài được thực hiện trong phạm vi phát triển một hệ thống theo mô hình **client–server**, bao gồm ứng dụng di động, Web API backend và cơ sở dữ liệu.

#### 6.2.1. Phạm vi chức năng

Ứng dụng tập trung vào các chức năng chính sau:

**Quản lý tài khoản người dùng**
- Đăng ký, đăng nhập, đăng xuất.
- Quản lý thông tin cơ bản người dùng.

**Quản lý ngữ cảnh (template) và thiết lập phiên chat**
- Màn hình chính cung cấp các lựa chọn **ngữ cảnh hỗ trợ ngôn ngữ** (bắt đầu nhanh).
- Tạo phiên chat theo ngữ cảnh đã chọn; cho phép thay đổi ngữ cảnh bằng cách tạo phiên mới.
- Hệ thống cung cấp **ngữ cảnh có sẵn** (ngữ cảnh chuyên sâu do hệ thống xây dựng); người dùng có thể **chọn và tùy chỉnh** theo nhu cầu.
- Cho phép người dùng **lưu ngữ cảnh đã tùy chỉnh** và **tái sử dụng** cho các phiên chat sau.

**Chọn ngôn ngữ phản hồi**
- Người dùng chọn ngôn ngữ phản hồi của trợ lý trước hoặc trong khi chat.
- Hệ thống đảm bảo phản hồi đúng **ngôn ngữ phản hồi** đã chọn và bám đúng **ngữ cảnh (template)** của phiên chat.

**Tương tác chat hỗ trợ ngôn ngữ**
- Gửi câu hỏi/tin nhắn và nhận phản hồi từ trợ lý trong phạm vi hỗ trợ ngôn ngữ.
- Xử lý tình huống người dùng hỏi lệch mục tiêu của ngữ cảnh (template): từ chối/định hướng lại phù hợp.

**Quản lý lịch sử hội thoại**
- Xem danh sách các phiên chat (sessions).
- Xem chi tiết tin nhắn trong một phiên chat (messages).

**Hỗ trợ giọng nói**
- Nhập liệu bằng giọng nói (STT) và/hoặc phát âm phản hồi (TTS).

#### 6.2.2. Phạm vi dữ liệu

Dữ liệu người dùng và vận hành hệ thống được lưu trữ trong **PostgreSQL**, bao gồm tối thiểu:
- Thông tin tài khoản người dùng (`users`).
- Danh mục ngữ cảnh/template (`templates`).
- Thông tin phiên hội thoại (`sessions`).
- Nội dung tin nhắn hội thoại (`messages`).
- Lưu **ngữ cảnh hệ thống** và **ngữ cảnh người dùng** (tùy chỉnh) để phục vụ chọn nhanh và tái sử dụng.
- Nhật ký sử dụng/hệ thống (`logs`) nếu áp dụng (phục vụ đánh giá và phân tích).

#### 6.2.3. Phạm vi công nghệ và công cụ

- **Ứng dụng di động:** Flutter (Dart), phát triển trên **Visual Studio Code**.
- **Backend Web API:** Python (triển khai theo mô hình RESTful).
- **Cơ sở dữ liệu:** PostgreSQL.
- **Tích hợp AI (dịch vụ/mô hình sử dụng trong phạm vi khóa luận):**
  - **LLM (Trí tuệ hội thoại):**
    - **Local LLM:** Ollama (mô-đun suy luận chính, tạo phản hồi theo ngôn ngữ phản hồi do người dùng lựa chọn và ngữ cảnh (template) của phiên chat).
    - **Cloud LLM:** Gemini (mô-đun dự phòng theo cấu hình hệ thống hoặc khi cần nâng cao chất lượng/độ ổn định).
  - **STT (Speech-to-Text):** Whisper chuyển giọng nói thành văn bản.
  - **TTS:** **gTTS (Google Text-to-Speech)** – tích hợp chức năng giọng nói; **ElevenLabs** là phương án bổ sung để nâng cao chất lượng giọng đọc khi đủ điều kiện.
- **Công cụ hỗ trợ:** Git/GitHub (quản lý phiên bản), Postman (kiểm thử API), Docker (nếu áp dụng triển khai môi trường).

#### 6.2.4. Phạm vi không gian và thời gian

**Phạm vi không gian**
- Ứng dụng được triển khai và thử nghiệm trong môi trường **thiết bị di động** (Android/iOS) phục vụ mục tiêu học tập và đánh giá trong phạm vi khóa luận.
- Backend Web API và cơ sở dữ liệu được triển khai trong môi trường **máy cá nhân hoặc máy chủ thử nghiệm** (local/server) phục vụ chạy thử, kiểm thử và trình diễn sản phẩm.

**Phạm vi thời gian**
- Thời gian thực hiện khóa luận dự kiến: **từ tháng 01/2026 đến hết tháng 05/2026**.

### 6.3. Các nội dung không thực hiện trong phạm vi khóa luận (giới hạn phạm vi)

Để đảm bảo tính khả thi trong thời gian thực hiện, đề tài **không** tập trung vào các nội dung sau:

- Không tập trung vào huấn luyện/đào tạo mô hình AI nền tảng; mô hình ngôn ngữ lớn (LLM) được tích hợp như mô-đun suy luận trong hệ thống.
- Hệ thống không phát triển theo hướng chatbot tư vấn chuyên môn đa lĩnh vực; hệ thống chỉ thực hiện các tác vụ liên quan đến ngôn ngữ học ngoại ngữ (dịch, giải thích ngữ pháp, từ vựng, luyện hội thoại/viết, luyện phát âm), dù nội dung câu hỏi có thể thuộc nhiều chủ đề đời sống.
- Không triển khai tính năng thanh toán, thương mại điện tử hoặc các nghiệp vụ ngoài mục tiêu hỗ trợ ngôn ngữ.
- Các tính năng nâng cao như streaming theo thời gian thực, vector memory/RAG, phân tích phát âm nâng cao… được xem là **hướng phát triển**, chỉ thực hiện khi đủ thời gian và điều kiện.

---

## 7. PHƯƠNG PHÁP NGHIÊN CỨU

### 7.1. Phương pháp thu thập thông tin và khảo sát

- Thu thập tài liệu liên quan đến trợ lý học ngoại ngữ trên thiết bị di động, kiến trúc client–server, và các kỹ thuật tích hợp LLM/STT/TTS.
- Khảo sát nhu cầu người dùng.
- Tham khảo các ứng dụng trợ lý ảo hiện có để rút ra ưu/nhược điểm, từ đó định hướng phạm vi chức năng phù hợp cho khóa luận.

### 7.2. Phương pháp phân tích và thiết kế hệ thống

- Phân tích yêu cầu hệ thống, xác định yêu cầu chức năng và phi chức năng; xây dựng tài liệu đặc tả yêu cầu (SRS).
- Mô hình hóa hệ thống bằng các sơ đồ phù hợp (Use Case, sơ đồ luồng xử lý/Activity, sơ đồ kiến trúc…).
- Thiết kế cơ chế phản hồi theo ngôn ngữ người dùng lựa chọn và ngữ cảnh (template) của phiên chat; trường hợp câu hỏi lệch mục tiêu của ngữ cảnh (template) thì hệ thống từ chối/định hướng lại phù hợp.

### 7.3. Phương pháp kế thừa và tổng hợp tài liệu

- Kế thừa các kiến thức nền tảng về lập trình di động, phát triển ứng dụng bằng Flutter/Dart, xây dựng Web API bằng Python và thiết kế cơ sở dữ liệu quan hệ PostgreSQL.
- Kế thừa tài liệu hướng dẫn/đặc tả của các thư viện và mô hình AI sử dụng trong đề tài (Ollama, Gemini; Whisper/gTTS nếu áp dụng).
- Tổng hợp, chọn lọc và hệ thống hóa tài liệu để xây dựng nền tảng lý thuyết và định hướng triển khai phù hợp với phạm vi khóa luận.

### 7.4. Phương pháp thực nghiệm, kiểm thử và đánh giá

- Đánh giá theo các tiêu chí: phản hồi đúng ngôn ngữ người dùng lựa chọn, bám đúng ngữ cảnh (template); ghi nhận độ trễ phản hồi và mức ổn định trong quá trình sử dụng (nếu đo lường).

---

## 8. Dự kiến kế hoạch học tập/thực hiện khóa luận (01/2026 – 05/2026)

| STT | Nội dung | Thời gian thực hiện | Ghi chú |
| :---: | :--- | :---: | :--- |
| 1 | Xây dựng và hoàn thiện đề cương khóa luận | Tháng 01/2026 | |
| 2 | Tìm kiếm, tổng hợp tài liệu; khảo sát yêu cầu; xây dựng SRS (đặc tả), chốt ngôn ngữ phản hồi và ngữ cảnh/chủ đề hỗ trợ ngôn ngữ; chốt phạm vi chức năng | Tháng 01/2026 | |
| 3 | Viết Chương 1: Tổng quan đề tài, cơ sở lý thuyết liên quan | Tháng 02/2026 | |
| 4 | Viết Chương 2–3: Phân tích yêu cầu; thiết kế hệ thống (kiến trúc), thiết kế CSDL PostgreSQL, thiết kế API và UI/UX | Tháng 03/2026 | |
| 5 | Triển khai hệ thống: Backend Python + PostgreSQL; ứng dụng Flutter; tích hợp AI (Ollama/Gemini); xây dựng chức năng chính và lưu lịch sử hội thoại | Tháng 04/2026 | ElevenLabs là phương án bổ sung |
| 6 | Kiểm thử, đánh giá (đúng ngôn ngữ phản hồi và đúng ngữ cảnh (template); hoàn thiện Chương 4 và hoàn thiện luận văn, in & nộp quyển | Tháng 05/2026 | |
| 7 | Chuẩn bị demo/slide và bảo vệ luận văn | Theo lịch của Khoa | |

---

## 9. Dự kiến kết cấu của khóa luận tốt nghiệp

- **Chương I: Tổng quan đề tài**
  Trình bày lý do chọn đề tài, mục tiêu, đối tượng và phạm vi nghiên cứu, phương pháp nghiên cứu, và tổng quan hướng tiếp cận trợ lý ảo hỗ trợ ngôn ngữ.

- **Chương II: Cơ sở lý thuyết và phân tích yêu cầu hệ thống**
  Trình bày các kiến thức nền tảng liên quan (trợ lý ảo AI, đa ngôn ngữ, mô hình client–server, Flutter/Dart, Web API Python, PostgreSQL), đồng thời phân tích yêu cầu chức năng/phi chức năng, các ngữ cảnh hỗ trợ ngôn ngữ và luồng nghiệp vụ chính.

- **Chương III: Thiết kế hệ thống**
  Thiết kế kiến trúc tổng thể (Flutter → Python Web API → PostgreSQL), thiết kế cơ sở dữ liệu, thiết kế API, thiết kế giao diện và mô tả cơ chế tích hợp AI (Ollama/Gemini; gTTS và ElevenLabs là phương án bổ sung nếu triển khai giọng nói).

- **Chương IV: Xây dựng, kiểm thử và đánh giá hệ thống**
  Trình bày quá trình triển khai hệ thống, các chức năng chính, kiểm thử, đánh giá kết quả (độ phù hợp ngôn ngữ phản hồi và ngữ cảnh hỗ trợ ngôn ngữ), và thảo luận ưu/nhược điểm.

- **Kết luận và hướng phát triển**
  Tổng kết kết quả đạt được, hạn chế và đề xuất hướng phát triển (mở rộng ngôn ngữ, mở rộng ngữ cảnh, tối ưu hiệu năng, nâng cấp giọng nói…).

- **Tài liệu tham khảo**
- **Phụ lục** (nếu có: bảng test, tài liệu API, hình ảnh giao diện, hướng dẫn cài đặt…)

---

*Hà Nội, ngày    tháng    năm 2026*

| CHỦ NHIỆM KHOA | GIÁO VIÊN HƯỚNG DẪN | NGƯỜI LÀM ĐỀ CƯƠNG |
| :---: | :---: | :---: |
| | ThS. Mai Hà An | Mai Thành Đạt |
