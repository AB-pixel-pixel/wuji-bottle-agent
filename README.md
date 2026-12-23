# Wuji Bottle Agent

在 Linux 上部署 [HexaShell](https://github.com/HexaFuture/HexaShell) Agent，运行瓶子流程的合成自检或 DexJoCo-X 仿真原语探针。合成用例覆盖矿泉水 `water` 到左平台，以及洗衣液 `detergent` 和洗洁精 `dish_soap` 到右篮的流程定义。

现场示教与只读采集入口见 [`teach` 分支](https://github.com/os-till-go/wuji-bottle-agent/tree/teach)。真机部署所需的接入项见[联调说明](MOD.md#现场部署缺口)。

## 安装与自检

使用 Linux x86_64、支持 Landlock 与 seccomp 的内核、Python 3.11（含 `venv`）、Git、tar 和 `flock`（util-linux）。首次安装需要访问 GitHub 和 Python 包镜像。以下命令创建仓库内的 `.venv`，安装固定版本的依赖，初始化 HexaShell，并验证视频写入与读回、沙箱和合成工具流程。

```bash
git clone https://github.com/os-till-go/wuji-bottle-agent.git
cd wuji-bottle-agent
bash deploy.sh
bash run.sh smoke --out runs/smoke-01
```

安装自检结果和依赖快照 `installed.txt` 位于终端给出的 `runs/deploy-*/`。用 `PYTHON_BIN=/path/to/python3.11 bash deploy.sh` 指定解释器。启动器使用当前仓库的 `.venv`，每次运行填写一个新输出目录。

仿真默认使用 OSMesa。Debian/Ubuntu 可用 `sudo apt-get install libosmesa6` 安装系统库。

```bash
bash deploy.sh --dex
bash run.sh dex --out runs/dex-01
```

仿真新会话会采用同一默认后端，无需手动导出渲染变量。已有固定版本的 DexJoCo-X checkout 可通过 `DEXJOCO_X_ROOT` 复用。因下载中断留下的旧版本或不完整 checkout 会报错，保留其内容供检查。见[仿真说明](MOD.md#仿真执行)。

更新用 `git pull --ff-only` 后重跑对应部署命令。直接运行 `agent.py` 时可用 `--source` 指向本地固定版本的 HexaShell checkout。安装完成后可运行 `.venv/bin/python -m unittest discover` 与 `.venv/bin/python test_gateway.py`，后者只使用回环测试网关。

| 模式 | 决策与反馈 | 适用场景 |
| --- | --- | --- |
| smoke | 上游 ScriptGateway、合成反馈与合成画面 | 无设备、无模型的首次自检 |
| model | 真实模型网关、合成反馈 | 测试所选模型的工具使用，可能计费 |
| dex | 固定脚本调用 MuJoCo 原语 | 验证位移和闭指 |
| dex-model | 网关模型选取参数，MuJoCo 执行 | 测试模型工具调用 |

## HexaShell 模型与工具

子模块锁定 [11d48444](https://github.com/HexaFuture/HexaShell/tree/11d48444ca8a09413cb03fe9d6e2521d3e1e8fa3)。启动时从该提交导出运行包到临时目录，加入 [Robot 代理](proxy.py)，不改上游工作树。复用上游 Episode、Conversation、模型网关、Python 沙箱、工具协议及记录器。模型调用 `python` 和 `finish`，沙箱内通过 `robot.look()` 获取进度。专用工具的定义见[提示词](prompts/bottle.md)。

```text
find → measure → open → grasp → holding → lift → holding
     → transport → release → verify_place
```

工具请求对应核验，包含接触、离桌、滑移和释放后稳定性检查。未接入自动三维定位、运动规划、闭环控制或自主视觉裁判。模型权重及服务不随仓库分发。

配置上游所用的 `HEXASHELL_MODEL`、`HEXASHELL_API_BASE` 与 `OPENAI_API_KEY`，由本地环境注入密钥。API 地址填服务提供的基础路径，例如 OpenAI 兼容网关通常以 `/v1` 结尾，HexaShell 会追加具体接口。远程网关使用 HTTPS，本机回环可用 HTTP。默认使用 OpenAI 兼容工具调用接口，可用 `--no-stream` 切换。Anthropic Messages 接口用 `--api anthropic` 并保持流式。可先用 `.venv/bin/python test_gateway.py` 验证回环工具协议。

```bash
# 仅合成场景，模型请求上限由 --turns 指定
bash run.sh model --turns 16 --seconds 600 --out runs/model-01
```

网关不自动重发，异常先查发出意图和返回日志。时间预算不代替看护。

## 结果目录

| 文件 | 内容 |
| --- | --- |
| `00-start.json`、`*-summary.json` | 运行模式、时钟起点、总耗时、阶段、停止原因、调用数、令牌和媒体异常 |
| `*-intent.json`、`*-result.json` | 每步的动作、核验条件、回答、耗时和动作前后视频帧号 |
| `*-request-*.json`、`*-reply-*.json`、`*-failed-*.json` | 模型请求意图与耗时，失败单列 |
| `media/<view>.mp4`、`media/<view>.csv` | 各视角全程视频及逐帧主机采集时间（smoke 为合成画面） |
| `media/*.jpg` | 每路开始、结束及每步前后照片。中断时可能只有部分照片 |
| `episodes/*/` | HexaShell 的事件、对话、代码单元、工具返回和最终判定 |

`elapsed_ms` 相对 `start_monotonic_ns`。若进程被强制杀死，末尾视频或总结可能不完整，保留原目录并核对逐步日志。原始记录和本地配置请留在 `runs/` 与 `local/`，均由 Git 忽略。不要将真实数据或凭据提交到公开仓库。
