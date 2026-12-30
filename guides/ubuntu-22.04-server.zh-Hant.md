# 在 Ubuntu 22.04 LTS Server 上安裝 zinc：從乾淨系統到第一條連結

**寫於 2026-12-09，對應 zinc 0.1.2；2026-12-14 依一位測試者的回報更正：他在真正的 Ubuntu 22.04 Server 上跑了第 1 到第 4 部分（從 PyPI 裝的 zinc 0.1.2，2026-12-10 測試）。第 5 到第 8 部分、以及 zinc 本身在 `fbterm` 裡的樣子，還沒有人在上面跑過。**
每一步都標了「驗證到哪裡」。標著 **UNVERIFIED（未驗證）** 的步驟，是從文件或讀程式碼得來的；照著做的人，請把看到的結果回報（見最後的「回報」）。

驗證標記的意思：

| 標記 | 意思 |
|---|---|
| ✅ 沙盒 | 在 Linux 沙盒裡實際跑過（Ubuntu **24.04**、Python 3.13、連不到 Cloudflare 的 tunnel 服務）。畫面是從那次執行複製的，**不是** 22.04 的結果。 |
| 🧪 實測 | 一位測試者在真正的 Ubuntu 22.04 Server 上跑過並回報（zinc 0.1.2，2026-12-10）。一個人、一台機器。 |
| 📄 文件 | 取自工具的官方文件（Ubuntu、Cloudflare），沒有跑。 |
| 🔎 程式碼 | 從 zinc 的原始碼讀來的，沒有在這台機器上跑。 |
| ⚠️ UNVERIFIED | 憑知識寫的，沒有跑過也沒有來源。在有人確認前，當作猜測。 |

**驗證到哪裡，一張表看完**

| 部分 | 做什麼 | 驗證到哪裡 |
|---|---|---|
| 1 | apt 基本工具：Python、pipx、tmux | 🧪 實測（Python 3.10.12、glibc 2.35、pipx 1.0.0-1） |
| 2 | cloudflared | 🧪 實測者拿到 cloudflared 2026.12.0；回報沒說他是怎麼裝的 |
| 3 | 用 pipx 裝 zinc | 🧪 實測：Python 3.10 上 `pipx install zinc-link` 成功（zinc 0.1.2） |
| 4 | 用 fbterm 在真正的主控台看中文 | 🧪 實測：fbterm 在真正的主控台用 `-s 14` 或 `-s 12` 能啟動；**UNVERIFIED：zinc 在 fbterm 裡** |
| 5 | 第一條連結和 `curl` 測試 | **UNVERIFIED**（表單的游標：🧪 0.1.2 要按 Tab） |
| 6 | tmux | **UNVERIFIED**（尤其是 fbterm 裡再跑 tmux） |
| 7 | 升級與備份 | **UNVERIFIED** |
| 8 | 全部移除 | **UNVERIFIED** |

**你需要**

- 一台裝好的 Ubuntu 22.04 LTS **Server**（沒有桌面），有一個能用 `sudo` 的使用者。
- 人坐在伺服器自己的鍵盤和螢幕前。本指南 **不用 SSH**。（如果你用 SSH，可以跳過第 4 部分：你自己電腦的終端機本來就能顯示中文，而且 `fbterm` 透過 SSH 本來就啟動不了。）
- 伺服器能上網：`apt`、PyPI、Cloudflare 都要連得到。大約 20 分鐘。
- 不需要網域、不需要 Cloudflare 帳號、不需要開任何埠。

**最後你會得到：** Python 3.10（22.04 本來就有）、`cloudflared`、用 `pipx` 裝好的 zinc、一個能顯示 zinc 繁體中文介面的畫面，
以及一條你在第二個主控台實際測過的連結。

---

## 開始前，先知道兩件會決定成敗的事

**1. 用 zinc 0.1.2（PyPI 上的版本）時，在 Ubuntu 22.04 上不要用 Releases 頁的 Linux 執行檔或 `.deb`。**
v0.1.2 的 `zinc-linux-x64` 能啟動、也能印出版本，但一進終端機畫面就當掉，訊息是 `GLIBC_2.42 not found`。
Ubuntu 22.04 的 glibc 是 2.35。我們在 glibc 2.39 上實際跑過（✅ 沙盒），一樣失敗；`.deb` 包的是同一個執行檔 🔎。
請用 `pipx` 安裝（第 3 部分）。0.2.0 beta 的執行檔和 `.deb` 已改在 Ubuntu 22.04 上編譯來修這件事，但還沒有人在真正的 22.04 伺服器上跑過（**UNVERIFIED**）；倉庫裡的 `field-test/PLAYBOOK.md` 就是要查清楚這件事的計畫。

