---
name: local-plan-orchestrator
description: >-
  [Local] Tạo artifact kế hoạch triển khai & kiểm thử (implementation_plan.md) chuẩn hóa theo mô hình Goal-driven:
  1 Orchestrator duy nhất (Main Conversation) điều phối /swarm 1 tầng trực tiếp theo Task trong từng Wave
  (fallback invoke_subagent; tùy chọn 1 /teamwork cho Mega-Wave độc lập rất lớn);
  tích hợp Design Patterns thực dụng, chuyển hóa luồng AI lặp lại trong hệ thống thành /run-workflow,
  đánh giá thư viện ngoài theo 7 tiêu chí, watchdog chống kẹt, cổng kiểm định 4 tầng Blind Audit Gate (`0 BLOCK`)
  qua workflows/audit_diff_workflow.py, chạy tự động theo Stop/Confirm Gates và hoàn tất Release Checklist sau khi chốt.
---

# Local Plan Orchestrator

Quy trình chuẩn hóa việc **lập kế hoạch (Plan)** và **điều phối thực thi + kiểm thử** cho các tác vụ kỹ thuật trung bình đến phức tạp.

## 1. Nguyên Tắc Bất Biến

1. **Làm rõ trước khi lập plan:** Nếu yêu cầu còn quyết định thiết kế mở, tự tra codebase trước rồi hỏi gọn từng nhánh (kiểu `/grill-me`). Nếu phạm vi/spec đã khóa rõ thì bỏ qua bước hỏi.
2. **Xuất Artifact `implementation_plan.md` & Chế độ Tự động vs. Chờ duyệt:**
   - **Chế độ Tương tác (mặc định khi gọi độc lập):** Tạo artifact `implementation_plan.md` trong `<Artifact Directory Path>` (`UserFacing: true`, `RequestFeedback: true`) chứa đủ 6 phần bên dưới rồi dừng chờ người dùng xác nhận trước khi sửa mã nguồn.
   - **Chế độ Tự động (khi gọi từ `/local-system-audit-refactor`, Chế độ Tự động của `/local-problem-workflow`, hoặc khi người dùng chỉ định chạy tự động trong 1 conversation):** Tạo `implementation_plan.md` (`UserFacing: true`, `RequestFeedback: false`), in báo cáo tóm tắt lên Main Conversation và **mở ngay Wave 1 trong cùng lượt** — chỉ dừng nếu chạm **Confirmation Gate**.
   - Sau khi hoàn thành & xác minh 100%, luôn tạo thêm artifact `walkthrough.md` tổng hợp kết quả bàn giao.
3. **Goal-Driven & `0 BLOCK` — Chỉ bàn giao khi xong thật và sạch kiểm định:** Không bàn giao bản dở dang hoặc chưa test. Phải đạt 100% *Definition of Done*, pass toàn bộ *Verification Plan* và đạt **`verdict == "PASS"` (`0 BLOCK`, `100%` độ phủ file)** từ cổng **4-Tier Blind Audit Gate** (`references/audit_gate_spec.md` + `workflows/audit_diff_workflow.py`) mới được phép xuất `walkthrough.md` và bàn giao.
4. **Pure Orchestrator 1 Tầng — Main Là Orchestrator Duy Nhất (ưu tiên `/swarm` 1 tầng theo Task, fallback `invoke_subagent`):**
   - Trong pha thực thi, **Main Conversation (`coordinator`) là Orchestrator duy nhất**: trực tiếp mở từng Wave, `swarm{action:"add"}` các **Task Worker** (không tạo lớp trung gian `wave-<n>-orch`), theo dõi `monitor`/Watchdog, tích hợp/merge diff từ `share`/`branch`, kích hoạt `run_workflow` Blind Audit Gate, cập nhật tiến độ cho user, xuất `walkthrough.md` và hoàn tất release sau khi chốt.
   - **Tuyệt đối không tự thực thi task trong main conversation:** Mọi task triển khai mã nguồn/cấu hình (kể cả Wave chỉ có **1 task** tuần tự) và chạy test/verify nặng đều **bắt buộc** giao cho worker/subagent thực hiện. *(Ngoại lệ duy nhất cho main conversation: tra cứu nhẹ khi lập plan, đọc/cập nhật artifact, chạy `run_workflow` audit, merge nhánh sạch và thao tác git release cuối cùng.)*
   - **Chính sách Kiểm định Phân tầng (Lean Dynamic 3-Role Blind Audit Gate — Thinking-First):**
     - **Ưu tiên tư duy trước khi gọi agent:** Khóa chặt *Impact & Contract Matrix* (Tầng 1) và chạy sạch test deterministic 0-token (Tầng 2) trước khi kích hoạt AI review.
     - **Không** miễn audit độc lập cho Wave chạm symbol dùng chung (API route, DB/schema, UI component `≥ 2` nơi, auth/guard, infra/deploy).
     - Chỉ Wave Tier S (`≤ 3` file code, `< 150` LOC, không risk flag) chạy fast-path (`1` reviewer gộp); mọi Wave Tier M/L chạy tối đa **`3` blind reviewer phân vai ĐỘNG theo từng task** (`args["roles"]` hoặc Auto-Role Selector, model `"inherit"`, read-only không chạy test/build) + Consolidator **on-demand**.
     - Trước `walkthrough.md`, chạy **Final Cumulative Diff Audit** (`mode: "cumulative"`, tối đa `3` vai động) trên `base...HEAD`; các vòng sửa `Cycle 1+` bắt buộc **delta-only** (`base_ref=<commit_trước_fix>`).
