# Agent-VScreen Android 10 兼容 + 主屏读写补丁

这是一个针对 **Agent-VScreen（fusion 版，基于开源项目 [kilolonion/agent-vscreen](https://github.com/kilolonion/agent-vscreen) v2.1.0-beta4 main 分支构建）** 的字节码补丁工程，实现两个目标：

1. **在 Android 10 设备上完整运行**（原包按 minSdk 30 编译优化，Android 10 上启动即崩、UI 无响应）
2. **让 agent 可以读取和操控主屏幕**（原设计只操作隐形副屏，主屏被架构级隔离）

最终产物 APK 在本仓库 [Releases](../../releases) 页（`avscreen-v23-main-screen-support.apk`），已在华为 VCE-AL00（Android 10）真机上全链路验证通过。

> ⚠️ 免责声明：补丁仅用于个人设备研究与学习。补丁以 smali 补丁脚本形式发布（修改的是反编译字节码，不含任何原项目源码），原版权利归上游项目所有。重打包使用自签名证书，安装前请自行验证。

---

## 一、Android 10 兼容修复（v1–v17）

**根因**：该 fusion 包由 R8 按 `minSdk 30` 优化——androidx 和应用代码里所有 `SDK < 30` 的分支被整体删除，Android 10 运行时必踩空。逐版本真机验证修复：

| 版本 | 崩溃点 / 现象 | 修复方式 |
|---|---|---|
| v1 | 无法安装（minSdk 30） | 二进制 AndroidManifest 的 minSdkVersion 改 29（`patch_minsdk.py`） |
| v2 | Application.onCreate 即崩：`getMaximumWindowMetrics()` | `mainScreenMetrics` 改用 `Display.getRealMetrics()` |
| v3 | `WindowCompat.setDecorFitsSystemWindows` 崩 | R8 删了 SDK 分支，整体 no-op |
| v4 | `EdgeToEdge.enable` / `WindowInsetsControllerCompat` 构造崩 | enable 三重载 no-op；构造恢复 API 23/30 分级路由 |
| v5 | Compose 挂载时 `WindowInsetsAnimation` 崩 | `setCallback` no-op |
| v6 | `setImportantForContentCapture` 崩 | 中性化 |
| v7 | Compose `calculateWindowSize` 走 `getCurrentWindowMetrics()` | 改 DisplayMetrics 直读 |
| v8 | `WindowInsets$Type.captionBar()`（Android 15 API） | 删除该分支 |
| v9 | `WindowInsetsCompat` 实现分级被删 | 恢复 Impl29 路由 |
| v10 | `getRootWindowInsets` 崩 | 补 API 守卫回退 CONSUMED |
| **v11** | **ICCE：`DrawScope.offsetSize` 是"接口私有实例方法 + invoke-direct"**——Android 11+ 的 ART 容忍、Android 10 直接抛 IncompatibleClassChangeError | 改为 static 方法 + 8 处调用点同步修改 |
| v12 | 弹窗边界 / 布局调试开关崩 | `getWindowBounds` 改 DisplayMetrics；`isShowingLayoutBounds`/`setFitInsets*` no-op |
| v13 | 点"去授权"秒退：无障碍常量 `ACTION_PRESS_AND_HOLD` 等 6 个（API 30/32/34） | `<clinit>` 改回 null（上游在老系统的原生行为，构造器自带回退） |
| v14 | Compose 图层 `Outline.setPath`（API 30） | 改 `setConvexPath`；节点 stateDescription 中性化 |
| **v15** | **整个 UI 点按无响应**：`Objects.checkIndex(II)` 是 Android 11 才有的 Java API，R8 类型分派在 7 个 dex 里生成 27 处调用 | 全部替换为寄存器直传 |
| v16 | 操作中偶发秒退：`getVisibleInsets()` 只剩 throw | 改返回 null（调用方自带 null 回退） |
| v17 | 悬浮窗创建秒退：`NoClassDefFoundError: android.view.WindowMetrics`（逃逸 runCatching） | 方法内所有 WindowMetrics 引用指令整体移除，走 DisplayMetrics 回退 |

## 二、主屏读写功能（v18–v23）

原 App 的隐私架构有三道锁，全部在字节码层打通：

| 锁 | 原行为 | 补丁后（主屏模式开启时） |
|---|---|---|
| 截图管线 | 只读虚拟屏自己的 ImageReader | 帧获取方法（`getLatest`/`awaitFrameAfter`/`awaitUsableFrame`/`latestUsableWithVersion`/`latestWithVersion`/`awaitNewFrame`/`getLatestCaptureAtMs`）全部改为：走 `screencap`（经 Shizuku 以 shell 身份）截主屏 → 解码返回 |
| 无障碍元素树 | `getWindowsOnAllDisplays()` 是 API 30+ 方法（Android 10 直接 NoSuchMethodError 且被吞）→ 元素树从未工作；且拒绝 display 0 | 新增 `windowsMapCompat()` 回退到 `getWindows()`；`rootNodesForDisplay` 主屏模式下路由到 display 0 |
| 输入注入 | 服务端 `mayInject` 拒绝主屏；客户端手势/按键/launch 全部定向虚拟屏 | `tap/swipe/drag/key/keyWithMethod/launch/bringToFront` 主屏模式下 displayId → 0；`mayInject(0)` 放行 |

**主屏模式开关**（不改动默认行为，关闭时与原版完全一致）：

```bash
adb shell settings put global vscreen_main_mode 1   # 开：读/控主屏
adb shell settings put global vscreen_main_mode 0   # 关：恢复副屏模式（默认）
```

App 内实现：`mainModeOn()` 读 `Settings.Global`（1 秒缓存）；`mainFrame()` 经 Shizuku 执行 `screencap -p /data/local/tmp/.vsmain.png` 并解码（400ms 缓存防子进程风暴）。

顺带修复：**OCR 双引擎复活**——`ContextCompat`/`Api30Impl`/`GoogleApi` 三处 `getAttributionTag()`（API 30）改返回 null（v22）。

### 验证记录（真机）

- `launch com.android.settings` → 应用真的开在主屏
- `act` → 元素来自主屏：`设置 / 搜索设置项 / WLAN / 蓝牙 已关闭 / 移动网络 …`（OCR 文本齐全）
- `act "tap WLAN"` → **主屏的设置跳转到 WLAN 页面**（注入生效）

### 已知残留

- 主屏模式下任务卡的应用身份显示 `(no app on the screen)`（任务元数据仍取虚拟屏列表）
- launch 到主屏时 App 提示 `MAIN_SCREEN_CHANGED`（原生的"打扰主屏"保护，属预期）

---

## 三、补丁脚本说明

| 文件 | 作用 |
|---|---|
| `patch_minsdk.py` | 二进制 AndroidManifest 的 minSdk/targetSdk 降级（v1） |
| `axml_rm.py` | 从编译期 AXML 删除元素子树并修正 chunk size（用于去 ProfileInstaller 等） |
| `patch_mainmode.py` | 阶段 1：主屏模式开关 + VScreenDisplay 帧源替换 |
| `patch_stage2.py` | 阶段 2：a11y 窗口源 compat + display 0 路由 |
| `patch_stage3b.py` | 阶段 3：输入/launch 路由到 display 0 + 服务端放行 |

工具链：`baksmali` / `smali` 3.0.10（fat jar）、Android build-tools 的 `zipalign` / `apksigner`（debug keystore 重签）。

## 四、复现构建（概要）

```bash
# 1. 反编译
baksmali d classes6.dex -o bak3        # 其余 dex 同理（classes/3/4/5/6/8/9）
# 2. 按 v1→v23 顺序应用补丁（兼容性修复需对照上表逐点修改）
python3 patch_mainmode.py              # 等
# 3. 重汇编 + 替换 dex + 对齐 + 签名
smali a bak3 -o classes6_new.dex
zipalign -f -p 4 base.apk aligned.apk
apksigner sign --ks debug.keystore --out final.apk aligned.apk
```


## 六、v24 补充：主屏模式下的空闲自动释放

**问题**：主屏模式下 `launch` 把应用开到主屏，虚拟屏上永远是空的，App 的"agent 结束后 ~20 秒自动关闭后台屏"机制（On demand 空闲释放）会把屏拆掉——后续所有命令报 `NO_SCREEN`，元素树和截图全部拿不到（这正是"跑一会儿就失效"的原因）。

**修复**：主屏模式下跳过 `idleRelease` 调度（显式 `done` / `release` 仍正常关闭）。agent 可以持续读写主屏，不再被自动拆屏打断。


## 七、v25 补充：免 launch 直接读主屏

**问题**：裸 `act` / `look` 仍报 `NO_SCREEN`（命令管线强制要求屏幕实例存在）。主屏模式下用户不想先 launch 任何应用。

**修复**：`acquireOwned` 入口在主屏模式下强制 `create=true`——任何命令到达时自动创建一个**隐形空虚拟屏**作管线载体（无应用运行其上、不触碰主屏、不弹预览交互），实际帧（screencap）、元素（display 0）、输入（display 0）全部来自真主屏。配合 v24 的不自动释放，一次创建长期有效。


## 八、v26 补充：主屏模式隐藏悬浮窗

**问题**：主屏模式下 agent 一连接就会自动建载体屏，悬浮窗预览（显示空副屏画面）跟着弹出——用户不想看到它。

**修复**：`Overlay.show()` 入口在主屏模式下直接返回（不 addView）。agent 连接、建屏、读主屏全程无悬浮窗；副屏模式（开关关闭）行为不变。

## 五、运行前提

- Android 10 设备（低于 10 未验证）
- [Shizuku](https://github.com/RikkaApps/Shizuku) v13+，Android 10 需每次重启后经 adb 启动：
  `adb shell /data/app/moe.shizuku.privileged.api-*/lib/arm64/libshizuku.so`
- 授予 Shizuku 权限 → 悬浮窗 / 无障碍 / 电池白名单（App 内 7 步向导）
