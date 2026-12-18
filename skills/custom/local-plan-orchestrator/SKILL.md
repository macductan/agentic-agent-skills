---
name: local-plan-orchestrator
description: >-
  [Local] Tạo artifact kế hoạch triển khai & kiểm thử (implementation_plan.md) chuẩn hóa theo mô hình Goal-driven:
  1 Orchestrator duy nhất (Main Conversation) điều phối /swarm 1 tầng trực tiếp theo Task trong từng Wave
  (fallback invoke_subagent; tùy chọn 1 /teamwork cho Mega-Wave độc lập rất lớn);
  tích hợp Design Patterns thực dụng, chuyển hóa luồng AI lặp lại trong hệ thống thành /run-workflow,
  đánh giá thư viện ngoài theo 7 tiêu chí, watchdog chống kẹt, Review Exit Gate độc lập,
  chạy tự động theo Stop/Confirm Gates và hoàn tất Release Checklist sau khi chốt.
---

# Local Plan Orchestrator

Quy trình chuẩn hóa việc **lập kế hoạch (Plan)** và **điều phối thực thi + kiểm thử** cho các tác vụ kỹ thuật trung bình đến phức tạp.

## 1. Nguyên Tắc Bất Biến

1. **Làm rõ trước khi lập plan:** Nếu yêu cầu còn quyết định thiết kế mở, tự tra codebase trước rồi hỏi gọn từng nhánh (kiểu `/grill-me`). Nếu phạm vi/spec đã khóa rõ thì bỏ qua bước hỏi.
2. **Xuất Artifact `implementation_plan.md` & Chế độ Tự động vs. Chờ duyệt:**
   - **Chế độ Tương tác (mặc định khi gọi độc lập):** Tạo artifact `implementation_plan.md` trong `<Artifact Directory Path>` (`UserFacing: true`, `RequestFeedback: true`) chứa đủ 6 phần bên dưới rồi dừng chờ người dùng xác nhận trước khi sửa mã nguồn.
   - **Chế độ Tự động (khi gọi từ `/local-system-audit-refactor`, Chế độ Tự động của `/local-problem-workflow`, hoặc khi người dùng chỉ định chạy tự động trong 1 conversation):** Tạo `implementation_plan.md` (`UserFacing: true`, `RequestFeedback: false`), in báo cáo tóm tắt lên Main Conversation và **mở ngay Wave 1 trong cùng lượt** — chỉ dừng nếu chạm **Confirmation Gate**.
   - Sau khi hoàn thành & xác minh 100%, luôn tạo thêm artifact `walkthrough.md` tổng hợp kết quả bàn giao.
3. **Goal-Driven — Chỉ bàn giao khi xong thật:** Không bàn giao bản dở dang hoặc chưa test. Phải đạt 100% *Definition of Done* và pass toàn bộ *Verification Plan* mới bàn giao.
4. **Pure Orchestrator 1 Tầng — Main Là Orchestrator Duy Nhất (ưu tiên `/swarm` 1 tầng theo Task, fallback `invoke_subagent`):**
   - Trong pha thực thi, **Main Conversation (`coordinator`) là Orchestrator duy nhất**: trực tiếp mở từng Wave, `swarm{action:"add"}` các **Task Worker** (không tạo lớp trung gian `wave-<n>-orch`), theo dõi `monitor`/Watchdog, tích hợp/merge diff từ `share`/`branch`, cập nhật tiến độ cho user, xuất `walkthrough.md` và hoàn tất release sau khi chốt.
   - **Tuyệt đối không tự thực thi task trong main conversation:** Mọi task triển khai mã nguồn/cấu hình (kể cả Wave chỉ có **1 task** tuần tự) và chạy test/verify nặng đều **bắt buộc** giao cho worker/subagent thực hiện. *(Ngoại lệ duy nhất cho main conversation: tra cứu nhẹ khi lập plan, đọc/cập nhật artifact, merge nhánh sạch và thao tác git release cuối cùng.)*
   - **Chính sách Independent Verifier (V2):** Wave có `≥ 2` task song song, có task `High`, hoặc là Wave tổng hợp cuối **bắt buộc** có **1 Independent Verifier / Reviewer độc lập** (không sửa code của Wave đó) review & chạy lại lệnh verify. Wave chỉ có `1` task `Low/Med` thì Task Worker tự chạy đủ verify suite và báo `@coordinator [done]` để tiết kiệm quota/latency.
