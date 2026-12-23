# 仿真执行

C 线采集与相对示教文档见 [`teach` 分支的 MOD.md](https://github.com/os-till-go/wuji-bottle-agent/blob/teach/MOD.md)。

安装 OSMesa（Debian/Ubuntu 的 `libosmesa6`）后，从仓库根目录运行 `bash deploy.sh --dex`。部署脚本会将仿真依赖安装到同一个 `.venv`，复用固定版本 [DexJoCo-X](https://github.com/dexjoco-x/DexJoCo-X-public/tree/39f7c25018f674232ffcf385a61b89a116fde02d) 代码和资产，并在 CPU 上执行原语自检。默认检出到 `local/dexjoco-x`。也可用 `DEXJOCO_X_ROOT` 指定已有的同版 checkout。资产遵循上游许可。无需下载演示数据集或模型权重。所有输出目录须为新目录。

```bash
bash run.sh dex --out runs/probe
.venv/bin/python test_dex_gateway.py --out runs/loopback
# 只有以下命令调用实际配置模型，先确认预算与数据权限
bash run.sh dex-model --out runs/model-probe
```

试验场为上游 bimanual_photograph 开发场景，固定种子 124778，仅借用双臂与灵巧手。不是瓶子分类评测。原语直接使用 Executor 和原生 shape_targets，未映射到现场硬件。参考 [dex.cells](dex.cells) 和[工具描述](sim_prompt/agent.md)。试验可重复调整动作，最多 32 次工具调用，默认右手。state 返回实测值，preview 和 reach 检查直线段运动学，hand 在预检后移动。arc 直接调用上游圆弧实现。没有全路径碰撞检查，不能当作真机规划器。

```python
s = robot.state("right")
xyz = list(s["grasp"])
xyz[2] += 0.012
if robot.preview("right", xyz)["kinematics_ok"]:
    print(robot.hand("right", xyz=xyz, point="grasp"))
    print(robot.fingers("right", shape="wrap", amount=0.25))
```

仿真 success 仅代表 hand 推进且未报告 blocked、fingers 推进且无中止。逐调用的 intent/result 保留指令、实测、控制步与耗时。仿真模式没有现场录像，也不验收抓持。

## 现场部署缺口

| 所需能力 | 当前代码和剩余工作 |
| --- | --- |
| 真机通信与执行 | `teach` 可只读采集。自动执行需要现场确认的 Franka 和 Wuji 驱动、ROS 2 控制接口、关节名与单位映射，以及可取消的轨迹适配器。 |
| 三类瓶与目标位姿 | 需要相机标定、时钟对齐、物体和容器到机器人基座的坐标变换，以及三类实物的尺寸和质量。 |
| 规划与现场保护 | 需要现场机器人的 MoveIt 2 配置、规划场景与碰撞检查、速度和工作空间限制，并验证反馈中断时的停止与现场急停。 |
| 抓持、滑落与放置验收 | 需要将带时间戳的关节、接触或物体位姿反馈接入核验，按瓶类验证抓起、搬运和释放后稳定。 |
| 目标模型联调 | 回环夹具覆盖工具协议。现场指定模型还需验证其流式输出、工具选择、超时和可用性。 |
