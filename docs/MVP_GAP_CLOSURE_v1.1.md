# Denvoy — MVP 功能缺口修復與完整驗收規格

**版本：v1.1 | 日期：2026-12-14 | 狀態：供工程師執行及產品負責人驗收**  
**Repository：** https://github.com/nardo-kong/Denvoy  
**審查基線：** `main` / `7db7704a7bdd5231064f3ae548c66426a162f0b6`（2026-12-11）  
**原需求：** `Agent_Messenger_Requirements_v1.0.md`（以下簡稱 PRD v1.0）  
**用途：** 補充而非取代原需求；明確調整實施順序、定義用戶聊天 MVP、列出缺陷與完整測試 Gate。若工程師已提交更新，先將本文件的缺口與最新 commit 對照，不重複修復已驗證項目。

---

## 0. Executive decision / 工程執行指令

Denvoy 首先是一個獨立聊天軟件，其次才是通用 Agent Communication Platform。第一個里程碑必須是：兩個從未使用過 Denvoy 的普通人，透過正常 UI 完成帳戶啟用、建立聯絡關係、私聊；第三個普通人可加入群組。過程不能依賴工程師、SQL、curl、API 文件或預先 seed 的聊天／ContactGrant。管理員可透過正常 UI 建立租戶、邀請及批准聯絡，但不能要求工程師為每對用戶寫入資料。

**當前判定：** 目前有可運行架構及真實聊天 API；邀請註冊、私聊及群聊已實作，但完整新用戶 onboarding 未打通，前端及權限仍有風險。不能宣稱完整 P0 已完成。允許在隔離測試環境使用合成資料進行內部測試；禁止直接向真實酒店客戶或員工開放。

**執行原則：**
- 先完成 Gate A（Human Messaging MVP），再擴展 Gate B（PWA/Push/運維），最後 Gate C（真實 Agent Integration）。安全、資料可靠性及測試隔離在第一天即須處理；Push 的真機 technical spike 可和 Gate A 並行，不等 UI 全部完成。Gate 分階段驗收不代表縮減 PRD v1.0 的 P0。
- 保留自研 React/TypeScript、FastAPI、PostgreSQL、WebSocket、durable outbox、Docker Compose 架構。沒有證據支持推倒重寫。禁止引入必須付費才能運作的 Chat/Push/Identity SaaS、SDK、軟件或服務。
- 每個缺陷先寫可重現測試（或最小可驗證案例），再修復，再以同一測試證明 PASS；附原始碼 commit、測試命令及結果。未重現者須附反證及適用範圍，不得默默關閉工單。
- UI 必須接入真實 API，所有按鈕具實際功能；正常用戶流程不得靠 seed、自動登入、直接 API、假資料、Toast 代替後端操作。Mock 可用於隔離外部業務或錯誤注入，不可代替核心流程的 E2E 驗收。
- 涉及公開註冊、跨租戶通訊、身份驗證政策、個人資料曝光、Agent 授權、授權條款或大範圍架構變更，需 ADR 及產品負責人確認。其餘工程決策可自行完成並記錄。

## 1. 現況與證據

本次靜態審查讀取最新 main、原 PRD、README、Acceptance Report、資料模型、API、前端、worker、測試。未在本輪重新執行完整 Docker/DB/Browser/真機測試；下列 PASS 記錄來自倉庫工程報告，而非本輪獨立運行證據。問題按「缺失 / 原碼可確認 / 風險待重現 / 測試未執行」區分。

| 能力 | 基線狀態 | 證據及限制 |
|---|---|---|
| 邀請制新帳戶 | 已實作 | Admin 生成一次性 link；Login.tsx / auth.py 設定名稱和密碼、建立 User、TenantMember、Principal、Session；不是公開註冊 |
| 既有帳戶加入另一租戶 | 缺失 | redeem_invitation 遇到有 password_hash 的帳戶直接 409 account_exists，未見 authenticated accept 流程；登入後亦應保留 invite context |
| 用戶聯絡關係 | 部分 | Admin API 可建立雙向 ContactGrant；Contacts.tsx 只展示已授權人員；Admin.tsx 沒有會員選擇和 contact-grant UI；無 request/accept |
| 普通用戶私聊／群聊 | API/UI 已有 | createDirect/createGroup、message POST、列表及會話；前提是已存在 ContactGrant；E2E 未跑 |
| 群組 lifecycle | 部分 | API 有改名、成員加入/移除、owner transfer；UI 管理功能不足 |
| 發送／歷史／已讀／未讀 | 部分 | 資料庫 seq、idempotency、REST 和 WS；存在 UI 去重、gap sync、read、history preview 等缺陷 |
| 管理後台 | 部分 | Invite/reset/Agent/credential/grant UI；會員列表、聯絡管理、identity/context、失敗事件等需補齊 |
| PWA / Web Push | 已實作未驗證 | manifest、SW、VAPID、worker；未跑真機，存在裝置撤權及錯誤處理風險 |
| Agent Gateway | 基本已實作 | Registry、scope、grant、identity、signed webhook、send、Echo；需負向及故障測試 |
| Elli / SF 真實 Connector | 缺失 | 只有 connectors/common 及 connectors/echo；seed 的名稱不等於真實業務連接 |
| 測試及 CI | 部分 | 17 個 backend tests 報告通過；無 Playwright E2E/Actions workflow；無真機、load、fault injection、restore 實測證據 |
| 商用及授權 | 待審查 | LICENSE_INVENTORY.md 已有；psycopg LGPL 未簽核，transitive SBOM/notice 未完成；repo 為 public，應確認是否有意 |

基線 `docs/ACCEPTANCE_REPORT.md`：26 項場景中 5 PASS（包含 API / manual 限定）、11 PARTIAL、9 NOT RUN、1 N/A（T18）；不等於 26 項驗收通過。17 個 pytest tests 與 26 個場景不是同一分母。

## 2. MVP 範圍及產品決策

### 2.1 本輪 Gate A 最小業務價值

使用者 A/B/C 可從空白或獨立測試租戶開始，由管理員透過 UI 建立邀請；A/B 分別註冊登入，建立雙向聯絡授權、發起私聊、互相收發、歷史、未讀、已讀、引用；A/B/C 群聊、成員管理；正常斷網／重連不漏訊息。Agent 關閉仍能正常使用。包括獨立 session、帳戶切換、租戶安全、基本 Admin 和 Responsive UI。Gate A 仍為內部 MVP，而非可以向客戶承諾的 WhatsApp 替代品。

### 2.2 註冊與聯絡政策（必須明確落地）

PRD v1.0 AUTH-01 明確採邀請制並禁止公開註冊；CHAT-02 要求 default-deny，不提供公開全域搜尋。此次用戶要求「能夠註冊、用戶互相對話」，未明確要求完全公開註冊。以下保守預設可直接執行，無須等待公開註冊政策決定：

