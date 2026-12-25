---
name: local-system-audit-refactor
description: >-
  [Local] Khảo sát toàn bộ codebase để chia MECE thành các phần theo lộ trình 5 Đợt Bottom-Up,
  xuất Playbook kế hoạch SSOT và dừng tại cổng duyệt Plan / đổi Model trước khi sửa code,
  sau đó tự động điều phối thực thi trọn gói Đợt 1..5 trong 1 conversation bằng /swarm 1 tầng
  (Main Conversation làm Orchestrator duy nhất trực tiếp điều phối các Task/Part Worker &
  Independent Verifier theo từng Đợt), hướng tới hệ thống gọn nhẹ, sạch bug,
  bảo mật cao, áp dụng Design Patterns thực dụng, chuyển hóa luồng AI lặp lại thành /run-workflow,
  đánh giá thư viện ngoài theo 7 tiêu chí và AI đọc code dễ hiểu flow.
---

# Local System Audit & Refactor Playbook (Single-Conversation `/swarm` 1 Tầng)

Quy trình meta-điều phối gồm **2 pha rõ ràng trong cùng 1 conversation**: **(Pha 1 — Lập Kế Hoạch Read-Only)** khảo sát MECE toàn codebase, xếp lịch 5 Đợt Bottom-Up, xuất `system_audit_refactor_playbook.md` (`RequestFeedback: true`) và **dừng lượt để người dùng duyệt Plan / đổi sang Model thực thi**; **(Pha 2 — Thực Thi Tự Động)** ngay sau khi người dùng xác nhận (*Proceed*), Main làm Orchestrator duy nhất điều phối `/swarm` 1 tầng chạy liền mạch Đợt 1 → 5 tới Release Gate.

## Mục Tiêu Xuyên Suốt (North Star)

Mọi phân tích, refactor và review trong quy trình đều phải phục vụ đồng thời 5 mục tiêu sau:
1. **Gọn nhẹ:** Dọn sạch dead code, tách god-file/monolith, giảm lặp có chừng mực, tận dụng thư viện đạt chuẩn thay cho code tự viết cồng kềnh, loại bỏ bloat và indirection thừa.
2. **Dọn sạch bug (ưu tiên tối ưu tận gốc):** Phát hiện và xử lý triệt để lỗi tiềm ẩn, edge case, race condition và các điểm nuốt lỗi âm thầm bằng cách sửa từ nguyên nhân gốc, không vá triệu chứng.
3. **Tăng bảo mật:** Gia cố bề mặt tấn công (auth/phân quyền, secrets/token, input validation, SQL/command injection, path traversal, XSS/SSRF, cấu hình mặc định an toàn, không rò rỉ dữ liệu nhạy cảm qua log/API/Docker/tunnel).
4. **Dễ mở rộng:** Ranh giới module rõ ràng, áp dụng **Design Patterns thực dụng** đúng chỗ, chuyển hóa các **luồng AI lặp đi lặp lại trong hệ thống thành `/run-workflow`**, tách trách nhiệm gọn và bọc thư viện ngoài qua Adapter để thêm tính năng mới cục bộ mà không sửa dây chuyền.
5. **AI đọc code dễ hiểu & không hiểu sai flow:** Tên file/hàm/biến phản ánh chính xác hành vi; luồng điều khiển & dữ liệu tuyến tính, tường minh; trạng thái/schema rõ ràng theo **Single Source of Truth**; comment/docstring/docs/skills luôn khớp thực tế code.

## Bước 0: Kiểm Tra Trạng Thái, Cổng Lập Plan / Đổi Model & Resume

1. **Kiểm tra Resume (`<Artifact Directory Path>/system_audit_refactor_playbook.md`):**
   - **Nếu đã có `system_audit_refactor_playbook.md`** và người dùng vừa bấm *Proceed* / xác nhận thực thi (hoặc yêu cầu chạy tiếp Đợt tiếp theo): đọc lại Playbook, **không khảo sát/lập lại từ đầu**, kiểm tra đồng bộ model của swarm nếu đã mở (`swarm{action:"status"}` -> nếu người dùng vừa đổi model phiên chính thì gọi `swarm{action:"model", name:"all"}` để chuyển toàn bộ worker `waiting`/`stopped` sang model mới), rồi đi thẳng vào **Bước 4.2**.
