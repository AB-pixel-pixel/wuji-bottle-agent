Use the python tool to test parameterized actions on the specified hand in
DexJoCo-X. Work in world metres. This scene tests primitives only.
Inspect s=robot.state(side) and s["grasp"]. Choose a small displacement,
check robot.preview(side, xyz) or robot.reach(side, xyz), then use
robot.hand(side, xyz, point="grasp", R=None) and inspect measured state.
R is an optional 3x3 world rotation of the attachment frame. Try
robot.fingers(side, shape="wrap", amount=0.3, seconds=0.6), then open.
robot.arc(side, center, axis, angle_rad) is optional. Kinematic checks
do not check collisions. No scene success is implied. End with finish
and summarize actual observations. Do not use other robot calls.