| 決策 | 本輪預設 |
|---|---|
| 註冊 | 邀請制不變。登入頁明確提供「接受邀請／註冊」入口及使用說明（可貼上邀請 link/code）；沒有有效邀請不建立帳戶。首位租戶 Admin 由 Operator 建立。 |
| 聯絡人 | 新增自助、經同意或管理員批准的聯絡流程。預設可由 Admin 透過 UI 選擇會員並授權（必做）；建議同時新增受租戶政策控制的精確聯絡邀請/request/accept（本輪產品新增需求，預設啟用於專用內測租戶）。 |
| 酒店／HR 租戶 | 預設 admin-only 授權，不可搜尋全租戶其他客戶；可用業務授權、已知聯絡邀請加入對話。不得因知道 Email 即取得他人資料。 |
| 既有帳戶 | 登入後驗證 invitation 與本人身份、加入目標租戶；禁止覆蓋原密碼、帳戶劫持或建立重複 user。 |
| 公開 Sign up | 未批准，不實作公共全域註冊、不自動給 tenant/admin 權限。若產品負責人希望兩人只靠公網 URL 自行註冊，另提受控測試 workspace enrollment code、開關、有效期、限流及信箱驗證方案；默認關閉，須批准後才啟用。 |
| 跨租戶 | 不允許通訊。用戶可以加入多個租戶，切換後只見該租戶資料。 |
| 聯絡權撤銷 | 提交 ADR 明確 DM 現有歷史與新發送語義；MVP 安全預設：撤銷／block 後不准雙方繼續發起及發送 DM，既有歷史僅在合法 membership 且政策允許時可讀；不自動解除獨立群組 membership。租戶停用及群組移除仍禁止服務端讀寫。 |

上表自助 contact request 為本次建議的產品增量，非原 PRD 已確認功能。應作為 Gate A 預設補強；若產品方只接受 admin-controlled contacts，須保留完整 UI 授權路徑並標註普通用戶無自行加好友能力，不能宣稱任意註冊用戶可直接聊天。

## 3. Workstream A1 — 帳戶、註冊及聯絡人（最高優先級）

| Ticket | Requirement / Implementation | Acceptance |
|---|---|---|
| MVP-01 | Login + Accept Invitation：登入頁提供入口，接受 link 或 token；展示目的租戶的非敏感資訊、名稱/密碼（至少 12 字符）及錯誤；不顯示未驗證個資；成功後落在正確租戶。 | A 從新 browser context 開啟有效 invite 完成註冊；無 invite、錯誤/過期/已用 token 均拒絕；刷新仍可登入。 |
| MVP-02 | 既有帳戶 join tenant：獨立受驗證的 accept route，例如 POST /auth/invitations/accept；先登入同一 email；invite 必須 purpose/tenant/email/expiry 一致；交易內 lock token、建立/恢復合規 membership + principal、consume。明確處理已加入／已停用會員，不由邀請自動繞過停用政策。 | A 先加入租戶 A，再接受租戶 B 邀請；仍只有一個 user，原密碼不變；錯誤帳戶、重放、競態皆拒絕；切換後資料隔離。 |
| MVP-03 | Admin Tenant Member UI：本租戶會員列表（分頁及管理員限定搜尋）、狀態/角色、邀請、撤銷/重發未用 invite、停用/恢復、reset link；Operator 有租戶建立/首位 admin 流程。新增 API 時保留權限與審計。 | Admin 不使用 API 手動操作即能邀請 A/B/C，查看狀態，撤銷邀請／停用；普通 member、外租戶 admin 無法操作；admin 不得因此讀取聊天正文。 |
| MVP-04 | Admin Contacts UI：從本租戶會員 picker 選擇 A/B，建立、列出、撤銷 ContactGrant；重複 grant 冪等；不能跨租戶／自己授權自己；不要求輸入 UUID。 | 在全新 tenant 中邀請 A/B 後，Admin 只用 UI 完成授權；雙方重新同步可見對方並開始 DM；撤銷效果符合 2.2。 |
| MVP-05 | 自助聯絡邀請：受 tenant policy `admin_only` / `mutual_invite` 控制；建議 UI「Add contact」生成一次性、高熵、限時、可撤銷的 contact invite link/code；另一個已登入同租戶 human 兌換成 pending request，由發出者確認才建立 ContactGrant。拒絕/撤回/過期/重複/自己/停用/跨租戶均處理。無全域搜尋；若提供精確 handle 搜尋，僅在明確 opt-in 且同租戶限流，不能枚舉。 | 在 mutual_invite 測試 tenant，A/B 不靠 Admin 為每對人批准：A 分享邀請、B 接受、A 確認後雙方可聊天。未批准前不能列出/發送。admin_only 租戶同一入口不可越權。 |
| MVP-06 | 聯絡人更新：新增/撤銷 grant/request 後 UI 重新抓取或收安全事件；明確 empty state（Add contact 或 Contact admin）；拒絕、過期、blocked 狀態清楚。 | A/B 在線時完成聯絡後在 UI 可見對方，無需改 DB；刷新或重新登入結果一致。 |
| MVP-07 | Auth 安全：一次性 invite/reset 在 transaction 內原子 consume；reset 成功後登入頁清楚提示；避免 reset 畫面要求無關 email；敏感 URL token 使用後清理、Referrer-Policy/no-store、代理 access log 不記錄 query token；管理員發 link 必須經可信渠道。 | 並發兌換 20 次同一 token 只成功一次；無法使用他人的 tenant invite、重設已失效 token；token 不出現在 log／第三方 referrer；舊 session 撤銷。 |
| MVP-08 | Account / tenant / session：維持最新 commit 的跨 tab auth epoch；確保舊請求回應、WS 及 toast 不會污染新帳戶；登出真正撤銷 server session（網絡失敗不假報成功）；停用策略、last admin、雙裝置撤銷。 | 用不同 browser profile A/B 可同時聊天；同 profile 跨 tab 換帳戶時全部清除舊資料；撤銷單一裝置不誤傷其他有效裝置；停用不再讀寫。 |

### 3.1 建議 API / Data Model 增量（可按現有 conventions 調整）

基於 `/api/v1`，T = `/tenants/{tenant_id}`。保留現有 endpoints，新增或完善：

| Endpoint | 語義 |
|---|---|
| POST /auth/invitations/accept | authenticated existing account，token 只能匹配自己的 email |
| GET T/admin/members | 管理員分頁查詢會員；僅必要欄位 |
| GET T/admin/invitations / DELETE T/admin/invitations/{id} | 列出狀態，不返回原 token；撤銷未用邀請 |
| GET/POST T/admin/contact-grants / DELETE T/admin/contact-grants/{id} | 管理員列出、建立、撤銷，校驗同租戶 |
| POST T/contact-invites | 生成一次性 link/code；回傳明文一次 |
| POST T/contact-invites/redeem | 兌換為 pending request，不自動建立聯絡權 |
| GET T/contact-requests | 僅列本人 incoming/outgoing、分頁 |
| POST T/contact-requests/{id}/accept 或 reject/cancel | 只有有權方能操作；接受與 grant 同一交易 |

可增加 `contact_invites`、`contact_requests`、tenant `contact_policy`（default admin_only）、邀請撤銷欄位；使用 Alembic forward migration，不刪表。Token 只存 hash，限 tenant、人類角色及用途、期限、一次性。聯絡 grant 唯一 canonical pair；所有 request transitions 原子、審計不記 token/聊天正文。所有 UI 操作必須使用 human session、CSRF 和 server-side authorization，不能使用 Admin secret 作為一般用戶憑證。限流防止邀請 spam、token guessing、用戶枚舉。

