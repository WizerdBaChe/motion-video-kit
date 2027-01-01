# 證據（EVIDENCE）

這份說明這次發版實際量了什麼、每條方法規則從哪來、哪些由程式強制、哪些不宣稱。
行號以 v1.2.0 的 `reference-impl/` 為準，每次發版重新核對（發版步驟 2）。

## 實測（v1.2.0）

環境：Windows 11、Python 3.12.7、numpy 2.5.2、scipy 1.18.0、matplotlib 3.11.1、opencv-python-headless 4.12.0.88、pillow 12.3.0、
playwright 1.62.0、OpenTimelineIO 0.18.1、ffmpeg 在 PATH。以上為 `verify/controls_run.txt` 第 1、2 行（環境行與 packages 行）印出的版本；授權見 `THIRD_PARTY_NOTICES.md`。

**驗收控制（`verify/controls_run.txt`）：17 列全部 OK。** 每一列都印出「應有值」與「實際值」，突變版必須讓實際值改變：

| id | 正確版（實際值） | 突變版（實際值） |
|---|---|---|
| K1 | `reference-impl/` 160 個檔案的位元組與 `verify/reference-impl.sha256` 相同：160 files, 0 differ | K1-neg：在暫存副本多附 1 個位元組：1 file differs |
| K2 | `filmkit/selftest.py --smoke`：51 pass, 0 fail, 0 skipped；陽性對照 26 個確實觸發 | 內含（selftest 的每個 `[negative]` 臂都跑已知為假的輸入） |
| K3 | `filmkit_rules_selftest.py`：43 pass, 0 fail；陽性對照 27 | K3-neg：規則檔拿掉 hype-ad 片種：42 pass, **1 fail**，exit 1 |
| K4 | `tools/timeline/selftest.py`：368 pass, 0 fail, 0 skipped；陽性對照 226 | K4-neg：schema 的 `schema_version` const 改為 2：selftest exit 1，`schema agreement` 臂報出 validator `[]` 對 schema `['$.meta.schema_version: const']` 的差異 |
| K5 | `tools/review/selftest.py`：165 pass, 0 fail；陽性對照 108 | K5-neg：拒絕規則 id INV-R4 在 review.py 全部改名：163 pass, **2 fail**，exit 1 |
| K6 | `tools/edit/selftest.py`：84/84 controls hold | 內含 |
| K7 | 29 支量測儀器的 `--selftest`：29 exit 0 | K7-neg：phaselock 的 `lock()` 永遠回「未鎖定」：selftest exit 1（KeyError `mean_phase_ms`） |
| K8 | 範例片經 `tl.py validate --static` / `resolve` / `validate --timed`：exit 0 x3，blocking 0 與 0 | K8-neg：`decisions.energy.value` 改成 `frantic`（不在 calm / lively / hype）：exit 2，1 blocking |
| K9 | 改片快線（FK-REV-1 至 3）：12 pass, 0 fail；陽性對照 8。查的是：輸出的每一格和逐格輸出相同、改一處只重畫那幾塊並列出秒數、只換聲音不畫任何一格、壞掉的塊或頁面錯誤不會發佈舊畫面 | K9-neg：抽查永遠看不到差異的副本：FK-REV-1 有 1 項失敗（4 pass, **1 fail**），exit 1 |
| K10 | `tools/storyboard_build.py --selftest`：11 pass, 0 fail | 內含 |

**乾淨 clone 與相依套件封鎖（`verify/fresh_clone_run.txt`）：** 在空的 HOME、USERPROFILE、CLAUDE_CONFIG_DIR 下，clone 後（`6cff6ae`，審查修正後在 `5279006` 再跑一次，檔尾）執行控制項：14 of 14 OK，執行後 `git status` 乾淨；這台機器安裝的 numpy 是 2.2.6，所以 2.5.2 由 PYTHONPATH 提供（記在該檔第 2 行）。
再各封鎖一個套件重跑（維護者的 control 資料夾裡 block_imports 工具的 PYTHONPATH 模式，以 `-I` 啟動的子程序不在封鎖範圍；每次的 `--probe` 兩行記在 `verify/fresh_clone_run.txt`）：封鎖 matplotlib → 13 of 14，K6 的 70 of 80 通過（edit 的素材閱讀卡 F2 有 10 項失敗）；封鎖 scipy → 13 of 14，K7 的 `cutdrivers` 與 `springfit` 兩支失敗；
封鎖 OpenTimelineIO → 13 of 14，K6（edit selftest）失敗、沒有輸出控制項行數。所以 matplotlib、scipy 與 OpenTimelineIO 對各自的工具都不是選用（v1.0.0 時 matplotlib 對控制項是選用，本版素材閱讀卡之後不是）。opencv-python-headless、pillow、playwright 沒有逐一封鎖，沒有量。