5. **Chia theo Wave để kiểm soát rủi ro & review (Wave-first, không chia thuần theo phụ thuộc):** Ưu tiên phân rã công việc thành các **Wave** nhỏ, có phạm vi rủi ro tách biệt và kích thước review vừa tầm (ví dụ: Wave nền tảng/contract rủi ro cao -> Wave nghiệp vụ chính -> Wave tích hợp/UI/hardening). Kể cả các task độc lập về kỹ thuật vẫn nên tách sang Wave khác nếu gộp chung làm phình phạm vi review hoặc tăng blast radius.
6. **Release & Deploy trọn gói sau khi chốt (tuân thủ Release Confirmation Gate):** Chỉ thực hiện chuỗi phát hành khi người dùng xác nhận chốt ở **Release Gate** (hoặc đã ủy quyền chạy thẳng tới release từ đầu phiên):
   - Commit sạch trên nhánh làm việc (không lẫn `.env`, secrets, hay file nháp).
   - Đồng bộ & merge về `main` (nếu `main` có commit mới thì rebase lên `main` và chạy lại toàn bộ Verification Plan trước khi fast-forward merge).
   - `git push origin main`.
   - **Redeploy Docker nếu cần:** Nếu diff có đụng tới runtime/container (`core/studio/`, `Dockerfile`, `docker-compose.yml`, `requirements-studio.txt`, hoặc biến `.env` mới), chạy `./scripts/deploy.sh --auto` tại repo chính (dùng `--all` khi thay đổi `docker-compose.yml`/base runtime; không dùng `docker compose down` khi cập nhật từng service) và xác minh container `Healthy` (`/api/health` trả `200 OK`).

## 2. Cấu Trúc Bắt Buộc Của Một Plan Chuẩn

Mọi artifact `implementation_plan.md` tạo theo skill này phải gồm đủ 6 phần sau:

### A. Mục Tiêu & Definition of Done (Goal Gate)
- Mô tả rõ vấn đề, phạm vi (In-scope / Out-of-scope) và danh sách tiêu chí hoàn thành đo kiểm được.
- Xác nhận nguyên tắc: *chỉ bàn giao khi mọi tiêu chí DoD và Verification Plan đều pass.*

### B. Lộ Trình Theo Wave — Điều Phối, Thiết Kế & Review Gate
- Chia kế hoạch thành các **Wave tuần tự theo mức độ rủi ro và tính gắn kết khi review** (ưu tiên khóa sớm nền tảng/contract/task rủi ro cao ở Wave đầu để phát hiện sai lệch sớm).
- Vẽ sơ đồ `mermaid` (`flowchart LR` hoặc `TD`, đặt nhãn trong `"..."`) thể hiện **luồng Wave -> Exit Gate -> Wave tiếp theo**.
- Quy tắc thiết kế mỗi **Wave**:
  - **Mục tiêu & Rủi ro kiểm soát:** Nêu rõ mỗi Wave khóa rủi ro gì và giới hạn blast radius tới đâu.
  - **Kích thước review vừa tầm:** Tách Wave nếu diff quá lớn hoặc trộn thay đổi lõi với thay đổi phụ.
  - **Song song có kiểm soát trong Wave:** Chỉ chạy song song các task trong cùng 1 Wave khi sở hữu tập file/module tách biệt (`Write Boundary`) và không xung đột phụ thuộc.
  - **Wave Exit Gate (Go/No-Go):** Wave sau **chỉ mở** khi Wave trước pass đủ verify của riêng Wave đó (kèm Review độc lập nếu Wave đạt ngưỡng Verifier V2); nếu fail thì sửa hoặc rollback gọn trong phạm vi Wave hiện tại.
