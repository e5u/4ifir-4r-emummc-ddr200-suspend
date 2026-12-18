# 4IFIR 4R emummc.kipm — DDR200 唤醒/使用 + SDR 睡眠唤醒补丁

[English README](README.md) | [技术细节](docs/TECHNICAL.md)

针对 **Nintendo Switch OLED + 4IFIR 4R** 的 `bootloader/sys/emummc.kipm` 逆向分析与补丁。

测试存储卡：**Lexar Play 256 GB**（Longsys / Lexar，Maker ID `0xAD`，型号 LX256）。

## 最终效果

原始 4IFIR 4R 的 KIPM 会让该卡持续工作在 DDR200：亮屏使用时正常，但睡眠唤醒会失败。这个补丁实现：

1. 正常使用时保持 **DDR200**；
2. 进入睡眠前将卡切换到 **SDR104**（失败时回退到 SDR12）；
3. 唤醒后调用 4R 原有的完整 UHS 初始化函数 `0x2F10(storage, 15, ...)` 恢复 **DDR200**；
4. 在切换 timing 前清理 DDR200 周期重调校标志 `host+0x5C`，避免卡处于 SDR 状态时误触发 DDR200 重调校；
5. 保留 SanDisk MID `3` 原有的 SDR104 分支；Longsys/Lexar MID `0xAD` 在亮屏 DDR200 与睡眠 SDR 之间切换。

**状态：已在测试机上验证开机、睡眠、唤醒均正常。**

## 关键事实

- 4R 的 `emummc.kipm` **不是 KIP1 格式**。它由 `0x80` 字节 KIPM capability header 和后面的 `0x106000` 字节扁平 ARM64 镜像组成，总大小 `1,073,280` 字节。
- 镜像虚拟地址：`VA = 文件偏移 − 0x80`。
- 如果把整个文件从偏移 0 按 raw binary 加载进 IDA，则 `IDA EA = VA + 0x80`。
- 本补丁针对精确的这个 4IFIR 4R 构建：
  - 原始 `emummc.kipm` SHA-256：`f8b32bf51271fa58263599e965ec13794f0675b4a76d2c429f818e03cde9e931`
  - 补丁后 `emummc.kipm` SHA-256：`4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1`
- 补丁按 MID `0xAD` 匹配，适用于所有 Longsys/Lexar MID `0xAD` 卡，不仅限于 LX256。
- SanDisk MID `3` 保持 4R 原行为。
- 仓库**不包含**完整的 4IFIR 固件文件，只发布脚本、字节范围补丁清单和技术文档。使用者需要自己提供对应版本的原始 `emummc.kipm`。

## 原固件行为与改动依据

在原始 4R KIPM 中，完整 UHS 初始化函数位于 VA `0x2F10`（IDA `sub_2F90`）：

```text
VA 0x2F98: ldr  w1, [x19, #0x44]   ; storage->cid.manfid
VA 0x2F9C: cmp  w1, #3             ; SanDisk MID
VA 0x2FA0: b.eq 0x325C             ; 特殊分支，转到 SDR104 回退路径
```

当请求 timing 15（DDR200）时，MID `3` 会进入特殊 SDR104 分支；MID `0xAD` 不匹配，继续执行正常 DDR200 路径。4R 的时钟表中没有 SDR106/212MHz 条目，因此目标 timing 是 SDR104。

4R 的 close/open 路径没有上游项目那样的完整 suspend 状态机，所以补丁在 4R 自己的函数上做小型 hook，并复用原有 UHS 初始化流程。

## 最终实现

### Hook 位置

| 镜像 VA | 触发点 | 跳到 | 作用 |
|---|---|---|---|
| `0x8B74` | `0x8960` 关闭/睡眠准备路径 | `0x26680` ENSURE | 拦截原 `0x2EA0` DDR200 关闭重调校；必要时切 SDR104 并设置睡眠标志 |
| `0x8E04` | close 辅助路径调用 `0x4DC0` 前 | `0x26800` SKIP_RESET | 当前不是 200MHz 时跳过 `0x4DC0` 复位，DDR200 下保留原逻辑 |
| `0x8F70` | `controller_open` 中 native open 返回后 | `0x26900` OPEN | 睡眠标志存在时清 `host+0x5C`，调用 `0x54B0(host,0)` 和完整 `0x2F10(storage,15,...)`，之后恢复 `0x54B0(host,1)` |
| `0x9078` | `controller_close` 缓存刷新之后 | `0x26600` CLOSE | 如果还在 DDR200，尝试切换 SDR；设置睡眠标志；再执行原关闭流程 |

### 代码洞布局

