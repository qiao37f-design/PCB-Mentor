"""无损均匀线的行波练习。输入是教学假设，不能从布线长度推断真实阻抗。"""
import math


def reflection(termination, z0):
    return 1.0 if termination == "open" else (termination - z0) / (termination + z0)


def port(z0, load):
    """纯电阻端口，返回功率占入射功率的比例。无穷大用空值和明确标记表示。"""
    gamma = reflection(load, z0)
    rho = abs(gamma)
    # 接近短路时，分母 1 - |Γ| 有效位不足。对纯电阻直接取阻值之比。
    total = load == "open" or load == 0
    return dict(gamma=gamma, reflected=rho*rho, delivered=1-rho*rho,
                vswr=None if total else max(z0/load, load/z0),
                vswr_infinite=rho == 1,
                return_loss_db=None if rho == 0 else (0.0 if rho == 1 else -20*math.log10(rho)),
                return_loss_infinite=rho == 0)


def standing(metrics):
    """在距负载 0 至 1 个波长处合成两列相向行波，入射电压幅度为 1。"""
    gamma = metrics["gamma"]
    rows = []
    for i in range(401):
        distance = i / 400
        # 对 λ/4 的整数倍直接取实数，以免短路、开路波节显示为残余小电压。
        if i % 100 == 0:
            amplitude = 1 + (-1)**(i//100)*gamma
        else:
            phase = 4 * math.pi * distance
            amplitude = abs(1 + gamma * complex(math.cos(phase), math.sin(phase)))
        rows.append((distance, amplitude))
    return dict(samples=rows, units=["距负载的波长数", "电压幅度与入射幅度之比"])


def step(config):
    """由每轮入射增量累加到端口，时间零点在源端。仅计算最初六次到达。"""
    v, z, rs, rl, delay = (config[k] for k in
                          ("step_v", "z0_ohm", "source_ohm", "load_ohm", "delay_ns"))
    metrics = port(z, rl)
    gs, gl = reflection(rs, z), metrics["gamma"]
    launch = v*z/(z+rs)
    loop = gs*gl
    stable = abs(loop) < 1
    settled = None
    if stable:
        settled = v if rl == "open" else v*rl/(rs+rl)
    near, far = launch, 0.0
    rows = [dict(ns=0, end="source", incident_v=launch, near_v=near, far_v=far)]
    for k in range(6):
        forward = launch*loop**k
        far += (1+gl)*forward
        rows.append(dict(ns=(2*k+1)*delay, end="load", incident_v=forward, near_v=near, far_v=far))
        back = gl*forward
        near += (1+gs)*back
        rows.append(dict(ns=(2*k+2)*delay, end="source", incident_v=back, near_v=near, far_v=far))
    return dict(launch_v=launch, source_gamma=gs, port=metrics, round_trip=loop,
                converges=stable, limit_v=settled, arrivals=rows)
