# 以鼓演奏 set

[English](play-set.md) | 繁體中文

這份指南帶你從一個空的 Live set，走到一個跟著你手指鼓演奏的樂團：你在 MPC Sample
的 pad 上演奏，內建的 preset `play-set` 啟動 Live set 中的 scene
（[RFC 0007](rfcs/0007-a-set-to-play-through.md)、[ADR 0016](adr/0016-set-files.md)，
皆為英文）。依序進行；除了最後兩步，每一步對一個 set 只做一次。

`play-set` 做的事就是這些：在每一條小節線，依固定的規則讀剛演奏的小節（**move**、
**fill** 或 **no change**），並在樂句結束前把下一個要播放的 scene 的 MIDI note 送給
Live。其中沒有任何東西經過訓練或學習，它不判斷你演奏的風格，自己也不發出聲音：除了
你的鼓，聽到的一切都在你的 Live set 裡。

需要：以 USB 連接、依[參考範例](../README.zh-TW.md#參考範例)第 3 步設定好的 MPC
Sample（**MIDI Port** 為 USB、**Pad MIDI Out** 為 Always），在 Mac 上安裝好的本
repository，以及 Ableton Live（任何版本）。

## 1. Live set

在 Live 中製作 set，要借助什麼都可以。engine 需要它的四件事。

**每一格一個 scene。** set 是一張小地圖：上下是能量的 **level**（例如 verse，再上去是
chorus），左右是同一首歌的 **variant**（你的 home 版本，以及以鼓的 move 到達的鄰居）。
每個 variant 的每個 level 各做一個 scene。所有 variant 的調性、速度與和弦相同，換
variant 聽起來像同一首歌換了口音。本 repository 的範例 set 有兩個 level、兩個
variant，所以是四個 scene：

| Scene | Variant | Level |
| --- | --- | --- |
| 1 | home | verse |
| 2 | home | chorus |
| 3 | slow（half-time） | verse |
| 4 | slow（half-time） | chorus |

set 有 break 時，每個 variant 也各給它一個 scene。set 檔會寫出它並給它一個 note，但樂團
還不會走到那裡：可以自己啟動它。

scene 中的 clip 會循環播放。Live 的全域 launch quantisation 保持 **1 Bar**（控制列中
速度旁的選單）：engine 在目標小節的前一個小節內送出每個 start，其他 quantisation 會讓
變化提早或延後。

**速度。** 把 Live 的速度設成 set 的速度。engine 跟隨 Live 的 MIDI clock；set 檔中寫的
速度是給你與畫面看的，兩者不同時畫面會提醒。

**以 pad 演奏的 drum rack。** 鼓不在 scene 裡：鼓由你演奏。建立一條含 Drum Rack 的
MIDI 軌，MIDI From 設為 MPC Sample（或 All Ins），Monitor 設為 In（或 Auto 並把軌道
armed）。bank A 的 pad 1 到 16 從 C1 往上送出 note，所以會依序演奏 rack 從 C1 往上的
pad。

**哪些 pad 是 kick、snare 與 hat。** `play-set` 只讀這三個部分。除非 set 檔另外寫明
（下文的 `roles`），它這樣讀：

| 角色 | Pad |
| --- | --- |
| kick | 1 與 5 |
| snare | 2 與 6 |
| hat | 3、4 與 7 |
| 自由（不讀） | 8 到 14 |
| 永遠不讀 | 15 與 16 |

pad 1 在左下角，pad 16 在右上角。把 kick、snare 與 hat 的聲音放在這些 pad 上，或在
set 檔寫出你用的 pad。

## 2. set 檔

set 檔告訴 engine 你的 Live set 的配置：有哪些 scene、哪個 note 啟動哪一個。它是 engine
資料夾（預設 `mpc-iml-data`，git 會忽略）中 `sets` 資料夾裡的 JSON 檔。你的 set 檔和
Live set、其中的 clip 與聲音一樣，只留在你的電腦上：不要 commit 也不要上傳。

從範例 `examples/sets/harbour-lights.json`（名稱是虛構的）開始，以你的 set 的名稱複製：

```bash
mkdir -p mpc-iml-data/sets
```

```bash
cp examples/sets/harbour-lights.json mpc-iml-data/sets/my-set.json
```

再修改它。以下是範例，`name` 已改成與檔名相同：

```json
{
  "format": "mpc-iml-set",
  "format_version": 1,
  "name": "my-set",
  "title": "Harbour lights",
  "description": "An invented set: a verse and a chorus at home, and a half-time neighbour in the same key, tempo and chords.",
  "tempo": 92,
  "channel": 16,
  "levels": ["verse", "chorus"],
  "variants": [
    {"name": "home", "title": "Home"},
    {"name": "slow", "title": "Slow", "move": "half-time"}
  ],
  "starts": {
    "home": {"verse": 36, "chorus": 37},
    "slow": {"verse": 38, "chorus": 39}
  }
}
```

每個欄位，以及它在演奏時改變什麼（完整規則見 [ADR 0016](adr/0016-set-files.md)）：

| 欄位 | 是什麼 | 演奏時改變什麼 |
| --- | --- | --- |
| `format`、`format_version` | 固定為 `mpc-iml-set` 與 `1` | 不改變什麼 |
| `name` | 小寫字母、數字與連字號；與檔名相同 | 選擇 set 時用的名稱 |
| `title`、`description` | 文字；`description` 可省略 | 顯示在畫面上 |
| `tempo` | set 的速度，20 到 300 BPM | 不改變什麼：engine 跟隨 Live 的 clock；Live 的速度不是這個時畫面會提醒 |
| `channel` | 1 到 16，省略時為 16 | 送出 start 的 MIDI channel |
| `levels` | 2 到 4 個名稱，從最低的開始 | 樂團從最低的開始；fill 讓它上一個 level |
| `break` | 可省略，不是 level 的名稱 | 目前不改變什麼：它有 note，但樂團不會走到那裡 |
| `variants` | 1 到 6 個；第一個是 home，沒有 `move`，其他每個都有 `move`（每個 move 只出現一次） | 你 hold 住一個 move，樂團就到那個 move 的 variant：清單中第一個 move 被讀到的 |
| `starts` | 每個 variant 的每個 level（與 break）各一個 note（0 到 127）；note 不重複 | 啟動該 scene 時送出的 note；在 Live 中把每個 note 對應到它的 scene |
| `roles` | 可省略：`kick`、`snare` 與 `hat`，各為 pad 1 到 14 的清單，例如 `{"kick": [1], "snare": [3], "hat": [7]}` | 讀成各部分的 pad；沒列出的 pad 都是自由的。省略時用上方表格的 pad |
| `settings` | 可省略：演奏這個 set 的設定，例如 `{"down": "sparse", "sparse-hits": 5}` | 每次選擇這個 set 時套用；沒寫的設定回到預設值（見下表） |
| `home` | 可省略：`{"time": "normal"}`、`"half"` 或 `"double"`，以及 `"four-on-the-floor": true` 或 `false`（省略時為 false） | 你的 home groove 的 time。省略時，home 是 Live 開始後你 hold 住的第一個 feel，所以要從 home groove 開始演奏 |

variant 可以寫的 move，以及 engine 把什麼讀成那個 move（step 從 0 數 16 分音符，所以第
1 到 4 拍是 step 0、4、8、12）：

| Move | 與 home 相比，你演奏的是 |
| --- | --- |
| `half-time` | snare 在第 3 拍，而不是第 2、4 拍 |
| `double-time` | snare 在至少三個「and」上（step 2、6、10、14），而且不在第 2、3、4 拍 |
| `four-on-the-floor` | 每一拍都有 kick |
| `hats-16ths` | hat 是 16 分音符（8 分音符之間至少三個 hat） |
| `hats-8ths` | home 是 16 分音符時，回到較少的 hat |
| `lighter`、`heavier` | 打得較輕或較重：平均力度比 home 低或高 16 |
| `varied` | 圍繞 home 小節變化：與它至少有兩個 step 不同（早或晚一個 step 的 hit 算同一個），而且不是變稀疏 |

`varied` 的 variant 放在清單最後：演奏 half-time 之類的 move 時，小節也會與 home 小節
不同。

set 檔可以寫的設定（每一項也是控制項，見下文）：

| 設定 | 值（預設） | 作用 |
| --- | --- | --- |
| `down` | `fill` 或 `sparse`（`fill`） | 樂團怎麼下一個 level：在最高 level 的 fill，或稀疏的小節 |
| `sparse-hits` | 整數（2） | `down` 為 `sparse` 時，hit 數不超過這個數的小節是稀疏的 |
| `fill-bars` | `last` 或 `any`（`last`） | fill 只在樂句最後一個小節算數，或在任何小節都算 |
| `fill-hits` | 整數（2） | 小節要算 fill 至少要有的 hit 數 |
| `fill-more` | 0 到 8（0） | fill 在第 4 拍之前的 kick 與 snare 要比 groove 多這麼多個 |
| `gate` | `fills`、`all` 或 `off`（`fills`） | 要等 meter 至少到 `gate-bars` 的是：fill、fill 與 move，或都不等 |
| `gate-bars` | 0 到 `meter-bars`（4） | 小節數 |
| `meter-bars` | 1 以上（8） | meter 最多數到幾個小節 |
| `half-time` | `variant` 或 `level`（`variant`） | half-time 帶到它的 variant，或下一個 level |

檢查檔案：

```bash
uv run python -m mpc_iml.sets check mpc-iml-data/sets/my-set.json
```

它印出一行：level、variant 與它們的 move、channel 與速度（set 檔有 home、roles 與
settings 時一併印出），或錯誤與所在的欄位，例如 `starts.slow.chorus: note 37 is also
starts.home.chorus`。engine 在啟動時讀 set 檔：修改檔案後，停止 engine 再重新啟動。有錯誤的
檔案會被略過。

## 3. 連接

**先啟動 engine**，讓 Live 開啟時它的 MIDI port 已經存在，並讓終端機保持開著：

```bash
uv run mpc-iml --no-patch --preset play-set --clock
```

engine 開兩個 MIDI port，在 Live 中顯示為 output `mpc-iml clock`（Live 把 clock 送到這
裡）與 input `mpc-iml`（start 從這裡進來）。MPC Sample 在 engine 之前或之後連接、開機
都可以：沒有它時 engine 印出 `MPC input: … waiting for one`，大約每秒找一次，讀到時印出
`MPC input: reading …`。要保留每次執行，加上 `--takes mpc-iml-data/takes`（見[執行 engine](../README.zh-TW.md#執行-engine)）。

**啟動畫面**，在第二個終端機（畫面顯示什麼見第 5 步）：

```bash
uv run python -m mpc_iml.screen
```

它印出網頁的位址 `http://127.0.0.1:6452/`，並在瀏覽器開啟。以這個位址開啟網頁，不要用
`localhost`：設定用的按鈕只在這個位址有作用。畫面重新啟動後，重新載入網頁。

**在 Live 中**，打開 Settings > Link, Tempo & MIDI 的 MIDI Ports 表格：

- output `mpc-iml clock`：開啟 **Sync**，MIDI Clock Type 設為 **Song**；
- input `mpc-iml`：開啟 **Remote**（Track 關閉），讓它的 note 啟動 scene；
- MPC Sample 的 input：開啟 **Track**，給 drum rack 用。

Live 會記住這些設定。如果 Live 比 engine 先開，把 port 關掉再打開（或重新啟動 Live）。

**選擇 set**（Live 必須停止）。在畫面的 **Live** 頁打開 **Set up**，在 **Set** 下點你的
set 名稱。或從終端機：engine 在 port 6450 接收 OSC 控制訊息，這個指令送出控制項 `set` 與
你的 set 檔名稱：

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/set', 'my-set')"
```

`play-set` 的每個控制項都可以同樣方式送出：位址 `/mpciml/preset/play-set/<控制項>` 與
它的值。畫面顯示已選擇的 set，沒有選擇時顯示可以選的名稱。每次啟動 engine 之後都要再
選一次。

**把每個 scene 對應到它的 note。** Live 停止時進入 MIDI Map Mode（Live 右上角的
**MIDI** 按鈕），點一個 scene 的啟動按鈕。再送出那一格的 start：在畫面的 **Live** 頁打開
**Set up**，在 **Scenes in Live** 中點那一格的 **Map**；或從終端機送出控制項
`learn-start <variant> <level>`：

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/learn-start', ['home', 'verse'])"
```

Live 把這個 note 對應到這個 scene。每一格都照做（`home chorus`、`slow verse`、
`slow chorus`，set 有 break 時也包括它），再離開 MIDI Map Mode。Live 把對應與 set 一起
儲存，所以只需做一次。

**開始。** 在 Live 的 arrangement 位於開頭時，啟動 home 最低 level 的 scene（範例中是
home verse），讓 Live 送出 Start：engine 從這裡開始數小節（bar 0），樂團從 home 的最低
level 開始。這第一個 start 不由 engine 送出。

## 4. 演奏

從你的 home groove 開始。樂團在小節線上回應它讀到的：

- **Move。** 改變 feel 並 hold 住，例如 half-time。兩個小節一致之後，這個 move 就算
  hold 住，樂團到那個 move 的 variant。回到 home groove，樂團就回到 home。`half-time`
  設為 `level` 時，half-time 改為讓樂團下一個 level。
- **Fill。** 在樂句的最後一個小節，從第 3 拍開始離開 groove。engine 在第 4 拍讀到這個
  小節離開了 groove，樂團上一個 level。在最高的 level，fill 讓它再下一個 level
  （`down` 為 `fill`），或不做什麼（`down` 為 `sparse`）。fill 只在 meter（見下）至少到
  `gate-bars`（4）時算數，而且 `fill-bars` 為 `last` 時只在樂句最後一個小節算數：其他
  小節的 fill 不做什麼。
- **No change。** 每個在 groove 上的小節讓 meter 加一，最多到 `meter-bars`（8）。有變化
  時歸零。meter 本身從不改變音樂：它只顯示你停留了多久。
- **變稀疏**，`down` 為 `sparse` 時：hit 數不超過 `sparse-hits` 的小節（例如拿掉 hat 的
  groove）讓樂團下一個 level。這時 fill 只讓它往上。這樣演奏的 set 在檔案中寫明：
  `"settings": {"down": "sparse", "sparse-hits": 5}`。

樂團多快回應。一個樂句是四個小節，從 bar 0 開始數。變化在樂句開頭生效：engine 在樂句
最後一個小節內送出 start，Live 在下一條小節線啟動 scene。

- 樂句最後一個小節的 fill 在第 4 拍讀到，在下一條小節線生效。
- 穩定的新 pattern 在兩個小節後算 hold 住。在樂句的第一或第二個小節開始時，在下一個
  樂句開頭回應，也就是開始後 4 或 3 個小節。在第三或第四個小節開始時，趕不上這個樂句，
  在再下一個樂句開頭回應，也就是開始後 6 或 5 個小節；它在樂句最後一個小節的部分也可能
  在那裡被讀成 fill，樂團先上一個 level。
- 一次一個變化：同時要求 level 與 variant 時，先換 level，variant 等下一個樂句。

設定在兩次演奏之間、Live 停止時，以與 `set` 類似的指令修改（畫面不送設定），例如控制項
`down` 設為 `sparse`：

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/down', 'sparse')"
```

這樣送出的設定維持到你再次選擇 set 為止，選擇 set 時套用檔案的設定。`shift-ms`（-100
到 100，預設 0）不在 set 檔中：hit 被讀得太早時，它把每個 hit 當作晚那麼多 ms 到達。
一個 pad 的部分可以改變，直到再次選擇 set：在畫面的 **Pads** 頁打開 **Edit roles**，點
pad，再點 Kick、Snare、Hat 或 Free；或送出控制項 `role <pad> <kick|snare|hat|other>`。
Live 播放的 scene 與樂團所在的不同時（你手動啟動了某個 scene），在 Live 播放時送出樂團
所在那一格的 start：打開 **Set up** 的 **Live** 頁上的 **Resend**，或控制項 `resend`。

## 5. 畫面

畫面（第 3 步啟動）是電腦上的一個網頁，顯示樂團從你的鼓聽到什麼、往哪裡去。它有三頁：**Play**（樂團聽到什麼、set 的地圖與
樂團所在和要去的位置、你的鼓與 home 小節的比較、meter）、**Pads**（十六個 pad 與各自的
角色）與 **Live**（各項連接，以及 scene 與它們的 note）；按 1、2、3 切換。Play 只顯示。Pads
與 Live 也可以設定，在開關 **Edit roles** 與 **Set up** 之後（每次載入網頁時都是關閉的）：
pad 的角色、set、每個 scene 的對應與 resend，如第 3、4 步。設定以指令送出。

畫面是一個前端，和 Pure Data patch 一樣：一次只能開一個前端，所以 engine 以
`--no-patch` 啟動。送出控制項的指令不是前端，畫面開著時也可以送。詳細內容見
[docs/screen.md](screen.md)（英文）。

## 6. 樂團沒有跟上時

執行 engine 的終端機在每條小節線印出一行，例如 `play-set: bar 7: home/verse ->
slow/verse (move); start note 38; meter 0; read K … S … H …; offset -12 ms; feel half,
…; held half, …; moves half-time`：樂團在哪、要去哪與原因、送出的 note、meter、讀到什麼
與 hold 住哪些 move。畫面以文字顯示同樣的內容，**Live** 頁以燈號顯示每一項連接。

| 看到的狀況 | 看哪裡 | 怎麼做 |
| --- | --- | --- |
| 沒有 clock | Live 頁的 Clock from Live：waiting、stopped、lost，或「the engine was started without --clock」；終端機的 `play-set: needs MIDI clock (start the engine with --clock); nothing is sent` 或 `MIDI clock lost` | 以 `--clock` 啟動 engine。在 Live 中為 `mpc-iml clock` 開啟 Sync、Clock Type 設為 Song；Live 先開時，把 port 關掉再打開。按 Play。 |
| 沒有 set | Play 頁顯示「No set chosen」與可選的名稱；Live 頁的 Set：「none chosen」，有檔案被略過時為琥珀色；終端機的 `play-set: skipped a set file: …` | 再選一次 set（engine 重新啟動後不會保留）。以 `python -m mpc_iml.sets check` 檢查被略過的檔案，再重新啟動 engine。 |
| 速度 | Live 頁的 Tempo：Live 與 set 的速度，相差超過半個 BPM 時為琥珀色 | 把 Live 的速度設成 set 的速度。engine 依 Live 的小節放置你的 hit。 |
| 對應 | 終端機顯示 `start note 38`，樂團（Play、Live 頁）已在新的格子，但 Live 仍播放原來的 scene | 重新對應這個 scene（Live 停止時）：打開 **Set up** 的 Live 頁上的 **Map**，或 `learn-start`。確認 input `mpc-iml` 的 Remote 已開啟，以及 set 的 `channel`。Live 與樂團不一致時，在 Live 播放時再送一次 start：Live 頁的 **Resend**，或 `resend`。 |
| 沒有讀到控制器 | 終端機顯示 `MPC input: … waiting for one` 或 `is gone`；Pads 頁沒有任何 pad 亮起，Live 頁的 MPC pads 顯示 engine 在等什麼 | 檢查 USB 線與 MPC Sample 是否開機。engine 大約每秒找一次，讀到時印出 `MPC input: reading …`；set 與地圖都維持原樣。MPC 開著卻一直在等時，從它印出的輸入清單找到 MPC 的名稱，以 `--port <part of that name>` 啟動 engine（<part of that name> 換成名稱的一部分）。 |
| 樂團聽到別的東西 | Play 頁的「The band hears」與「Last bar」；Pads 頁的 kick、snare 與 hat 是哪些 pad；終端機的 `read K … S … H …` | 對照 pad 與角色（set 檔的 `roles`；Pads 頁的 **Edit roles**，或控制項 `role`）。不是從 home groove 開始時，在 set 檔寫明 `home`。hit 被讀早一個 step 時，試試 `shift-ms`。 |
| 樂團從別的地方開始 | 畫面上的小節不是從 0 開始 | 停止 Live，把 arrangement 移到開頭，再啟動 home 的 scene。 |
