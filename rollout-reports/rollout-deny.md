# 坏包与禁止回退重放

## 中间工位坏包与禁止回退名单重放

计划完整性：无全量合法顺序，仅能部分推进
步骤数：2；每步最多更新一台设备，每步结束主线最多关闭一处交接点，独立线交接点全程开放。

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

### 逐步被拒动作
- 第 1 步完成后尝试更新 s1：关闭后对端候选为坏包，没有恢复路径（交接点 h1）
- 第 1 步完成后尝试更新 s3：关闭后对端候选为坏包，没有恢复路径（交接点 h2）
- 第 2 步完成后尝试更新 s1：关闭后对端候选为坏包，没有恢复路径（交接点 h1）
- 第 2 步完成后尝试更新 s3：关闭后对端候选为坏包，没有恢复路径（交接点 h2）
- 第 3 步完成后尝试更新 s1：关闭后对端候选为坏包，没有恢复路径（交接点 h1）
- 第 3 步完成后尝试更新 s3：关闭后对端候选为坏包，没有恢复路径（交接点 h2）

### 最终状态与交付集合
- 主线关闭交接点数：0；独立线关闭交接点数：0
  - h1（主线）：开放
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - status.secure @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - h2（主线）：开放
  - door.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 4959c8bcdeba
  - shortcut.lock @ zh → 终点 door.lock，命中语言 zh（实译），文字「门已锁定」，词包 bcbc7f7d8a5a
  - h3（独立线）：开放
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 4959c8bcdeba
  - screen.glow @ ja → 终点 screen.glow，命中语言 en（回退），文字「Screen glow」，词包 bcbc7f7d8a5a
- 可交付设备：t1、t2
- 待处理设备及现场约束：
  - s1（主线）
    - 关闭后无恢复路径（对端候选不可用或终点不一致）（交接点 h1，两端实际文字或命中语言不一致）
  - s2（主线）
    - 候选坏包：prefix_span，展开偏移 0，块 13
    - 候选词包核验未通过，只能待处理
  - s3（主线）
    - 关闭后无恢复路径（对端候选不可用或终点不一致）（交接点 h2，两端实际文字或命中语言不一致）

### 禁止回退探针（真实查词）
- zh 请求：命中语言 zh，文字「门已锁定」，回退=False
- ja 请求：命中语言 en，文字「Door locked」，回退=True；h2 禁止回退，此类命中将判失配。