## 4. Workstream A2 — 完整 Human Messaging UX

| Ticket | 要求 | 驗收 |
|---|---|---|
| MVP-09 | Chats：可搜尋本人會話名稱、未讀/時間/最後可見訊息、分頁、正常空白/載入/錯誤；DM 顯示對方名字，不顯示自己或 generic Direct message。 | 新建 DM 後兩端在正確列表可見；不需 reload；超過 50 chats 可找回；新成員看不到 pre-join preview。 |
| MVP-10 | Direct Chat：Contacts → Message；恰好兩個 principal，雙方有效及具聯絡權；canonical pair 唯一；雙方同時建立返回同一 ID。 | A/B 從 UI 相互發起，只有一個 DM；C/外租戶不能讀寫；Agent 停止仍能收發。 |
| MVP-11 | Group Details：建群、查看成員、改名、加入／移除、退出、移交 Owner；明確角色和確認提示；新加入僅從 joined_seq 之後可見。提供合規 Agent 加入入口，普通成員不可超權。 | A/B/C 建群互相發送；移除/重加、owner transfer、停用 owner、上限 50 人；所有管理操作可用 UI 且即時更新。 |
| MVP-12 | Message composer：中英文、Emoji、長文本、換行、IME、引用、結構化 mention；發送中／已持久化／失敗；重試同一原始 payload + client ID；未完成草稿隔離。 | IME composition 不意外送出；空白／超長拒絕；8,000 Unicode 字符邊界；跨群引用被拒；mention 與實際選人一致，編輯文字不會殘留隱形 mention。 |
| MVP-13 | History：按 seq 排序、向上分頁、保持滾動位置；位於底部才自動捲動；讀舊消息顯示新訊息提示；跳到首未讀或最新位置。 | 150+ 訊息連續分頁不重複/漏失，讀舊消息時到新訊息不跳底。 |
| MVP-14 | Read/unread：Server authoritative；DM 顯示對方已讀位置；只有前台實際呈現可見消息才標已讀，不因收到 WS/push/背景同步而讀；本人消息不計未讀。 | 兩裝置、前後台切換、讀舊消息、部分已讀；未讀數永不 NaN/負數；收件方讀後發件方狀態更新。 |
| MVP-15 | Preferences：mute/unmute、archive/unarchive UI；新訊息按 PRD CHAT-06 恢復封存列表；歸檔不刪資料，靜音不影響未讀。 | 操作立即同步、重開仍保留，mute 不推送，新訊息恢復 archive；非本人不能改 preference。 |
| MVP-16 | Responsive 及語言：維持現有設計，不作無謂重構；繁體中文/English 可切換，手機底部導航、聊天頁獨立、桌面雙欄、safe area、dvh、鍵盤、44px touch、長文本及 focus。 | 360/390/768/1024/1440 px 截圖及真實 iOS/Android 鍵盤驗收，無橫向溢出／遮擋／裁切；返回保存列表位置及草稿。 |

不新增公開社交目錄、朋友圈、音視頻、附件、訊息編輯撤回、E2EE、Native App；圖片/PDF/Rich Card 仍為 P1。若原始要求涉及未完成 UI（例如語言、聊天列表搜尋、Admin 群組元資料），不可因現有 API 已有而當作完成。

## 5. Workstream A3 — 缺陷修復清單（含安全及可靠性）

優先級 S0：資料洩漏、越權、資料破壞或訊息可靠性硬阻塞； S1：核心產品使用或測試證據阻塞； S2：非阻塞改善。以下為基線原碼審查結果，並非全部已 E2E 重現；所有項目都須有 Regression Test 或有證據的 not-applicable 說明。