5. **Chia theo Wave, Diff Budget & Kỷ Luật Phạm Vi (Scope Minimalism):**
   - Ưu tiên phân rã công việc thành các **Wave** nhỏ, rủi ro tách biệt và giữ **Diff Budget mỗi Wave `≤ 8–10` file code hoặc `≤ 400–600` LOC diff** (lớn hơn thì tách Wave).
   - **Chống Scope Creep:** Cấm refactor code lân cận không liên quan ngoài Write Boundary của task (nguồn sinh `BLOCK` impact lớn nhất ở task lớn).
6. **Release & Deploy trọn gói sau khi chốt (tuân thủ Release Confirmation Gate):** Chỉ thực hiện chuỗi phát hành khi người dùng xác nhận chốt ở **Release Gate** (hoặc đã ủy quyền chạy thẳng tới release từ đầu phiên):
   - Commit sạch trên nhánh làm việc (không lẫn `.env`, secrets, hay file nháp).
   - Đồng bộ & merge về `main` (nếu `main` có commit mới thì rebase lên `main`, chạy lại Verification Plan + Cumulative Audit trước khi fast-forward merge).
   - `git push origin main`.
   - **Redeploy runtime/Docker nếu repo có:** Nếu diff đụng tới runtime/container (`Dockerfile`, `docker-compose.yml`, dependencies, hoặc biến `.env` mới), chạy script deploy chuẩn của repo (ví dụ nếu có `./scripts/deploy.sh --auto`; dùng `--all` khi đổi compose/base runtime) và xác minh healthcheck `200 OK`.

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
- Bảng phân rã mỗi Wave/task gồm: `Wave`, `ID`, `Rủi ro kiểm soát`, `File sở hữu (Write Boundary)`, `Diff Budget`, `Phụ thuộc (nếu có)`, `Độ khó (Low/Med/High)`, `Task Worker / Execution Mode`, `Wave Exit Gate (Tier 2 + Blind Audit)`.
- **Tầng 1 — Impact, Contract & Parity Matrix (bắt buộc cho Tier M/L, xem `references/audit_gate_spec.md`):**
  - *Impact & Contract Matrix:* Dùng `rg` thật để liệt kê toàn bộ external callers/consumers của mọi symbol, route API, DB table/column, CLI flag hoặc UI prop sắp chạm; khóa cứng signature, JSON payload keys, status codes và điểm nối composition root (`create_app()` / router / DI) trước khi mở Wave 1.
  - *Parity & Guard Inventory Matrix (bắt buộc khi rewrite/migrate/nâng cấp UI lớn):* Liệt kê từng control, field, `ConfirmDialog`, unlock/status gate, sanitizer, và cách ly tenant/channel cũ -> vị trí mới -> test kiểm chứng để không rơi rụng tính năng âm thầm.