- Bảng phân rã mỗi Wave/task gồm: `Wave`, `ID`, `Rủi ro kiểm soát`, `File sở hữu (Write Boundary)`, `Phụ thuộc (nếu có)`, `Độ khó (Low/Med/High)`, `Task Worker / Execution Mode (Role & Workspace hoặc /teamwork nếu Mega-Wave)`, `Wave Exit Gate (Verifier/Self-Verify + Verify)`.
- **Chuẩn Thiết Kế & Tối Ưu Áp Dụng (nêu rõ trong Plan khi liên quan):**
  1. **Design Patterns thực dụng:** Áp dụng `Strategy/Policy`, `Adapter/Facade`, `Repository/Data Boundary`, `Factory/Registry`, `Pipeline/Middleware`, `DI/Composition Root`, `State Machine/Observer` khi có **≥ 2 biến thể thực tế** (hoặc điểm mở rộng rõ) hay để **cách ly ranh giới bên ngoài (Adapter)**. Không over-engineer cho 1 implementation nội bộ; giữ flow tuyến tính, AI-legible (không global mutable state / magic import side-effect).
  2. **Chuyển hóa luồng AI lặp đi lặp lại trong hệ thống thành `/run-workflow`:** Nếu hệ thống/tính năng đang xử lý có **luồng dùng AI lặp đi lặp lại** (fan-out/map-reduce nhiều item cùng mẫu hoặc pipeline AI nhiều bước cố định), thiết kế chuyển hóa thành workflow script gọi qua `/run-workflow` (`ScriptPath`, JSON `schema`, `role`, phân tầng `model`). *(Không dùng để thay thế điều phối Wave.)*
  3. **Thư viện ngoài theo bộ 7 tiêu chí (`Reuse -> Adopt -> Build`):** Kiểm tra thư viện sẵn có trong repo trước; nếu cần thêm thư viện ngoài, chấm 7 tiêu chí (*Độ phủ ≥ 80–100%, Bảo trì uy tín, Docs & Type safety, Bảo mật/Supply-chain sạch, License permissive `MIT/Apache-2.0/BSD/ISC`, Tương thích Stack/Footprint nhẹ, Bọc được sau Adapter mỏng*). Ghi rõ thư viện đạt **Auto-Adopt (7/7, nhẹ, không đổi kiến trúc)** hay phải dừng **Confirm Gate**.

### C. Đánh Giá Task Khó & Tiêu Chí Leo Thang (`/boost`)
- Rà soát các task gắn nhãn `High` (kiến trúc lõi, đồng bộ dữ liệu, concurrency, bảo mật, nhiều edge-case):
  - Nêu rõ rủi ro chính, điểm cần kiểm tra sâu, và **cô lập vào Wave sớm hoặc Wave riêng** để giới hạn blast radius nếu phải đổi thiết kế.
  - Đánh dấu điều kiện kích hoạt hoặc đề xuất dùng `/boost` (tư duy sâu, ủy quyền chuyên sâu & verify nhiều vòng) khi triển khai task khó hoặc khi fail review quá 1 lần.

### D. Watchdog Chống Kẹt
- **Khi chạy bằng `/swarm`:** Ưu tiên dùng `swarm_monitor` (nếu có trong danh sách skill khả dụng) để phát hiện stall tự động trên board; chỉ dùng `schedule` (`CronExpression: "*/15 * * * *"`) nếu không có `swarm_monitor`.
- **Khi chạy fallback `invoke_subagent`:** Bật `schedule` (`CronExpression: "*/15 * * * *"`, không dùng `sleep` trong shell) ngay khi mở Wave đầu tiên, quét `manage_subagents(list)` / `manage_task(list)` mỗi 15 phút để gỡ nghẽn và hủy watchdog (`manage_task(kill)`) ngay khi toàn bộ Goal hoàn tất.