| ID | Priority / 狀態 | 發現與修復要求 | Source / Test |
|---|---|---|---|
| BUG-01 | S0 / 原碼可確認 | `conv_summary` 直接使用全群 latest_message，serializer 的 visible_after 只限制引用正文，會洩漏加入前最後訊息。所有列表、摘要、Agent API、搜尋、WS 均應按 recipient epoch/seq 過濾。 | conversations.py 69–89；messaging.py 47–81,315–322；A15 |
| BUG-02 | S1 / 原碼可確認 | Optimistic bubble、WS、HTTP ACK 只靠 message.id 不足；WS 先於 ACK 會重複。以 server ID + scoped client_message_id 合併並以 seq 排序；ACK/WS/poll 任意順序一致。 | App.tsx 146–155,306–379；A10 |
| BUG-03 | S0 / 原碼可確認 | 同步使用最後收到的 seq，若收到 6 但漏 3，after_seq=6 永遠漏 3。追蹤 contiguous cursor（由初始可見 window 起始）、gap detection、立即補洞、has_more 分頁直至 high-water，定期 reconciliation 兜底。重連/foreground/resync 立即抓取。 | App.tsx 266–289；A11/A12 |
| BUG-04 | S1 / 原碼可確認 | unread_count 被 undefined 覆蓋再加一，產生 NaN；duplicate events 亦可能多計，read.updated 不應無條件清零。使用服務端權威狀態及單調 cursor；未讀計算整數非負。 | App.tsx 157–189；A09 |
| BUG-05 | S0 / 高風險 | WS fan-out 依快取 conversations；撤權 NOTIFY 遺失、非回 ping 客戶端、tenant/Session 停用可保留舊權限。不可只靠 heartbeat/NOTIFY；發送時驗證當前 session、tenant、principal、conversation membership/epoch，撤權後不再發送，timeout 清理；新建 DM/群組即時加入有效訂閱。 | realtime.py；routers/realtime.py；A13/A14 |
| BUG-06 | S0 / 高風險 | 發送前驗權、之後才鎖 conversation；add/remove 無一致鎖序及重新讀取；並發撤權/重加入可能非法讀寫。定義統一交易鎖序、鎖內重新授權，覆蓋 human/Agent/grant/epoch；idempotent retry 亦要驗權。 | messaging.py 92–209；conversations.py 400–490,564–585；A14 |
| BUG-07 | S0 / 原碼可確認 | PushSubscription 與 LoginSession 沒有強綁定；logout/reset/revoke 未同步撤銷相關 device binding。按 Session/device 維持有效 subscription，停用/登出撤權，worker 發送前 revalidate；用戶多裝置不能互相誤傷。 | auth.py 193–216,269–298；models.py PushSubscription；B05 |
| BUG-08 | S0 / 原碼可確認 | push.subscribe 不同 user 使用相同 endpoint 時先 revoke 舊 row 再 insert，但 endpoint unique，可能 500。使用原子轉移/更新，舊 user 立刻失去綁定；前端 getPushState 不能只看 browser sub，須對比 server binding。 | routers/push.py；pwa.ts；B05 |
| BUG-09 | S0 / 原碼可確認 | WEBHOOK_ALLOW_PRIVATE 預設 true，production validate_runtime 未 fail closed；push endpoint 只在訂閱時 DNS 檢查，callback check 到 HTTP client 連線存在 TOCTOU。Production/staging 安全預設、出站 allowlist、禁止 private/loopback/link-local/metadata/multicast 等非批准目的地，實際連線 DNS/IP 驗證、無 redirect；私有 Agent 若必要僅明確 allowlist＋網絡隔離。 | config.py；worker.py 74–173；push.py；C06/B06 |
| BUG-10 | S0 / 原碼可確認 | conftest 對 TEST_DATABASE_URL 無強制 DB 名／環境 guard，之後 TRUNCATE CASCADE。獨立 disposable postgres service、專用 credentials/DB，必須 fail closed，拒絕非測試名稱及 production DSN；不允許拿真實 db 當 fixture。 | tests/conftest.py；A00 |
| BUG-11 | S1 / 原碼可確認 | Push worker 對部分非 2xx（例如 400/401/403/413）未標失敗；多 device 一個 retry 可能重推已成功 device。獨立 device delivery id/state，正確區分 2xx、404/410、429、5xx、永久錯誤、TTL。 | worker.py 174–235；B06 |
| BUG-12 | S1 / 原碼可確認 | echo_demo 看到任何既存 agent message 即成功，超時只 print。必須使用本次唯一 client ID / event ID / reply_to 驗證正確 Agent/Conversation，timeout non-zero。其他 smoke script 同樣核對。 | scripts/echo_demo.py；C01 |
| BUG-13 | S1 / 原碼可確認 | 同 ID 只比較文字/type；mentions、quote、version 不同仍返回舊消息。對正規化完整 payload fingerprint 比較；同內容同 ID 冪等，差異 409。 | messaging.py 118–131,flush exception path；A10 |
| BUG-14 | S1 / 原碼可確認 | Push payload 有 tenant_id，SW notificationclick 只傳 conversation；多租戶可能打開錯 tenant 或丟失登入後跳轉。安全路由保留 tenant/conversation pending target，登入後驗權，未授權不顯示內容。 | public/sw.js；App.tsx 291–305；B04 |
| BUG-15 | S0 / 風險待重現 | Invite/reset token 查詢沒有可見 row lock，並發 token 使用可能雙成功/500；租戶 admin reset 全域帳戶的信任邊界需評審，不能只憑管理員可見 email 即重置其他租戶身份。 | auth.py 86–175,205–216；admin.py 120–150；A02/A04 |
| BUG-16 | S1 / 風險待重現 | 新 DM/群組建立未見 notify，既有 recipient WS 不即時獲新 membership；列表/對話可能需等輪詢且 30s poll 不等於即時。安全發佈 membership changed 至合法 recipient，更新 subscription 並補漏。 | conversations.py 200–331；App.tsx；A07 |
| BUG-17 | S1 / 原碼可確認 | 非當前 tab／背景/讀舊消息可能直接歸零 unread 或自動 markRead(high_water_seq)，未證明實際閱讀；read.updated WS 只給自己，DM peer read receipt 未完整。 | App.tsx 106–189；realtime.py；A09 |
| BUG-18 | S1 / 風險待重現 | UI offline 提示說會自動 retry，實際只見 manual retry；HTTP send 期間切換會話、舊 async response、reconnect gap、排序及 request 取消需驗證。保持未送原始 payload；若手動才 retry，UI 必須如實說明。 | App.tsx 106–136,260–390；Conversation.tsx；A11/A16 |
| BUG-19 | S1 / 原碼可確認 | enablePush 在 Notification.requestPermission 前 await 網絡；iOS transient user activation 可能失效。先預取 key 和 SW ready，使用明確 user click 在合適時機請求；install-required 優先判斷，state/error 可見。 | pwa.ts；B02/B03 |
| BUG-20 | S0 / 風險待重現 | queued webhook 只 recheck active grant/member，未看到 identity/context revision 或 delivery mode/epoch 重新檢查；撤銷／改綁後不應送舊業務身份。明確 snapshot 與 revoke 語義，worker/connector 驗證最新 version；`mention_only` 的歷史讀權限須與已授權可讀範圍一致。 | messaging.py 209–280；worker.py 105–171；agent_api.py；C05/C06 |

另外驗證：Agent DM grant 建立是否能由正常授權流程完成；SF 不可加群，即使 generic Admin UI 預設 dm,group；人類不能偽造 agent sender；真正跨租戶 Agent 測試必須向另一租戶資源送有效 token，而非只測未授權同租戶或壞 token；不要以 `pytest.raises(Exception)` 吞掉不相關失敗。完整 WebSocket 測試須運行真實 listener / 多 client，不能只有握手及 ping/pong。

## 6. Workstream B — PWA、Web Push、正式測試環境及運維

- B-F01：提供隔離 staging HTTPS/WSS（受手機信任的 TLS，不用普通 HTTP LAN）；測試用戶自行從 URL 開啟、不必安裝。可使用已批准的私有測試網絡，禁止把 seeded admin 開放全網。更新 PWA manifest、icons、install guidance、SW version 更新策略。Cache 只允許靜態資源，不保存聊天/身份資料。
- B-F02：實作 profile 通知狀態、iOS 安裝引導、enable/disable/test；權限拒絕或不支援時仍正常聊天。iOS 必須在加入主畫面後由用戶動作授權；Android/desktop 使用 capability detection。
- B-F03：自研 RFC 8291 aes128gcm / VAPID 必須用 RFC 測試向量、獨立解密／JWT 驗證及真實瀏覽器證明；檢查 payload size、keys pair、endpoint audience、TTL。若維護成本或安全風險高，優先改用經授權審查的成熟免費 library（MPL 不等於禁止商用，仍需履行義務）；不自行發明加密。
- B-F04：Push 不攜帶聊天正文、Event/HR/付款資訊；多租戶、登出、撤權、帳戶切換及多裝置正確綁定；provider acceptance ≠ device receipt ≠ user read；worker 各 device 去重及狀態、backoff、過期和死信，任何 provider 故障不影響發送消息。Push 失敗仍須重連補漏。
- B-F05：原 PRD NFR-01 負載驗收：2–4 vCPU、4–8 GB RAM、100 concurrent WS、20 messages/s 持續 10 分鐘、至少 100,000 條歷史消息、最大 50 人群組；記錄環境/RTT ≤100 ms、P50/P95/P99、CPU/RAM/DB、錯誤及逐條對帳。Optimistic P95≤100ms、commit ACK≤500ms、在線收件≤1s、50條歷史/列表≤500ms、恢復首批≤3s；零遺失、重複 DB、未授權交付。原始 threshold 不可擅自放寬。
- B-F06：備份恢復、空庫 migration、現有 DB 升級、worker/API restart、outbox claim lease recovery、多 process LISTEN、丟失 NOTIFY、webhook timeout-after-accepted；用獨立測試 DB 演練 restore，核對資料/密鑰/配置、耗時、消息計數與權限。
- B-F07：安全測試：XSS、CSRF、Origin、rate limit（原 PRD human 60/min、agent 120/min 可配置）、payload length、SSRF、登入枚舉、secret/log redaction、HTTP headers、DB tenant constraints、Admin 不能讀未加入私聊。production fail closed；無未處理 High/Critical 安全問題。
- B-F08：CI（GitHub Actions 在現有額度內或本地免費 runner，不要求付費）：pytest + disposable Postgres、TypeScript check/build、frontend unit tests、Playwright、dependency/container scans、SBOM/licence；失敗非零 exit、保存 junit/log/screenshots/trace。若不能使用 hosted Actions，提供完全可重現本地 runner，同樣 Gate。版本固定、不要在 release 中跳過 test。
- B-F09：License inventory 核對全部 direct/transitive npm/Python/container/font/brand 依賴，生成 SBOM 和第三方 notice，psycopg LGPL 及其他 copyleft 由負責人決策（LGPL 可免費商用，不必因其名稱直接重寫）；確認公開 GitHub repo 是否符合公司 IP 政策。不能自行變更 repo visibility 或授權。
- B-F10：提供 health/live/ready、worker/outbox queue age/dead letter、WS count、API latency、backup runbook、TLS、secret rotation；不打印 token、密碼及訊息正文。Seed 僅 synthetic/dev，production 拒絕執行。清楚區分 setup、admin onboarding、一般用戶 onboarding、測試及恢復指令。

