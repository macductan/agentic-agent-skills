---
name: local-problem-workflow
description: >-
  [Local] Quy trình chuẩn hóa để tìm hiểu, phân tích, lập kế hoạch và thực thi vấn đề theo 4 bước
  (`grill_me_spec.md` -> `swarm_research.md` -> `implementation_plan.md`), hỗ trợ cả
  Chế độ Tương tác (tạm dừng `/compact` sau Bước 4 để chạy `/goal`) lẫn Chế độ Tự động
  (Autonomous / Orchestrated Mode — chạy trọn gói 1 conversation không dừng hỏi khi được
  Main Orchestrator gọi hoặc người dùng yêu cầu), đồng bộ 3 chuẩn kỹ thuật: Design Patterns thực dụng,
  chuyển hóa luồng AI lặp lại trong hệ thống thành `/run-workflow`, và 7 tiêu chí thư viện ngoài.
---

# Local Problem Workflow (Discovery -> Research -> Plan / Autonomous Execution)

Quy trình điều phối chuẩn cho 1 bài toán hoặc 1 Phần/Task cụ thể, hỗ trợ linh hoạt 2 chế độ vận hành:
1. **Chế độ Tương tác (Standalone mặc định khi yêu cầu mới còn mở):** Hỏi cấu hình Bước 1 -> `/grill-me` (tùy chọn) -> `/swarm` Research (tùy chọn) -> `/local-plan-orchestrator`, rồi dừng tại checkpoint `/compact` duy nhất sau Bước 4.
2. **Chế độ Tự động (`Autonomous / Orchestrated Mode`):** Kích hoạt khi được gọi từ **Main Orchestrator** của `/local-system-audit-refactor` (hoặc Task Worker thực thi 1 Part/Task) hoặc khi người dùng yêu cầu chạy trọn gói tự động trong **1 conversation duy nhất** — tự động bỏ qua Bước 1 & `/grill-me` (nếu brief đã rõ), bỏ điểm dừng `/compact`, chuyển thẳng sang thực thi theo `/local-plan-orchestrator` và **chỉ dừng khi chạm Stop / Confirmation Gates**.

## Bước 0: Kiểm Tra Trạng Thái, Chế Độ Chạy & Resume

Trước khi bắt đầu (hoặc khi resume phiên bị gián đoạn):
1. Xác định chế độ chạy:
   - Nếu đang chạy dưới quyền điều phối của **Main Orchestrator** (`/local-system-audit-refactor`) hoặc brief/người dùng đã khóa rõ phạm vi & yêu cầu chạy tự động trong 1 conversation -> bật **Chế độ Tự động**.
   - Ngược lại -> chạy **Chế độ Tương tác**.
2. Kiểm tra các artifact đã tồn tại trong `<Artifact Directory Path>` và `swarm{action:"status"}` (nếu swarm đang mở):
   - `grill_me_spec.md` (đầu ra Bước 2)
   - `swarm_research.md` (đầu ra Bước 3)
   - `implementation_plan.md` (đầu ra Bước 4)
3. Nếu đã có artifact từ bước trước (hoặc người dùng chỉ rõ bước tiếp theo): đọc lại artifact liên quan để khôi phục ngữ cảnh và đi thẳng sang bước kế tiếp chưa hoàn thành, **không** hỏi lại Bước 1 hoặc lặp lại bước đã xong.

---

## Bước 1: Hỏi Cấu Hình Quy Trình (`/grill-me` & `/swarm`)

*Ở **Chế độ Tự động**: tự động bỏ qua Bước 1 & Bước 2 nếu brief/yêu cầu đã rõ ràng về phạm vi & tiêu chí; chuyển thẳng sang Bước 3 (nếu cần điều tra thêm) hoặc Bước 4.*

Ở **Chế độ Tương tác** (chưa có artifact chặng nào), dùng `ask_question` với 1 câu hỏi gọn:
- **Câu hỏi:** *"Bạn muốn bật những bước nào trước khi lập kế hoạch bằng `/local-plan-orchestrator`?"*
- **Các lựa chọn:**
  1. `(Recommended) Chỉ bật /grill-me — Phỏng vấn làm rõ yêu cầu -> Tự tra codebase & lập plan (không bật /swarm, tiết kiệm quota/CPU)`
  2. `Bật cả /grill-me và /swarm — Cho bài toán lớn, đa phân hệ`
  3. `Chỉ bật /swarm — Điều tra song song -> Lập plan`
  4. `Bỏ qua cả hai — Đi thẳng vào /local-plan-orchestrator`

