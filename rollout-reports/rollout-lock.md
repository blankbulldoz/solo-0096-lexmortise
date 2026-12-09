# 强制开放重放

## 本班强制 h1 开放的重放

计划完整性：无全量合法顺序，仅能部分推进
步骤数：3；每步最多更新一台设备，每步结束主线最多关闭一处交接点，独立线交接点全程开放。

### 初始状态核对
- 交接点 h1（主线）：开放
    - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
    - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
- 交接点 h2（主线）：开放
    - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
    - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
- 交接点 h3（独立线）：开放
    - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
    - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba

### 逐步重放
- 第 1 步：更新工位 t1（独立线），装入词包 4959c8bcdeba，398 字节，语义身份 c9f883d02225
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - 本步无新增停线。
- 第 2 步：更新工位 t2（独立线），装入词包 bcbc7f7d8a5a，338 字节，语义身份 c9f883d02225
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - 本步无新增停线。
- 第 3 步：更新工位 s3（主线），装入词包 9eea060937e3，342 字节，语义身份 bdc18b66aab2
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2：关闭，两端实际文字或命中语言不一致
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - 停线：h2 自第 3 步暂停；暂停后等 s2 更新完成才恢复

### 逐步被拒动作
- 第 1 步完成后尝试更新 s1：本班强制开放的交接点会被关闭
- 第 1 步完成后尝试更新 s2：一步内同时关闭两处主线交接点，超出每步一处的上限、本班强制开放的交接点会被关闭
- 第 2 步完成后尝试更新 s1：本班强制开放的交接点会被关闭
- 第 2 步完成后尝试更新 s2：一步内同时关闭两处主线交接点，超出每步一处的上限、本班强制开放的交接点会被关闭
- 第 3 步完成后尝试更新 s1：本班强制开放的交接点会被关闭
- 第 3 步完成后尝试更新 s2：一步内同时关闭两处主线交接点，超出每步一处的上限、本班强制开放的交接点会被关闭
- 第 4 步完成后尝试更新 s1：一步内同时关闭两处主线交接点，超出每步一处的上限、本班强制开放的交接点会被关闭
- 第 4 步完成后尝试更新 s2：本班强制开放的交接点会被关闭

### 最终状态与交付集合
- 主线关闭交接点数：1；独立线关闭交接点数：0
  - h1（主线）：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2（主线）：关闭，两端实际文字或命中语言不一致
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3（独立线）：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
- 可交付设备：s3、t1、t2
- 待处理设备及现场约束：
  - s1（主线）
    - 本班要求该交接点保持开放，更新会使其失配（交接点 h1，两端实际文字或命中语言不一致）
  - s2（主线）
    - 本班要求该交接点保持开放，更新会使其失配（交接点 h1，两端实际文字或命中语言不一致）
    - 交接点已关闭，需等对端更新后恢复（交接点 h2，两端实际文字或命中语言不一致）