## 7. Workstream C — Agent Gateway 與 Elli / SF 連接

保持 Denvoy 不讀寫 Elli/SF Business DB，不在 Core 硬編業務角色、Wedding 或 HR fields。各 Agent 以具名 Principal、scoped credentials、HMAC webhook、identity/context mapping 與獨立業務權限運作。維持既有 OpenWA transport，不破壞正式流程。

| Ticket | 要求 |
|---|---|
| AG-01 | 完成 Admin UI：Agent 列表、註冊、allowed conversation types、啟停、credential issue/revoke/rotation、grant observe_all/mention_only、identity/context link 建立/撤銷、Webhook delivery status/retry；每一步可從 UI 選擇有效對象且不洩密。 |
| AG-02 | Echo 完整端到端：DM/group，mention picker、observe_all、mention_only、非 mention 不觸發、Agent reply、無近期入站主動 send、Agent-to-Agent 不自動 loop；新增第三個測試 Agent 無需改 Core。 |
| AG-03 | 整合可靠性：webhook HMAC timestamp/event/key id、接收端 durable dedupe、2xx 僅在接收端持久化/enqueue 成功後；錯簽、過期、重複、revoked token、wrong grant、SSRF、timeout/replay、identity/grant revision 變更測試；Agent 失敗不阻塞人聊。 |
| AG-04 | Elli connector：在 Elli_Agent 獨立分支新增 denvoy provider/adapter，重用 inbox/outbox、Worker、已授權 Person/Event Role 及 Agent Policy。不能直接假造 OpenWA JID 或 LID。將 verified principal link 映射到有效 Person/Event membership，context 映射 Event；處理 group/DM、結構化 Mention、引用、主動提醒。重新核對來源授權及 delivery target，不繞過原有 L0–L3/業務確認政策。以合成婚宴 Event 測查已確認 tasting、非成員/未綁定拒絕、跨 Event 不能查、主動提醒及回覆。 |
| AG-05 | SF connector：在 SF_Agent 獨立分支新增 channel-neutral envelope、Denvoy API send、provider-aware enrollment/identity mapping、worker/notify/broadcast adapter；不以假電話號碼或 LID 冒充身份。SF User ID 必須由經驗證 mapping + SF 本身權限決定；拒絕未綁定/撤權/查他人/群聊洩漏。用兩位測試員工各自查 Goals，測本人主動提醒、工作流回覆。保持原 SafeCLIExecutor/RBP 及寫入確認規則。 |
| AG-06 | OpenWA regression：Elli/SF 各自原有 transport、授權及 workflow 測試通過，Denvoy 故障不影響 WhatsApp；不得在真實客戶群測試。若外部服務不可用，標明 BLOCKED 和 Mock 範圍。 |

原始碼參考：Elli `app/agent/channel.py`, `app/agent/worker.py`, `app/services/identities.py`, `app/services/action_reminders.py`；SF `agent-backend/app/api/webhook.py`, `agent-backend/app/workers/consumer.py`, enrollment/openwa_client 相關模組。上述為此前讀取的路徑，開發前以最新 commit 核對。Connector 只接入測試 Agent runtime；可 mock LLM/OData/業務資料，但不可只寫 echo stub 取代真實身份授權及業務流程。

## 8. 測試執行合同（Test Strategy）

### 8.1 隔離環境及 fixtures

- `test` Compose project 使用獨立 PostgreSQL container/volume、DB name `messenger_test`、只獲該 DB 權限的 test credentials；測試 runner 拒絕空 URL、不符測試環境或正式 DSN。啟動失敗應 FAIL（非安靜 skip）。絕不對 live database 執行 truncate/drop/migration/restore。
- `staging` 使用獨立 HTTPS URL、獨立 secrets、獨立 DB、合成用戶、無真實客戶/HR 資料。只有經批准的測試者可存取。不能把 admin credentials、invite token、VAPID private key 放進 CI logs 或錄屏。
- E2E 可用 fixture 建立最初的 Platform Operator，但每次核心 onboarding test 必須由 Operator/Admin UI 建立全新 tenant 和普通用戶 invite；禁止 seed A/B/C 的帳戶、聯絡權或聊天；禁止 Playwright 直接 API 代替正在驗收的使用者操作。其他測試可以 fixture 快速造資料，但須有明確範圍。
- Tenant H (Hotel, admin_only)：Admin H、Bride H1、Groom H2、Coordinator H3、另一婚宴客戶 H4、Elli、未綁定 Guest；Tenant E (Enterprise, admin_only)：Admin E、Employee E1/E2、SF Agent；Tenant M (mutual_invite)：全新 A/B/C、Operator。準備一個同時加入 H/E 的 global account，及未授權用戶 D。
- 不同真人帳戶使用不同 browser context/profile 或實際手機，不以同 browser 多 tab 假裝獨立 session。另測同 profile 多 tab 的 account switch，應共享 cookie 並清除舊狀態。
- 固定資料集可識別 seq、sender、tenant；對帳以已提交 ID、payload、seq 和會員 epoch 為準；不可只看畫面有一條消息就判成功。

### 8.2 測試分層及預期交付

| 層 | 必須做 |
|---|---|
| Unit | canonical pair、authorization、token consume、payload fingerprint、前端 reducer/dedup/gap/read state、push crypto/vector、notification routing、webhook signature/replay |
| Integration | pytest 真實 PostgreSQL + migrations；auth/contact/group/message/read/agent/push/outbox concurrency 和負向路徑 |
| Browser E2E | Playwright 多 BrowserContext，桌面與 mobile viewport，實際 API/Nginx/DB/worker；保留 trace/video/screenshot 及 assertion；Chromium + WebKit 為主，Firefox 視支援 |
| Fault injection | HTTP ACK drop、WS disconnect/reorder、missed NOTIFY、API/worker process kill、retry timeout、duplicate provider callbacks、DB restart、multi-replica |
| Real devices | iOS Home Screen、Android Chrome、桌面 browser；實際鎖屏、關閉、通知點擊、鍵盤、Wi-Fi/mobile；模擬器/WebKit 不能代替真機 |
| Load / security / operations | NFR-01、跨租戶負向、SSRF/CSRF/XSS、scan/SBOM、backup/restore、migration、secret rotation |