> Lưu ý: Khi bật `/swarm`, không giới hạn cứng số lượng agent — để `/swarm` tự do phân vai và chia mảnh theo độ lớn thực tế của bài toán. Dừng chờ lựa chọn trước khi chạy Bước 2/3/4.

---

## Bước 2: `/grill-me` — Phỏng Vấn Làm Rõ Yêu Cầu *(Tùy chọn)*

*Bỏ qua bước này ở Chế độ Tự động (khi yêu cầu đã rõ) hoặc nếu người dùng không chọn `/grill-me` ở Bước 1.*

### Cách thực hiện
1. **Tra codebase trước khi hỏi:** Mọi câu hỏi có thể tự kiểm chứng từ mã nguồn, tài liệu hoặc cấu hình repo phải tự đọc (read-only) thay vì hỏi người dùng.
2. **Phỏng vấn từng nhánh một:** Dùng `ask_question`, hỏi **mỗi lượt 1 câu** theo cây quyết định thiết kế, giải quyết dứt điểm từng nhánh phụ thuộc. Luôn đặt phương án đề xuất đầu tiên với tiền tố `(Recommended)`.
3. **Điểm dừng:** Kết thúc phỏng vấn khi hai bên đã thống nhất hoàn toàn về bài toán, phạm vi (In/Out-of-scope), ràng buộc kỹ thuật, quyết định thiết kế chính và tiêu chí hoàn thành.

### Tạo Artifact & Chuyển Tiếp Liền Mạch
1. Tạo artifact `<Artifact Directory Path>/grill_me_spec.md` (`UserFacing: true`, `RequestFeedback: false`) gồm: mục tiêu & bối cảnh, phạm vi (`In-scope` / `Out-of-scope`), bảng quyết định đã chốt, ràng buộc kỹ thuật/edge cases, tiêu chí nghiệm thu sơ bộ.
   - **Nếu là task rewrite / migrate / nâng cấp UI lớn:** Bắt buộc ghi rõ **Parity Requirements & Safety Guards** cần bảo toàn (controls, confirmation dialogs, unlock/status gates, sanitizers, cách ly tenant/channel).
2. **Không dừng lại để `/compact`:** Chuyển thẳng sang Bước 3 hoặc Bước 4.

---

## Bước 3: `/swarm` — Điều Tra & Phân Tích Song Song *(Tùy chọn)*

*Bỏ qua bước này nếu không cần điều tra sâu ở Chế độ Tự động hoặc người dùng không chọn `/swarm` ở Bước 1.*

### Cách thực hiện
1. Đọc `grill_me_spec.md` (nếu có) để khóa phạm vi điều tra; đồng thời đọc `AGENTS.md`/`CLAUDE.md` ở root và các module liên quan, và tra lessons/memory-bank nếu repo có (ví dụ `./studio lessons match --text "<lỗi>" --json` / `./studio lessons search --path <module> --json` trên KomaLens).
2. Đọc hướng dẫn chuẩn của builtin skill `native_swarm_coordination` (`<appDataDir>/builtin/skills/native_swarm_coordination/SKILL.md`) hoặc `native_swarm` và đóng vai trò coordinator duy nhất.
3. Gọi tool `swarm`:
   - Đặt tên swarm bằng `swarm{action:"title", ...}`.
   - **Không giới hạn cứng số lượng worker:** Tự do chia bài toán thành bao nhiêu vai điều tra / phân mảnh độc lập sát domain tùy độ lớn thực tế (kèm `verifier`, và tách `channels` khi swarm lớn theo hướng dẫn chuẩn của `/swarm`). Để trống `model` (dùng mặc định `"inherit"`) trừ khi người dùng yêu cầu khác.
   - Thêm `narrator` và `monitor` theo đúng chuẩn của `/swarm` (`native_swarm`) khi các skill tương ứng có sẵn trong danh sách skill.
   - Điều phối qua `swarm_wait` và `read_board` cho tới khi thu đủ kết quả đã kiểm chứng.
