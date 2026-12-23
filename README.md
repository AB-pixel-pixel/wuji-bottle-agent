# Wuji Bottle Agent

**新版入口**　[现场相对位姿采集与 DexJoCo-X 仿真](MOD.md) · [原始只读基线](https://github.com/os-till-go/wuji-bottle-agent/tree/baseline/readonly-b7ca1a7)。真机仍然只读。带参数的运动工具仅在 `dex` 和 `dex-model` 模式生效。

用 [HexaShell](https://github.com/HexaFuture/HexaShell) 的 Agent 循环观察单瓶操作，记录双 Franka + Wuji 的现场示教，并对照手部关节状态。一次试验选一侧手和一个物体。支持矿泉水 `water` 到左平台，洗衣液 `detergent` 和洗洁精 `dish_soap` 到右篮。

**当前版本只读联调。** 现场控制器和操作员负责运动。此项目不启动机器人驱动，不发布关节目标，不自动回放示教。现场的成功来自人工逐步确认，合成模式的成功仅说明软件链路可用。现场验证及保护措施由设备负责人按现场流程实施。

## 安装与自检

使用 Linux x86_64、支持 Landlock 的内核、Python 3.11（含 `venv`）、Git 和 tar。以下命令创建仓库内的 `.venv`，安装固定的应用依赖，初始化锁定版本的 HexaShell，并执行一次合成自检。自检会验证视频写入与读回、HexaShell 沙箱和全部工具检查阶段。

```bash
git clone https://github.com/os-till-go/wuji-bottle-agent.git
cd wuji-bottle-agent
bash deploy.sh
```

退出码为 0 时可在终端给出的 `runs/deploy-*/smoke/` 查看结果。用 `PYTHON_BIN=/path/to/python3.11 bash deploy.sh` 指定解释器。RealSense 安装加 `--realsense`，旧 LeRobot Parquet 提取加 `--parquet`。需要跑仿真原语时先安装 OSMesa（Debian/Ubuntu 为 `libosmesa6`），再运行 `bash deploy.sh --dex`。已有固定版本的 DexJoCo-X checkout 可通过 `DEXJOCO_X_ROOT` 复用。见[仿真说明](MOD.md#仿真执行)。

更新用 `git pull --ff-only` 后重跑对应部署命令。直接运行 `agent.py` 时可用 `--source` 指向本地固定版本的 HexaShell checkout。安装完成后可运行 `.venv/bin/python -m unittest discover` 与 `.venv/bin/python test_gateway.py`，后者只使用回环测试网关。

| 模式 | 决策与反馈 | 适用场景 |
| --- | --- | --- |
| smoke | 上游 ScriptGateway、合成反馈与合成画面 | 无设备、无模型的首次自检 |
| site-check | 录制一段真实相机和 ROS 状态 | 现场采集前检查输入、时间戳及录制 |
| model | 真实模型网关、合成反馈 | 测试所选模型的工具使用，可能计费 |
| guided | 固定检查顺序、人工回答、相机 | 先采集现场示教，零模型请求 |
| operator | 本机模型选择工具、人工回答、相机 | 现场测试 Agent 观察与判断 |
| dex | 固定脚本调用 MuJoCo 原语 | 验证位移和闭指 |
| dex-model | 网关模型选取参数，MuJoCo 执行 | 测试模型工具调用 |

## 现场运行和记录

先在终端加载现场 ROS 2 环境，能订阅臂和手的 `sensor_msgs/JointState`。Agent 使用部署脚本创建的 Python 3.11 环境。订阅进程使用 `ROS_PYTHON`，通常是加载 ROS 环境后的 `/usr/bin/python3`。相机需能由采集进程独占读取。

```bash
mkdir -p local
cp -n site.env.example local/site.env
# Edit local/site.env with the site's device, topics and joint names.
source local/site.env
bash site.sh check
bash site.sh guided
```

配置 `TOP_CAMERA`、`LEFT_CAMERA`、`RIGHT_CAMERA` 中至少一项。值可取 OpenCV 设备号或 `rs:SERIAL`。默认手话题为 `/<side>_hand/joint_states`，臂话题为 `/<side>/joint_states`，可用 `HAND_TOPIC`、`ARM_TOPIC` 覆盖。手按 `right_hand_finger1_joint1` 等 20 个关节名绑定，臂按 `right_fr3_joint1` 等 7 个关节名绑定，左侧使用 `left` 前缀。现场命名不同时，用 `HAND_MAP`、`ARM_MAP` 分别指定本地 JSON，键为本工程期望名，值为驱动发布名。映射需完整且一对一。

`site.sh check` 对实际配置持续采样，写出 `site-check.json`、短视频和 ROS 反馈。通过时 `ready=true`。失败时查报告及 `observer.log`，相机与反馈异常会返回非零退出码。每次生成带 UTC 时间和进程号的结果目录，也可用 `SITE_OUT` 指定新的目录。启用 C 线位姿采集时，预检也检查掌、物体和手指指令流。见[相对位姿采集](MOD.md#现场先核对三路附加输入)。

只需单测相机和人工检查时，可运行 `.venv/bin/python agent.py guided --camera top=0 --out runs/camera-only-01`。该用法无需 ROS。

每一步只对已经观察到的结果填写 `yes`、`no` 或 `unknown`。不确定时填 `unknown`。遇到失抓、反馈中断或动作越序，Agent 结束该次检查。软件退出不会制动外部设备。现场急停和运动保护独立于本项目。

## HexaShell 模型与工具

子模块锁定 [11d48444](https://github.com/HexaFuture/HexaShell/tree/11d48444ca8a09413cb03fe9d6e2521d3e1e8fa3)。启动时从该提交导出运行包到临时目录，加入 [Robot 代理](proxy.py)，不改上游工作树。复用上游 Episode、Conversation、模型网关、Python 沙箱、工具协议及记录器。模型调用 `python` 和 `finish`，沙箱内通过 `robot.look()` 获取进度以及可选画面。专用工具的定义见[提示词](prompts/bottle.md)。

```text
find → measure → open → grasp → holding → lift → holding
     → transport → release → verify_place
```

工具请求对应现场核验，包含接触、离桌、滑移和释放后稳定性检查。定位、测量和持物证据由操作员提供。未接入自动三维定位、运动规划、闭环控制或自主视觉裁判。模型权重及服务不随仓库分发。

配置上游所用的 `HEXASHELL_MODEL`、`HEXASHELL_API_BASE` 与 `OPENAI_API_KEY`，由本地环境注入密钥。默认使用 OpenAI 兼容工具调用接口。直接运行 agent.py 还支持 `--api anthropic` 和 `--no-stream`。先用 `python test_gateway.py` 检查回环模拟网关，再按已批准的模型预算启动。

```bash
# 仅合成场景，模型请求上限由 --turns 指定
python agent.py model --turns 16 --seconds 600 --out runs/model-01
# 已配置现场相机和 ROS 时，模型必须在本机回环地址
bash site.sh operator
```

现场默认只向本机模型提供检查状态。仅在本机模型获准查看现场画面且无外部转发时开启 `LOCAL_VISION=1`。此时起始画面与 look 照片进入模型上下文。网关不自动重发，异常先查发出意图和返回日志。时间预算不代替现场看护，终端等待人工输入可能跨过截止时间。

## C 线示教对照

用 `bash deploy.sh --parquet` 安装可选读取依赖。以下命令使用 `source .venv/bin/activate` 后的 Python。输入为 LeRobot v2.1 绝对关节命令数据，含动作语义、按名标注的手状态、命令及来源年龄。先人工核实物体和结果，再传入同一段中张手、初触、离桌、释放完成的四个帧号。示例帧号仅展示格式。

```bash
python teach.py "$DATASET" --episode 0 --side right --item water \
  --frames 10 30 45 90 --out local/reference.json
REFERENCE=local/reference.json bash site.sh
```

示教提取保存连续的单手 20 维命令和实测角。现场结束后按关节名计算各标志帧与现场最接近样本的 RMS 弧度差。不同标志允许匹配到同一帧，误差不能证明接触、成功或时序正确。仅在手型、零位、单位和标定已确认一致后分析。

## 结果目录

| 文件 | 内容 |
| --- | --- |
| `00-start.json`、`*-summary.json` | 运行模式、时钟起点、总耗时、阶段、停止原因、调用数、令牌、媒体和反馈异常 |
| `site-check.json` | 现场输入预检结果、各相机帧数与故障 |
| `*-intent.json`、`*-result.json` | 每步的动作、核验条件、回答、耗时和动作前后视频帧号 |
| `*-request-*.json`、`*-reply-*.json`、`*-failed-*.json` | 模型请求意图与耗时，失败单列 |
| `media/<view>.mp4`、`media/<view>.csv` | 各视角全程视频及逐帧主机采集时间。视频按名义 15 FPS 播放，精确对齐使用 CSV |
| `media/*.jpg` | 每路开始、结束及每步前后照片。中断时可能只有部分照片 |
| `joints.jsonl`、`joints.arm.jsonl`、`observer.log` | ROS 手与臂状态、来源时间、接收单调时钟及订阅程序日志 |
| `*-reference_match.json` | 可选的示教姿态对照 |
| `episodes/*/` | HexaShell 的事件、对话、代码单元、工具返回和最终判定 |

`elapsed_ms` 相对 `start_monotonic_ns`，与同机 ROS 接收时间对齐。不同相机独立采集，未做硬件同步。若进程被强制杀死，末尾视频或总结可能不完整，保留原目录并核对逐步日志。原始记录、图像和本地配置请留在 `runs/` 与 `local/`，均由 Git 忽略。不要将真实数据或凭据提交到公开仓库。