### 8.3 Gate A — Human Messaging MVP 驗收矩陣

以下全部須 PASS 才可交付 Human Messaging MVP；A20 的雙語及主要 UI 完成度仍受 PRD 規範。使用獨立合成資料，API 測試與 UI 驗收不可互相代替。

| ID | Scenario / 操作 | 必須結果 / Evidence |
|---|---|---|
| A00 | 用非 test DSN 嘗試執行 test runner；再從空白 test DB migration | 危險 DSN 在任何破壞性操作前被拒絕；合法測試正常運行；無正式 DB 連線 |
| A01 | Operator 建立 tenant、Admin UI 邀請全新 A/B/C；三個新 browser contexts 分別開啟 link、設定名稱密碼、登入 | 帳戶、member、principal、session 各正確建立；不靠 seed/SQL/API；錄屏及 DB assertion |
| A02 | 錯誤/過期/已撤銷/已使用 invite，20 併發 redeem；錯誤密碼；匿名直接進 chat | 拒絕、至多一次 consume/帳戶；一致錯誤、不枚舉、無 token 泄漏 |
| A03 | 同一帳戶接受第二租戶邀請；錯誤身份、停用會員及已使用 link | 不重建 user/覆寫密碼；正確加入；權限及 tenant switch 隔離；不自動恢復禁用會員 |
| A04 | Reset Link、舊密碼、跨租戶 admin reset、兩裝置登入、撤銷單一及所有 sessions、登出失敗 | 合法 reset 成功、舊 sessions/密碼失效；跨租戶信任邊界不被繞過；不偽報 logout 成功 |
| A05 | admin_only 下 Admin 以 UI 搜尋 A/B/C、建立及撤銷 ContactGrant；普通用戶嘗試 admin API | 授權前無聯絡資料，授權後雙方可見；普通用戶/外租戶 admin 拒絕；不輸入 UUID |
| A06 | mutual_invite 下 A 生成 contact link、B 兌換、A accept；reject/cancel/expired/replayed/self/foreign tenant/disabled/blocked | pending 前不能 DM，accept 原子建立一 grant；非法情況拒絕；admin_only 不可自助繞過 |
| A07 | A 從 Contacts 選 B 點 Message，B 在線且原無對話；雙方同時建立 DM；不刷新 | 兩端即時顯示同一 DM、正確對方名稱；canonical 唯一，無重複/500；B 收第一條訊息 ≤原目標 |
| A08 | A/B 交替發 20 條中英文、Emoji、換行；空白/超長/偽造 sender/IME；重開頁及 server restart | 原文、作者、時間、順序正確；非法拒絕；歷史持久化；Agent 停止時不影響聊天 |
| A09 | 收件者未開對話、背景 tab、讀舊訊息、前台到底、兩裝置 read cursor、重複 event、本人發送 | 未讀為非負整數、不 NaN；不自動讀未呈現內容；DM peer read 正確；跨裝置一致 |
| A10 | 延遲 HTTP ACK 使 WS 先到，反向順序，重複 event，100 併發同 ID，重試同 payload，改文字/mention/quote/version | DB 單條，UI 單 bubble，完整 payload conflict=409，seq 一致；測試包含前端 reducer + 真實 E2E |
| A11 | ACK 丟失後重試、網絡離線再連線、切換 Wi-Fi/流動網絡、重開當前頁 | 不重複、不遺失已提交訊息；未提交草稿或失敗狀態如實顯示；立即同步，不等 30s poll |
| A12 | 強制 client 漏 seq 3 但收到 4–6、漏多頁、亂序、雙 API replica/丟失 NOTIFY | gap-aware 修復並按 seq 排序，完整分頁到 high-water；逐 ID 與 DB 核對；不得跳洞標已讀 |
| A13 | 已連 WS 用戶被停用 tenant/account 或 revoke session；移除 group membership，故意丟 revoke NOTIFY，惡意 client 不回 heartbeat | 從撤權提交後無任何新消息、內容、push；所有 HTTP/WS 路徑拒絕；連線關閉或確實停止 fan-out |
| A14 | 併發 100 次群組 send/add/remove/rejoin 或 revoke grant | 統一鎖序與 recheck；結果符合交易提交順序，無撤權後非法發送/讀取；無重複 membership/seq |
| A15 | 群組先有秘密標記消息，新成員加入、退出、重加；查 summary/preview/history/quote/WS/Agent routes | 新成員完全看不到 pre-join 正文，包括 last_message；重加入新 epoch 不可讀舊資料；未授權群組 404/拒絕 |
| A16 | A/B/C 從 UI 建群、改名、加成員、轉 owner、退出、移除及上限；發送／開啟會話中切換另一聊天 | 成員及角色正確；新舊會話及 async 回應不混淆；owner 不能直接退出；管理員可合規處理停用 owner |
| A17 | 引用同會話、跨會話及 pre-join；@Mention picker、手打 @、編輯後殘留 mention、無權 member ID | 只引用可見正文；無權則拒絕/顯示不可用；結構化 mention 合法，不偽造 sender/隱形觸發 |
| A18 | 150 條歷史向上翻頁、多於 50 chats 列表分頁、名稱搜尋、讀舊消息收到新消息 | 無重複／漏失、維持 scroll，首未讀/新消息入口；不強制跳底 |
| A19 | 靜音/解除、封存/解除、新消息後恢復、雙裝置更新 | preference 僅影響本人；mute 不影響 unread；archive 不刪內容，新消息恢復 |
| A20 | 360/390/768/1024/1440 px；繁中/English；iPhone/Android 真機鍵盤、safe area、長名字、長訊息、橫豎屏 | 無截斷/遮擋/橫溢/不可點控件；實際 UI screenshots + 真機錄屏；不以 mockup 驗收 |
| A21 | 同租戶未獲聯絡授權者／外租戶用戶猜測 ID、查 lists/summary/messages/WS/members/identity；Admin 未加入 DM | 全部拒絕；不返回他人名稱或正文；token/UUID 不等於權限；XSS/CSRF/Origin 負向測試 |
| A22 | 同 profile A 登出換 B，跨 tab 已開會話、舊請求仍 pending、tenant switch | 任何舊資料、草稿、toasts、WS、通知綁定不混入 B；A 與 B 不共用授權；多 tab 狀態正確 |

Gate A 的最小人工 UAT 錄屏：Operator/Admin → 三個新帳戶註冊 → A/B 建聯絡 → 私聊互傳 → 三人群聊 → 移除 C → 斷網重連 → 登出。不得剪掉授權操作或使用 seed 對話。可用 3 個獨立 Playwright context 及桌面/手機混合執行；必須展示真實 Server commit 的結果。

### 8.4 Gate B — Mobile / Push / Hardening

