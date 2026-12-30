# zinc

**免費、自架的「長網址產生器」。** 把任何連結變成 `https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w`
這種長長的網址，並附一個終端機儀表板：看誰點開、換目標、銷毀。不用註冊、不用伺服器、不用網域，
全部跑在你自己的電腦上，靠 [Cloudflare Quick Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)。

每條連結最後一定會跳到你指定的原始網頁。`/` 後面那串隨機字就是暗號，沒有暗號的人只會看到 404，
跟那裡什麼都沒有一模一樣。

> English: [README.md](README.md)

## 功能一覽

<!-- sync:capabilities -->

| | |
|---|---|
| **玩法**（訪客被轉走之前看到什麼） | `plain` 直接跳、`note` 先看一張紙條、`count` 「你是第 N 位」、`box` 盲盒、`door` 選門（可加 `!` 陷阱門）。目標若在預檢中被發現有狀況，每一種都會先停在確認頁。 |
| **分流**（先命中的算） | A/B 加權（同一個人永遠分到同一邊）、依國家／洲、依瀏覽器語言、依裝置（iOS／Android／手機／電腦）。規則不會疊加：先命中的那一種就定案（先後順序可調），權重只在那條規則自己的目標之間分配 |
| **語系適配** | 可選：把訪客送到目標網站*自己的*在地化頁面（先看頁面宣告的 `hreflang`，再用小型規則表），絕不亂猜 `/zh-tw` |
| **限制** | 存活時間、人數上限、通關次數上限（一次性連結）、開放時間（「明天 09:00 才開」）、密碼 |
| **儀表板** | 開啟／不重複／通關／機器人、迷你折線、各國各洲人數、A/B 成績；匯出 CSV + JSON；終端機 QR，或存成 PNG／SVG |
| **安全檢查** | 內建本機檢查一定會跑；可填你自己的免費 API key：VirusTotal、Google Safe Browsing、abuse.ch URLhaus。被標記的目標預設拒絕建立（可強制） |
| **Webhook** | 有人開啟／通關／連結死亡時通知 Discord、Slack 或通用 JSON（HMAC 簽章）。絕不送出 IP、暗號或目標網址 |
| **設定** | 69 項設定，分「簡單／進階／專家」三層，每項一句白話說明；有預設組合、可單條連結覆寫、可用環境變數 |

<!-- /sync:capabilities -->

## 安裝

需要 **Python <!-- sync:python-floor -->3.10<!-- /sync:python-floor --> 以上** 和 **cloudflared**。

### 先試試 beta（0.2.0 beta 3）

最新的功能放在 beta 裡，它不在 PyPI 上（`pip install zinc-link` 拿到的仍是 0.1.2）。這是預發行版：難免粗糙，壞了請告訴我們。beta 1 試過的：wheel 能裝並印出版本，Linux 的程式在 Ubuntu 24.04 上能打開主畫面。還沒有的：beta 3 本身還沒有人試過（beta 2 打了 tag，但它的建置在 macOS 的一個測試失敗，所以從來沒有發佈），也沒有人告訴我們他在 Windows 或 macOS 上親手打開過 beta 的主畫面，那正是我們最想聽到的。

```bash
pipx install https://github.com/zien0709/zinc/releases/download/v0.2.0-beta.3/zinc_link-0.2.0b3-py3-none-any.whl
zinc --version                 # zinc 0.2.0b3
```

沒有 Python？到 [beta 的發佈頁](../../releases/tag/v0.2.0-beta.3)拿程式：`zinc-windows-x64.exe`、`zinc-macos-arm64` 或 `zinc-linux-x64`，Debian/Ubuntu 也可以用 `zinc_0.2.0-beta.3_amd64.deb`。`zinc-nuitka-*` 那幾個先別碰：它們是實驗性的。Linux 的程式是在 Ubuntu 22.04 上建的，所以需要 glibc 2.35 以上。

### 方式 1：pip（PyPI）

```bash
# 1) cloudflared（Cloudflare 的隧道程式）
#    macOS:   brew install cloudflared
#    Windows: winget install --id Cloudflare.cloudflared
#    Linux:   https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/

# 2) zinc
pip install zinc-link        # 或 pipx install zinc-link
zinc
```

### 方式 2：獨立執行檔（不需 Python）

到 [Releases](../../releases) 下載你 OS 的單一執行檔，一樣需要先裝 cloudflared。

- **Windows**：`zinc-windows-x64.exe`
- **macOS（Apple Silicon）**：`zinc-macos-arm64`
- **Linux（x86_64）**：`zinc-linux-x64`