| 地址 | 名称 | 大小 | 说明 |
|---|---|---|---|
| `0x26140` | CMD6 | 164 字节 | 复用 4R 的 CMD6/状态读取方式发送 CMD6 参数 |
| `0x26240` | SET_SDR | 360 字节 | 清 `host+0x5C`，尝试 SDR104，失败走 SDR12 回退，更新 `storage+0x82` |
| `0x263C0` | RESTORE | 448 字节 | 辅助恢复函数；当前 OPEN 入口不调用它 |
| `0x26600` | CLOSE | 120 字节 | 关闭阶段 SDR 切换和标志处理 |
| `0x26680` | ENSURE | 184 字节 | 睡眠准备阶段拦截原 DDR200 重调校 |
| `0x26800` | SKIP_RESET | 36 字节 | 根据 bus speed 决定是否调用 `0x4DC0` |
| `0x26900` | OPEN | 148 字节 | 唤醒后恢复 DDR200 的入口 |

### 关键结构字段与全局

- `[0x33020]`：SD storage 结构指针；
- `storage+0x00`：host 指针；
- `storage+0x44`：CID manufacturer ID；
- `storage+0x82`：当前 bus speed（200、104、12 等）；
- `storage+0xA8`：DDR200 active 标志；
- `host+0x14`：主机时钟/调校模式，由 `0x54B0(host, mode)` 控制；
- `host+0x5C`：DDR200 周期重调校标志；
- `host+0x68`：DDR200 调校时间戳；
- `host+0x78`：host reset 状态标志；
- `0x452A0`：native SD opened 状态；
- `0x452A4`：本补丁使用的“睡眠阶段已标记切换”标志。

### 工作流程

**睡眠时：**

1. 关闭/睡眠准备路径进入 ENSURE；若卡为 DDR200，则调用 SET_SDR 切换并设置标志 `0x452A4=1`，同时返回成功，跳过原 `0x2EA0` 的关闭重调校。
2. SET_SDR 先清除 `host+0x5C`，尝试将卡切到 SDR104；如果失败则回退 SDR12。
3. 缓存刷新后进入 CLOSE；若卡仍在 DDR200，再尝试切 SDR，并保留睡眠标志，随后继续原关闭流程。

**唤醒时：**

1. native SD open 成功后进入 OPEN。
2. 如果睡眠标志 `0x452A4=1` 且当前不是 DDR200：清 `host+0x5C`，调用 `0x54B0(host, 0)`。
3. 调用原固件完整 UHS 初始化 `0x2F10(storage, 15, scratch)`，恢复 DDR200。
4. 无论初始化结果如何都恢复 `0x54B0(host, 1)`；成功时写入 `storage+0xA8 = 1`，清除睡眠标志。

## 文件说明

- `scripts/build_patch.py`：在原始 4R KIPM 上汇编并生成补丁；
- `scripts/apply_patch.py`：按 `patches/patch.json` 应用字节范围补丁并校验 SHA；
- `patches/patch.json`：原始/补丁后字节范围清单；
- `docs/TECHNICAL.md`：更详细的地址映射、函数行为与验证说明；
- `README.md`：英文说明。

## 构建与使用

```bash
pip install -r requirements.txt
python scripts/build_patch.py /path/to/original/emummc.kipm emummc_ddr200.kipm
# 或直接应用已验证的字节范围补丁：
python scripts/apply_patch.py /path/to/original/emummc.kipm emummc_ddr200.kipm
```

输出 SHA-256 必须为：

```text
4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1
```

安装：

1. 备份 SD 卡 `/bootloader/sys/emummc.kipm`；
2. 将生成的 `emummc_ddr200.kipm` 复制为 `/bootloader/sys/emummc.kipm`；
3. 保留原始 KIPM 或已知可用的 KIPM 作为回滚。

## 推荐测试条件

本补丁验证时使用 4IFIR 稳定基线配置：

- `charging_current=1500`
- `governor_experimental=0`
- `watchdog=0`
- `emc_solver=0`
- 移除每 Title 的 `handheld_cpu` / `handheld_mem` / `handheld_lcd` / `docked_mem` / `docked_lcd`

测试时建议开机后等待 30–60 秒再进入睡眠，避免启动阶段其他超频初始化造成干扰。

## 注意事项

- 补丁针对的是 4IFIR 4R 的这个特定 KIPM SHA；升级 4IFIR 后 `emummc.kipm` 会被覆盖，需要重新对比和移植。
- 补丁按 MID `0xAD` 匹配，适用于同厂商的其他 Longsys/Lexar 卡，但不保证所有型号都能在 DDR200 下稳定。
- 目前在一台 Switch OLED、一张 Lexar Play 256、对应 4IFIR 4R 构建上完成实测，更广泛的兼容性需要社区验证。
- 原始 4IFIR 的激进超频配置可能触发其他独立问题，请与 SD timing 分开排查。
- 本仓库不包含 4IFIR 固件文件，仅供研究与补丁复现。风险自负，请保留备份。

## 致谢

感谢 [dominatorul/emummc-overclocking](https://github.com/dominatorul/emummc-overclocking) 提供 DDR200/SDR 睡眠切换的整体思路和公开实现；本工作针对 4IFIR 4R 定制 KIPM 做了独立分析与补丁。
