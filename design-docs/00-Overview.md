🚜 Hệ thống tự động hóa Outbound Sales (AI Revenue Squad)
Thay vì bắt nhân sự đi tìm từng khách hàng (cuốc đất thủ công), cỗ máy này tự động cày xới toàn bộ thị trường.

Cơ chế vận hành hệ thống: Đây chính là mô hình Multi-Agent liên kết. Nó kết nối các dòng dữ liệu với nhau thành một chuỗi xích: Quét data thô (Senses Agent) $\rightarrow$ Đọc vị cấu trúc doanh nghiệp (Profiler Agent) $\rightarrow$ Tự động dịch và viết thư kính ngữ (Keigo Copywriter) $\rightarrow$ Tự tạo Slide Proposal cá nhân hóa (Pitch Architect).

Sức mạnh khuếch đại (Đòn bẩy): Thay vì một nhân viên Sales chỉ có thể gửi 10-20 email chất lượng một ngày, "Cỗ máy cày" này có thể xử lý, phân tích chuyên sâu và gửi đi hàng trăm email cá nhân hóa chính xác theo "nỗi đau" của từng SME Nhật mỗi ngày. Con người không cần tốn sức tìm kiếm hay viết lách, chỉ xuất hiện ở bước cuối cùng để gặt hái kết quả (Chốt hợp đồng qua Zoom/Họp trực tiếp).


> **Mục lục:** [README.md](./README.md)  
> **Chi tiết kỹ thuật** (State, routing, tools): [agents/02-agent-responsibility.md](./agents/02-agent-responsibility.md)

## 🤖 ĐỘI NGŨ AI REVENUE SQUAD: CƠ CẤU & NHIỆM VỤ

Đội ngũ này được thiết kế theo mô hình chuỗi giá trị (Pipeline), Agent phía trước cung cấp "nguyên liệu" cho Agent phía sau, hoạt động độc lập và khoa học.

### 📊 Bảng tổng hợp Đội ngũ AI Sales & Marketing

| Tên Agent                                         | Vai trò chính                                                                                                                                                                                                                                                                            | Công cụ / Framework                                    | Đầu ra (Deliverable)                                                                                                                                                                          |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **0．Planner Agent**                              | Điều phối PDCA cho toàn bộ pipeline.<br> 1. Sinh strategy & tham số cho Senses / Profiler / Keigo.<br> 2. Áp dụng rollout, phản hồi KPI, đề xuất chỉnh sửa hoặc rollback.<br>3. Báo cáo run history / experiment results trên dashboard, nhận feedback và cập nhật strategy cho lần sau. | Gen AI                                                 | Strategy config + run reports. <br> Bao gồm: <br>- target segment / rollout_fraction<br>- fit threshold / nurture rules<br>- KPI metrics và outcome verdict<br>- recommendation / action plan |
| **1. Senses Agent** <br>(Quét & Phát hiện Lead)   | Tìm kiếm các SME Nhật đang có nhu cầu DX hoặc các Small SI cần đối tác công nghệ.                                                                                                                                                                                                        | Senses Batch + houjin.info/Excel (P1 free); PRONI/Saleshub (sau) | Danh sách Data khách hàng + "Pain points" cụ thể của họ.                                                                                                                                      |
| **2. Profiler Agent** <br>(Phân tích & Phân loại) | Nghiên cứu sâu về công ty mục tiêu, chấm điểm xem họ có tiềm năng hay không.                                                                                                                                                                                                             | AWS Bedrock (Claude 4.x: Sonnet 4.6 / Opus 4.8) + MCP scraper/registry | Hồ sơ chi tiết (Tech stack, tình hình tài chính, vấn đề vận hành).                                                                                                                            |
| **3. Keigo Copywriter** <br>(Soạn thảo Outbound)  | Viết email, tin nhắn tiếp cận bằng tiếng Nhật kinh doanh chuẩn mực theo từng tệp.                                                                                                                                                                                                        | Prompt Chuyên sâu + Kịch bản Free PoC                  | Thư chào hàng (Cold Mail/Pitch Mail) cá nhân hóa 100%.                                                                                                                                        |
| **4. Pitch Architect** <br>(Thiết kế Tài liệu)    | Tự động tạo khung slide proposal dựa trên thông tin thu thập được từ khách.                                                                                                                                                                                                              | Markdown to PPTX Tool / Template sẵn                   | Bộ Slide Sales 10-15 trang "đo ni đóng giày" cho riêng khách đó.                                                                                                                              |

---

## 🔄 QUY TRÌNH PHỐI HỢP KHOA HỌC (THE AGENTIC SALES FUNNEL)

Planner Agent bổ sung một lớp điều phối chiến lược trên quy trình này. Thay vì chỉ chạy tuần tự, pipeline sẽ hoạt động theo vòng lặp PDCA:

- **Plan:** Planner tạo chiến lược cho Senses/Profiler/Keigo.
- **Do:** pipeline thực thi lead scan và outbound dựa trên strategy.
- **Check:** Planner tổng hợp KPI và phản hồi từ kết quả mail / proposal.
- **Act:** Planner cập nhật threshold, rollout hoặc quay lại strategy mới.

Thay vì chạy hỗn loạn, 5 Agent này sẽ vận hành theo một quy trình tự động hóa khép kín để tối ưu hóa tỷ lệ chuyển đổi:

### Bước 1: Phát hiện cơ hội (Senses Agent)
Approach: 
- Agent này liên tục "nằm vùng" trên các nền tảng matching lớn như PRONI Aimitsu hoặc Saleshub. 

  *Ví dụ:* Ngay khi có một công ty sản xuất truyền thống đăng tin: *"Cần tìm giải pháp tối ưu hóa nhập liệu từ Fax vào Excel"*, Agent này lập tức hốt data về hệ thống.
- Crawl các doanh nghiệp thông qua các trang web.
- **Phase 1 (miễn phí):** quét **houjin.info** (kind=株式会社, ưu tiên 愛知/東京/岐阜県) + import **Excel** chuẩn bị sẵn; tự tìm homepage→email và lọc bỏ công ty không tiềm năng (pre-filter) trước khi vào Profiler. PRONI/Saleshub triển khai sau. Chi tiết: [agents/11-lead-sources.md](./agents/11-lead-sources.md).

Agent này quản lý state gồm:
- các hướng tiếp cận để get lead: có thể là 2 hướng tiếp cận bên trên hoặc các hướng khác.
- mức độ scan qua các hướng bên trên để tránh scan lại ở các lần scan sau đó.
- Tự động bổ sung các hướng tiếp cận để tăng lead.
### Bước 2: Khảo sát "bệnh án" (Profiler Agent)

Tiếp quản data từ Bước 1, Agent này tự động quét website công ty khách hàng, đọc báo cáo tài chính (nếu có), phân tích xem họ là doanh nghiệp lâu đời hay hiện đại. Nó sẽ đưa ra dự đoán: *"Doanh nghiệp này có vẻ đang dính 'Legacy System' (hệ thống cũ), phù hợp để pitch gói Simple ERP hoặc Tool Automation"*.

### Bước 3: Tấn công bằng "Kính ngữ" (Keigo Copywriter)

Dựa trên "bệnh án" của Bước 2, Agent này sẽ tự động viết một bức thư tiếp cận.

* *Điểm đặc biệt:* Thư không viết chung chung. Nó sẽ ghi rõ: *"Chúng tôi biết quý công ty đang xử lý X đơn hàng bằng Fax mỗi ngày. Chúng tôi đã có case study xử lý chính xác bài toán này cho một SME lâu đời khác (nhắc về Case Study 3 - Free PoC). Chúng tôi muốn đề xuất một bản chạy thử (PoC) miễn phí rủi ro trong 1 tuần..."*

### Bước 4: Chuẩn bị "Vũ khí" (Pitch Architect)

Nếu khách hàng phản hồi quan tâm, Agent này lập tức lôi bộ khung Slide Sales tiêu chuẩn ra. Nó tự động điền tên khách hàng, chèn logo của họ, đưa các Case Study tương ứng của Sample Co vào (VD: nếu khách làm Logistics, nó sẽ tự động đưa Case Study về LangGraph Multi-Agent vào slide chính), tạo ra một bản Proposal cá nhân hóa cao độ.

---

## 👥 VAI TRÒ CỦA CON NGƯỜI: THE ULTIMATE CLOSER (HITL)

Trong đội ngũ Sales & Marketing này, AI làm 80% các đầu việc nặng nhọc, lặp đi lặp lại và tốn thời gian. Bạn hoặc đội ngũ Core Team con người chỉ xuất hiện ở **2 điểm chạm quyết định (Chốt chặn Uy tín)**:

1. **Duyệt thư trước khi bấm gửi (Mail Approval):** Trước khi Keigo Copywriter bấm gửi email cho các bác Giám đốc SME Nhật, hệ thống sẽ bắn một thông báo qua Slack/Discord để bạn kiểm tra lại sắc thái ngôn từ xem đã chuẩn chỉnh chưa.
2. **Họp Online/Trực tiếp (The Genba Meeting):** Khi khách hàng đồng ý gặp qua Zoom hoặc tại văn phòng để xem Demo PoC, **bạn (Con người) sẽ xuất hiện**. Đây là lúc thể hiện sự chân thành, lắng nghe tinh tế và ký kết hợp đồng—điều mà AI hiện tại chưa thể thay thế trong văn hóa kinh doanh Nhật Bản.

> ⚙️ **Để chạy được ở quy mô thật (lớp "cơ bắp thực chiến"):** điểm chạm "duyệt mail" tiến hóa từ *duyệt từng cái* sang *giám sát ngoại lệ* — một **Critic Gate** tự kiểm tra fact + kính ngữ trước, con người chỉ chạm vào mail rủi ro cao ([trust & autonomy](./agents/08-trust-and-autonomy.md)). Quanh 2 điểm chạm là các lớp: **follow-up + hội thoại SDR** ([engagement](./agents/09-engagement-engine.md)), **học từ kết quả** ([learning flywheel](./agents/10-learning-flywheel.md)), và **tuân thủ + deliverability** ([compliance](./09-security-compliance.md)) — bắt buộc trước khi gửi thật ở Nhật.


---

**Tài liệu liên quan:** [README.md](./README.md) → [01-architect.md](./01-architect.md) → [agents/07-planner.md](./agents/07-planner.md) → [agents/02-agent-responsibility.md](./agents/02-agent-responsibility.md)