執行檔沒有簽章：Windows SmartScreen 會說「未知的發行者」（更多資訊 → 仍要執行）；macOS 先執行
`xattr -d com.apple.quarantine ./zinc-macos-arm64`；Linux／macOS 要先 `chmod +x`。每個 Release 都附 SHA-256 清單
（`SHA256SUMS.txt`）。

> **Linux、v0.1.2：先看你的 glibc 版本（`ldd --version`）。** v0.1.2 的執行檔是在 glibc 2.42 的機器上建的，裡面的函式庫也就要求那個版本：有些要 2.38，
> 處理終端機的兩個要 2.42。在 Ubuntu 24.04（glibc 2.39）上，`zinc --version` 跑得動，但儀表板一開就失敗（實測）。Ubuntu 22.04 是 glibc 2.35，更舊，
> 沒有實測。在 Linux 上請先用方式 1，等有版本改在較舊的系統上建置再說。*這是把執行檔拆開並實際執行得到的結果；原因出在建置機器：
> GitHub 的 `ubuntu-latest` 換成了 Ubuntu 26.04。*
>
> **beta（上面）改在 Ubuntu 22.04 上建。** 它的 Linux 程式在 Ubuntu 24.04 上能打開主畫面（實測）；Ubuntu 22.04 本身沒有實測。

### 方式 3：Debian/Ubuntu（.deb）

```bash
wget https://github.com/zien0709/zinc/releases/download/v0.1.2/zinc_0.1.2_amd64.deb
sudo dpkg -i zinc_0.1.2_amd64.deb
zinc
```

這個套件裡是同一個執行檔，所以方式 2 的 glibc 警告同樣適用，而且它宣告的 `libc6 (>= 2.34)` 對 v0.1.2 是錯的。Ubuntu 22.04 和 24.04 請用方式 1。beta 的 `.deb` 宣告 `libc6 (>= 2.35)`；還沒有人在真機上裝過它。

### 方式 4：winget（Windows）

還沒上架：現在沒有 zinc 的 winget 套件，這條路裝不到。請用方式 1 或 2。

找不到 cloudflared？設環境變數 `ZINC_CLOUDFLARED=/path/to/cloudflared`，或到 `k` 設定裡填路徑。
安裝 cloudflared 即表示你接受 Cloudflare 的授權與條款。

## 使用

1. 按 **n**，貼上目標網址，選玩法，Enter。
2. 幾秒後該列變成 `● 運作`，網址出現。**c** 複製、**q** 看 QR。
3. 看訪客進來。**e** 延長 10 分鐘、**p** 暫停、**t** 改目標（網址不變）、**y** 分身（新網址）、
   **x** 匯出統計、**d** 軟銷毀（訪客看到墓碑）、**D** 立刻殺掉隧道。

終端機畫面刻意只用繁體中文：只有一種語言，每個畫面、每段說明、每個測試才不會各走各的。這份 README、網站和訪客看到的頁面都有英文和繁體中文，網站上的「每個按鍵」表也用英文解釋了每個按鍵。

表單語法：

```
https://a.example https://b.example*3      A/B，B 的機率是三倍
https://a.example !                         一扇真門、一扇陷阱門
規則：asia=網址; TW=網址; lang:ja=網址; device:ios=網址
```

指令列：

```bash
zinc --help-settings basic     # 列出該層級所有設定與白話說明（basic | advanced | expert）
zinc --config-path             # 設定檔位置
zinc --version
```

**想請 AI 教你用？** 把這句貼給能讀網頁的 AI 助理：`請讀 https://raw.githubusercontent.com/zien0709/zinc/main/TEACHING.md ，然後一步一步教我用 zinc。` 這個檔案是寫給 AI 助理看的。它的按鍵、設定、限制和答案，跟這份 README 和網站出自同一份資料，也要求助理老實說 zinc 做不到什麼、哪些還沒有人驗證過。

### 設定

按 `k`：可搜尋、空白鍵切換開關、Enter 編輯、套用預設組合（`safe`、`fun`、`minimal`…）。
只有和預設不同的值會寫進設定檔（`~/.config/zinc/config.json`；Windows 是 `%APPDATA%\zinc\config.json`；
Unix 上權限為私人）。任何設定都能用環境變數 `ZINC_<名稱>` 指定。標示「每條連結」的設定，可以在表單的
進階區（`名稱=值; 名稱=值`）為單一連結覆寫。

API key（VirusTotal、Safe Browsing、URLhaus、webhook 密鑰）只存在設定檔或環境變數裡，畫面上會遮蔽，
任何錯誤訊息都會先洗掉。

#### 設定可以在哪裡改