`--full` 另跑完整的 filmkit 自我測試（原環境 441 項，這個數字沿用原環境紀錄，本 repo 沒有重跑驗證；乾淨環境下需要作品契約目錄的檢查會回報 skip，所以數字不同，不計入）。

**K7 的 29 支儀器各自證明了什麼：** 每支的 `--selftest` 餵入一個已知為真的合成輸入與一個已知為假的合成輸入（例如 phaselock 的合成節拍序列：鎖定與未鎖定），
要求兩者的判定相反。這證明的是儀器在合成資料上辨得出差別，**不是**它在真實影片上量得準；真實影片上的量測紀錄是原環境的，沒有隨附（見「不宣稱」）。

## 規則來源（origin records）

這些規則不是一次寫成的，而是原作者在一輪輪實際做片、被使用者看片後退回、再把退回原因寫成規則留下的。來源紀錄留在各檔案的出處行（provenance line），日期與 lesson id 保留：

- **證據等級**（`skills/motion-video/references/evidence-and-instruments.md` §Tiers）：每條規則標 user（使用者看片判斷）、measured（校準過的儀器在來源影片上量到）、
  verified（盲測 A/B 讓指標移動、區間不重疊）、unvalidated（量過但沒被模仿驗證）。
- **導演表層**（`docs/timeline-layer-design.md`、`docs/timeline-layer-psm.md`）：2026-10-08 使用者定案「分鏡表的載體是 JSON 加一頁產生的唯讀檢視頁」，
  再由後續幾輪補上關鍵幀（key / breakdown）、轉場視窗、`uses` 與核准紀錄。
- **渲染與驗片**（`docs/filmkit-psm.md`）：「每一格是時間的純函式、通過驗證才發佈檔名」來自手寫截圖腳本輸出壞檔仍被當成成品的事件。
- **審片迴圈**（`docs/agent-review-kbt-design.md`）：2026-10-19 使用者定案「使用者只給方向與設計內容；製作者建、派工者審且不改片」，
  G0–G3 四關、最多 3 輪、只有四類依據可以擋（INV-R4）。
- **剪輯路線**（`docs/edit-route-design.md`）：2026-10-18 使用者定案素材與生成媒體走剪輯路線、不是時間驅動頁面；沒有出處檔就拒絕渲染。
- **字的動態語彙**（`docs/text-motion-vocabulary.md`）：2026-10 一輪盲測發現「動態的名字」在目錄與業界的意思衝突時，會被做成業界的意思；因此名字要附描述。
- **量測儀器**：每支儀器的來源紀錄在其 docstring（例如 `tools/shotstats.py` 開頭）；其中一支的鏡頭切點偵測重新實作了 PySceneDetect 公開方法，並說明改了哪一處。

## 改片快線的實測時間（v1.2.0，原環境，n=1）

一支 108.6 秒、1080x1350、3259 格的說明動畫，Windows 11、32 執行緒，2027-01-02。這支片沒有隨附，所以這些數字不能用本 repo 重跑；可重跑的是 K9。

| 情況 | 時間 | 重畫的塊（共 55 塊） |
|---|---|---|
| 逐格輸出（不加 `--revise`） | 324 秒 | — |
| `--revise` 第一次 | 62–69 秒 | 55；3259 格全部和逐格輸出相同 |
| 只換聲音，或什麼都沒改 | 14–17 秒 | 0 |
| 改一句字幕 | 32–38 秒 | 4 |
| 一句旁白短 0.3 秒 | 32 秒 | 5；其他 17 句起點不變 |
| 換素材圖，改到 40.5 秒 | 56–64 秒 | 34 |
| 第 3 句後多停 0.5 秒 | 65 秒 | 47；改到 72.0 秒 |

## Enforcement map

「程式強制」= 違反時腳本判 FAIL / blocking / 拒絕（只警告的就標 note）；「process only」= 寫在 SKILL.md 或設計文件裡，靠代理人遵守，沒有腳本判。路徑皆在 `reference-impl/` 之下。