| ID | Scenario | 必須結果 / Evidence |
|---|---|---|
| B01 | 從乾淨容器 build/compose、migration/ready、HTTPS/WSS 手機登入、PWA manifest 和 SW 更新 | 無 paid SDK；真實手機可訪問；SW 靜態 cache 無聊天資料，更新不破壞已提交訊息 |
| B02 | iPhone iOS 16.4+ 實機 Home Screen install，前台/切走/鎖屏/關閉；人工點啟用通知 | 記錄 model/OS/browser/network；10 次受控正常網絡推送至少 9 次 30 秒內顯示（原 PRD 目標）；保留時間證據，不能用 toast 代替 |
| B03 | Android Chrome 實機 install 和非 install、背景/鎖屏、桌面 Chrome/Edge/Safari；通知 deny/unsupported、重新授權 | 普通聊天不依賴通知；Android 同原 PRD 推送目標；桌面按能力降級，記錄平台 |
| B04 | 通知 click 於目前 tenant、另一合法 tenant、登出後、已移除群組 | 正確跳轉；需登入則保留目標後重驗權；無權不洩露內容；不因通知送達標 read |
| B05 | A 訂閱後登出、換 B、撤銷單一 device、多 device、停用 tenant、改密碼；同 endpoint 再註冊 | A 舊 binding 失效且不推舊帳戶；B 新 binding 正常，不觸發 unique error；合法裝置仍正常 |
| B06 | Web Push RFC vector/VAPID 驗簽；2xx/400/401/403/404/410/413/429/5xx/network、TTL、兩 device 部分成功、SSRF、DNS/IP 政策 | 加密/簽名符合規格；分類及退避正確，invalid subscription 停用，不重發成功 device，不把 4xx 當成功，無未批准出站請求 |
| B07 | 靜音、已讀、會員撤權、Agent proactive message，手機離線後回來 | 通知 suppression/重新授權正確；已存消息永遠可補漏；push 只包含 generic payload |
| B08 | API commit 前／後 kill、worker claim 後 kill、重啟 DB、lost NOTIFY、webhook timeout after accepted | DB/outbox 一致，lease 恢復、接收端去重，零已提交訊息遺失；人聊不依賴 Agent/Push |
| B09 | 100 WS、20 msg/s × 10min、100k 歷史、50 人群，逐條對帳 | 滿足第 6 節 NFR 基線；附原始 benchmark、P50/P95/P99、資源、錯誤率、缺失數；不能以 client mock 代替實際 API |
| B10 | 空庫與升級 migration、備份→還原到隔離 DB、secret/VAPID/agent credential rotation、容器重啟 | 資料/權限/消息/identity links 還原；能再次聊天及發通知；報告 RPO/RTO 及操作紀錄 |
| B11 | GitHub Actions 或本地 CI 全流程、pytest/Playwright/TS/build/scan/SBOM/license inventory/log redaction | 非零 exit on failure；不將 skipped 計 PASS；High/Critical 安全問題清零或不予發布；授權負責人簽核 |
| B12 | 內地網絡若目標市場，實際 iOS/Android HTTPS/WSS/Push | 記錄網絡及平台；無測試裝置/地域則 BLOCKED，不影響非內地內測 Gate，但不得宣稱可在該市場使用 |

### 8.5 Gate C — Agent Integration

| ID | Scenario | 必須結果 / Evidence |
|---|---|---|
| C01 | UI 註冊 Echo、授權 DM/group、發唯一新消息、接 webhook、回覆，重複或超時 smoke | 必須收到本次對應 reply；超時/錯 agent/錯 conv 非零 exit；不是舊歷史 reply |
| C02 | observe_all/mention_only、無 mention、結構化 mention、Agent-to-Agent event | 路由符合 policy，不產生 bot loop；未授權 Agent 不讀寫 |
| C03 | 無近期入站的 Agent proactive send，前台/背景/鎖屏，失敗重試及重複 | 發送合法持久化、通知正確、idempotent；不依賴 24h window 或第三方付費通訊 |
| C04 | Admin UI 完成 credential、grant、identity/context mapping、撤銷、retry，新增第三個 Agent | 只改設定／adapter，無 Core business-specific code；秘密只顯示一次，撤權立即有效 |
| C05 | 舊 credential、跨 agent/tenant/grant token、identity/context revoke/rebind、membership epoch change 後重放 webhook | 無越權、舊 mapping 不被信任、資料不洩漏；具有明確版本與取消語義 |
| C06 | 無效 HMAC、過期 timestamp、同 event 重複、回調 DNS/IP、timeout after accepted、死信及 replay | 未驗證拒絕，2xx 在 durable acceptance 後，重試不重複處理，SSRF 測試安全有效 |
| C07 | Elli 真實 runtime + synthetic Event：H1/H2/H3 @Elli/普通群訊，查已確認 tasting，Guest 未綁定、H4 跨 Event，主動提醒 | 按 Person/Event role 處理；只有合法事件／客戶收到；保留原業務確認規則，無假 OpenWA ID |
| C08 | SF 真實 runtime + synthetic employee data：E1/E2 各查本人 goals、嘗試查他人、未綁定／撤權、加群、proactive | 本人資料隔離；SF DM only；出站 target 正確；原 SF RBP/CLI/工作流控制不被繞過 |
| C09 | Elli/SF OpenWA regression、Denvoy 服務中斷 | 原有 transport 不受影響；必要原測試通過，第三方網絡未測如實說明 |

## 9. 原 PRD T01–T26 Traceability Matrix

此表保留原始 P0，不因新增 Gate A 而刪除驗收項目。狀態取自基線 Acceptance Report，後續由工程師按實際結果更新。

| 原 Test ID | 基線 | 對應新測試 | 完成判定 |
|---|---|---|---|
| T01 | PARTIAL | A01–A04 | 既有＋新帳戶、reset、token 安全全部通過 |
| T02 | PARTIAL | A04,A13,A22,B05 | session/WS/push revoke 完整 |
| T03 | PASS（原報告） | A21,C05,B04 | HTTP/WS/Agent/push 多路徑驗證 |
| T04 | PASS（原報告） | A05,A06,A15,A21 | contact/member/default deny、admin 無正文越權 |
| T05 | PASS（API） | A07,A08,A09 | 真實兩人 UI 私聊及未讀 |
| T06 | PARTIAL | A14–A16 | 完整群組管理及歷史邊界 |
| T07 | PARTIAL | A17,C02 | quote/mention 安全及正確觸發 |
| T08 | PASS（原報告，16 並發） | A10 | 提升至原要求 100，並測 UI 及完整 payload |
| T09 | NOT RUN | A13,A14,B05 | race 及撤權通過 |
| T10 | PARTIAL | A11,A12 | gap/ACK/network 真實測試 |
| T11 | NOT RUN | B08,C06 | crash/lease/duplicate delivery recovery |
| T12 | PARTIAL | A12,B08 | multi process、missed NOTIFY |
| T13 | PARTIAL | A09,A18,A19,B07 | 已讀、多裝置、mute/archive |
| T14 | PASS（manual 限定） | C01–C04 | DM/group/proactive/新 Agent 全部 |
| T15 | PARTIAL | C05,C06,B06,B11 | HMAC、scope、SSRF、replay |
| T16 | NOT RUN | C07 | Elli 真實 connector |
| T17 | NOT RUN | C08 | SF 真實 connector |
| T18 | N/A（基線未改 Agent） | C09 | 整合後須回歸，不可沿用 N/A 當完成 |
| T19 | NOT RUN | B01,B02,B04,B05 | iPhone 真機 |
| T20 | NOT RUN | B03,B05 | Android/desktop 實測 |
| T21 | PARTIAL | B05–B07 | push error/device/read/expiry |
| T22 | PARTIAL | A20,B02,B03 | 五 viewport + 真機 |
| T23 | NOT RUN | B09 | 原 load baseline |
| T24 | PARTIAL | B10,B11 | migration/restore/license |
| T25 | NOT RUN | A00,A13,A21,B06,B11,C05,C06 | 安全負向與掃描 |
| T26 | NOT RUN | B12 | 按市場決策，未測標 BLOCKED |