| 在哪裡 | 怎麼改 | 影響範圍 |
|---|---|---|
| 設定畫面 | 按 `k`，改完按儲存 | 全部，而且會寫進設定檔 |
| 設定檔 | 編輯 `zinc --config-path` 印出來的那個 JSON | 全部，啟動時讀取 |
| 環境變數 | `ZINC_THEME=dark zinc` | 只有這一次執行；蓋過設定檔 |
| 單一連結 | 新增連結表單 →「進階」→ 設定覆寫：`theme=dark; language=en` | 只有那條連結；蓋過上面所有的 |

設定畫面一開始是「簡單」層級。要看全部，就用左上角的下拉選單切到「專家」，或直接在搜尋框打名稱的一部分。
`zinc --help-settings expert` 會印出同一份清單，每項都附預設值與可填的值。

大部分的改動，下一位訪客就會看到。只有兩項是在「這條連結的隧道啟動」時才讀的（`cloudflared_path`、
`tunnel_extra_args`），所以只影響你之後新建的連結。
有個小怪癖：從設定畫面儲存時，會把「目前生效的每個值」都寫進去，包括從環境變數來的，之後它們就留在檔案裡了。

#### 範例：只讓特定的人進得來（Protected Quick Tunnels）

Cloudflare 的 [Protected Quick Tunnels](https://blog.cloudflare.com/protected-quick-tunnels/)，會在隧道前面加一道
Email 一次性驗證碼，不需要 Cloudflare 帳號。zinc 會把額外的參數原封不動交給 `cloudflared`，所以 zinc 這邊
不用改任何東西。需要 cloudflared 2026.9.3 或更新版（Cloudflare 的部落格寫 2026.9.3、文件頁寫 2026.9.2，取新的那個）。

1. 按 `k`，切到「專家」，搜尋 `tunnel_extra_args`，填入參數（每個信箱重複一次旗標；可以用萬用字元；
   **不要**加引號）：
   ```
   --allowed-mail alice@example.com --allowed-mail *@example.org
   ```
2. 儲存，然後新建一條連結。也可以把同樣的東西寫在設定檔：
   ```json
   { "tunnel_extra_args": ["--allowed-mail", "alice@example.com", "--allowed-mail", "*@example.org"] }
   ```
   或只在這一次執行用環境變數：`ZINC_TUNNEL_EXTRA_ARGS="--allowed-mail alice@example.com" zinc`。

先講清楚再用：它對「用這個設定建立的每一條連結」都有效（不是單一連結）；連結預覽機器人和其他程式看到的是
Cloudflare 的登入頁，不是 zinc 的；登入最多維持四小時；要改名單就得換一條新隧道。通過之後，zinc 自己的後綴、
關卡與限制照常運作。我們還沒拿真的 cloudflared 實測過，所以請把它當成食譜，不是保證。想要「每條連結不同名單」，
需要新增一個每條連結的設定，目前還沒有。

## 安全承諾（以及不可調的底線）

- 本機伺服器只綁 `127.0.0.1`，唯一入口是隧道。
- 暗號錯、沒暗號、方法不對、路徑不存在：全部回同一個 404 假頁。
- 連結預覽機器人（Slack、Discord、WhatsApp…）只看到通用卡片，不算人數，也看不到目標。
- 密碼閘門：PBKDF2-SHA256（<!-- sync:pbkdf2 -->12 萬<!-- /sync:pbkdf2 -->次）、恆定時間比對、每個來源位址與每條連結都有猜測次數上限，只放行輸入密碼的那個瀏覽器（它會拿到一個 session cookie），密碼不會出現在任何網址。
- 預覽目標用的掃描器會拒絕私有、本機、link-local、CGNAT 與 NAT64 包裝的位址，每一跳轉址與每個 DNS 答案都重驗，
  並限制大小、時間與跳數。
- 訪客頁面使用嚴格的 CSP（每次回應一個 nonce），目標頁面的文字一律 HTML 跳脫。
- 絕不儲存訪客 IP，只存「每條連結各自加鹽」的雜湊。匯出與 webhook 不含 IP、暗號、目標網址。
- 轉址只用 302/303/307（301/308 會被瀏覽器快取，導致不計數）。

它**不是**匿名工具，也不是用來藏釣魚頁的：zinc 會掃描目標，拒絕被標惡意的網址。請不要拿來欺騙別人。

**確認頁。** 預檢發現目標有狀況時，任何玩法都不會自動把訪客轉走：`plain`、`note`、`count`、`box`、`door` 都一樣。訪客會看到一頁，寫明網址與原因，要自己按按鈕才會過去。只會跟著轉址跑的腳本會卡在這裡，真人至少會讀到自己要被帶去哪。沒有任何設定能關掉它，你在自己畫面上用 `l0_off`、`l0_levels` 把某項檢查調靜音，也不會讓訪客那邊跟著靜音。會觸發的情況：目標不是 HTTPS；網址是純 IP、帶 `user@` 前綴、用不常見的連接埠、含看不見的字元，或是長得像別的網站的主機名（punycode 或非 ASCII）；網址縮短服務；轉址超過 3 次或繞圈；目標本身是 `trycloudflare.com`；命中你自己的黑名單；或 VirusTotal、Safe Browsing、URLhaus 給了 `warn` 或 `block`。網址與黑名單在訪客到達的那一刻判斷；掃描結果與安全服務的回答則是建立連結時（或上次按 **r** 重掃時）存下來的那一份。在終端機裡，建立或修改這樣的連結後 zinc 會告訴你，詳情欄也會一直留著一行說明。每一頁給訪客看的頁面最下方都會寫明 zinc 是什麼：它只是轉址工具，不擁有、不審核、也不保證它帶你去的網站，這個連結是別人建立的。`note` 與 `count` 頁預設也會讓訪客看到目標的標題與檢查結果；`box` 與 `door` 則在訪客選擇之前把目的地留作驚喜。

## 從 Cloudflare Quick Tunnel 繼承的限制

依 Cloudflare 官方文件（2026 年 11 月查證）：Quick Tunnel「僅供測試與開發」、**不保證可用時間**、
**同時最多 200 個進行中的請求**（超過回 429）、**不支援 Server-Sent Events**，而且
`~/.cloudflared/config.yaml` 存在時無法使用（zinc 會提醒你）。`trycloudflare.com` 網址是隨機的，每次都不同。
zinc 每條連結各開一個 tunnel 程序，幾十條沒問題，上百條未測過。

## 平台與驗證狀況

| | 狀態 |
|---|---|
| Linux、Python <!-- sync:pythons-slash -->3.10／3.11／3.12／3.13<!-- /sync:pythons-slash --> | 整套自動測試（<!-- sync:tests -->1267<!-- /sync:tests --> 個測試函式，並做過突變檢查）在每個版本都通過；用宣告的最低相依版本（<!-- sync:deps-min -->aiohttp 3.14.4、Textual 4.0.0、Rich 13.9.4、segno 1.6.1<!-- /sync:deps-min -->）在 <!-- sync:python-floor-job -->3.13<!-- /sync:python-floor-job --> 也通過 |
| Windows、macOS | 純 Python 程式碼，除了設定路徑與檔案權限外無 OS 特定呼叫。作者在 Windows 電腦上手動跑過 zinc 與完整測試套件。**還沒有人回報在 Mac 上跑過，所以徵求 macOS 開發者與測試者：**跑跑看並告訴我們結果，或直接發 PR。CI 設定為在 windows-latest（Python <!-- sync:python-os-job -->3.12<!-- /sync:python-os-job -->）與 macos-latest（Python <!-- sync:python-os-job -->3.12<!-- /sync:python-os-job -->）上跑測試套件（<!-- sync:tests -->1267<!-- /sync:tests --> 個測試函式），每個 tag release 都會跑，並建置各平台自己的執行檔、做 smoke test。 |
| 真實 `cloudflared` | 隧道處理對擬真的假程式測過；作者也手動確認過，真的 Quick Tunnel 會傳訪客的國家（`CF-IPCountry`）。還沒對真的東西驗證的：上面 Protected Quick Tunnels 的做法，以及一次開上百條隧道。 |
| VirusTotal／Safe Browsing／URLhaus | 只對假伺服器測過；URLhaus 官方範例確認了端點、Auth-Key、url 表單欄位與 query_status，url_status 與 threat 在程式碼內仍標 `UNVERIFIED` |
| 語系規則表（google／youtube／microsoft／wikipedia／apple） | 憑記憶寫的，標為 `UNVERIFIED_RULES`；永遠先試目標自己的 `hreflang` |

### Linux 伺服器主控台（連不上 SSH 時）

坐在伺服器自己的鍵盤和螢幕前（核心主控台，`TERM=linux`），zinc 啟動得起來，但主控台畫不出中文，而 zinc 的畫面刻意只用繁體中文，所以大部分看起來是空白。zinc 做了什麼、你可以怎麼做：

- 啟動前先印一段簡短的英文提示，等 6 秒讓你讀完（`ZINC_NO_HINT=1` 可以把提示和等待一起關掉）。
- 離開 zinc 時會把畫面清掉。核心主控台沒辦法還原先前的畫面（其他終端機可以），不清的話介面會一直留在畫面上，要按很多下 Enter 才捲得掉。用偽終端機測試確認過有送出清畫面的指令，**UNVERIFIED：** 還沒在真的主控台上看過。
- 在 `TERM=linux` 下只用主控台有的 16 色（用偽終端機測試量過，不是猜的），對話框用直角邊框，活動曲線用純 ASCII。
- QR 碼（**q**）在螢幕容納不下你要的那級錯誤更正時，會自己降到較弱的一級，並告訴你。
  一條一般長度（70 字元左右）的連結在那一級需要 41×25 格，80×25 的主控台剛好放得下。連這樣也放不下時，
  對話框會用 ASCII 寫出需要的尺寸；按 **s** 存成 PNG，到別的地方看。
- 要看得到中文，在 **fbterm**（用一般字型在 framebuffer 上畫文字的終端機）裡跑 zinc。有一位測試者在真正的 Ubuntu 22.04 Server（zinc 0.1.2）上這樣做：
  `sudo apt install fbterm fonts-wqy-microhei`，再 `sudo usermod -aG video "$USER"` 並登出再登入（沒有 `video` 群組，fbterm 打不開 `/dev/fb0`），
  接著按 Ctrl+Alt+F3 切到真正的主控台，執行 `fbterm`，不加字型選項：後來有回報指出，用 `-n "WenQuanYi Micro Hei"`（不是等寬字型）指定字型，每個字都被切掉。字太小的話只加字級，例如 `fbterm -s 14`。
  Ubuntu 的 fbterm 自稱 `TERM=linux`；zinc 會認出是 fbterm 開的它，改用 fbterm 的畫法。
  他們發現兩件事：fbterm 只能在真正的主控台啟動，透過 SSH 或在 tmux 裡都不行（會說「stdin isn't a interactive tty!」）；
  `-s 18` 對他們的螢幕太大，`-s 14` 或 `-s 12` 才放得下。有一位使用者在 fbterm 裡的 tmux 中看到了 zinc 的中文畫面和 QR code（0.2.0 beta，當時顏色不對）。**UNVERIFIED：** 現在的顏色在真實螢幕上是否正確。
  `kmscon` 是這份 README 先前推薦的，但 Ubuntu 22.04 沒有這個套件，也沒有人在它底下跑過 zinc。你試了哪一個，請告訴我們結果。
- Ubuntu 22.04 Server 從乾淨系統到第一條連結的逐步指南在 [guides/ubuntu-22.04-server.zh-Hant.md](guides/ubuntu-22.04-server.zh-Hant.md)；第 1 到第 4 部分有一位測試者驗證過，其餘哪些還沒驗證，指南裡都標出來了。

## 已知限制，以及我們怎麼知道

zinc 不做的事、從 Cloudflare Quick Tunnels 繼承來的限制、還沒有人驗證過的事，全部放在一份清單裡。它只寫在 `docs/data/limits.json` 一處，
從那裡複製到這一節、[網站](https://zien0709.github.io/zinc/#honest)和 `AGENTS.md`；請不要在這裡手改。「不做的事」各有一個測試，哪天
不再成立就會失敗；「尚未驗證」會指出這個倉庫裡說明這一點的文字，所以這份清單不會悄悄過期。

<!-- sync:limits -->

**zinc 不做的事（刻意，或設計如此）。**每一條都有一個測試：哪天它不再成立，測試就會失敗，所以這份清單不會悄悄過期。

- **路由規則不能疊加。**一條規則一次只看一件事：訪客的國家、語言或裝置。不能串在一起（沒有「台灣而且是 iOS」），也不能接力（沒有「先看台灣，再依裝置分流」）。規則順序裡第一個有命中的種類說了算。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_rules_do_not_combine`。*
- **zinc 連結不會自動轉到另一條 zinc 連結。**目標在 `trycloudflare.com` 上會被 `tunnel_loop` 檢查標出來，而被標出來的目標一律先看到確認頁，就算主機端在自己的畫面上把這項檢查關掉也一樣。隧道串隧道可能繞圈，每多一條就多一個可能掉線的環節。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_zinc_link_in_zinc_link`。*
- **終端機畫面只有繁體中文。**刻意不提供語言設定：只有一種語言，才能讓每個畫面、說明和測試保持一致。訪客看到的頁面和網站則是雙語。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_terminal_traditional_chinese`。*
- **通過那道門的人就知道目標。**跳轉會把真正的網址交給瀏覽器，zinc 收不回來，所以通關的人可以把目標轉給別人。zinc 能做的是把連結本身關掉（一次性通關、密碼、期限）；要讓目標不外流，得靠目標自己上鎖。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_target_known_after_gate`。*
- **它不會藏起連結要去哪。**zinc 不是匿名工具，也不是用來藏釣魚頁的東西。確認頁會寫出訪客即將打開的網址，每個訪客頁面也都說明 zinc 只負責轉送。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_hides_nothing`。*
- **看起來一樣的兩台裝置算一個訪客。**zinc 用對外 IP 和瀏覽器識別字串認訪客，不放追蹤用的 cookie。同一個辦公室 Wi-Fi 上兩支同型號同版本的手機，在人數、人數上限和盲盒抽選上算同一個人，密碼的猜測次數上限也一起算。密碼不共用：每個瀏覽器都要自己輸入。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_alike_devices_count_once`。*
- **別的網域上的語系版本不會送信譽服務查。**開了自動換語系時，你設定的信譽服務查的是你輸入的網址，不是那個網頁另外宣告的其他語言網址。內建檢查（你的黑名單、IP 網址、非 HTTPS 等）仍然判斷訪客實際被送去的網址。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_language_version_not_looked_up`。*
- **單一執行檔沒有簽章。**Windows 和 macOS 在執行前都會警告你。發行流程裡沒有任何一步會替檔案簽章或公證。 *這件事一旦不再成立，這個測試就會失敗：`tests/test_limits.py::test_proof_executables_unsigned`。*

**Cloudflare Quick Tunnels 帶來的限制。**這些是 Cloudflare 的規則，zinc 改不了。

- **不保證可用時間。**Cloudflare 說 Quick Tunnel 只適合測試與開發。連結隨時可能失效。 *出自[Cloudflare 官方文件](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)，2026 年 11 月查證。*
- **同時最多 200 個請求。**同時處理中的請求超過 200 個，多出來的會收到 HTTP 429。 *出自[Cloudflare 官方文件](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)，2026 年 11 月查證。*
- **不支援 Server-Sent Events。**用 Server-Sent Events 向瀏覽器串流的頁面，透過 Quick Tunnel 不能用。 *出自[Cloudflare 官方文件](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)，2026 年 11 月查證。*
- **只要 `~/.cloudflared/config.yaml` 存在就不能用。**zinc 會檢查這個檔案，並在開隧道之前提醒你。 *出自[Cloudflare 官方文件](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)，2026 年 11 月查證。zinc 的因應有測試：`tests/test_tunnel_manager.py::test_preflight_flags_config_yaml`。*
- **網址是隨機的，每次都不同。**每條連結每次開隧道都會拿到新的 `trycloudflare.com` 網址，zinc 留不住它。 *出自[Cloudflare 官方文件](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)，2026 年 11 月查證。*

**還沒有人驗證過的事。**這些是照文件或憑記憶寫的，或只對假伺服器測過。你要是能驗證其中一條，請告訴我們結果。

- **還沒有人回報在 Mac 上跑過 zinc。**CI 會在 macOS 上測試與建置，但那和真人用過不一樣。徵求 macOS 開發者與測試者。 *尚未驗證。*
- **VirusTotal、Safe Browsing、URLhaus 只對假伺服器測過。**真的金鑰與真的服務還沒試過。 *尚未驗證。*
- **URLhaus 的 url_status 與 threat 欄位尚未驗證。**官方範例確認了端點、Auth-Key、url 表單欄位與 query_status，卻沒有提到這些欄位；程式碼把它們標為 `UNVERIFIED`。 *尚未驗證。程式裡標在 `zinc/reputation.py`。*
- **語系規則表是憑記憶寫的。**google、youtube、microsoft、wikipedia、apple 的規則標為 `UNVERIFIED_RULES`。永遠先試目標自己的 `hreflang`。 *尚未驗證。程式裡標在 `zinc/locale.py`。*
- **Protected Quick Tunnels 的做法還沒實跑過。**把隧道限制給特定信箱使用，是照 Cloudflare 文件寫的。請把它當成食譜，不是保證。 *尚未驗證。*
- **一次開上百條隧道沒測過。**每條連結各開一個隧道程序。幾十條沒問題，上百條還沒試過。 *尚未驗證。*
- **zinc 在 fbterm 裡的顏色還沒在真實螢幕上確認。**有一位使用者在 fbterm 裡的 tmux 中看到了 zinc 的中文畫面和 QR code（0.2.0 beta），但顏色不對。修正只在模擬環境驗過，也沒有人在 kmscon 下跑過 zinc。 *尚未驗證。*
- **真的 cloudflared 大多是透過假程式測的。**隧道處理是對擬真的假程式測的。作者手動確認過的，只有真的 Quick Tunnel 會傳訪客的國家（`CF-IPCountry`）。 *尚未驗證。*

<!-- /sync:limits -->

## 打包成單一執行檔

```bash
pip install pyinstaller
python tools/build_binary.py --tool pyinstaller --mode onefile --name zinc     # -> dist/zinc（Windows 是 dist/zinc.exe），約 25 MB
python tools/smoke.py -- dist/zinc                                              # 啟動、畫出介面、退出；結束碼 0 = 正常
python tools/glibc_floor.py dist/zinc --floor                                   # Linux：要求的 glibc 比 Ubuntu 22.04 的（2.35）新就結束碼 1
```

`tools/build_binary.py` 包裝了驗證過的作法（`packaging/entry.py` 是啟動器；zinc 用相對匯入，PyInstaller 需要它）。
`--tool nuitka` 也接好了（`pip install "nuitka==4.3.5" ordered-set zstandard`，需要 C 編譯器），但**屬實驗性：
旗標只對照過 `--help`，作者從沒實際跑過**。推薦 PyInstaller：已用 Textual 驗證、不用編譯器，而 zinc 瓶頸在網路，
Nuitka 的加速看不出來。兩者都不能交叉編譯，所以每個作業系統各自打包，CI 就是這樣做。

打包好的程式只能在 glibc 不比建置機器舊的系統上跑，因為裡面的函式庫就是照那個版本要求的。所以 Linux 版要在專案承諾支援的最舊系統上建
（`ubuntu-22.04`，寫在 `tools/ci_plan.py`），不能用會一直變的 `ubuntu-latest`；`tools/glibc_floor.py` 會讀出裡面任何地方提到的最新 glibc 版本，
包括 PyInstaller 封存檔裡壓縮過的函式庫。

## CI 與發版（`.github/workflows/ci.yml`）

單一 workflow，由 `tools/ci_plan.py` 決定跑什麼。

| 觸發 | 做什麼 |
|---|---|
| push 到 `main`、pull request | 便宜版：Linux、Python <!-- sync:pythons-cheap -->3.10 與 3.13<!-- /sync:pythons-cheap --> 的測試 |
| 推 `v*` 標籤（`git tag v0.1.0 && git push --tags`） | **全部**（見下），最後產生 **草稿** GitHub Release |
| *Actions → Run workflow* | 只跑你勾的；結果是可下載的 `release-bundle` |

發版跑的內容：Python <!-- sync:pythons-range -->3.10–3.13<!-- /sync:pythons-range --> + Windows + macOS + pyproject 允許的**最舊**相依版本（另做已知漏洞掃描）的測試；突變測試；
真實 `cloudflared` 檢查（`tools/live_check.py`，會用下表的選用 secrets）；bandit／pip-audit／vermin／SBOM；wheel + sdist
（`twine check`、裝進乾淨環境、冒煙測試）；各作業系統的 PyInstaller（單檔＋資料夾）與實驗性 Nuitka，每個都冒煙測試。
最後 `tools/report.py` 寫出 **`REPORT.md`**（每個面向 ✅／⚠️／❌、「這份報告不能證明什麼」、每個檔案的 SHA-256）；
草稿 Release 內有報告、`SHA256SUMS.txt`、所有執行檔、wheel/sdist、SBOM、`zinc-reports.zip`（全部原始報告）。
你看完報告再按 *Publish*。

儲存庫設定（全部選用）：

| 名稱 | 種類 | 作用 |
|---|---|---|
| `ZINC_VT_KEY`、`ZINC_GSB_KEY`、`ZINC_URLHAUS_KEY` | secret | 真實檢查也會去問這些服務 |
| `ZINC_WEBHOOK_URL`（＋變數 `ZINC_WEBHOOK_FORMAT`） | secret | 真實檢查會送一則測試通知 |
| `ZINC_RELEASE_SKIP` | variable | 省分鐘數用，例如 `mutation,macos`（可用詞：`mutation live nuitka pyinstaller security floor windows macos`） |
| `PUBLISH_PYPI` = `true` | variable | 報告為 **ready** 後也上傳 PyPI（需設定 PyPI trusted publisher 與 `pypi` environment，建議把自己設為必須審核者） |

Actions 分鐘數：公開儲存庫免費；私有儲存庫 Windows ×2、macOS ×10，突變測試最久，乾跑請用 `ZINC_RELEASE_SKIP` 或手動表單。
workflow 以 actionlint + shellcheck 檢查，並在本機演練過。
第一次跑預期要修點東西（最可能是 Windows／macOS 測試或 Nuitka）。

## 使用的技術

<!-- sync:stack -->

| 元件 | 種類 | 做什麼 |
|---|---|---|
| [Python](https://www.python.org/) `≥ 3.10` | 語言 | 全部都是 Python。在 3.10、3.11、3.12、3.13 上測試過。 |
| [aiohttp](https://docs.aiohttp.org/) `≥ 3.14.4` | 套件 | 面向網際網路的網頁伺服器：訪客頁面、跳轉、誘餌 404。 |
| [Textual](https://textual.textualize.io/) `≥ 4.0.0` | 套件 | 終端機儀表板。 |
| [Rich](https://rich.readthedocs.io/) `≥ 13.9.4` | 套件 | 終端機裡的顏色與排版。 |
| [segno](https://segno.readthedocs.io/) `≥ 1.6.1` | 套件 | QR code，可顯示在終端機，或存成 PNG、SVG。 |
| [maxminddb](https://github.com/maxmind/MaxMind-DB-Reader-python) `≥ 2.0` | 選用 | Cloudflare 沒有提供國家時，用 DB-IP 或 GeoLite2 檔案離線查訪客的國家。 |
| [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) | 另外安裝 | Cloudflare 的隧道程式，要另外安裝。每條連結一條 quick tunnel。 |
| [PyInstaller](https://pyinstaller.org/) | 建置與測試 | 打包成單一執行檔。也提供實驗性的 Nuitka 版本。 |
| [pytest](https://docs.pytest.org/) | 建置與測試 | 測試；另外有我們自己寫的突變檢查：故意把程式弄壞，確認有測試會抓到。 |
| [GitHub Actions](https://docs.github.com/actions) | 建置與測試 | 每個系統上的測試、安全掃描（bandit、pip-audit）、打包、發版報告，還有這個網站。 |

<!-- /sync:stack -->

上面的功能表、[網站](https://zien0709.github.io/zinc/#can)上的清單，以及這份文件裡的 Python 版本，全都來自 `docs/data/project.json` 和 `pyproject.toml`；執行 `python tools/sync_docs.py` 就會同步過來。

## 開發

```bash
pip install -e ".[dev]"
pytest -q                       # <!-- sync:tests -->1267<!-- /sync:tests --> 個測試函式
pytest -q -n 2 --dist loadscope # 同樣的測試分給兩個工作程序（pytest-xdist）：兩核心大約快一倍
python tools/mutate.py          # 故意弄壞程式、一次一處；每個「突變」都必須被測試抓到
python tools/mutate.py --list
```

`tools/mutate.py` 會在拋棄式副本裡套用 <!-- sync:mutants -->801<!-- /sync:mutants --> 個小小的刻意錯誤（差一、少跳脫、放寬 workflow 閘門…），要求測試對每一個都失敗。
出現 `SURVIVED` 就代表有一種行為沒人在檢查。

## 負責任的使用與檢舉

zinc 是拿來把自己的作品分享給認識的人：原型、檔案、對朋友的小惡作劇。請不要用它欺騙別人，或隱藏連結的去向。

- **zinc 對濫用做了什麼：** 建立連結前會掃描每個目標，被標為惡意的會拒絕；預檢發現目標有狀況時，每種玩法都會先停在確認頁，訪客得自己按下去才會過去；每個訪客頁面都寫明 zinc 只是轉址工具、不保證它帶你去的網站；`note` 和 `count` 玩法頁會讓訪客看到要去哪；不存訪客 IP，也不提供匿名。
- **它做不到什麼：** 檢查只認得已知的壞東西或可疑的形跡，所以看起來乾淨的網址仍可能通往壞地方；確認頁是阻力，不是保證（它擋得住腳本，也逼真人讀一眼網址，但真人要按還是能按）；程式碼是 MIT 授權，任何人都能 fork 後把這些全拿掉。鐵了心要濫用 Quick Tunnel 的人根本不需要 zinc，單用 `cloudflared` 就拿得到一樣的隧道。
- **如果你看到有人用 zinc 的連結做壞事：** 作者沒有營運任何伺服器，關不掉別人的隧道，但 Cloudflare 可以：請到 [abuse.cloudflare.com](https://abuse.cloudflare.com/)（Cloudflare 的通用檢舉入口，它的文件沒有單獨提到 Quick Tunnel）檢舉那個 `trycloudflare.com` 位址。
- **如果你找到的是 zinc 本身的資安漏洞：** 這跟濫用是兩回事。請照 [SECURITY.md](SECURITY.md) 私下回報，請不要開公開的 issue。

## 怎麼做的

zinc 是作者和 Claude 一起做的：限制（免費、免帳號、可自架、不需要瀏覽器去相信什麼）、品味和最後決定由作者來，程式由 Claude 寫。

讓這件事站得住腳的是驗收，不是誰的保證：<!-- sync:tests -->1267<!-- /sync:tests --> 個測試函式，加上 `tools/mutate.py` 一次埋一個、共 <!-- sync:mutants -->801<!-- /sync:mutants --> 個故意的 bug，看測試會不會報錯。變異活下來代表測試太鬆，所以每一個都要補上更好的測試，或在程式裡註明它為什麼改了也無妨再移除。對 AI 寫的程式，這裡是更不信任，不是更信任：沒辦法實際跑過的東西，標成 `UNVERIFIED`，不假設它是對的。

## 授權

MIT，見 [LICENSE](LICENSE)。