| 方法規則（出處） | 強制方式 | 位置 |
|---|---|---|
| 導演表的 `energy` 只能是 calm / lively / hype（whole-film-rules §0） | 程式強制（schema 驗證，blocking） | `tools/timeline/film.timeline.schema.json:69`；K8-neg |
| 導演表所在資料夾名稱必須等於 `meta.film_id`（TV-1） | 程式強制（blocking） | `tools/timeline/_tl/model.py:276` |
| 導演表的時間關係成立（無循環、段落不越過片尾，TL-INV-2、SEM-11） | 程式強制（blocking） | `tools/timeline/selftest.py:728`、`:753` 驗證其行為；檢查在 `tools/timeline/_tl/validate_static.py` 與 `tools/timeline/_tl/model.py` |
| 必填的決定（受眾、能量…）沒填 | 只是備註，不擋：`tl.py validate` 印 `decisions unset: ...`，exit 0 | `tools/timeline/tl.py:171` |
| 導演表經使用者核准才開始建頁面 | 部分：核准是檔案裡的紀錄（`tl.py approve`），沒有簽章；「沒核准不准建」是流程規則 | `tools/timeline/_tl/approve.py:100`；SKILL.md「Order of work」第 4 步 |
| 動手前先問使用者用途、受眾、能量；沒人可問時寫 `build/questions.md` | process only | `skills/motion-video/SKILL.md` 步驟 0 |
| 每支片先定一個受眾、一個基調、一個底色 | process only（導演表只檢查格式，不判斷選得好不好） | `skills/motion-video/references/whole-film-rules.md` §1 |
| 成品檔先驗證、通過才發佈檔名；失敗時保留前一版並標為過時 | 程式強制（exit 1 = 沒發佈新檔） | `tools/filmkit/render.py:55`（結束碼）、`:45`（匯入 `publish`）；`tools/filmkit/_fk/verify.py` |
| 成品檔的容器、長度、畫面尺寸、像素格式與編碼、音訊在場（FK-R-1 至 5） | 程式強制（FAIL / blocking） | `tools/filmkit/_fk/judge.py:100`–`:111`（FK-R-1 與呼叫處），各檢查在同檔 `_duration` :132、`_geometry` :146、`_codec` :166、`_audio` :185 |
| 正式片（delivery-web）必須是作品庫開過的項目且掛載未過期（FK-R-18、FK-R-19） | 程式強制（blocking），需要原環境的作品契約目錄，乾淨環境下 skip | `tools/filmkit/selftest.py:2249` 驗證其行為 |
| 響度只回報事實；對照平台目標要明示規則檔與目標名（FK-R-17） | 程式強制（info）；平台目標數字是規則檔裡有來源與 `review_when` 的主張 | `tools/filmkit_rules.json`；`tools/filmkit_rules_selftest.py` |
| 片種清單（intro / hype / tour / showreel / explainer / profile reel）與規則檔一致 | 程式強制（rules selftest 比對 `film-types.md`） | `tools/filmkit_rules_selftest.py`；K3 / K3-neg |
| 審片只有四類依據可以擋片：失敗清單、filmkit 列、產品真實性、重複出現的缺陷（INV-R4） | 程式強制（拒絕其他依據的 BLOCKER） | `tools/review/review.py:45`、`:817`；K5-neg |
| 每一關最多 3 輪，之後帶著未結項目放行（INV-R6） | 程式強制（Refused） | `tools/review/review.py:42`、`:748` |
| 審片者不是製作者；判定首行寫 `reviewer:` | 部分：review.py 寫入判定檔首行，但不驗證真有第二個身分 | `tools/review/review.py:1078`；`skills/motion-video/references/build-and-export.md` §3 |
| 改片時只重用沒變的塊；重用的塊壞掉、設定或工具改過、中間有過一次不加 `--revise` 的輸出，就全部重畫 | 程式強制；4 格以內的改動可能漏掉（`--revise full`） | `tools/filmkit/_fk/revise.py:100`、`:103`；K9、K9-neg |
| 換單句旁白時，沒重錄而字改過的句子照樣擋（TV-12） | 程式強制（blocking） | `tools/timeline/_tl/voice.py:132` |
| 每次渲染後預設跑頁面掃描（pagescan：QF-6 含慢速待機浮動、QF-9、QF-10），只列「要你看」不擋；`--no-pagescan` 才關 | 程式強制（預設執行；結果是 look 列，不擋） | `tools/filmkit/render.py:87`、`:569`–`:577` |
| 生成圖片素材要在導演表宣告生成路線（`gen_route`），且出處紀錄的 `params.gen_route` 與之相符（TV-25） | 程式強制（紀錄早於此欄位者只標 look） | `tools/timeline/_tl/validate_static.py:557` |
| 收片感受檢查：作者宣告的主題、故事、對象必須是 `build/questions.md` 等家檔裡的原句，讀者封包不得帶宣告文字（INV-RC-1） | 程式強制（Refused）；盲讀者的判讀品質是 process only | `tools/review/reception.py:175`、`:335`、`:427` |
| 審片骨架附讀片清單（G0 故事、G2／G3 回饋層） | 只是閱讀輔助：以一般發現回答，不檢查、不擋片 | `tools/review/review.py:151` |
| 剪輯路線每個素材都帶出處檔，否則拒絕渲染 | 程式強制（`ValueError` / verify 回報缺檔） | `tools/edit/assets.py:66`、`:88` |
| 29 支量測儀器對已知為真與已知為假的合成輸入給出相反的判定（compare、measure_arm、textcompare、make_beat_track、avio 沒有 selftest，不在此列） | 程式強制（`--selftest`，K7） | 各 `tools/<name>.py` 的 `--selftest`；例：`tools/phaselock.py:41`–`:53` |
| 「段落換在拍子上」「旁白下運動不中斷」「鏡頭有動」等判語要用儀器量成品檔 | process only：SKILL.md 規定用哪支儀器，沒有腳本強迫你跑 | `skills/motion-video/SKILL.md`「Verdicts this skill may give」 |
| `reference-impl/` 與發佈的位元組一致 | 程式強制（K1，sha256 逐檔） | `verify/run_controls.py:101`–`:105` |
| 規則的證據等級要如實標示，不把 unvalidated 說成已證明 | process only | `skills/motion-video/references/evidence-and-instruments.md` §Tiers |
| 器件基調與整片基調衝突時換器件、不換基調 | process only | `skills/motion-video/SKILL.md` 步驟 5 |
| 影片好不好看、是否抓住眼球 | 不宣稱（沒有儀器；要人看） | — |

