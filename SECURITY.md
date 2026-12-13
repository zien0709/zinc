# Security policy

zinc is written and run by one person, in their own time. This page says how to report a vulnerability in zinc itself, what counts as one, and what you can expect back. 繁體中文在下面。

## How to report

Use GitHub's private reporting: open the repository's **Security** tab and press **Report a vulnerability**, or go straight to <https://github.com/zien0709/zinc/security/advisories/new>. What you write there stays private between you and the maintainer until an advisory is published.

Please do not put the details in a public issue, pull request or discussion. There is no security email address on purpose: one place to look is easier to keep up with than two. If the button is missing, open a public issue that says only "I would like to report a security problem", with no details, and the maintainer will open a private advisory and invite you to it.

Tell us the version (`zinc --version`), your system, what you did, what happened and what you expected. A short way to reproduce it is worth more than a long explanation. Please do not send other people's personal data.

## What counts as a vulnerability

The README lists what zinc guarantees ("How it stays safe"). A way to break one of those guarantees is a vulnerability. For example:

- a target that the checks should refuse, or hold behind the confirmation page, reaching a visitor without it;
- a way to forge the proof that the confirmation page asks for, or to skip that page;
- script running on a visitor page despite its Content-Security-Policy, or text from a target page reaching a page unescaped;
- the scanner being made to fetch a private, loopback or link-local address;
- the password gate being bypassed, or a password or token turning up in a URL, an export or a webhook;
- a visitor IP being stored, or the config file being written so that other users can read it.

## What does not count

- zinc sending a visitor to the address its owner chose: that is what it is for.
- A zinc link being used to deceive people. zinc runs no server and cannot take a tunnel down; see the last section.
- A fork or patched copy with the checks removed: the code is MIT.
- A scanner report or a dependency alert with no way to reach the problem from zinc (the release checks already run pip-audit).
- Running out of memory or bandwidth on your own computer because you made hundreds of links or had a huge crowd: the README says plainly what has not been tried. (One request that crashes or hangs zinc is different, and does count.)
- Anything that needs the attacker to already control your computer or your config file.

## What you can expect

zinc has no staff and nobody on call. The maintainer will:

- reply within **7 days** (best effort, not a guarantee);
- say whether it looks like a vulnerability and what the plan is;
- fix it first, then publish an advisory, and ask GitHub for a CVE where it fits;
- name you in the advisory if you want to be named.

Please allow up to **90 days** for a fix before you publish the details. There is no bug bounty.

## Supported versions

Only the newest release gets security fixes (and, while one is out, the newest pre-release). If you run an older one, upgrade first, and say so if the problem is still there.

## Testing safely

Test only against your own zinc and your own tunnels. Do not test against anyone else's link or against Cloudflare's systems, do not use other people's data, and do not scan or flood anything.

## If a zinc link is being used for abuse

The maintainer runs no servers and cannot take a tunnel down. Cloudflare can: report the `trycloudflare.com` address at <https://abuse.cloudflare.com/>. The README's "Responsible use" section says more.

---

# 安全政策（繁體中文）

zinc 由一個人在自己的時間裡寫，也由他維護。這一頁說明怎麼回報 zinc 本身的資安漏洞、什麼算漏洞，以及你可以期待什麼回應。

## 怎麼回報

請用 GitHub 的私下回報：打開這個 repository 的 **Security** 分頁，按 **Report a vulnerability**，或直接前往 <https://github.com/zien0709/zinc/security/advisories/new>。在 advisory 公開之前，你寫的內容只有你和維護者看得到。

請不要把細節貼在公開的 issue、pull request 或 discussion。這裡刻意沒有資安用的 email：只有一個入口比兩個容易顧。如果看不到那顆按鈕，請開一個公開 issue，只寫「我想回報資安問題」，不要寫細節，維護者會開一個私下的 advisory 並邀請你。

請附上版本（`zinc --version`）、作業系統、你做了什麼、發生了什麼、你預期會怎樣。能重現的最短步驟，比一長串說明有用。請不要寄別人的個資。

## 什麼算漏洞

README 列出了 zinc 的保證（「安全承諾（以及不可調的底線）」）。能打破其中任何一條，就算漏洞。例如：

- 本該被檢查拒絕、或被擋在確認頁後面的目標，沒經過確認頁就到了訪客面前；
- 偽造確認頁要求的證明，或跳過那一頁；
- 訪客頁面在 Content-Security-Policy 之下仍執行了腳本，或目標頁面的文字未經轉義就出現在頁面上；
- 讓掃描器去抓私有、loopback 或 link-local 位址；
- 繞過密碼關卡，或密碼、token 出現在網址、匯出檔、webhook 裡；
- 存下了訪客 IP，或把設定檔寫成其他使用者讀得到。

## 什麼不算

- zinc 把訪客送到連結擁有者指定的位址：它本來就是做這個的。
- 有人拿 zinc 的連結騙人。zinc 沒有營運任何伺服器，關不掉隧道，請看最後一節。
- 有人 fork 後拿掉檢查：程式碼是 MIT。
- 在 zinc 裡實際走不到的掃描器報告或依賴套件警告（發版檢查已經跑 pip-audit）。
- 你在自己的電腦上建了幾百條連結、或湧進大量訪客，把記憶體或頻寬用光：README 寫明了哪些沒試過。（但**一個**請求就能讓 zinc 當掉或卡住，不在此列，算漏洞。）
- 需要攻擊者已經控制你的電腦或設定檔才能成立的事。

## 你可以期待什麼

zinc 沒有員工，也沒有人值班。維護者會：

- 在 **7 天**內回覆（盡力而為，不是保證）；
- 告訴你這看起來算不算漏洞，以及打算怎麼處理；
- 先修好，再發 advisory，適合的話向 GitHub 申請 CVE；
- 你想具名的話，在 advisory 裡列上你的名字。

請給最多 **90 天**的修復時間，再公開細節。沒有獎金。

## 支援哪些版本

只有最新的正式版會收到安全修補（有預先發行版時，也包括最新的預先發行版）。如果你跑的是舊版，請先升級；升級後問題還在的話，請告訴我們。

## 安全地測試

只對你自己的 zinc 和你自己的隧道測試。不要對別人的連結或 Cloudflare 的系統測試，不要用別人的資料，也不要掃描或灌流量。

## 如果有人拿 zinc 的連結做壞事

維護者沒有營運伺服器，關不掉別人的隧道，但 Cloudflare 可以：請到 <https://abuse.cloudflare.com/> 檢舉那個 `trycloudflare.com` 位址。README 的「負責任的使用與檢舉」有更多說明。
