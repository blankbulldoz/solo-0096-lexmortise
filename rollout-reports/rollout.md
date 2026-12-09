# 完整上线重放

## 词包分批上线重放（完整计划）

计划完整性：全部工位可上线
步骤数：5；每步最多更新一台设备，每步结束主线最多关闭一处交接点，独立线交接点全程开放。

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
- 第 1 步：更新工位 s1（主线），装入词包 9eea060937e3，342 字节，语义身份 bdc18b66aab2
  - h1：关闭，两端实际文字或命中语言不一致
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - 停线：h1 自第 1 步暂停；暂停后等 s2 更新完成才恢复
- 第 2 步：更新工位 s2（主线），装入词包 9eea060937e3，342 字节，语义身份 bdc18b66aab2
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h2：关闭，两端实际文字或命中语言不一致
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - 停线：h2 自第 2 步暂停；暂停后等 s3 更新完成才恢复
- 第 3 步：更新工位 s3（主线），装入词包 9eea060937e3，342 字节，语义身份 bdc18b66aab2
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - 本步无新增停线。
- 第 4 步：更新工位 t1（独立线），装入词包 4959c8bcdeba，398 字节，语义身份 c9f883d02225
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - 本步无新增停线。
- 第 5 步：更新工位 t2（独立线），装入词包 bcbc7f7d8a5a，338 字节，语义身份 c9f883d02225
  - h1：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h2：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
  - 本步无新增停线。

### 逐步被拒动作
- 开工前尝试更新 s2：一步内同时关闭两处主线交接点，超出每步一处的上限
- 第 1 步完成后尝试更新 s3：一步内同时关闭两处主线交接点，超出每步一处的上限

### 最终状态与交付集合
- 主线关闭交接点数：0；独立线关闭交接点数：0
  - h1（主线）：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h2（主线）：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门锁已闭合」，词包 9eea060937e3
  - h3（独立线）：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
- 可交付设备：s1、s2、s3、t1、t2
- 无待处理设备，全部工位完成上线。