## 不宣稱

- 不宣稱影片品質：量測儀器回答的是可量化的問題（節拍對齊、運動密度、鏡頭是否在動、數字是否真實）；是否好看、是否打動目標受眾，沒有任何控制項驗過。
- 不宣稱儀器在真實影片上量得準：K7 只證明儀器在合成的已知輸入上辨得出真與假；原環境在真實影片上的校準紀錄沒有隨附。
- 不宣稱 `unvalidated` 等級的規則成立：它們是在來源影片上量到的現象，沒有被模仿實驗驗證過。
- 不宣稱核准有防偽：導演表的核准、審片判定的 `reviewer:` 行都是檔案裡的文字；**威脅模型：這些閘門是防代理人粗心的安全帶，不是防蓄意規避的圍欄。**
  代理人可以自己寫核准紀錄、改掉 selftest 與被測程式碼。閘門擋得住漏填、格式錯、壞檔、沒驗證就發佈；擋不住刻意繞路。
- 不宣稱在 Windows 以外能跑；macOS / Linux 沒有實測。
- 不宣稱 numpy 2.5.2 以下的版本可用：`screenlines.py --selftest` 在 numpy 2.2.6 上失敗（「一個標題停 8 秒」報 2 行、應為 1 行；同一支在 2.5.2 上通過，兩個版本都是 2026-12-10 在原環境與本 repo 各實測），所以 `verify/requirements.txt` 寫 `numpy>=2.5.2`；2.3 到 2.5.1 之間沒有量。
- 控制項一律在空的 HOME 下執行，並把 `reference-impl/tools/work-structure/` 裝到該空 HOME 的 `.claude/tools/work-structure/`（安裝表的做法）；review 與 timeline 的關係檢查、方向詞檢查靠這個函式庫，沒有裝時只印 notice 並跳過，這個「缺函式庫」的分支由 review selftest 自己的控制項驗證。
- 不宣稱完整 filmkit 自我測試在乾淨環境的數字：需要原環境作品契約目錄的檢查（FK-R-18、FK-R-19）在乾淨環境 skip，所以 `--full` 的通過數與原環境的 441 不同。
- 不宣稱生成素材路線可用：需要本機 ComfyUI 與模型檔；公開版只驗證 mock 轉接器與出處檔的檢查。
- 不宣稱公開的五支成品影片可由本 repo 完全重現：只有說明動畫的頁面隨附；其餘四支只提供成品。
- 不宣稱每支腳本都有自我測試：`compare.py`、`measure_arm.py`、`textcompare.py`、`make_beat_track.py`、`avio.py` 沒有 `--selftest`；
  隨附的 `evidence-and-instruments.md` 開頭寫「每支儀器有 --selftest」是原環境的敘述，以本節與 K7 的 29 支為準。