2. **Mặc định khi bắt đầu phiên mới (chưa có Playbook):**
   - **Bắt buộc lập Plan trước, KHÔNG sửa code và KHÔNG mở `/swarm` ngay ở lượt đầu:** Chạy Read-Only từ **Bước 1 → Bước 4.1**, xuất `system_audit_refactor_playbook.md` (`UserFacing: true`, `RequestFeedback: true`) và **dừng lượt tại cổng Plan & Model-Switch Gate** để người dùng duyệt bảng chia MECE và kịp đổi từ model lập kế hoạch sang model thực thi (cũng như `/compact` nếu muốn).
   - *(Ngoại lệ duy nhất:* Chỉ bỏ qua điểm dừng 4.1 để chạy thẳng sang 4.2 trong cùng lượt nếu ngay trong tin nhắn đầu tiên người dùng chỉ định tường minh kiểu *"bỏ qua duyệt plan, giữ model hiện tại chạy thẳng Đợt 1..5 luôn"*.)

## Bước 1: Khảo Sát Codebase Read-Only (Cartography)

1. Liệt kê cấu trúc thư mục, số file và thống kê LOC theo từng phân hệ (loại trừ `node_modules`, `.venv`, `__pycache__`, artifact/media nặng).
2. Nhận diện:
   - **God-files / Monoliths** (`> 1.000 LOC`) cần chẻ nhỏ hoặc tách module.
   - **Pattern lặp chéo phân hệ** (I/O JSON/JSONL, timezone, DB connection/WAL, retry/HTTP backoff, OAuth/crypto, validation, notification, UI modal/table/CSS) để quy hoạch sớm **Tầng Dùng Chung (`Shared Primitives` & `Shared Integrations`)**.
   - **Cơ hội Design Patterns thực dụng:** Các cụm `if/elif` mở rộng theo loại (`Strategy/Registry`), gọi trực tiếp SDK/API ngoài (`Adapter`), logic nghiệp vụ trộn lẫn SQL/I/O (`Repository`), hoặc state ẩn (`DI/State Machine`).
   - **Luồng dùng AI lặp đi lặp lại trong hệ thống:** Các tác vụ/pipeline AI trong sản phẩm hoặc tooling đang gọi rời rạc/lặp mẫu — đánh dấu làm ứng viên chuyển hóa sang **`/run-workflow`**.
   - **Code tự viết phức tạp / nhiều edge-case:** Đánh dấu ứng viên thay thế bằng thư viện sẵn có trong repo hoặc thư viện ngoài đạt **7 tiêu chí**.
   - **Bề mặt bảo mật (Security Surfaces):** Entry point mạng/API/UI/CLI/MCP/Webhook, quản lý secrets/OAuth/token, truy vấn SQL/subprocess/file path, cơ chế auth/phân quyền, và cấu hình Docker/tunnel/CORS/logging.
   - **Điểm dễ gây hiểu nhầm flow cho AI (AI-Comprehension Hazards):** Naming mờ nhạt/trùng nghĩa hoặc lệch hành vi thực tế; magic side-effects khi import; global mutable state; luồng nhảy vòng nhiều tầng thừa hoặc fallback nuốt lỗi âm thầm; dual source of truth giữa DB/JSON/UI/Docs/Skills; comment/docs/skills lỗi thời mâu thuẫn với code hiện tại.
   - **Các điểm giáp ranh (Integration Boundaries):** DB <-> Domain <-> API/CLI/MCP <-> Web UI <-> Infra/Docker/Docs/Skills.
   - **Nhóm test tương ứng** để gắn đúng lệnh verify cho từng phần.

## Bước 2: Phân Chia MECE & Xếp Lịch 5 Đợt Bottom-Up

