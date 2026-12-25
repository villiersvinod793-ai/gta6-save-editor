# GTA VI Save Editor · Hot-Save Edition / GTA VI 修改器（免关游戏热改存档版）

**Language / 语言：** [简体中文](#简体中文说明) | [English](#english-documentation)

> Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)
>
> **Important Notice / 重要声明：** This is a **modified version of Save Garage and NOT the official release**. It is not made, checked, or supported by NotHGM. / 本项目是基于 Save Garage 二次开发与封装的**修改版，非官方原版**，NotHGM 未参与制作、审核或支持。
>
> If you like the original Save Garage engine, please consider supporting its author: [https://savegarage.dev/support](https://savegarage.dev/support)

---

## 简体中文说明

一款面向单机离线存档的 **GTA VI（PC 启动器 / Xbox ASAV 容器）** 桌面图形化修改器，内置 **PyWebView（Edge WebView2）** 深色简洁界面，支持 **一键切换全中文 / 全英文 UI**、**免关游戏原子版本化热改存档（Hot-Save）**、**全启动器通用自动寻档**、**自选枪械与商店解锁**、**全章节好结局前置体检与修复** 以及 **隐藏数值实时透视**。

### ✨ 全部功能一览

#### 1. 一键中英文界面切换（`EN / 中文`）
- 点击顶部右上角 `EN` / `中文` 按钮，即可**一键将全部界面文字（导航、提示、表单、武器分类、结局清单、页脚说明、状态栏）切换为全英文或简体中文**。
- 语言偏好自动持久化保存在 `localStorage`（键名 `gta6_editor_lang`），下次启动自动沿用。

#### 2. 免关游戏「热改存档」（Hot-Save Atomic Versioning）
- 已移除旧版易失效的内存扫描热改方案，全面升级为针对 XGameSave 版本化目录（`vN`）的**无损原子版本提交机制**（无需 `numpy`，无需管理员权限）。
- **工作原理**：
  1. 修改并点击「保存到存档」时，不覆盖原 `vN` 文件夹，而是先将原档完整备份到 `backups/`。
  2. 在临时目录 `.tmp_hot_*` 写入 `0`、`1`、`blobs`、`manifest` 并执行回读与签名校验，随后通过 `os.rename` 原子提交为新版本 `v(N+1)`。
  3. **并发冲突保护**：提交前检测最新目录（包含尚未写完 `manifest` 的游戏写入中目录），若检测到游戏刚创建了更新版本会主动拦截并提示重试，避免覆盖最新游戏进度。
  4. **游戏进程监控**：每 3 秒通过轻量 Win32 Toolhelp32 API 检测运行中的游戏进程及磁盘最新 `vN` 版本；检测到游戏运行中时自动强制勾选「热改模式」。
- **使用方法**：保持游戏运行 → 修改并点「保存到存档」→ 切回游戏按 **`Esc → 载入游戏`** 选择刚修改的槽位即可立即生效。
- **自动档提醒**：游戏运行中若选中自动存档（如 `SARC0015`），顶部会显示醒目警告；建议优先热改**手动存档槽（如 `SARC0000`）**。
- **热还原备份**：游戏运行中点击底部「还原备份」同样走原子 `v(N+1)` 热提交。

#### 3. 全启动器通用自动寻档
- 支持 **VODKA / LARP / larp-amd / VIctory / Whiplash / Garlic** 等常见启动器及标准 `00000000-0000-0000-0000-00007952987a` 容器目录。
- 自动读取环境变量（`VICTORY_DATA_DIR` / `VICTORY_HOME` / `LARP_DATA_DIR` / `VODKA_DATA_DIR`）、`AppData` / `LocalAppData` 及 `launcher-config.json`。
- 点击「选游戏目录(寻档)」时，只需选择游戏根目录或启动器根目录即可自动检索，并在下拉菜单中随时切换多个启动器的存档源。

#### 4. 资金与账户（自动同步 5 处隐藏镜像）
- 支持编辑：
  - **随身现金（Cash）**：硬上限 `$20,000`（`stat 265` / `274`）。
  - **安全屋床底私房钱（Safehouse Stash）**：10 个箱子合计 `$200,000`（`stat 266`，实验性）。
  - **BuckMe 支票账户（Checking）**：按卡档显示上限（Standard `$15k` / Silver `$100k` / Gold `$500k` / Black `$2M`），支持可选「突破上限」堆栈扩容。
  - **家庭储蓄账户（Family Savings）**：安全上限 `$2,000,000`（`stat 275`，好结局硬门槛之一）。
  - **BuckMe 待入账工资（Pending）**：推荐上限 `$750,000`，进游戏后由系统作为合法收入打入。
- 每次改钱自动联动同步 `stat 265 / 262 / 274 / 275 / 266` 与 `ScriptBankLedger` 账本流水及待入账队列，并支持「一键安全拉满当前可用上限」。

#### 5. 角色体格、犯罪侧写、隐藏怨气与好感度
- **双写体格与成长上限**：同时写入 `Stats` 与 `ScriptCharacterPhysique`，支持力量（Muscle）、心肺耐力（Cardio）、专注力（Focus）、体重（Weight）以及四条成长上限（生命/体力/近战耐力/专注槽）。自动重算合成体型值 `4×力量 + 体重`，并提示 Jason 力量安全档为 `3`（避免健身房卡死）。
- **特殊能力条与 7 项隐藏技能**：一键拉满特殊槽（`100`）与技能（`99`），自动跳过与体重绑定的冲突槽位 `14`。
- **犯罪侧写荣誉分（`-100 ~ +4`）**：支持一键预设 `+4`（专业 / 黄）、`-25`（老练 / 橙）、`-100`（疯狂 / 浅灰）。
- **崩溃点层级（`profileLevel 0~3`）与暗账事件计数器**：可直接查看并修改 `profileLevel`、`numnegativetemperamentevents`（负面事件积怨计数器）与 `numpositivetemperamentevents`。提供「一键洗白侧写」预设（荣誉 `+4`、`profileLevel` 归 `0`、负面事件归 `0`；注：解除已进入「不可救药」状态属实验性操作，请保留备份）。
- **双主角好感度 / 关系值**：支持正常范围调整、「破锁到当前上限」及实验性「强破剧情上限（`0~100 / Lv.4`）」。
- **防弹衣、生命值与时间**：支持防弹衣补满并穿戴（`150` 护甲）、`PlayerPed fHealth`（`1~250`）以及只改时/分不动日期的时钟同步（防止破坏任务与商店冷却）。

#### 6. 弹药补充、随身消耗品与地图战争迷雾
- **Missing Ammo 弹药补充**：仅补齐缺失弹药行并正确注册物品槽指针 `(row << 4)|1`；可选包含 RPG、榴弹、鱼叉、信号枪、电击枪等特殊重武器弹药（实验性）。
- **随身消耗品补充（Pocket Consumables）**：
  - 独立双人对照表支持 **Lucia / Jason** 分别设置数量（`0 ~ 游戏上限`）或一键补满。
  - **9 项原版实存档验证消耗品**（支持「一键补满双人常规 (9项)」）：肾上腺素（`3`）、Zombix 止痛片（`5`）、香烟（`40`）、Macizo 雪茄（`3`）、Driip 电子烟（`2`）、大麻卷烟（`1`）、Vitality Manifestick（`5`）、Pure Manifestick（`5`）、可卡因小袋（`1`）。上限严格对齐原版实存档最高值，绝不超自然上限。
  - **5 项实验性消耗品**（默认折叠，勾选「显示实验性消耗品」后可选）：创伤急救包（`10`）、急救包（`10`）、能量棒（`10`）、兽用药片（`2`）、宠物零食 x10（`10`）。
  - 填入 **`0`** 可按游戏规则安全移除该随身物品行（不留 0 数量废行，仅改 `slotid_pocket` 不碰安全屋储物与统计）。
- **FogOfWar 地图迷雾**：支持清理全图 889 个区块迷雾并同步 52 个 `Region visited` 奖杯条件；默认推荐勾选「保留 1 个区域」，进游戏踏入即可正常触发全图探索成就。

#### 7. 枪械解锁、金色武器与商店同步解锁（实验性）
- 按 **13 个武器大类**筛选 + **中英文关键词 / ID 搜索** +「仅看未拥有」「仅看商店未解锁」过滤，支持「全选当前筛选」并自由勾选发给露西娅 / 杰森 / 双人。
- 分为 4 个子标签页：
  1. **基础与重型武器（Base & Heavy Guns）**：直接发进武器柜/后备箱，并支持**同步解锁商店购买标记**（**同时**将武器 ID **与其默认基础套件**抬至 `14`：`UF_VISIBLE | UF_UNLOCKED | UF_PURCHASABLE`，修复只解锁武器 ID 导致商店显示「已售罄」的问题）。覆盖尚未到剧情章节解锁的重武器，例如第 5 章才开放购买的 **`GLR40` 六管榴弹炮**、**`H-AT` 火箭筒**、**`LMG 6` 轻机枪** 等（提示：重武器通常在大型军火店如 Big Shots、Woodhatch、Black Eagle、Phil's Ammu-Nation 上架）。
  2. **传奇 / 奖励 / 剧情枪（Standouts）**：自动检测并补齐依赖的基础武器。
  3. **角色限定 / 金色变体（Variants）**：如 **蒙蒂的 1922 金色手枪**、第 4 章可错过的 **弗朗西斯科的 LMG 6** 等。
  4. **金色镀层 & 仅商店旗标**：支持一键解锁 **靶场 42 金牌 + 12 项奖励**（含 `Gold Plating` 金色镀层、`Stainless Steel`、`Bronze Plating`、`Pocketblast DSG`、`Nightmare KZ-59` 等），并列出无独立配方但仅需抬高商店旗标的武器。
- 支持顺便补齐缺失弹药（含重武器/特殊弹药），所有写入经过防丢校验。

#### 8. 车库解锁、违禁载具与分车库自定义配车（实验性）
- **一键解锁全部车库 / 房产**：支持一键勾选全部未拥有的 **19 处标准车库**（含房地产车库、剧情车库、限定版车库），可选展开 **6 处实验性安全屋 / 未开放车库**。勾选后其即将开放的空闲车位会立即出现在「目标车位」下拉框中，一次保存即可同时**解锁车库 + 配好每个车位的车辆**。
- **全分类自选列表（333 辆 · 22 个大类）**：涵盖 `军用载具`、`警用/急救`、`飞行器`、`超级跑车`、`跑车`、`肌肉车`、`双门轿跑`、`轿车`、`SUV`、`皮卡`、`厢式货车`、`越野车`、`摩托车`、`船只`、`重型卡车`、`运输/工具/工业/挂车/列车` 等；支持关键词/模型 ID 搜索、「仅看有可用配置」「仅看军警/飞行/违禁」「仅看可武装」筛选及自定义车牌（最多 8 位）。
- **军用 / 飞行器 / 违禁重车呼叫槽（ScooterBros）**：对于 `P-996 LAZER` 战斗机、`Rhino Tank` 坦克、`APC`、`Buzzard`、`Valkyrie`、`Police Riot` 等载具，支持伪装成普通公路车登记进手机呼叫槽（切回游戏空旷处呼叫，**切勿打开车库门**），并为 `APC` / `Buzzard` / `Valkyrie` / `Sea Sparrow` / `'92 Patriot` 提供**武装版（含炮塔/火箭弹）**选项。
- **警车 / 特警涂装专页（67 项）**：包含 `Police Tempesta`、`Police '19 Buffalo`、`Police Lowline`、`Alpha Bison`、`Enforcer Coquette`、`Valiant Tempesta`、便衣无顶灯（`Slicktop`）以及 `Police Spec` 警用规格变体。
- **已拥有车辆管理**：支持查看当前全部登记车辆、修改支持编辑的车牌、移除追踪器（`untrack`）与安全移除车辆（`remove`）。

#### 9. 结局前置体检、劫案修复与活动金牌
- **终章最佳结局（`Two Years Later`）三大硬门槛体检**：检查家庭储蓄 `≥ $2,000,000`、关系 `Lv.3~4`、双主角 `Professional +4.0` 且负面积怨为 `0`，提供「一键补齐终章数值门槛」。
- **第 1～5 章好结局核查清单**：
  - 第 1～2 章：关系与底线提醒（可存档直接修改）。
  - 第 3 章银行劫案（`ScriptHeist`）：检测 `Safe Word` 筹备、`Gil's Kalinga .50`、蒙蒂审讯 3 项完整情报（`f452267f / d27a069b / fa0ce8b8`）、3 座信号塔与 `Company Property` 关键标记（`a36b473f`），未完成时可一键补齐。
  - 第 4 章机场劫案：只读进度、`VCIA Takedown` 可错过武器 `Francisco's LMG 6` 状态（带快捷跳转按钮），以及 **`Raul` 不来电软锁**检测与实验性修复（`storyfixes.raulCall`）。
  - 第 5 章终局分支：清晰标明必须手动操作的剧情节点（击毙 Méndez + 桥上选 `Swim For It`）。
- **活动 / 靶场 / 竞速全金牌（`activities2`）**：显示每项验证等级（已验证 / 已实测 / 推断 / 仅计数），支持「全选已验证项」。

#### 10. 隐藏数值图鉴与实时透视
- 内置 6 张核心机制说明卡片，并在底部表格实时透视当前存档的镜像索引、`overall_pct`、`story_pct`、`overpowers`、`buffs`、`workouts`、`times_wanted`、`deaths`、`busted`、`stolen`、`earned_buckme` 等隐藏统计项。

---

### 📦 密钥准备与运行 / 打包

> **重要安全说明：** 出于版权与合规要求，本仓库**不包含**也不提供 `keys/gta6_keys.json` 解密/签名密钥文件。

1. 将你自行合法提取的密钥保存为 `keys/gta6_keys.json`（字段格式参考 [`keys/gta6_keys.example.json`](keys/gta6_keys.example.json)：`counter`、`fingerprint`、`inner`、`key`、`outer`）。
2. **源码运行**（推荐 Python 3.12 + [`uv`](https://docs.astral.sh/uv/)）：
   - 双击 [`启动修改器.bat`](启动修改器.bat)，或执行：
     ```powershell
     uv run --no-project --python 3.12 --with cryptography --with pywebview python app.py
     ```
3. **无头只读与 UI 双语冒烟自检**：
   ```powershell
   python app.py --headless-test --out headless_report.json
   python app.py --smoke-ui smoke_report.json
   ```
   `--smoke-ui` 会启动真实 WebView2 窗口，测试存档加载、关系破限、结局预设、武器与商店勾选、**`ZH ↔ EN` 一键切换及 EN 模式下零中文残留校验**、以及页脚 `NOTICE` 署名校验。
4. **打包单文件 EXE（无需 `numpy`）**：
   ```powershell
   uv run --no-project --python 3.12 --with pyinstaller --with cryptography --with pywebview pyinstaller --noconfirm --onefile --windowed --icon assets/app.ico --add-data "ui;ui" --add-data "assets;assets" --add-data "keys/gta6_keys.json;keys" --add-data "vendor/save-garage/engine;vendor/save-garage/engine" --name "GTA6_修改器" app.py
   ```
   *(若公开发布编译后的 EXE，请注意不要在发行包中夹带你不拥有分发权的密钥文件。)*

### ⚠️ 免责声明
- 仅限**单机离线存档学习与研究**使用，切勿用于任何联机模式或破坏他人体验。
- 虽然修改器内置自动备份、内存回读验证与原子版本提交保护，但修改存档仍存在风险，**重要进度请务必提前手动备份**。

---

## English Documentation

A clean, dark-themed desktop GUI save editor for **GTA VI (PC launchers / Xbox ASAV containers)** powered by **PyWebView (Edge WebView2)**. Features a **one-click full Chinese / English UI toggle**, **no-restart atomic Hot-Save versioning**, **universal multi-launcher save discovery**, **categorized weapon & shop unlocks**, **Chapters 1–5 & Finale good-ending checks/fixes**, and **live hidden-value telemetry**.

### ✨ Complete Feature List

#### 1. One-Click Bilingual UI Toggle (`EN / 中文`)
- Click **`EN`** / **`中文`** in the top-right bar to instantly switch the entire UI (navigation, tooltips, forms, weapon categories, ending checklists, footer notices, and status messages) between Simplified Chinese and full English.
- Preference persists automatically in `localStorage` (`gta6_editor_lang`).

#### 2. Hot-Save Without Closing the Game (Atomic `vN+1` Versioning)
- The old fragile memory-scanning trainer has been removed in favor of **atomic versioned save commits** for XGameSave `vN` folders (no `numpy`, no administrator privileges required).
- **How it works**:
  1. Never overwrites the original `vN` folder. Backs up the source slot to `backups/` first.
  2. Stages `0`, `1`, `blobs`, and `manifest` into `.tmp_hot_*`, verifies checksums/decryption by reading back, then atomically renames to `v(N+1)`.
  3. **Race / conflict guard**: Inspects the highest version folder name (including in-progress folders without a `manifest` yet) and aborts cleanly if the game writes a newer version concurrently.
  4. **Live watcher**: Polls Win32 Toolhelp32 every 3 seconds for running game processes and newer on-disk `vN` versions; forces Hot-Save mode automatically while the game is running.
- **Usage**: Keep the game running → edit values → click **Save Changes** → switch back to the game and press **`Esc → Load Game`** on that slot.
- **Autosave warning**: Displays a warning banner when an autosave (`SARC0015`) is selected while playing. Prefer editing a **manual slot (e.g. `SARC0000`)**.
- **Hot restore**: Restoring a backup while the game is running also commits atomically as `v(N+1)`.

#### 3. Universal Multi-Launcher Save Discovery
- Automatically discovers saves for **VODKA, LARP, larp-amd, VIctory, Whiplash, Garlic**, and standard `00000000-0000-0000-0000-00007952987a` containers.
- Reads launcher environment variables (`VICTORY_DATA_DIR`, `VICTORY_HOME`, `LARP_DATA_DIR`, `VODKA_DATA_DIR`), `AppData` / `LocalAppData`, and `launcher-config.json`.
- Click **Pick Game Dir** and select your game root or launcher root — switch between multiple launchers anytime from the dropdown.

#### 4. Money & Accounts (5 Hidden Mirrors Synced Automatically)
- **Pocket Cash** (hard cap `$20,000`, `stat 265` / `274`).
- **Safehouse Stash** (10 boxes, `$200,000` total, `stat 266`, experimental).
- **BuckMe Checking** (card tier caps: Standard `$15k`, Silver `$100k`, Gold `$500k`, Black `$2M`; optional **Bypass Cap** stack expansion).
- **Family Savings** (safe cap `$2,000,000`, `stat 275`, required for best ending).
- **BuckMe Pending Income** (recommended cap `$750,000`, credited in-game as legitimate income).
- Automatically updates `stat 265 / 262 / 274 / 275 / 266` and `ScriptBankLedger` / pending queues. Includes **Max Safe Limits** one-click fill.

#### 5. Characters, Criminal Profile, Temperament Counters & Relationship
- **Dual-write physique & growth caps**: Syncs `Stats` + `ScriptCharacterPhysique` for Muscle, Cardio, Focus, Weight, and 4 growth caps (`healthmax`, `staminamax`, `meleestaminamax`, `specialabilitymax`). Recomputes composite build `4×muscle + weight` and notes Jason's safe max muscle tier (`3`).
- **Special meter & 7 hidden skills**: Maxes meter (`100`) and skills (`99`) while skipping conflicting `slot 14` (weight-linked).
- **Criminal Profile Score (`-100 ~ +4`)**: Quick buttons for `+4` (Professional), `-25` (Hardened), `-100` (Psycho).
- **Crash Level (`profileLevel 0–3`) & Temperament Event Counters**: Edit `profileLevel`, `numnegativetemperamentevents`, and `numpositivetemperamentevents`. Includes **Wash Profiles (Pro +4 & Neg 0)** preset (clearing Irredeemable is experimental — keep backups).
- **Relationship Bond**: Edit normally, unlock to current story cap, or use experimental **Override Cap (`0–100 / Lv.4`)**.
- **Body Armor, Health & Clock**: Fill & equip vest (`150`), edit `PlayerPed fHealth` (`1–250`), and edit HH:MM only without altering the calendar date.

#### 6. Ammo Fill, Pocket Consumables & Fog of War
- **Missing Ammo**: Inserts only missing ammo rows with item-slot links `(row << 4)|1`; optional experimental toggle for heavy/special ammo (RPG, GL, Harpoon, Flare, Taser).
- **Pocket Consumables**:
  - Compact side-by-side table lets you edit **Lucia** and **Jason** independently (exact count `0..max` or one-click `Max`).
  - **9 vanilla-seen consumables** (supported by **Fill Standard (Both, 9)**): Adrenaline (`3`), Zombix (`5`), Cigarettes (`40`), Macizo Cigar (`3`), Driip Vape (`2`), Joint (`1`), Vitality Manifestick (`5`), Pure Manifestick (`5`), and Coke Baggie (`1`). Caps match the highest values observed in real vanilla saves.
  - **5 experimental DB consumables** (hidden behind the Experimental toggle): Trauma Kit (`10`), First Aid Kit (`10`), Energy Bar (`10`), Veterinary Pills (`2`), and Pet Snacks x10 (`10`).
  - Setting **`0`** cleanly removes the pocket item row (matching game behavior; touches `slotid_pocket` only, never safehouse storage or stats).
- **Fog of War**: Clears all 889 map cells and 52 `Region visited` flags; **Leave 1 region** is enabled by default so stepping into it pops the exploration trophy.

#### 7. Categorized Weapon Picker, Gold Rewards & Shop Unlock (Experimental)
- Filter across **13 weapon classes**, search by English/Chinese name or hex ID, filter **Unowned only** / **Shop-locked only**, **Select Filtered**, and choose **Lucia**, **Jason**, or both.
- **4 Sub-tabs**:
  1. **Base & Heavy Guns**: Grants guns to weapon locker/trunk and optionally sets **shop unlock flags (`0 → 14`: visible / unlocked / purchasable) on both the gun ID and its default base kit(s)** (fixing the “Sold Out” bug when only the gun ID was raised) — including story-locked heavy weapons like Ch.5 **`GLR40` rotary grenade launcher**, **`H-AT` RPG**, and **`LMG 6`** (heavy arms typically appear at major gun shops such as Big Shots, Woodhatch, Black Eagle, and Phil's Ammu-Nation).
  2. **Standouts / Rewards / Story Guns**: Auto-queues missing base guns when needed.
  3. **Character / Gold Variants**: Includes **Monty's 1922** and the missable Ch.4 **Francisco's LMG 6**.
  4. **Gold Plating & Shop-Only Flags**: One-click unlock for **42 Shooting Range Golds + 12 Rewards** (incl. `Gold Plating`, `Stainless Steel`, `Bronze Plating`, `Pocketblast DSG`, `Nightmare KZ-59`), plus shop-flag-only locked entries.
- Includes optional missing-ammo fill (heavy/special included) and anti-loss verification.

#### 8. Unlock Garages, Contraband / Police / Military Vehicles & Per-Garage Picker (Experimental)
- **Unlock All Garages & Properties**: One-click selection for all **19 standard unowned garages** (Real Estate, Story, Edition), with an optional toggle for **6 experimental safehouses / unavailable garages**. Checked garages immediately expose their upcoming free spots in the **Target Spot** selector so one save unlocks garages AND fills every spot together.
- **Full Categorized Vehicle Picker (333 vehicles · 22 classes)**: Filter across `Military`, `Emergency`, `Aircraft`, `Supercars`, `Sports`, `Muscle Cars`, `Coupes`, `Sedans`, `SUVs`, `Pickups`, `Vans`, `Off-Road Vehicles`, `Bikes`, `Watercraft`, `Trucks`, `Utility`, `Industrial`, `Trailers`, `Trains`, etc., with search, **Has build record**, **Military / Emergency / Air**, **Armed only**, auto-advance spot, and optional custom plate (max 8 chars).
- **ScooterBros Call Slot & Armed Builds**: Military, aircraft, and heavy emergency vehicles (e.g. `P-996 LAZER`, `Rhino Tank`, `APC`, `Buzzard`, `Valkyrie`, `Police Riot`) can be registered under a road-car call slot so you can summon them outdoors via the phone app (**do NOT open the garage door**). Optional **Armed** builds add turrets/rocket pods on `APC`, `Buzzard`, `Valkyrie`, `Sea Sparrow`, and `'92 Patriot`.
- **Police & Patrol Tab (67 entries)**: Dedicated picker for `Police Tempesta`, `Police '19 Buffalo`, `Police Lowline`, `Alpha Bison`, `Enforcer Coquette`, `Valiant Tempesta`, slicktops, and `Police Spec` patrol variants.
- **Owned Vehicles Manager**: Inspect every registered vehicle, edit editable plates, remove trackers (`untrack`), and cleanly remove cars (`remove`).

#### 9. All-Chapter Good-Ending Checklist, Heist Prep Fix & Activity Golds
- **Finale Best-Ending Hard Checks (`Two Years Later`)**: Verifies Family Savings `≥ $2,000,000`, Relationship `Lv.3–4`, and both Criminal Profiles at `Professional +4.0` with zero negative temperament events. One-click **Auto-Fill Finale Requirements** button included.
- **Chapters 1–5 Checklist**:
  - **Ch. 1–2**: Bond & honor tips (editable directly).
  - **Ch. 3 Bank Heist (`ScriptHeist`)**: Checks `Safe Word`, `Gil's Kalinga .50`, Monty's 3 interrogation flags (`f452267f / d27a069b / fa0ce8b8`), 3 cell towers, and `a36b473f` charge bonus, with repair checkboxes when active.
  - **Ch. 4 Airport Heist & Softlock**: Read-only progress, missable `Francisco's LMG 6` status (with jump button), and **Raul call softlock** detection / experimental fix (`storyfixes.raulCall`).
  - **Ch. 5 Manual Choices**: Clear reminders for mandatory in-game decisions (**Shoot Méndez** and choose **`Swim For It`**).
- **Activities / Range / Races Gold Medals (`activities2`)**: Displays verification tags (`Verified`, `Tested`, `Inferred`, `Counter only`) with a **Select Verified** helper.

#### 10. Hidden Values Guide & Live Telemetry
- 6 structured guide cards explaining save internals plus a live stats table showing mirror indices, completion %, overpowers, buffs, workouts, wanted stats, deaths, busted count, vehicles stolen, and BuckMe earnings.

---

### 📦 Setup, Verification & Build

> **Keys Notice:** This repository does **NOT** include `keys/gta6_keys.json`.

1. Place your own legitimately extracted keys at `keys/gta6_keys.json` (see [`keys/gta6_keys.example.json`](keys/gta6_keys.example.json) for required field names: `counter`, `fingerprint`, `inner`, `key`, `outer`).
2. **Run from source** (Python 3.12 + [`uv`](https://docs.astral.sh/uv/)):
   ```powershell
   uv run --no-project --python 3.12 --with cryptography --with pywebview python app.py
   ```
   Or double-click [`启动修改器.bat`](启动修改器.bat).
3. **Self-tests**:
   ```powershell
   python app.py --headless-test --out headless_report.json
   python app.py --smoke-ui smoke_report.json
   ```
   `--smoke-ui` opens WebView2, tests save reading, relationship override, ending autofill, weapon/shop edits, **full `ZH ↔ EN` toggle with zero stray CJK checks in EN mode**, and footer `NOTICE` attribution visibility.
4. **Build single-file EXE (no `numpy` needed)**:
   ```powershell
   uv run --no-project --python 3.12 --with pyinstaller --with cryptography --with pywebview pyinstaller --noconfirm --onefile --windowed --icon assets/app.ico --add-data "ui;ui" --add-data "assets;assets" --add-data "keys/gta6_keys.json;keys" --add-data "vendor/save-garage/engine;vendor/save-garage/engine" --name "GTA6_修改器" app.py
   ```
   *(Be mindful not to bundle or redistribute copyrighted key files if publishing prebuilt binaries.)*

---

## License & Attribution / 开源协议与署名

- Licensed under **GNU General Public License v3.0 (GPL-3.0)** with the additional Section 7 terms in [`NOTICE`](NOTICE). See [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), and [`CREDITS.md`](CREDITS.md).
- **Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)**
- This repository is a **modified version of Save Garage**, not official Save Garage, and is not made, checked, or supported by NotHGM.
- Support the original Save Garage project: [https://savegarage.dev/support](https://savegarage.dev/support)
- For single-player offline use only. Always keep backups of important saves.