### E. Review & Verification Plan (Bắt Buộc Trước Bàn Giao)
- **Wave Exit Gate (Cross-Review & Spot Verify):** Sau mỗi Wave đạt ngưỡng Verifier V2 (`≥ 2` task song song, task `High`, hoặc Wave tổng hợp cuối), Reviewer/Verifier độc lập đối chiếu plan, edge-case, quy tắc repo, **Design Patterns (không over-engineer, không global state)**, **Adapter bọc thư viện ngoài** và **schema `/run-workflow` (nếu có)** kèm verify cục bộ để chốt **Go / No-Go** trước khi mở Wave kế tiếp (Wave `1` task `Low/Med` do Task Worker tự chạy đủ verify và Main đối chiếu kết quả).
- **Automated Tests:** Liệt kê lệnh chạy chính xác cho unit test, integration test, typecheck/lint và kết quả kỳ vọng.
- **Manual / E2E Check:** Các kịch bản kiểm tra đầu-cuối (CLI, API, UI) và bước dọn dữ liệu test sạch trước khi bàn giao.
- **Engineering Lessons Gate (trước khi commit):** Nếu vừa sửa lỗi không tầm thường, ghi/thăng cấp bài học qua `./studio lessons log` / `promote` và xác minh `./studio lessons render --check --json`.
- **Release & Deploy Checklist (sau Confirmation Gate Release):** Commit nhánh feature -> rebase/merge về `main` (re-test nếu rebase) -> `git push origin main` -> nếu ảnh hưởng Docker runtime thì chạy `./scripts/deploy.sh --auto` (thêm `--all` khi thay đổi Compose/base runtime) + verify healthcheck.

### F. Điều Kiện Dừng, Lập Lại Plan & Confirmation Gates
Chỉ dừng và báo gọn 3 ý *(Nguyên nhân — Trạng thái hiện tại — 2–3 phương án kèm `(Recommended)`)* khi chạm 1 trong 2 nhóm:
1. **Lỗi nghiêm trọng / Re-plan Triggers:** Wave Exit Gate fail **> 2 vòng sửa**; thiếu dependency / xung đột schema / yêu cầu mâu thuẫn làm đổi thiết kế tầng nền; lỗi hạ tầng/môi trường/thiếu secret/hỏng DB/git conflict không an toàn; hết quota không có model thay thế.
2. **Confirmation Gates:** Hành động phá hủy dữ liệu / breaking contract ngoài phạm vi; thêm thư viện ngoài vượt ngưỡng Auto-Adopt; hoặc Release nhạy cảm (`merge main`, `push origin main`, deploy production) khi chưa được ủy quyền trước.

## 3. Giao Thức Điều Phối & Phối Hợp Slash Commands