1. **Nguyên tắc chia MECE:**
   - Phủ 100% mã nguồn cần quản lý, **không trùng lặp file sở hữu** giữa các phần cùng chạy.
   - Quy mô mỗi phần vừa tầm `~4k–20k LOC`, tối đa 1–2 monolith lớn.
   - Tách rõ thư mục bên thứ ba/dữ liệu tĩnh (chỉ kiểm tra cơ chế nạp/schema/bảo mật biên, không audit code vendor).
2. **Sắp xếp 5 đợt Bottom-Up:**
   - **Đợt 1 (Tuần tự — Lõi):** Tạo tầng `Shared Primitives` (nếu chưa có) + audit/refactor lõi dữ liệu (DB, config, sync, backup), chuẩn hóa schema/contract và truy vấn an toàn.
   - **Đợt 2 (Song song 2A / 2B — Dịch vụ & Pipeline độc lập):** Chạy các miền nghiệp vụ tách biệt thư mục. Nếu có 2+ phân hệ dùng chung client/auth/scheduler, xếp phần **tạo `Shared Integrations` ở Nhịp 2A** và phần **tái sử dụng ở Nhịp 2B**.
   - **Đợt 3 (Tuần tự — Vỏ giao tiếp):** Audit & thu gọn API server / CLI / MCP server thành **thin adapters** gọi xuống tầng lõi/dịch vụ; chuẩn hóa input validation, auth/access boundary và error handling nhất quán.
   - **Đợt 4 (Song song — Bề mặt & Vận hành):** Frontend UI (module hóa JS/CSS, tránh XSS và state ẩn) || Infra/Docker/Sync/Skills/Docs (gia cố cấu hình bảo mật, cập nhật tài liệu & skills khớp 100% cấu trúc/flow mới sau Đợt 1–3 để AI không hiểu sai).
   - **Đợt 5 (Tuần tự — Phần Tổng Hợp Cuối):** Review toàn bộ hệ thống sau khi các phần trước đã commit, kiểm chứng khớp nối, bảo mật end-to-end, tính nhất quán flow/Single Source of Truth và xung đột trên mọi điểm giáp ranh, xử lý dứt điểm mọi tồn đọng rồi mới chốt release.

## Bước 3: 12 Luật Bất Biến (9 Luật Nền + 3 Luật Tối Ưu Mới)

Main Orchestrator (`coordinator`) và mọi Task/Part worker trong swarm phải tuân thủ nghiêm 12 luật sau:
1. **Git Hygiene & Quy Ước Nhánh / Worktree:**
   - Khóa rõ **1 nhánh tích hợp chuẩn (`<integration_branch>`)** cho toàn bộ Playbook (ví dụ: `refactor_local_system_audit`).
   - **Đợt tuần tự (Đợt 1, 3, 5):** Làm và commit trực tiếp trên `<integration_branch>`; chỉ `git add` đích danh các file thuộc Write Boundary (cấm `git add -A` / `git commit -a`).
   - **Đợt song song (Đợt 2A, 2B, 4):** Mỗi Task/Part worker chạy trên `workspace:"share"` (cô lập `git index`), commit trên nhánh riêng của mình rồi Main Orchestrator (`coordinator`) merge về `<integration_branch>` và chạy verify sau merge trước khi `kill` worker.
   - **KHÔNG merge vào `main` / KHÔNG push `origin`** cho tới khi Đợt 5 đạt 100% Verification Gate và qua Confirmation Gate Release.