4. **Đóng hoặc tái sử dụng swarm gọn gàng:**
   - Nếu chạy **Chế độ Tự động** (tiếp tục dùng swarm này để thực thi Bước 4 trong 1 conversation): chỉ `kill` các research worker tạm, giữ lại swarm + `narrator`/`monitor` cho Bước 4.
   - Nếu chạy **Chế độ Tương tác**: đăng `[done] <tóm tắt>` (không có `@`) lên board và `kill` các worker điều tra tạm.

### Tạo Artifact & Chuyển Tiếp Liền Mạch
1. Tạo artifact `<Artifact Directory Path>/swarm_research.md` (`UserFacing: true`, `RequestFeedback: false`) gồm:
   - Các mảng đã phân rã cho Swarm & mục tiêu từng mảng
   - Phát hiện kỹ thuật đã xác minh (kèm link `file://...#L...`)
   - **Caller & Blast-Radius Map (bằng `rg` thật):** Toàn bộ callers/consumers bên ngoài các file sắp sửa, các điểm nối composition root (`create_app()`/router/DI), và ranh giới API ↔ UI ↔ DB/schema
   - **Parity & Contract Baseline (bắt buộc khi rewrite/migrate/task lớn):** Danh sách tính năng, JSON keys, guards, `ConfirmDialog`, sanitizers, và cách ly tenant/channel không được phép làm rụng
   - **Phân tích Design Patterns phù hợp, luồng AI lặp lại trong hệ thống có thể chuyển thành `/run-workflow`, và ứng viên thư viện sẵn có / thư viện ngoài (7 tiêu chí)**
   - So sánh phương án kiến trúc & Trade-offs (đã qua verifier kiểm chứng)
   - Rủi ro, xung đột tiềm ẩn & đầu vào bắt buộc cho Bước 4
2. **Không dừng lại để `/compact`:** Chuyển thẳng sang Bước 4 (`/local-plan-orchestrator`).

---

## Bước 4: `/local-plan-orchestrator` — Lập Plan & Thực Thi

1. Đọc `.agents/skills/local-plan-orchestrator/SKILL.md` và toàn bộ artifact đầu vào đã tạo (`grill_me_spec.md`, `swarm_research.md` nếu có).
2. Thực hiện đúng quy trình của `local-plan-orchestrator` (đủ 6 phần A–F, lồng 3 chuẩn kỹ thuật bên dưới):
   - **Ở Chế độ Tự động:** Xuất `<Artifact Directory Path>/implementation_plan.md` (`UserFacing: true`, `RequestFeedback: false` trừ khi có Confirm Gate), Main Conversation (Orchestrator duy nhất) báo cáo tóm tắt và **chuyển thẳng sang điều phối các Wave bằng `/swarm` 1 tầng theo Task trong cùng conversation** (không dừng `/compact`, không dừng hỏi giữa các Wave; chỉ dừng khi chạm Stop / Confirm Gates).
   - **Ở Chế độ Tương tác:** Xuất `<Artifact Directory Path>/implementation_plan.md` (`UserFacing: true`, `RequestFeedback: true`), **không sửa mã nguồn** và **dừng lượt** tại checkpoint `/compact` duy nhất gồm đúng 3 ý gọn:
     1. Link clickable tới `implementation_plan.md` (và `grill_me_spec.md` / `swarm_research.md` nếu có).
     2. Gợi ý chạy `/compact` trước khi thực thi để có context sạch.
     3. Lệnh copy-paste sẵn để thực thi artifact sau khi `/compact` (thay `<Artifact Directory Path>` bằng đường dẫn tuyệt đối thật):

```text
/goal Đọc và thực thi đầy đủ kế hoạch tại <Artifact Directory Path>/implementation_plan.md (tham khảo thêm <các artifact spec/research nếu có>) theo đúng chế độ Pure Orchestrator của skill .agents/skills/local-plan-orchestrator/SKILL.md: conversation chính chỉ điều phối, giữ kỷ luật phạm vi (không over-refactor ngoài Write Boundary), bật Watchdog, chạy cổng 4-Tier Blind Audit Gate (audit_diff_workflow.py) và bắt buộc đạt PASS (0 BLOCK) trên Final Cumulative Diff Audit + 100% Automated Tests trước khi xuất walkthrough.md và bàn giao, sau đó hoàn tất Release Checklist khi chốt.
```

---

## Chuẩn Kỹ Thuật Xuyên Suốt & Chính Sách Dừng

Áp dụng đồng bộ ở Bước 3 (Research), Bước 4 (Plan & Thực thi) và Review Exit Gate:

1. **Design Patterns Thực Dụng & Kỷ Luật Phạm Vi (Diff Discipline):**
   - Ưu tiên đúng chỗ: `Strategy/Policy` (nhiều biến thể/nhánh `if-elif`), `Adapter/Facade` (bọc thư viện ngoài, API/CLI/MCP hoặc tương thích ngược), `Repository/Data Boundary` (tách SQL/I/O khỏi nghiệp vụ), `Factory/Registry` (đăng ký handler theo key/config), `Pipeline/Middleware` (chuỗi xử lý nhiều bước), `DI/Composition Root` (bỏ global mutable state), `State Machine/Observer` (vòng đời nhiều trạng thái / tách side-effect).
   - **Guardrail chống Over-engineering:** Chỉ áp dụng khi có **≥ 2 biến thể thực tế** (hoặc điểm mở rộng rõ) hay để **cách ly ranh giới bên ngoài (Adapter)**; cấm tạo abstract class/interface thừa cho 1 implementation nội bộ; giữ flow tuyến tính dễ đọc cho AI.
   - **Scope Minimalism / Diff Discipline:** Chỉ áp dụng pattern bên trong Write Boundary của task đang làm; **cấm tiện tay refactor code xung quanh ngoài phạm vi** (nguyên nhân chính gây phình diff và `BLOCK` impact ở task lớn).
2. **Chuyển Hóa Luồng Dùng AI Lặp Đi Lặp Lại Trong Hệ Thống Thành `/run-workflow`:**
   - Khi trong phạm vi bài toán có **luồng nghiệp vụ/vận hành của hệ thống dùng AI lặp đi lặp lại** (fan-out/map-reduce nhiều item cùng mẫu hoặc pipeline AI nhiều bước cố định), xem xét **chuyển hóa thành workflow script gọi qua `/run-workflow`** (đọc skill `run-workflow`, dùng `ScriptPath`, ép JSON `schema`, gán `role`, phân tầng `model`). *(Đây là chuẩn tối ưu code/luồng AI của hệ thống, không dùng để thay thế điều phối Wave của `/swarm`.)*
3. **Đánh Giá & Thêm Thư Viện Ngoài (7 Tiêu Chí):**
   - Thứ tự ưu tiên: `Reuse` (sẵn có trong repo) -> `Adopt` (thư viện ngoài đạt chuẩn) -> `Build` (chỉ tự viết logic đặc thù nghiệp vụ hoặc helper `< 30–50 LOC` không edge-case ẩn).
   - **7 Tiêu Chí:** (1) Độ phủ bài toán ≥ 80–100% + edge cases; (2) Bảo trì & cộng đồng uy tín, không `deprecated`; (3) Tài liệu rõ & có TypeScript types / Python type hints; (4) Bảo mật & supply-chain sạch (nguồn chính chủ, không CVE nghiêm trọng, cây dep gọn); (5) License permissive (`MIT`, `Apache-2.0`, `BSD-2/3-Clause`, `ISC`); (6) Tương thích Stack & Footprint nhẹ; (7) Bọc được sau **Adapter / Facade mỏng** để dễ test & thay thế.
   - **Auto-Adopt vs. Confirm Gate:** Tự thêm + báo cáo về Main nếu đạt **7/7 tiêu chí**, license permissive, nhẹ, tương thích sẵn stack/Docker và không đổi kiến trúc lõi (pin version + pass test). Ngược lại (thư viện lớn đổi kiến trúc, copyleft `GPL`/`AGPL`/`SSPL`, trả phí/API key, trade-off lớn) -> dừng ở Confirm Gate.
4. **Stop / Confirmation Gates (Ở Chế Độ Tự Động):**
   - Chỉ dừng và báo gọn 3 ý *(Nguyên nhân — Trạng thái hiện tại — 2–3 phương án kèm `(Recommended)`)* khi: (1) **Lỗi nghiêm trọng** (fail > 2 vòng sửa / Re-plan tầng nền / lỗi hạ tầng, thiếu secret, hỏng DB, git conflict không an toàn / hết quota không có model thay thế); hoặc (2) **Confirmation Gate** (mơ hồ lớn ở đầu phiên / hành động phá hủy dữ liệu hoặc breaking contract ngoài phạm vi / thư viện ngoài ngưỡng Auto-Adopt / Release `merge main`, `push origin main`, deploy production khi chưa ủy quyền trước).