- **Chuẩn Thiết Kế & Tối Ưu Áp Dụng (nêu rõ trong Plan khi liên quan, tuân thủ Scope Minimalism):**
  1. **Design Patterns thực dụng:** Áp dụng `Strategy/Policy`, `Adapter/Facade`, `Repository/Data Boundary`, `Factory/Registry`, `Pipeline/Middleware`, `DI/Composition Root`, `State Machine/Observer` khi có **≥ 2 biến thể thực tế** (hoặc điểm mở rộng rõ) hay để **cách ly ranh giới bên ngoài (Adapter)**. Không over-engineer cho 1 implementation nội bộ; chỉ áp dụng trong Write Boundary của task; giữ flow tuyến tính, AI-legible.
  2. **Chuyển hóa luồng AI lặp đi lặp lại trong hệ thống thành `/run-workflow`:** Nếu hệ thống/tính năng đang xử lý có **luồng dùng AI lặp đi lặp lại** (fan-out/map-reduce nhiều item cùng mẫu hoặc pipeline AI nhiều bước cố định), thiết kế chuyển hóa thành workflow script gọi qua `/run-workflow` (`ScriptPath`, JSON `schema`, `role`, phân tầng `model`). *(Không dùng để thay thế điều phối Wave.)*
  3. **Thư viện ngoài theo bộ 7 tiêu chí (`Reuse -> Adopt -> Build`):** Kiểm tra thư viện sẵn có trong repo trước; nếu cần thêm thư viện ngoài, chấm 7 tiêu chí (*Độ phủ ≥ 80–100%, Bảo trì uy tín, Docs & Type safety, Bảo mật/Supply-chain sạch, License permissive `MIT/Apache-2.0/BSD/ISC`, Tương thích Stack/Footprint nhẹ, Bọc được sau Adapter mỏng*). Ghi rõ thư viện đạt **Auto-Adopt (7/7, nhẹ, không đổi kiến trúc)** hay phải dừng **Confirm Gate**.

### C. Đánh Giá Task Khó & Tiêu Chí Leo Thang (`/boost`)
- Rà soát các task gắn nhãn `High` (kiến trúc lõi, đồng bộ dữ liệu, concurrency, bảo mật, nhiều edge-case):
  - Nêu rõ rủi ro chính, điểm cần kiểm tra sâu, và **cô lập vào Wave sớm hoặc Wave riêng** để giới hạn blast radius nếu phải đổi thiết kế.
  - Đánh dấu điều kiện kích hoạt hoặc đề xuất dùng `/boost` (tư duy sâu, ủy quyền chuyên sâu & verify nhiều vòng) khi triển khai task khó hoặc khi fail review quá 1 lần.

### D. Watchdog Chống Kẹt
- **Khi chạy bằng `/swarm`:** Chỉ thêm `swarm_monitor` (nếu có trong skill list) khi swarm có **`≥ 3` worker chạy đồng thời**; bỏ `narrator`/`monitor` khi `≤ 2` worker. Dùng `schedule` (`CronExpression: "*/15 * * * *"`) nếu không có `swarm_monitor`.
- **Khi chạy fallback `invoke_subagent`:** Bật `schedule` (`CronExpression: "*/15 * * * *"`, không dùng `sleep` trong shell) ngay khi mở Wave đầu tiên, quét `manage_subagents(list)` / `manage_task(list)` mỗi 15 phút để gỡ nghẽn và hủy watchdog (`manage_task(kill)`) ngay khi toàn bộ Goal hoàn tất.

### E. Review & Verification Plan — 4-Tier Blind Audit Gate (Bắt Buộc Trước Bàn Giao)
Chi tiết đầy đủ & mẫu gọi tại `references/audit_gate_spec.md` (script tái sử dụng độc lập repo: `workflows/audit_diff_workflow.py`).

- **Tầng 2 — Automated Deterministic Gate (0-token, bắt buộc pass trước AI audit):**
  - Liệt kê lệnh chạy chính xác tự nhận diện theo stack của repo (`pytest`/`unittest`/`ruff`/`mypy`, `npm`/`bun`/`pnpm` `typecheck`/`test`/`build`, `go test`, `cargo test`, OpenAPI/schema sync nếu có).
  - Bắt buộc chạy test của module bị sửa **cộng thêm test của các module caller/contract** (không chỉ unit test mock mới viết) và kiểm tra `git diff --name-only` nằm gọn trong Write Boundary.
- **Tầng 3 — Wave Blind Audit (mỗi Wave Exit Gate, trần cứng `≤ 3` vai động):**
  - Gọi `run_workflow(ScriptPath="<abs-repo>/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py", Args={"mode": "wave", "tier": "auto", "write_boundary": [...], "roles": [...], "reviewer_model": "inherit", "plan_path": "...", "output_path": "<Artifact>/audit_wave_N.md"})`.
  - Orchestrator **tự chọn `1–3` vai sát rủi ro của Wave** (hoặc để Auto-Role Selector chọn từ Role Catalog; không nhân chéo shard). Reviewer chỉ đọc code/diff (cấm chạy test/build nặng), kiểm tra 8 nhóm lỗi `BLOCK` thực tế; Consolidator chỉ chạy khi có candidate `BLOCK`/`conf >= 75`/missed file/`> 15` findings.
  - Wave chỉ mở Wave kế tiếp khi `verdict == "PASS"` (`0 BLOCK`, độ phủ file `100%`).