2. **Khóa Phạm Vi Ghi (Write Boundary):** Chỉ sửa trong danh sách file/thư mục được cấp phép; mọi yêu cầu chỉnh sang phần khác ghi vào mục **Handoff Notes**.
3. **Luật Facade Tạm Thời:** Khi tách monolith, bắt buộc giữ facade/re-export tương thích ngược tại đường dẫn import cũ để không làm gãy các phần chưa chạy; Đợt 5 sẽ dọn sạch shim thừa.
4. **Luật Xóa Dead Code An Toàn:** Trước khi xóa bất kỳ symbol/route/flag/tool/file nào, bắt buộc `rg` kiểm tra tham chiếu trên **toàn repo**. Dead code thuần nội bộ không còn caller -> xóa ngay; thành phần public nghi thừa nhưng có thể được gọi từ phần khác -> gắn nhãn `[UNUSED-CANDIDATE]` vào Handoff Notes để Đợt 5 kiểm chứng toàn cục rồi xóa dứt điểm.
5. **Bảo Toàn Hành Vi & Đo Lường:** Giữ 100% hành vi sản phẩm hợp lệ (trừ bug/lỗ hổng bảo mật đã xác minh & dead code đã chứng minh không dùng); luôn báo cáo thống kê **LOC trước/sau** và danh sách đã xóa.
6. **Pragmatic DRY (Không Cực Đoan):** Chỉ gom dùng chung những phần lặp rõ ràng, có giá trị thực tế; tránh tách nhỏ quá mức hoặc tạo abstraction gượng ép làm tăng coupling / che mờ flow.
7. **Tối Ưu Tận Gốc (Root-Cause First, Không Vá Triệu Chứng):** Khi phát hiện bug, luôn truy tới nguyên nhân gốc (schema, invariant, state lifecycle, contract) để sửa & tối ưu thiết kế từ gốc kèm regression test; tránh vá víu cục bộ (`try/except` nuốt lỗi, `if` chắp vá, fallback che giấu bug).
8. **Bảo Mật Theo Nguyên Tắc Phòng Thủ Sâu (Security-by-Default):** Kiểm tra và bịt các lỗ hổng trong phạm vi sở hữu: không hardcode hay lộ secret/token vào code/log/response; validate & sanitize dữ liệu đầu vào tại boundary; dùng parameterized SQL, tránh `shell=True`/command injection, chống path traversal, XSS (`innerHTML` không escape) và SSRF; áp dụng đặc quyền tối thiểu & fail-closed cho auth/permission/network.
9. **Dễ Mở Rộng & AI-Legible Flow:** Thiết kế ranh giới module sạch, tách trách nhiệm rõ để mở rộng cục bộ không sửa dây chuyền. Đặt tên file/hàm/biến khớp chính xác hành vi; giữ luồng điều khiển & dữ liệu tường minh, tuyến tính (tránh magic side-effects lúc import, global state ẩn, fallback nuốt lỗi). Khai báo rõ type/schema/contract tại boundary, duy trì **Single Source of Truth**, và cập nhật/xóa ngay comment, docstring, docs hoặc skill lỗi thời khi đổi flow để AI ở các phiên sau không hiểu sai.
10. **Áp Dụng Design Patterns Thực Dụng:**
    - Bảng ánh xạ chuẩn: `Strategy/Policy` (nhiều biến thể/nhánh `if-elif`), `Adapter/Facade` (bọc thư viện ngoài, API/CLI/MCP hoặc tương thích ngược), `Repository/Data Boundary` (tách SQL/I/O khỏi nghiệp vụ), `Factory/Registry` (đăng ký handler theo key/config), `Pipeline/Middleware` (chuỗi xử lý nhiều bước độc lập), `DI/Composition Root` (bỏ global mutable state), `State Machine/Observer` (vòng đời nhiều trạng thái / tách side-effect).
    - **Guardrail chống Over-engineering:** Chỉ áp dụng khi có **≥ 2 biến thể thực tế** (hoặc điểm mở rộng rõ) hay để **cách ly ranh giới bên ngoài (Adapter)**; cấm tạo abstract class/interface thừa cho 1 implementation nội bộ; ưu tiên composition và giữ flow tuyến tính cho AI.
11. **Chuyển Hóa Luồng Dùng AI Lặp Đi Lặp Lại Trong Hệ Thống Thành `/run-workflow`:**
    - Khi gặp các **luồng nghiệp vụ hoặc vận hành của hệ thống đang dùng AI lặp đi lặp lại** (fan-out/map-reduce nhiều item cùng mẫu hoặc pipeline AI nhiều bước cố định), xem xét **chuyển hóa thành workflow script gọi qua `/run-workflow`** (đọc builtin skill `run-workflow` trước khi viết; dùng `ScriptPath`, ép JSON `schema`, đặt `role`, phân tầng `model` hợp lý) thay cho các hàm gọi AI thủ công rời rạc.
    - *(Lưu ý: đây là chuẩn tối ưu hóa mã nguồn/luồng AI của hệ thống đang xử lý, không dùng để thay thế cơ chế điều phối Wave của `/swarm`.)*