### 3.1. Chế Độ `/swarm` 1 Tầng Theo Task (Main = Orchestrator Duy Nhất — Mặc Định)
Ưu tiên dùng cho mọi kế hoạch nhiều Wave chạy tự động trong 1 conversation (bao gồm `/local-system-audit-refactor` và Chế độ Tự động của `/local-problem-workflow`):
- **1 Orchestrator duy nhất (`coordinator` = Main Conversation):**
  - Khởi tạo (hoặc tái sử dụng) **1 `/swarm` duy nhất**, giữ board mở xuyên suốt các Wave (`swarm_wait` để ngủ chờ miễn phí).
  - Trong từng Wave `N`: Main `swarm{action:"add"}` trực tiếp các **Task Worker** (`1` worker trên `workspace:"inherit"` cho Wave tuần tự/coupled; `2–5` workers trên Write Boundary tách biệt, dùng `workspace:"share"` khi chạy build/git song song) + `wave-<n>-verifier` độc lập nếu Wave đạt ngưỡng Verifier (`≥ 2` task / task `High` / Wave tổng hợp). Tái sử dụng worker `waiting` cùng miền trước khi tạo worker mới; trích dẫn `#seq` thay vì copy-paste log.
  - **Peer-to-peer handoff trong Wave:** Nếu Wave có Verifier, Task Worker bàn giao `@wave-<n>-verifier [done]` (không CC `@coordinator`). Nếu `NO-GO`, Verifier trả thẳng `@<task-worker>` sửa tối đa 2 vòng; quá 2 vòng vẫn fail -> báo `@coordinator [blocked]`. Khi `GO`, Verifier báo `@coordinator [done]` (≤ 25 dòng).
  - **Chuyển Wave liền mạch:** Khi Wave `N` xong, Main tích hợp/merge các nhánh `share` (nếu có) về workspace/nhánh tích hợp chính và verify sau merge -> `kill` các worker/verifier hết việc (hoặc giữ worker `waiting` nếu Wave kế tiếp dùng lại ngay) -> **in báo cáo tiến độ gọn (5–10 dòng)** lên Main Conversation -> **mở ngay Wave `N+1` trong cùng lượt** (không dừng hỏi).

### 3.2. Tùy Chọn Mega-Wave: 1 `/teamwork` Cho 1 Wave
- Chỉ kích hoạt khi trong kế hoạch có **1 Mega-Wave độc lập rất lớn** (`≥ 5–6` task con phức tạp, tự trị theo 1 thư mục/module riêng, ít phụ thuộc chéo) cần cô lập toàn bộ context khỏi Main.
- Main gọi `invoke_subagent(TypeName="teamwork", Prompt="[skip-interview] <mục tiêu Wave, Write Boundary, DoD, lệnh verify và yêu cầu báo cáo ≤ 25 dòng>")`. Không dùng mặc định cho Wave nhỏ/trung bình vì tốn quota cold-start và khó ép Write Boundary chi tiết.

### 3.3. Fallback `invoke_subagent` (Khi Không Dùng `/swarm`)
- **Implementer subagent:** `invoke_subagent(TypeName="self", Role="Wave <N> <Area> Implementer", Model="inherit", Workspace="inherit"|"share"|"branch")`. Nếu dùng `share`/`branch`, bắt buộc tích hợp mọi thay đổi về workspace chính trước khi `manage_subagents(kill)`.
- **Wave Exit Gate Reviewer subagent:** Nếu Wave đạt ngưỡng Verifier V2, mở **1 subagent mới** (`Role="Wave <N> Exit Gate Reviewer"`, `Workspace="inherit"`) trả phán quyết **GO / NO-GO**; nếu `NO-GO`, gửi lỗi lại Implementer qua `send_message`; quá 2 vòng fail -> dừng theo Mục F hoặc `/boost`.
- **Compact Handoff Contract (≤ 25 dòng):** (1) `DONE`/`BLOCKED` hoặc `GO`/`NO-GO`; (2) File đã sửa kèm link `file://`; (3) Kết quả verify tóm tắt (**không dán raw log dài**); (4) Vấn đề/quyết định cần Orchestrator xử lý.

### 3.4. Phối Hợp Slash Commands Khi Thực Thi
- **`/swarm` 1 tầng theo Task trong 1 conversation:** Không cần mở conversation mới hay dừng `/compact` giữa các Wave.
- **`/goal`:** Giữ vòng lặp điều phối xuyên suốt mọi Wave tới khi đạt 100% DoD (đặc biệt hữu ích khi chạy fallback `invoke_subagent` sau `/compact`).
- **`/boost`:** Áp dụng cho các task gắn nhãn `High`, kiến trúc lõi, hoặc khi fail Wave Exit Gate.
- **`/teamwork`:** Chỉ dùng theo Mục 3.2 cho Mega-Wave độc lập rất lớn.
