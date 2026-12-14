# From wheel speeds to a pose on the map

[Project overview](../README.md) · [Architecture](architecture.md) · [EKF implementation](../modules/Ros2_sensor_fusion)

Imagine that the left wheel travels at 0.10 m/s and the right at 0.30 m/s.
The robot bends to the left. How tight is the turn? Where will the robot be
one second later? And what happens if one wheel slips?

## One axle, two ways to describe motion

The differential drive describes the hardware. The unicycle model describes
the motion of the midpoint of the axle. Its pose is **(x, y, θ)**, where θ
is the heading in the odometry frame. Under rolling without lateral slip,
the only instantaneous motions are forward travel and rotation about the
vertical axis. In ROS these are `linear.x` in m/s and `angular.z` in rad/s.

The configured wheel radius **r** is 0.0346 m. The wheel separation **b** is
0.20 m. With wheel rates in rad/s and positive signs for forward travel,

```text
left  = r × left_rate                 right = r × right_rate
v     = (right + left) / 2            ω     = (right − left) / b

dx/dt = v cos θ                       dy/dt = v sin θ
dθ/dt = ω
```

For the example above, **v = 0.20 m/s** and **ω = 1 rad/s**. The centre of
the axle traces a circle of radius **v / ω = 0.20 m**. Starting at the
origin facing along +x, one second of constant motion gives an ideal pose
of about **(0.168 m, 0.092 m, 1 rad)**. This is a geometric reference for
steady motion. The actual robot takes time to accelerate.

Two useful limits follow directly. Equal wheel speeds give a straight line,
so avoid dividing by zero to compute a turning radius. Equal and opposite
wheel speeds give zero forward motion and a rotation about the axle midpoint.

## What the filter knows

The extended Kalman filter (EKF) carries six estimates. Position and heading
describe where the robot is. Forward speed and yaw rate describe how it is
moving. A sixth value estimates the yaw gyroscope's bias. The filter also
tracks uncertainty and correlations between these values.

| ROS input | Role in the estimate | Why it matters |
| --- | --- | --- |
| `/cmd_vel/accepted` · `Twist` | Predict the response to the accepted command | A requested command on `/cmd_vel` can differ from what the driver accepts |
| `/enc/twist_meas` · `TwistStamped` | Correct forward speed and yaw rate | Encoders measure wheel rotation and can overstate travel during slip |
| `/imu` · `Imu` | Correct yaw rate and gyro bias using `angular_velocity.z` | The gyro senses body rotation even when the wheels lose traction |

In the default `twist` mode the STM32 driver already converts the encoder
measurements to body velocities. The EKF uses them directly. In the alternate
`joint_states` mode the filter performs the wheel conversion itself and needs
the joint names, signs and geometry.

### Prediction

The filter advances x, y and θ with the current velocity and heading.
It then moves each speed toward the accepted reference using a first-order
response. For a time step Δt, the forward speed evolves as

```text
v_next = v_ref + (v − v_ref) exp(−alpha_v × Δt)
```

The same equation applies to ω with `alpha_w`. The defaults of 5 and 8 per
second give time constants of 0.20 s and 0.125 s. After one time constant
about 63% of a step change has taken effect in the prediction alone.
The filter predicts at a nominal 50 Hz and subdivides long intervals into
steps of at most 20 ms. The exponential update applies to the speeds.
The position update uses the heading at the beginning of each step.

### Correction

Each observation is compared with the prediction. For the gyroscope the
expected reading is **ω + bias**. A small persistent discrepancy can therefore
change the bias estimate. Larger measurement variance reduces the influence
of that observation. The filter uses the IMU's reported yaw-rate variance
when it is positive and finite, falling back to the configured variance.

The filter checks discrepancies relative to their uncertainty using a
Mahalanobis gate. The default thresholds are 9.0 for the gyro and 9.21 for
the two encoder components together. Measurements up to 5 ms late can be
treated as simultaneous. Older ones are rejected. Inspect timestamps,
sensor axes and units before relaxing either check.

## Why the robot needs both odometry and a map

```text
map ── SLAM ──► odom ── EKF ──► base_link ── robot description ──► laser_link
```

- **Local motion** stays continuous in `odom`. The EKF publishes `/odom`
  and owns the transform from `odom` to `base_link`. Straight-line wheel
  slip can still fool it because the yaw gyro cannot measure forward travel.
- **Global corrections** belong to the selected SLAM backend. Recognising a
  previous location can shift `map → odom` while local odometry remains smooth.
- **Encoder-only odometry** on `/odom/solo` is a comparison signal. It
  publishes no transform, so it cannot compete with the EKF.

## Diagnose the estimate before tuning it

| Observation | First comparison |
| --- | --- |
| The robot turns in the wrong direction in odometry | Compare the signs of encoder and IMU `angular.z` during the same turn |
| Straight runs consistently appear too long or short | Check wheel radius, encoder scaling and slip against a measured distance |
| Straight travel looks right but the turn angle is wrong | Check wheel separation and compare encoder yaw rate with the gyro |
| A wall rotates or doubles in the map | Check scan timing and the selected LiDAR transform before changing filter noise |
| Only the global pose jumps on returning to a room | Compare `map → odom` with `odom → base_link` to isolate a SLAM correction |

The defaults live in `modules/Ros2_sensor_fusion/config/ekf.yaml`. The node
is in `modules/Ros2_sensor_fusion/src/ekf/src/ekf_node.cpp`. Compare geometry
with the [robot model](../src/robot_descriptor/descriptor/robot_core.xacro)
and the [STM32 driver](../drivers/Ros2_stm32_driver). Compare a repeatable route
before and after changing a single parameter.