12. **Tiêu Chí Đánh Giá & Thêm Thư Viện Ngoài (7 Tiêu Chí):**
    - **Thứ tự ưu tiên:** `Reuse` (thư viện sẵn có trong repo) -> `Adopt` (thư viện ngoài đạt chuẩn) -> `Build` (chỉ tự viết logic đặc thù nghiệp vụ hoặc helper `< 30–50 LOC` không edge-case ẩn).
    - **Bộ 7 Tiêu Chí:**
      1. *Độ phủ bài toán:* Phủ ≥ 80–100% các case đang làm + edge cases chính, không phải hack.
      2. *Bảo trì & Cộng đồng:* Nguồn uy tín, còn bảo trì (hoặc ổn định hoàn thiện), không `deprecated`/archived.
      3. *Chất lượng & Type Safety:* Tài liệu rõ, API gọn, có TypeScript types / Python type hints chuẩn.
      4. *Bảo mật & Supply-Chain:* Nguồn chính chủ (PyPI/npm), không CVE nghiêm trọng chưa vá, cây dependency gọn, không hành vi bất thường.
      5. *Giấy phép & Chi phí:* Permissive (`MIT`, `Apache-2.0`, `BSD-2/3-Clause`, `ISC`), miễn phí/OSS rõ ràng.
      6. *Tương thích Stack & Footprint:* Khớp Python/Node/OS/Docker hiện tại, không xung đột dependency hay phình nặng image/bundle.
      7. *Khả năng thay thế:* Bọc được sau một **Adapter / Facade mỏng** để dễ mock test và thay đổi sau này.
    - **Ngưỡng Quyết Định:**
      - **Auto-Adopt (tự thêm + báo cáo về Main):** Đạt **7/7 tiêu chí**, license permissive, nhẹ/tương thích sẵn manifest & Docker, không đổi kiến trúc lõi; bắt buộc pin version + pass test + ghi rõ lý do trong báo cáo Đợt.
      - **Confirm Gate (dừng xin xác nhận):** Thư viện/framework cỡ lớn đổi kiến trúc hoặc thêm service/Docker layer nặng; license copyleft (`GPL`/`AGPL`/`SSPL`); trả phí/cần API key; hoặc phân vân 2 phương án trade-off lớn.

## Bước 4: Xuất Playbook SSOT & Chạy Tự Động Bằng `/swarm` 1 Tầng

### 4.1. Xuất Playbook (`system_audit_refactor_playbook.md`) & Dừng Tại Cổng Duyệt Plan / Đổi Model
Tạo artifact `<Artifact Directory Path>/system_audit_refactor_playbook.md` (`UserFacing: true`, `RequestFeedback: true`) làm **bảng điều phối Single Source of Truth**, gồm:
1. Mục tiêu North Star & 4 Trụ cột (+ Trụ cột 5 ở Đợt 5).
2. 12 Luật Bất Biến (theo Bước 3).
3. Sơ đồ lộ trình 5 Đợt (Mermaid `flowchart TD`, nhãn đặt trong `"..."`).
4. Bảng phân chia MECE & Checklist tiến độ (link `file://...`, LOC, Write Boundary, cột `Nhánh / Worktree`, `Commit`, `Trạng thái`, ghi rõ `<integration_branch>`).
5. Nhật ký Handoff Notes, `[UNUSED-CANDIDATE]`, Design Patterns / `/run-workflow` / Thư viện ngoài đã áp dụng.

**Điểm dừng bắt buộc sau Bước 4.1 (Plan & Model-Switch Gate):**
- Sau khi tạo `system_audit_refactor_playbook.md`, **TUYỆT ĐỐI KHÔNG gọi `swarm`, KHÔNG sửa mã nguồn** trong lượt này.
- Kết thúc lượt với thông báo ngắn gọn (3–5 dòng): (1) Link tới `system_audit_refactor_playbook.md`; (2) Nhắc người dùng **đổi sang Model thực thi mong muốn** trên thanh chọn Model (và chạy `/compact` nếu phiên khảo sát dài); (3) Hướng dẫn bấm **Proceed** (hoặc nhắn *"Tiếp tục thực thi Playbook"*) để Main tự động điều phối trọn gói Đợt 1 → 5 bằng model vừa chọn.