- 不宣稱 K7-neg 證明所有儀器：突變版只針對 phaselock 一支，且它是以 `KeyError` 失敗（程式崩潰），不是斷言值改變；其餘 28 支沒有對應的突變版。
- K6 沒有突變列；`edit/selftest.py` 印出「84/84 controls hold」，但在乾淨 HOME 下那個數字不含需要外部輸入的控制項：乾淨 HOME 實跑印出 5 行 `[skip]`，即 ComfyUI 生成（`reference-impl/tools/edit/selftest.py:79`，連 `127.0.0.1:8188` 失敗）、F2-P4 與 F2-N3 逐字稿（`:226`／`:242`／`:247`，沒有 local-transcript-maker 或 SAPI 語音，印 NOT DONE）、F2-R1 真實素材（`:309`／`:320`）與 F1-R 真實影片（`:684`）。skip 不是通過；這幾項在本 repo 沒有被實跑。
- 不宣稱素材閱讀卡的選用輸入可用：`LTM_REPO`（逐字稿）、Windows OCR 語言包（`tools/winocr.ps1`）、SAPI 語音都沒有隨附，也沒有在乾淨環境實跑過其逐字稿路徑。
- 不宣稱未隨附的原環境工具可用：`effects.py`（SKILL.md 引用的效果登錄）、`pagescan_feedback.py` 與其標註檔、收片感受檢查的隔離執行器、作品契約工具 `works_contract.py` 都沒有隨附。收片感受檢查的自動 `read`／`judge` 要用該執行器並呼叫付費模型（每次審片約 US$0.3–1.5）；手寫答案檔的路徑由 `selftest_reception.py` 以 stub 驗證，真實執行器沒有跑過。
- 不宣稱 `tools/work-structure/` 有自己的自我測試：origin 的 README 引用的 `selftest.py` 與 Q012 校準對沒有隨附；函式庫只由 review 與 timeline 的自我測試間接行使。
- 控制項的網路：沒有對外連線；唯一的連線是對本機 `127.0.0.1:8188` 的 ComfyUI 探測（`reference-impl/tools/edit/selftest.py:76`–`:79`）。
- 14 列的 K6 在擋掉 matplotlib 的那次是 70/80（素材閱讀卡的 10 項控制失敗；分母是 `reference-impl/tools/edit/selftest.py:921` 的 `len(RESULTS)`，即該次實際記錄到的控制數，所以比正常的 81 少 1，沒有逐項查明是哪一項沒有被記錄），見 `verify/fresh_clone_run.txt`。
- 控制項在 `reference-impl/` 原地執行正向檢查（突變版才用暫存副本），並關閉 bytecode 寫入；`--full` 會在存在時讀取 `~/.claude` 下的作品契約工具，
  不存在就略過那幾項。乾淨 clone 的紀錄附 `git status` 以證明沒有留下檔案。
- 導演表的時長：範例片的分鏡標題寫 57.5 s（導演表 `film.end`），渲染命令用 59.5 s（`build_showcase.py` 的 `--duration`，含片尾停留）；兩者的關係是片尾停留 2.0 s 之差，渲染時間以頁面的實際長度為準。
- 公開的宣傳片動圖內有來源徽章（IG / YT / TH 縮寫與虛構的帳號名），是平台縮寫的示意；不宣稱「完全沒有第三方標示」，只宣稱沒有真人與第三方的標誌圖樣。
- 方法文件與設計文件提到的外部作品與工具（HyperFrames、lemo-opuscar、Remotion、reelmimic 等）是原環境的先行研究紀錄，其中關於公司或專案的敘述（議題數、授權）是當時的快照，沒有在本次發版重新查證。
- 影片的音軌在公開版已移除（宣傳片、產品介紹），所以節拍對齊與旁白相關儀器沒有在公開的 MP4 上示範。