- **Tầng 4 — Final Cumulative Diff Audit (bắt buộc trước `walkthrough.md`):**
  - Sau khi merge/rebase toàn bộ Wave về nhánh đích, chạy `audit_diff_workflow.py` với `mode: "cumulative"` trên `base...HEAD` (`parity_mode: true` nếu là rewrite/migrate/nâng cấp UI lớn; tối đa `3` vai động), xuất `<Artifact>/audit_final.md`.
  - **Vòng Fix -> Regression Test -> Delta-Only Re-Audit:** Còn `BLOCK` (`confidence >= 80`) -> giao thẳng findings cho worker sửa gốc + regression test -> chạy Tầng 2 + re-audit **chỉ delta vừa sửa** (`base_ref: "<pre_fix_commit>"`). Tối đa **2 vòng sửa**; quá 2 vòng vẫn `BLOCK` -> dừng theo Mục F.
- **Manual / E2E Check:** Các kịch bản kiểm tra đầu-cuối (CLI, API, UI responsive/mobile nếu đụng frontend) và bước dọn dữ liệu test sạch trước khi bàn giao.
- **Engineering Lessons Gate (nếu repo có):** Nếu vừa sửa lỗi không tầm thường và repo có cơ chế lessons (ví dụ `./studio lessons log` / `promote` + `render --check --json`), ghi/thăng cấp bài học trước khi commit.
- **Release & Deploy Checklist (sau Confirmation Gate Release):** Commit nhánh feature -> rebase/merge về `main` (re-test + re-audit nếu rebase) -> `git push origin main` -> nếu ảnh hưởng runtime/Docker và repo có script deploy (ví dụ `./scripts/deploy.sh --auto`), chạy deploy + verify healthcheck.

### F. Điều Kiện Dừng, Lập Lại Plan & Confirmation Gates
Chỉ dừng và báo gọn 3 ý *(Nguyên nhân — Trạng thái hiện tại — 2–3 phương án kèm `(Recommended)`)* khi chạm 1 trong 2 nhóm:
1. **Lỗi nghiêm trọng / Re-plan Triggers:** Wave Exit Gate fail **> 2 vòng sửa**; thiếu dependency / xung đột schema / yêu cầu mâu thuẫn làm đổi thiết kế tầng nền; lỗi hạ tầng/môi trường/thiếu secret/hỏng DB/git conflict không an toàn; hết quota không có model thay thế.
2. **Confirmation Gates:** Hành động phá hủy dữ liệu / breaking contract ngoài phạm vi; thêm thư viện ngoài vượt ngưỡng Auto-Adopt; hoặc Release nhạy cảm (`merge main`, `push origin main`, deploy production) khi chưa được ủy quyền trước.

## 3. Giao Thức Điều Phối & Phối Hợp Slash Commands

### 3.1. Chế Độ `/swarm` 1 Tầng Gọn Nhẹ (`1–2` worker mặc định, trần `≤ 3`)
Dùng cho kế hoạch nhiều Wave chạy tự động trong 1 conversation; với task gọn **1 Wave / `≤ 3` file**, ưu tiên dùng `1` `invoke_subagent` (Mục 3.3) thay vì mở cả `/swarm`:
- **1 Orchestrator duy nhất (`coordinator` = Main Conversation):**
  - Khởi tạo **1 `/swarm` duy nhất**, giữ board mở xuyên suốt (`swarm_wait` ngủ chờ miễn phí). **Bỏ `narrator` & `monitor`** khi swarm có `≤ 2` worker đang chạy.
  - Trong từng Wave `N`: mặc định **`1–2` Task Worker** (**trần cứng `≤ 3` worker chạy đồng thời**; `workspace:"inherit"` cho Wave tuần tự, `workspace:"share"` chỉ khi chạy build/git song song trên Write Boundary tách biệt). **Tái sử dụng worker đang `waiting`** qua các Wave thay vì `kill`/cold-start liên tục; trích dẫn `#seq` thay vì copy-paste log.
  - **Không double-review:** Nếu Wave Exit Gate chạy `audit_diff_workflow.py` (trần `≤ 3` vai động), **không** spawn thêm `wave-<n>-verifier` trùng lặp. Task Worker tự chạy Tầng 2 deterministic tests rồi báo `@coordinator [done]` (≤ 25 dòng) để Main chạy Blind Audit.
  - **Chuyển Wave liền mạch:** Khi Wave `N` xong, Main tích hợp nhánh `share` (nếu có) -> giữ worker `waiting` nếu Wave kế tiếp dùng lại (hoặc `kill` worker hết việc) -> in báo cáo gọn (5–10 dòng) -> mở ngay Wave `N+1`.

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