### 4.2. Điều Phối `/swarm` 1 Tầng Trong 1 Conversation (Sau Khi Người Dùng Duyệt Plan & Chốt Model)
Đọc builtin skill `native_swarm_coordination` (`<appDataDir>/builtin/skills/native_swarm_coordination/SKILL.md`) hoặc `native_swarm` và vận hành trực tiếp 1 tầng:
1. **Khởi tạo & đồng bộ Model cho 1 `/swarm` duy nhất:**
   - Gọi `swarm{action:"title", ...}`. **Bỏ `narrator` & `monitor`** khi Đợt chỉ có `≤ 2` worker (chỉ thêm `monitor` khi có đủ `3` worker chạy lâu).
   - Luôn để trống `model` khi `add` (mặc định ăn theo model thực thi người dùng vừa chọn cho Main) trừ khi người dùng chỉ định tên model cụ thể. Nếu người dùng đổi model giữa chừng khi swarm đã mở, gọi `swarm{action:"model", name:"all"}` (khi các worker đang `waiting`/`stopped`) để đồng bộ toàn bộ worker sang model mới trước khi giao Đợt tiếp theo.
2. **Mở tuần tự từng Đợt (1 -> 5, trần cứng `≤ 3` worker đồng thời):**
   - Main `swarm{action:"add"}` trực tiếp **`1–2` Task/Part worker (tối đa `3`)** của Đợt hiện tại (không qua `wave-<w>-orch`); **tái sử dụng worker đang `waiting`** qua các Đợt tuần tự:
     - Đợt tuần tự (Đợt 1, 3, 5): `workspace:"inherit"` trên `<integration_branch>`.
     - Đợt song song (Đợt 2A/2B, Đợt 4): `workspace:"share"` theo Write Boundary MECE.
     - **Checklist bắt buộc trong Brief của mỗi Task/Part Worker:**
       1. Đọc `.agents/skills/local-plan-orchestrator/SKILL.md` (Chế độ Tự động) và **lập trước artifact `implementation_plan.md` (`UserFacing: true`, `RequestFeedback: false`)** trong thư mục artifact của worker — bắt buộc chạy `rg` thật để khóa **Tầng 1 Impact, Contract & Parity Matrix** trước khi sửa dòng code đầu tiên.
       2. Thực thi bám sát 4 Trụ cột (Đợt 5 đủ 5 Trụ cột) + 12 Luật trong đúng Write Boundary được cấp.
       3. Tự chạy sạch **Tầng 2 Deterministic Gate** (test module + caller/contract, typecheck/lint/schema sync), commit đích danh file trong Write Boundary và báo `@coordinator [done]` (≤ 25 dòng, kèm link tới `implementation_plan.md` của worker).
   - **Không double-review:** Thay vì vừa mở `wave-<w>-verifier` vừa chạy Blind Audit, mỗi Đợt Tier M/L dùng thẳng **Blind Audit qua `run_workflow`** (`ScriptPath="<abs-repo>/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py"`, `mode: "wave"`, truyền **`1–3` vai động `roles`** sát rủi ro của Đợt, model `"inherit"`, read-only không chạy test/build). Với Đợt nhỏ Tier S, chỉ cần `1` vai review gộp.
   - *(Tùy chọn Mega-Wave:)* Chỉ khi 1 Đợt/Part đơn lẻ quá lớn (`≥ 5–6` task con độc lập rõ theo module) mới tách riêng qua `invoke_subagent(TypeName="teamwork", Prompt="[skip-interview] ...")`.