**2. 在伺服器自己的螢幕上，主控台畫不出中文。** zinc 的畫面刻意只有繁體中文（單一語言讓每個畫面和測試保持一致）。
Linux 主控台（`TERM=linux`）沒有中文字型，所以畫面大部分是空白。zinc 0.1.2 自己的提示和 README 建議用 `kmscon`，但 **Ubuntu 22.04 沒有 `kmscon` 套件**
（🧪 實測；Ubuntu 的套件頁只列 23.10 以後 📄）。本指南改用 `fbterm`，它能從 22.04 的 `universe` 軟體庫安裝 🧪（第 4 部分）。
實測者在真正的主控台上啟動了 `fbterm`；還沒有人確認 zinc 的中文畫面在裡面看得到。

---

## 第 1 部分：更新系統、裝基本工具

需要 `sudo`。

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip pipx curl ca-certificates tmux
```

**你應該看到** `apt` 列出套件清單、結束時沒有 `E:` 開頭的行。🧪 實測者的 22.04 機器是 Python 3.10.12、glibc 2.35，apt 的 `pipx` 是 1.0.0-1（舊，但 `pipx install zinc-link` 用它成功了）。

**檢查點**

```bash
python3 --version          # Python 3.10.x
pipx --version             # 1.0.0 以上
lsb_release -ds            # Ubuntu 22.04.x LTS
echo "$TERM"               # linux（在伺服器自己的螢幕上）
locale charmap             # UTF-8
```

**如果失敗**

| 你看到 | 代表 | 怎麼辦 |
|---|---|---|
| `Temporary failure resolving 'archive.ubuntu.com'` | 伺服器沒有 DNS 或沒有網路 | 用 `ip a`、`ip route` 看有沒有位址和閘道；先修網路（`sudo nano /etc/netplan/*.yaml`，再 `sudo netplan apply`） |
| `E: Unable to locate package pipx` | `universe` 軟體庫沒開 | `sudo add-apt-repository universe && sudo apt update`（指令不存在就先裝 `software-properties-common`） |
| `locale charmap` 印出 `ANSI_X3.4-1968` | 語系不是 UTF-8 | `sudo locale-gen en_US.UTF-8 && sudo update-locale LANG=en_US.UTF-8`，登出再登入 |

**還原：** `sudo apt remove pipx tmux`（不要動 `python3`，Ubuntu 要用它）。

---

## 第 2 部分：安裝 cloudflared

`cloudflared` 是 Cloudflare 的 tunnel 程式，zinc 每建一條連結就會啟動它。安裝它代表你接受 Cloudflare 的授權與條款。
需要 `sudo`。以下是 Cloudflare 官方給 Debian／Ubuntu 的步驟 📄（頁面：pkg.cloudflare.com）；22.04 在那裡的代號是 `jammy`。

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update && sudo apt-get install -y cloudflared
```

**你應該看到** `Setting up cloudflared (...)`。

**檢查點**

```bash
cloudflared --version
```

✅ 沙盒（同一個程式，用 Cloudflare 的 `.deb`，在 Ubuntu 24.04 上）：

```
cloudflared version 2026.12.0 (built 2026-12-03-14:52 UTC)
```

🧪 實測者的 22.04 機器也回報 cloudflared 2026.12.0（回報沒說是怎麼裝的；上面的 apt 軟體庫是 Cloudflare 自己的）。

你的數字會不一樣：cloudflared 常常發新版。zinc 不鎖版本，而且用 `--no-autoupdate` 啟動 cloudflared 🔎，
所以它不會自己更新；要更新就用 `apt`（第 7 部分）。

**如果失敗**

| 你看到 | 代表 | 怎麼辦 |
|---|---|---|
| `NO_PUBKEY` 或 `The repository ... is not signed` | 金鑰檔不在，或 `signed-by=` 的路徑不對 | 重跑前兩行；用 `ls -l /usr/share/keyrings/cloudflare-main.gpg` 確認檔案不是空的 |
| `curl: (6) Could not resolve host: pkg.cloudflare.com` | 沒有 DNS／沒有網路 | 同第 1 部分 |
| 不想加第三方軟體庫 | | 直接下載 `.deb`：`curl -fsSLO https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb`，再 `sudo apt install ./cloudflared-linux-amd64.deb`（📄 網址來自 Cloudflare 下載頁；之後更新要重做一次） |

**防火牆：** zinc 和它的小網站只聽 `127.0.0.1` 🔎，所以你 **不用開任何進來的埠**。cloudflared 是 **往外** 連：
連 Cloudflare 的 7844 埠（TCP 和 UDP），並用 443 埠連 `api.trycloudflare.com` 要一條連結 📄 ✅（這個名字出現在下面 cloudflared 自己的訊息裡）。
Ubuntu Server 預設不啟用 `ufw`；如果你啟用了，預設允許往外，所以不用改。

**還原：**

```bash
sudo apt remove cloudflared
sudo rm /etc/apt/sources.list.d/cloudflared.list /usr/share/keyrings/cloudflare-main.gpg
sudo apt update
```

---

## 第 3 部分：安裝 zinc

不需要 `sudo`。`pipx` 會把 zinc 放進它自己的獨立 Python 環境，不會動到系統的 Python。

```bash
pipx install zinc-link
pipx ensurepath
```

關掉 shell 重新登入（或執行 `exec bash -l`），讓 `~/.local/bin` 進入 `PATH`。

🧪 這在真正的 22.04 伺服器上用 zinc 0.1.2 成功了。0.2.0 正式發布之前，PyPI 上還是 0.1.2。

**檢查點**

```bash
zinc --version
zinc --config-path
```

✅ 沙盒（用 `venv` + `pip` 裝的，不是 `pipx`；Python 3.13）：

```
zinc 0.1.2
/root/.config/zinc/config.json
```

在你的機器上，第二行會是 `/home/<你的使用者>/.config/zinc/config.json`。你改過設定之前，這個檔案不存在。

如果 `pipx` 太舊或不正常，改用普通的虛擬環境（✅ 沙盒）：

```bash
python3 -m venv ~/zinc-venv
~/zinc-venv/bin/pip install zinc-link
mkdir -p ~/.local/bin && ln -sf ~/zinc-venv/bin/zinc ~/.local/bin/zinc
```

**如果失敗**

| 你看到 | 代表 | 怎麼辦 |
|---|---|---|
| `zinc: command not found` | `~/.local/bin` 還沒進 `PATH` | `exec bash -l`，或直接跑 `~/.local/bin/zinc --version` |
| `ERROR: Could not find a version that satisfies the requirement` | pip 連不到 PyPI，或 Python 低於 3.10 | `python3 --version`；用 `pipx install -vv zinc-link` 看第一行錯誤 |
| `No matching distribution found for aiohttp>=3.14.4` | 實測者的安裝用的是現成的 Python 3.10 `aiohttp` wheel 🧪，所以不該發生；可能是 pip 太舊或網路被擋 | 執行 `python3 -m pip --version`，把完整輸出回報給專案；不要改裝系統的 `python3-aiohttp`，版本太舊 |

**還原：** `pipx uninstall zinc-link`（或 `rm -rf ~/zinc-venv ~/.local/bin/zinc`）。

---

## 第 4 部分：讓螢幕顯示中文（在伺服器自己的主控台上）

如果你只用 SSH 連線，跳過這一部分。

先看看沒做這一步會怎樣。執行一次 `zinc`（下一部分說明接著怎麼做）。你會先看到兩秒鐘的英文提示 🔎 ✅（文字在 0.1.2 和 0.2.0 beta 的原始碼裡；後續版本這裡會改成 `fbterm`）：

```
zinc: this is the Linux kernel console (TERM=linux). It cannot draw Chinese,
      so most of the screen will be blank. Install kmscon and a CJK font to
      fix that (README, "Linux server console"). ZINC_NO_HINT=1 hides this.
```

接著畫面會打開，版面畫得出來，但大部分中文是空白。用 **Ctrl+Q** 離開。（畫面底下寫的是 `^q 離開`；單獨按 `q` 是顯示 QR code。）
提示裡提到 `kmscon`；22.04 沒有這個套件，所以用 `fbterm`：

```bash
sudo apt install -y fbterm fonts-wqy-microhei
fc-list :lang=zh family          # 記下一個字型家族名稱，例如 "WenQuanYi Micro Hei"
sudo usermod -aG video "$USER"   # 讓你能寫入 framebuffer；做完要登出再登入
ls -l /dev/fb0                   # 必須存在
```

`usermod` 之後要登出再登入（群組只對新的登入有效）。接著按 **Ctrl+Alt+F3** 切到真正的主控台（`tty3`；`tty1` 到 `tty6` 都行），登入後執行：

```bash
fbterm
```

不需要指定字型。後來有回報指出 `-n "WenQuanYi Micro Hei"`（不是等寬字型）會讓每個字都被切掉，所以不要加 `-n`。字太小或太大就只用 `-s` 給字級（像素大小，來自 fbterm 的手冊 📄），例如 `fbterm -s 14`。
🧪 實測者發現 `-s 18` 對他的螢幕太大；`-s 14` 和 `-s 12` 放得下。
Ubuntu 的 `fbterm` 自稱 `TERM=linux`。zinc（0.2.0 beta 3 之後的版本）會認出是 fbterm 開的它，改用 fbterm 的畫法，你不用設定任何東西。
**fbterm 只能在真正的主控台啟動。** 🧪 透過 SSH 或在 `tmux` 裡，它會停在 `stdin isn't a interactive tty!`。沒有 `video` 群組，它打不開 `/dev/fb0`。
**檢查點：** 輸入 `echo 你好 繁體中文`，你應該讀得到字，而不是方塊或空白。**UNVERIFIED：** 回報說 fbterm 啟動了，但沒說有讀到中文，也沒說在裡面跑過 zinc。

套件名稱、`video` 群組和 `/dev/fb0` 是實測者在一台機器上確認的 🧪。還不知道的事：你的硬體有沒有 `/dev/fb0`（用 `nomodeset` 或沒有顯示輸出的伺服器可能沒有）；
以及 `fbterm` 的快速鍵是否需要手冊提到的額外權限（⚠️ UNVERIFIED）：

```bash
sudo setcap 'cap_sys_tty_config+ep' "$(command -v fbterm)"     # 只有在 fbterm 抱怨快速鍵時才需要
```

**如果失敗**

| 你看到 | 代表 | 怎麼辦 |
|---|---|---|
| `stdin isn't a interactive tty!` | `fbterm` 是透過 SSH 或在 `tmux` 裡啟動的 🧪 | 在真正的主控台啟動（Ctrl+Alt+F3） |
| 字太大或太小 | 像素大小 | 改 `-s`（🧪 14 和 12 放得下實測者的螢幕，18 放不下） |
| `fbterm: cannot open framebuffer device` | 沒有 `/dev/fb0`，或沒有權限 | `ls -l /dev/fb0`；你要在 `video` 群組裡（登出再登入）；完全沒有 `/dev/fb0` 的話，這台機器上 fbterm 沒辦法用 |
| 中文變成方塊 | 字型家族名稱不對 | 完全照 `fc-list :lang=zh family` 的輸出複製 |
| 寬字元互相重疊 | 寬度不明確的字元 | 在 `fbterm` 指令加上 `-a`（選項見手冊 📄） |

**`fbterm` 不行時的退路：** 從另一台電腦用 SSH 連進來（它的終端機畫得出中文），或接受中文空白地讀 zinc：
網址都是純 ASCII，按鍵也一樣（第 5 部分有列）。

**還原：** `sudo apt remove fbterm fonts-wqy-microhei && rm -f ~/.fbtermrc && sudo gpasswd -d "$USER" video`

---

## 第 5 部分：執行 zinc，建立第一條連結

```bash
zinc
```

✅ 沙盒。cloudflared 沒裝的時候，畫面底部會顯示（從實際執行複製）：

```
 找不到 cloudflared：請安裝，或設環境變數
 ZINC_CLOUDFLARED 指向它。
```

裝好 cloudflared（第 2 部分）就不會有這則訊息。接著：

1. 按 **n**。輸入或貼上目標網址，例如 `https://example.com`。表單是中文的；第一個欄位是網址。
   🧪 zinc **0.1.2** 的表單打開時，游標不在第一個框裡：要按 **Tab** 才進得去（實測者打字沒反應，直到按了 Tab）。0.2.0 起一打開游標就在那裡（🔎 原始碼裡的 `AUTO_FOCUS`；⚠️ 還沒在真正的終端機上看過）。別指望滑鼠：Linux 主控台沒有滑鼠，透過 SSH 點擊也沒有人確認過。
2. 按 **Enter**。幾秒後那一列會變成 `● 運作`，並顯示像 `https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w` 的網址
   （README 的範例）。最後一個 `/` 後面那段就是秘密。
3. 把 **完整** 網址抄下來。主控台沒有剪貼簿，所以 **c**（複製）在這裡沒有用。你可以按 **q** 顯示 QR code 用手機掃
   （約 70 字元的連結需要 41×25 個字元格；80×25 的主控台剛好放得下 🔎）。

| 按鍵 | 作用 |
|---|---|
| `n` | 新增連結 |
| `d` | 讓它優雅結束（訪客看到「已結束」頁） |
| `D` | 立刻殺掉 tunnel |
| `e` | 加 10 分鐘 |
| `p` | 暫停／恢復 |
| `q` | QR code（`s` 存成 PNG） |
| `Ctrl+Q` | 離開 zinc（**所有連結都會結束**，見第 6 部分） |

⚠️ UNVERIFIED（22.04 上）：建立連結並用 `curl` 測試；實測者的回報裡沒有這一步。

**檢查點（真正的測試）：在第二個主控台。** 按 **Alt+F2** 登入（⚠️ 在 `fbterm` 裡未驗證；如果 Alt+F2 沒反應，就照第 6 部分在 `tmux` 裡跑 zinc，再按 **Ctrl+B** 然後 **C** 開第二個視窗）。用你自己的網址執行：

```bash
curl -s -o /dev/null -w '%{http_code}\n' "https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w"
curl -s -o /dev/null -w '%{http_code}\n' "https://quiet-fox-lake-dew.trycloudflare.com/"
```

- 帶秘密時，訪客會被帶過去（轉址或該玩法的頁面，看你選的玩法；⚠️ 確切狀態碼未驗證）。
- 不帶秘密，是 **404** 🔎（README：沒有秘密的人拿到的就是一般的 404）。

按 **Alt+F1**（在 `tmux` 裡是 **Ctrl+B** 再按 **0**）回到 zinc。表格裡的訪客數應該會增加。有增加，就代表 zinc 和 tunnel 都正常。

**如果失敗**

| 你看到 | 代表 | 怎麼辦 |
|---|---|---|
| 那一列一直在「啟動中」，最後出現 `提前結束` 或 `沒拿到 trycloudflare 網址` | cloudflared 連不到 Cloudflare | 手動跑 `cloudflared tunnel --url http://127.0.0.1:8080`（那個埠要有東西在聽）看真正的錯誤。✅ 沙盒在沒有網路時的例子：`failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": dial tcp: lookup api.trycloudflare.com ...: no such host` → 修 DNS／往外的連線 |
| `~/.cloudflared/config.yaml 存在` 警告 | 這個設定檔會讓 Quick Tunnel 失效（Cloudflare 的規則；zinc 會檢查 🔎） | `mv ~/.cloudflared/config.yaml ~/.cloudflared/config.yaml.off` |
| `找不到 cloudflared` | 不在 `PATH` 裡 | `command -v cloudflared`；或 `export ZINC_CLOUDFLARED=/完整/路徑/cloudflared` |
| 一切正常，但有訪客看到「請先確認」頁 | zinc 的預檢發現目標有可疑之處，會讓訪客確認後才通過 | 這是功能：見 README「Safety checks」 |

**還原：** `Ctrl+Q`。不會留下任何東西：連結只存在記憶體裡 🔎（`Store(":memory:")`）。

---

## 第 6 部分：讓它持續運作（刻意不做成服務）

zinc 是一個「畫面程式」，不是背景服務：它沒有 daemon 模式、沒有 `systemd` 單元、也沒有 log 檔 🔎。連結只存在記憶體裡，
**隨程式結束而消失，tunnel 也一樣**。Quick Tunnel 的網址每次也都會變。所以對 zinc 來說，「持續運作」就是「讓這個畫面程式一直開著」。

要在你登出主控台後還開著，把它跑在 `tmux` 裡（第 1 部分已安裝）：

```bash
tmux new -s zinc        # 新工作階段，名字叫 zinc
zinc                    # 在裡面啟動 zinc
# 離開但讓它繼續跑：按 Ctrl+B，再按 D
tmux attach -t zinc     # 之後回來
tmux kill-session -t zinc   # 結束 zinc 和所有連結
```

想從另一台電腦（透過 SSH）看 zinc 現在畫了什麼，不用手機也不用拍照：`tmux capture-pane -p -t zinc` 會把畫面印成文字 🧪（實測者用過）。它只對 tmux 工作階段有效，單獨的 `fbterm` 不行。

⚠️ UNVERIFIED：在 `fbterm`（第 4 部分）裡再跑 `tmux`。如果中文在 `tmux` 裡亂掉，就直接在 `fbterm` 裡跑 `zinc`。
重開機會結束所有連結，重開後要再啟動 zinc。開機自動重啟 zinc 的 `systemd` 單元需要有終端機可以畫，而且連結仍然是新的，所以本指南不提供。

**東西放在哪裡** 🔎

| 什麼 | 在哪 |
|---|---|
| 設定檔 | `~/.config/zinc/config.json`（或 `$XDG_CONFIG_HOME/zinc/config.json`）。只在你改設定時才寫入，只有你能讀；API 金鑰以明文存在裡面 |
| 連結、訪客、統計 | 只在記憶體。離開前按 **x** 匯出成 CSV 和 JSON |
| 日誌 | zinc 不寫。cloudflared 的最後 30 行留在記憶體裡給畫面顯示 |
| 只改這一次執行的設定 | `ZINC_<名稱>=值 zinc`（例如 `ZINC_THEME=dark zinc`） |
| 每個設定的意思 | `zinc --help-settings basic`（或 `advanced`、`expert`） |

---

## 第 7 部分：升級與備份

```bash
pipx upgrade zinc-link                                  # zinc
sudo apt update && sudo apt install --only-upgrade cloudflared   # cloudflared
zinc --version
```

如果你用的是 `venv`：`~/zinc-venv/bin/pip install -U zinc-link`。

**備份** 唯一值得備份的東西：設定檔（裡面有你的 API 金鑰，所以備份要保密）：

```bash
install -m 600 ~/.config/zinc/config.json ~/zinc-config.backup.json
```

還原：`install -m 600 ~/zinc-config.backup.json ~/.config/zinc/config.json`。連結無法還原（第 6 部分）。

---

## 第 8 部分：全部移除

```bash
pipx uninstall zinc-link                    # 或：rm -rf ~/zinc-venv ~/.local/bin/zinc
rm -rf ~/.config/zinc ~/zinc-config.backup.json
sudo apt remove -y cloudflared
sudo rm -f /etc/apt/sources.list.d/cloudflared.list /usr/share/keyrings/cloudflare-main.gpg
sudo apt update
# 只有在你為了這份指南才裝它們時：
sudo apt remove -y fbterm fonts-wqy-microhei tmux pipx && rm -f ~/.fbtermrc
```

---

## 回報（給第一位照著做的人）

請針對每個部分回報：第幾部分、有沒有成功，以及下面這些指令的輸出。送出前請先拿掉 API 金鑰和網址裡的秘密部分。

```bash
lsb_release -ds; uname -r; python3 --version; pipx --version; cloudflared --version; zinc --version
echo "$TERM"; locale charmap; ls -l /dev/fb0; fc-list :lang=zh family | head -3
```

要回報 zinc 畫了什麼：`tmux capture-pane -p -t zinc > screen.txt` 把畫面存成文字（先拿掉裡面網址的秘密部分）。

---

## 要補的截圖（草稿清單）

不需要手機。在 `tmux` 裡（SSH 或主控台都行），`tmux capture-pane -p -t zinc > S6.txt` 會把畫面存成文字 🧪。要拍伺服器真正螢幕的圖，用倉庫裡的 `field-test/ft shot NAME`（從 SSH 執行，需要 `video` 群組）會寫出 PNG，`fbgrab`（套件 `fbgrab`）也做同樣的事；兩者在真正的硬體上都是 ⚠️ UNVERIFIED。每個擷取配一行說明。

| # | 位置 | 圖要顯示什麼 |
|---|---|---|
| S1 | 第 1 部分 | 同一個畫面裡有 `python3 --version`、`echo $TERM` = `linux`、`locale charmap` = `UTF-8` |
| S2 | 第 2 部分 | apt 安裝後的 `cloudflared --version` |
| S3 | 第 3 部分 | `zinc --version` 和 `zinc --config-path` |
| S4 | 第 4 部分 | 沒有 fbterm 的核心主控台上的 zinc：先是英文提示，再是中文空白的畫面 |
| S5 | 第 4 部分 | 同一個畫面在 `fbterm` 裡，中文看得到 |
| S6 | 第 5 部分 | 已輸入網址的新增連結表單 |
| S7 | 第 5 部分 | 有一列 `● 運作` 的表格（發布前，把網址的秘密部分打碼或換掉） |
| S8 | 第 5 部分 | 第二個主控台上的 `curl` 檢查：一個 404、一個被帶過去 |
| S9 | 第 6 部分 | `tmux ls` 顯示 `zinc` 工作階段 |

不要發布含有真實網址（連同秘密）、API 金鑰、伺服器主機名稱或 IP、或你不想公開的使用者名稱的圖片。