## 10. 工程執行順序與 Release Gates

| Milestone | 工作內容 | Exit criteria |
|---|---|---|
| R0 — Reproduce & Safety | 固定基線、建立隔離測試 DB/CI、收集 17 tests 原始結果、BUG-01~20 regression cases；確認產品政策 | A00 PASS；每個缺陷有 owner、repro 或反證；不得向真實客戶暴露 |
| R1 — Account & Contacts | MVP-01~08、invite、existing join、Admin UI、contact request/grant | A01~A06、A21/A22 相關部分 PASS；全新三帳戶正常 onboarding |
| R2 — Human Messaging Core & UI | MVP-09~16、核心安全/可靠性 BUG、雙語及管理介面 | Gate A A00~A22 PASS；完整人工 UAT 錄屏及 E2E；批准內部 Human MVP |
| R3 — Mobile & Push / Hardening | B-F01~10、真機 spike 可提前並行；效能、故障、備份、CI、安全及授權 | Gate B B01~B11 PASS；B12 依市場；批准內部跨平台 Messaging MVP（不代表正式客戶 Pilot） |
| R4 — Agent Gateway / Business Integration | AG-01~06；Echo、Elli、SF；OpenWA regression | Gate C C01~C09 PASS；原 T01~T25 全部 PASS，T26 依市場；完整 P0 可提交產品負責人審批 |
| R5 — Pilot readiness（非本輪） | PRD P1：附件安全、SSO/MFA、資料政策、正式監控、支援及合規等 | 另定 Pilot Gate；不可用 P0 PASS 代替真實客戶上線審核 |

**排序理由：** 優先解決真實人類使用、同時修安全及可靠性；Push 是取代 WhatsApp 的必要技術門檻，可和前兩輪並行；Agent 整合不應阻塞普通人聊天 MVP，但仍阻塞完整 Agent Messenger P0。不要將 Gate A PASS 稱為原項目全部完成。

工程工作量：請先跑 R0 並按實際缺陷重新估算；本文不承諾完成日期。建議工程師以 Workstream 拆分 PR、先寫 tests，再修復；每個 PR 必須通過相關 CI，不要把所有改動集中在一個難以審查的 commit。

## 11. 最終交付物及證據格式

- `docs/MVP_GAP_CLOSURE.md`：逐 MVP-01~16 / BUG-01~20 / B-F01~10 / AG-01~06，記錄 status、commit、文件、測試及未完成原因。
- `docs/ACCEPTANCE_REPORT.md`：更新 T01–T26，並附 A00–A22、B01–B12、C01–C09 的逐項結果。每一項記錄 PASS/FAIL/BLOCKED，不准把 NOT RUN 或 skipped 包進 PASS；N/A 必須由產品方批准並說明適用範圍。
- `docs/TEST_PLAN.md` + 可執行的 `make test`、`make e2e`、`make smoke`、`make load-test`（名稱可調整但 README 有清楚命令），全部使用 disposable test services，錯誤退出 non-zero。CI 設定及 CI run URL／本地原始報告。
- JUnit/pytest、Playwright traces、完整 UI screenshots（含所有 viewport）、人工 UAT 及真機通知錄屏/時間戳、load raw metrics、fault injection 結果、backup/restore log。敏感資料需遮蔽。
- 完整部署 runbook：從空機開始的 setup、migration、建立首位 operator、建立 tenant、邀請及聯絡人、普通使用者入門、手機 HTTPS 安裝及通知、health、備份、故障處理。不能要求新用戶使用工程師 API。
- API OpenAPI/契約、ERD 更新、migration scripts、ADR（註冊/聯絡政策、身份、撤權、Push 及安全決策）、LICENSE_INVENTORY/SBOM/notices、掃描報告；Elli/SF connector 對應 repo/branch/commit 及 regression reports。
- 最終摘要：最新 Commit SHA、GitHub links、可供產品方登入的 staging URL（不要公開秘密）、角色及獨立測試帳戶發放方式、剩餘風險、每個 Gate 的 Go/No-Go 建議。

建議結果表：

| ID | Status | Commit | Environment | Command / Steps | Expected | Actual | Evidence | Owner / blocker |
|---|---|---|---|---|---|---|---|---|
| A01 | NOT RUN | — | — | — | 完整新帳戶註冊 | — | — | — |

不要預填 PASS。測試報告須能將證據與當前 release commit、環境及測試資料關聯，不能引用過期截圖證明新版正常。

## 12. 參考原碼及基線

以下連結均指向本輪審查的固定 commit，便於工程師核對。行號可能在後續 commits 變動。

- [README](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/README.md)
- [Acceptance Report](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/docs/ACCEPTANCE_REPORT.md)
- [Login.tsx](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/frontend/src/components/Login.tsx) · [Contacts.tsx](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/frontend/src/components/Contacts.tsx) · [Admin.tsx](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/frontend/src/components/Admin.tsx) · [App.tsx](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/frontend/src/App.tsx)
- [auth.py](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/routers/auth.py) · [admin.py](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/routers/admin.py) · [conversations.py](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/routers/conversations.py) · [messaging.py](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/services/messaging.py)
- [Realtime](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/realtime.py) · [Push](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/routers/push.py) · [Worker](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/app/workers/worker.py) · [Test configuration](https://github.com/nardo-kong/Denvoy/blob/7db7704a7bdd5231064f3ae548c66426a162f0b6/backend/tests/conftest.py)
- [Elli_Agent](https://github.com/nardo-kong/Elli_Agent) · [SF_Agent](https://github.com/nardo-kong/SF_Agent)

## 13. 工程師啟動指令

請閱讀 PRD v1.0 與本文件 v1.1，核對最新 commit，先提交 Gap Matrix、Implementation Plan、實際測試環境與 R0 結果，再依 R1→R2→R3→R4 執行。第一個交付物必須讓普通新用戶透過正式 UI 完成註冊、建立聯絡、私聊及群聊；禁止直接用預設測試帳戶或直接寫 DB 作為驗收。每個 Gate 提交獨立的 commit、可重現測試及實際證據。所有已知缺陷與未測項如實記錄。不得修改正式環境或擅自放寬租戶隔離、公開註冊或引入付費依賴。

**產品方決策待確認：** 是否允許公開／自助註冊（預設否）；哪些租戶允許 mutual_invite（預設只在內測租戶）；ContactGrant 撤銷後合法歷史是否保留（預設按第 2.2 節）；是否允許 LGPL 依賴及 public repo（需簽核）；真實手機與地域測試資源。除需要額外批准的功能之外，工程師可按保守預設立即完成 Gate A，不因這些問題停工。