3. **Ngủ chờ & xử lý `BLOCK`:** Main ngủ bằng `swarm_wait` (không polling). Nếu Blind Audit trả `BLOCK`, giao thẳng findings cho `@<task-worker>` sửa gốc + regression test rồi **re-audit delta-only** (`base_ref: "<pre_fix_commit>"`) tối đa 2 vòng; quá 2 vòng vẫn fail -> dừng theo Mục 4.3.
4. **Khi Đợt `W` đạt `PASS` (`0 BLOCK`):**
   - Nếu là Đợt song song (`share`): Main merge lần lượt các nhánh của Đợt về `<integration_branch>` và chạy lại verify sau merge (qua worker hoặc verify nhanh).
   - Giữ worker `waiting` nếu Đợt sau dùng lại ngay; chỉ `kill` worker hết việc **SAU KHI** thay đổi đã nằm an toàn trên `<integration_branch>`.
   - Cập nhật trạng thái, commit hash, LOC delta, `[UNUSED-CANDIDATE]` & Handoff Notes vào `system_audit_refactor_playbook.md`.
   - In **Báo cáo tổng hợp Đợt `W` (5–10 dòng)** lên Main Conversation và **mở ngay Đợt `W+1` trong cùng lượt** (không dừng hỏi).

### 4.3. Chính Sách Dừng Bắt Buộc (Stop / Confirm Gates)
Chỉ dừng lượt và hỏi người dùng (báo gọn 3 ý: *Nguyên nhân — Trạng thái hiện tại — 2–3 phương án kèm `(Recommended)`*) khi chạm 1 trong 2 nhóm:
1. **Lỗi nghiêm trọng (Critical / Unrecoverable):** Đợt/Task fail > 2 vòng sửa hoặc đụng vấn đề kiến trúc tầng nền; lỗi hạ tầng/môi trường/thiếu secret/hỏng DB/git conflict không an toàn; hết quota không có model thay thế.
2. **Confirmation Gates:**
   - Yêu cầu đầu vào còn mơ hồ lớn ở Bước 0.
   - **Plan & Model-Switch Gate sau Bước 4.1:** Dừng chờ người dùng duyệt `system_audit_refactor_playbook.md` (`RequestFeedback: true`) và chọn Model thực thi trước khi mở `/swarm` Đợt 1.
   - Hành động phá hủy / khó đảo ngược (xóa dữ liệu/bảng DB thực, migration có nguy cơ mất dữ liệu, breaking contract ngoài phạm vi).
   - Thêm thư viện ngoài vượt ngưỡng Auto-Adopt (lớn/đổi kiến trúc, license copyleft `GPL`/`AGPL`/`SSPL`, trả phí/API key).
   - **Release Gate sau Đợt 5:** `merge main`, `git push origin main`, redeploy production Docker (trừ khi người dùng đã ủy quyền chạy thẳng tới release ngay từ đầu phiên).

### 4.4. Hoàn Tất Đợt 5 & Bàn Giao
Sau khi Đợt 5 đạt Tầng 2 + Wave Audit `PASS`:
1. Main Orchestrator **bắt buộc** chạy **Final Cumulative Blind Audit** qua `run_workflow` với `ScriptPath="<abs-repo>/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py"` (`mode: "cumulative"`, `tier: "auto"`, `max_reviewers: 3`, `reviewer_model: "inherit"`, `output_path: "<Artifact Directory Path>/audit_final.md"`) trên toàn bộ diff của `<integration_branch>` so với nhánh gốc (`main`/`origin/main`).
2. Nếu còn bất kỳ `BLOCK` nào -> sửa gốc + thêm regression test -> chạy lại verify + **delta-only re-audit** (`base_ref: "<pre_fix_commit>"`), tối đa 2 vòng; quá 2 vòng -> dừng theo Mục 4.3.
3. Chỉ khi đạt **`verdict == "PASS"` (`0 BLOCK`, độ phủ file `100%`)**: đăng `[done] <tóm tắt>` (không `@`) lên board để `monitor` dừng theo dõi, xuất `<Artifact Directory Path>/walkthrough.md` (`UserFacing: true`, `RequestFeedback: false`), báo cáo kết quả tổng thể (kèm `audit_final.md`) và dừng xin confirm tại **Release Gate** (nếu chưa được ủy quyền trước).
